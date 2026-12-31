"""Persistent public CLI transport, one outstanding request, no automatic replay."""
from __future__ import annotations

import json
import os
from re import fullmatch
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from .core import StudioError, _path_without_links, daemon_cli_options, python_executable, settings_path
from .external import run, spawn
from .chat_protocol import frames

if TYPE_CHECKING:
    from .core import Controller, Job

# Local stdin delivery is not proof of daemon admission. An unresponsive child
# must not block the Qt thread or release the durable request_id for replay.
CHAT_STDIN_WRITE_TIMEOUT_SECONDS = 10.0


class ChatClient:
    def __init__(self, core: Controller):
        self.core = core
        self.lock = threading.RLock()
        self.session_id = "studio-" + uuid4().hex
        self.pending: str | None = None
        self._pending_user_text_sha256: str | None = None
        self._pending_daemon_instance_id: str | None = None
        self._preparing_request: str | None = None
        # The pending request is bound to this endpoint for its entire life.
        # Switching ports during resume could otherwise poll the wrong daemon.
        self.daemon_url = core.settings.daemon_url
        self.daemon_options = daemon_cli_options(core.settings)
        # A final stays pending until the GUI confirms its presentation.
        self._awaiting_gui_ack: str | None = None
        self._confirmed_failed: dict[str, str] | None = None
        self.started_at = 0.0
        self.job: Job | None = None
        self.checkpoint = _path_without_links(settings_path(core.root).with_name("chat-checkpoint.json"))
        if self.checkpoint.is_file():
            if self.checkpoint.stat().st_size > 4096:
                raise StudioError("Nieprawidłowy checkpoint rozmowy")
            try:
                saved = json.loads(self.checkpoint.read_bytes())
            except (ValueError, RecursionError) as exc:
                raise StudioError("Nieprawidłowy checkpoint rozmowy") from exc
            if not isinstance(saved, dict):
                raise StudioError("Nieprawidłowy checkpoint rozmowy")
            for key in ("session_id", "request_id"):
                value = saved.get(key)
                if key == "request_id" and value is None:
                    continue
                if not isinstance(value, str) or not fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
                    raise StudioError("Nieprawidłowy identyfikator checkpointu")
            if saved.get("daemon_url") not in (self.daemon_url, self.daemon_url + "/"):
                if saved.get("request_id"):
                    raise StudioError("Checkpoint pochodzi z innego albo niezweryfikowanego endpointu; nie wznawiaj na obcym daemonie")
                # A completed conversation from a different endpoint must not
                # silently become the local history of a newly chosen daemon.
            else:
                self.session_id = saved["session_id"]
                self.pending = saved.get("request_id")
                digest = saved.get("user_text_sha256")
                if digest is not None and (
                    not isinstance(digest, str) or fullmatch(r"[0-9a-f]{64}", digest) is None
                    or self.pending is None
                ):
                    raise StudioError("Nieprawidłowy hash wiadomości checkpointu")
                self._pending_user_text_sha256 = digest
                pin = saved.get("expected_daemon_instance_id")
                if "expected_daemon_instance_id" in saved and (
                    not isinstance(pin, str) or fullmatch(r"[A-Za-z0-9_.:-]{1,256}", pin) is None
                    or self.pending is None or digest is None
                ):
                    raise StudioError("Nieprawidłowa instancja checkpointu")
                self._pending_daemon_instance_id = pin

    def _save(self) -> None:
        self.checkpoint.parent.mkdir(parents=True, exist_ok=True)
        _path_without_links(self.checkpoint)
        data = {"session_id": self.session_id, "request_id": self.pending,
                "daemon_url": self.daemon_url}
        if self.pending is not None and self._pending_user_text_sha256 is not None:
            data["user_text_sha256"] = self._pending_user_text_sha256
        if self.pending is not None and self._pending_daemon_instance_id is not None:
            data["expected_daemon_instance_id"] = self._pending_daemon_instance_id
        fd, name = tempfile.mkstemp(dir=self.checkpoint.parent, prefix=".chat-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(data, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.checkpoint)
        finally:
            Path(name).unlink(missing_ok=True)

    def select_session(self, session_id: str) -> None:
        """Change the selected conversation only with no live or pending turn.

        The daemon is never asked to replay or move a request. A session may
        be reselected only while its transport is disconnected.
        """
        from .chat_session_catalog import SESSION_ID
        if not isinstance(session_id, str) or SESSION_ID.fullmatch(session_id) is None:
            raise StudioError("Nieprawidłowy identyfikator rozmowy")
        with self.lock:
            if (self.pending or self._awaiting_gui_ack
                    or (self.job is not None and not self.job.done.is_set())):
                raise StudioError(
                    "Najpierw rozstrzygnij turę i rozłącz transport; sesja nie zostanie zmieniona")
            if session_id == self.session_id:
                return
            previous = self.session_id
            self.session_id = session_id
            self.job = None
            self._confirmed_failed = None
            try:
                self._save()
            except OSError:
                self.session_id = previous
                raise

    def _require_same_endpoint(self) -> None:
        if self.core.settings.daemon_url != self.daemon_url:
            raise StudioError("Zmieniono endpoint daemona; rozłącz klienta i rozstrzygnij poprzednią turę przed ponownym połączeniem")
        if daemon_cli_options(self.core.settings) != self.daemon_options:
            raise StudioError("Niezgodność zweryfikowanego endpointu daemona")

    def connection_command(self) -> list[str]:
        self._require_same_endpoint()
        return [python_executable(self.core.settings), "-X", "utf8", str(self.core.root / "run.py"),
                "--chat-ollama", "--ensure-daemon", *self.daemon_options,
                "--ollama-model", self.core.settings.model, "--session-id", self.session_id]

    def resume_command(self, request: str) -> list[str]:
        self._require_same_endpoint()
        return [python_executable(self.core.settings), "-X", "utf8", str(self.core.root / "run.py"),
                "--daemon-result", request, *self.daemon_options]

    def connect(self) -> None:
        if not self.core.settings.model:
            raise StudioError("Wybierz model Ollama w ustawieniach")
        # Validate endpoint/model before reserving a long-lived job. Otherwise
        # changing the selected daemon leaves an unfinished "chat" reservation
        # and blocks the next connection attempt even though no process spawned.
        argv = self.connection_command()
        job = self.core._reserve("chat")
        self.job = job
        def worker() -> None:
            try:
                proc = spawn(argv, cwd=self.core.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=self.core.child_environment(profile=True))
                job.proc, job.pid, job.state = proc, proc.pid, "running"
                self.core.emit("chat", "state", job.snapshot())
                assert proc.stdout is not None and proc.stderr is not None
                output = proc.stdout
                # stderr is redacted and bounded by the shared reader; stdout is private protocol.
                stderr = threading.Thread(target=self.core._read, args=(job, proc.stderr), daemon=True)
                stderr.start()
                def reader() -> None:
                    try:
                        for payload in frames(output):
                            self.receive(payload)
                    except (OSError, ValueError, subprocess.SubprocessError):
                        job.error = "chat_protocol_error"
                        self._emit_transport_protocol_error()
                        job.cancel.set()
                thread = threading.Thread(target=reader, daemon=True)
                thread.start()
                while proc.poll() is None:
                    if job.cancel.wait(0.1):
                        proc.terminate()
                        try:
                            proc.wait(3)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait(3)
                        break
                    self._check_wait_timeout()
                thread.join(3)
                stderr.join(3)
                job.returncode = proc.returncode
                if not job.cancel.is_set() and job.error is None:
                    job.error = "chat_transport_exit:" + str(proc.returncode)
                job.state = "failed" if job.error else "stopped" if job.cancel.is_set() else "failed"
            except (OSError, ValueError) as exc:
                job.state, job.error = "failed", type(exc).__name__
            finally:
                job.output.clear()
                job.finished = time.time()
                job.done.set()
                self.core.emit("chat", "state", job.snapshot())
                self._emit_transport_closed(failed=bool(job.error))
        threading.Thread(target=worker, daemon=True).start()

    def _wait_budget(self) -> int:
        from latka_jazn.core.local_budget import qwen_budget
        if getattr(getattr(self.core, "settings", None), "model", "").rsplit("/", 1)[-1].lower().startswith("qwen3"):
            return max(180, qwen_budget(os.environ.get("JAZN_MODEL_MAX_OUTPUT_TOKENS", "800"), self.core.settings.model) + 45)
        return 180

    def _check_wait_timeout(self) -> None:
        with self.lock:
            if (self.pending and self.started_at and self._confirmed_failed is None
                    and self._awaiting_gui_ack is None and time.monotonic() - self.started_at > ChatClient._wait_budget(self)):
                self.started_at = 0
                self.core.emit("chat", "chat_state", f"Oczekiwanie przekroczyło {ChatClient._wait_budget(self)} s. Nie wysłano ponownie wiadomości; wznów ten sam wynik.")

    def _emit_transport_protocol_error(self) -> None:
        """A protocol failure is not evidence of a request when none is pending."""
        with self.lock:
            pending = self.pending is not None
        message = (
            "Błąd transportu. Zachowano request_id; użyj Wznów wynik."
            if pending else
            "Błąd transportu bez aktywnego żądania. Brak request_id do wznowienia."
        )
        self.core.emit("chat", "chat_state", message)

    def _emit_transport_closed(self, *, failed: bool) -> None:
        """Report pending/accepted/idle state without replay or checkpoint mutation."""
        with self.lock:
            pending = self.pending
            awaiting_gui_ack = bool(pending and self._awaiting_gui_ack == pending)
        if awaiting_gui_ack:
            message = (
                "Transport zamknięty. Zaakceptowany wynik oczekuje na "
                "potwierdzenie w Studio; zachowano request_id."
            )
        elif pending:
            message = "Transport zamknięty. Nierozstrzygnięte żądanie zachowano do wznowienia."
        elif failed:
            message = "Transport zamknięty z błędem. Brak oczekującego żądania do wznowienia."
        else:
            message = "Transport zamknięty. Brak nierozstrzygniętego żądania w tej sesji."
        self.core.emit("chat", "chat_state", message)

    def _prepare_admission(self, message: str) -> tuple[str, str]:
        self._require_same_endpoint()
        checked = run([python_executable(self.core.settings), "-X", "utf8", "-m",
                       "tools.jazn_run_studio.validation_worker"], cwd=self.core.root,
                      data=json.dumps({"mode": "prepare_admission", "message": message,
                                       "session_id": self.session_id,
                                       "daemon_url": self.daemon_url}, ensure_ascii=False).encode("utf-8"),
                      timeout=10)
        if checked.returncode or len(checked.stdout) > 4096:
            raise StudioError("Niezweryfikowana instancja przed submit")
        result = json.loads(checked.stdout)
        pin, digest = result.get("daemon_instance_id"), result.get("user_text_sha256")
        if (result.get("admission_verified") is not True
                or not isinstance(pin, str) or fullmatch(r"[A-Za-z0-9_.:-]{1,256}", pin) is None
                or not isinstance(digest, str) or fullmatch(r"[0-9a-f]{64}", digest) is None):
            raise StudioError("Niezweryfikowana instancja przed submit")
        return pin, digest

    def send(self, message: str) -> str:
        self._require_same_endpoint()
        with self.lock:
            if self.pending:
                raise StudioError("Najpierw odbierz wynik poprzedniego request_id; wiadomość nie zostanie powtórzona")
            if not message.strip() or len(message.encode("utf-8")) > 65536:
                raise StudioError("Wiadomość musi zawierać od 1 do 65536 bajtów")
            job = self.job
            if job is None or job.proc is None or job.proc.poll() is not None or job.proc.stdin is None:
                raise StudioError("Najpierw połącz lokalny czat")
            self.pending = "studio-turn-" + uuid4().hex
            self._confirmed_failed = None
            # Reserve in memory, then acquire live evidence off the GUI thread.
            # No bytes can reach stdin before the pinned checkpoint is durable.
            write_done = threading.Event()
            owned_job = job
            stdin = job.proc.stdin
            request_id = self.pending
            self._preparing_request = request_id
            self._pending_daemon_instance_id = None
            self._pending_user_text_sha256 = None
            session_id = self.session_id

            def write_once() -> None:
                try:
                    pin, digest = self._prepare_admission(message)
                    with self.lock:
                        self._require_same_endpoint()
                        if (self.pending != request_id or self._preparing_request != request_id
                                or self.session_id != session_id or self.job is not owned_job
                                or owned_job.cancel.is_set() or owned_job.proc is None
                                or owned_job.proc.poll() is not None):
                            raise StudioError("Stan transportu zmienił się przed submit")
                        self._pending_daemon_instance_id = pin
                        self._pending_user_text_sha256 = digest
                        self._save()
                        self._preparing_request = None
                    payload = {"message": message, "session_id": session_id, "request_id": request_id,
                               "expected_daemon_instance_id": pin}
                    data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
                except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError, StudioError):
                    with self.lock:
                        if self.pending == request_id and self._preparing_request == request_id:
                            # No transport write has been attempted. If a
                            # checkpoint write was attempted, retain its identity.
                            if self._pending_daemon_instance_id is None:
                                self.pending = None
                                self.started_at = 0.0
                            self._preparing_request = None
                    self.core.emit("chat", "chat_state", "Nie wysłano wiadomości — brak dowodu przyjęcia: " + request_id)
                    return
                try:
                    threading.Thread(target=watch_write, name="jss-chat-stdin-watchdog", daemon=True).start()
                    stdin.write(data)
                    stdin.flush()
                except (OSError, ValueError, RuntimeError):
                    self.core.emit("chat", "chat_state",
                        "Niepewny transport. Zachowano request_id; wznów ten sam wynik bez ponowienia wiadomości.")
                    owned_job.cancel.set()
                finally:
                    write_done.set()

            def watch_write() -> None:
                if not write_done.wait(CHAT_STDIN_WRITE_TIMEOUT_SECONDS):
                    self.core.emit("chat", "chat_state",
                        "Nie zakończono zapisu do transportu; zachowano request_id: " + str(request_id))
                    owned_job.cancel.set()

            self.started_at = time.monotonic()
            threading.Thread(target=write_once, name="jss-chat-stdin-write", daemon=True).start()
            return request_id

    def _verify_terminal_failure(
        self, payload: dict[str, Any], request: str, *, expected_proof: dict[str, str] | None = None,
    ) -> dict[str, str] | None:
        try:
            self._require_same_endpoint()
            checked = run([python_executable(self.core.settings), "-X", "utf8", "-m",
                           "tools.jazn_run_studio.validation_worker"], cwd=self.core.root,
                          data=json.dumps({"mode": "terminal_failure", "payload": payload,
                                           "request_id": request, "session_id": self.session_id,
                                           "daemon_url": self.daemon_url,
                                           "expected_proof": expected_proof}, ensure_ascii=False).encode("utf-8"),
                          timeout=10)
            if checked.returncode or len(checked.stdout) > 2097152:
                return None
            result = json.loads(checked.stdout)
            proof = result.get("failure_proof") if isinstance(result, dict) else None
            if (not isinstance(result, dict) or result.get("terminal_failure_verified") is not True
                    or not isinstance(proof, dict)
                    or any(not isinstance(value, str) for value in proof.values())
                    or proof.get("request_id") != request or proof.get("session_id") != self.session_id
                    or proof.get("daemon_url") != self.daemon_url or not proof.get("daemon_instance_id")
                    or (self._pending_daemon_instance_id is not None
                        and proof.get("daemon_instance_id") != self._pending_daemon_instance_id)
                    or (self._pending_user_text_sha256 is not None
                        and proof.get("user_text_sha256") != self._pending_user_text_sha256)
                    or (expected_proof is not None and proof != expected_proof)):
                return None
            if expected_proof is not None:
                from latka_jazn.core.local_observations import safe_metrics
                self._failure_metrics = safe_metrics(result.get("turn_metrics"))
            return proof
        except (OSError, ValueError, TypeError, subprocess.SubprocessError, StudioError):
            return None

    def receive(self, payload: dict[str, Any]) -> None:
        with self.lock:
            request = self.pending
            if self._preparing_request is not None:
                return  # No admitted request exists while preflight is in progress.
        if not request:
            self.core.emit("chat", "chat_state", "Odebrano diagnostykę transportu bez aktywnego żądania.")
            return
        nested = payload.get("result")
        candidate = nested if isinstance(nested, dict) else payload
        code_value = payload.get("error_code") or candidate.get("error_code")
        if (payload.get("ok") is False or candidate.get("ok") is False) and code_value:
            code = str(code_value)
            if not code.isascii() or not code.replace("_", "").isalnum() or len(code) > 100:
                code = "runtime_error"
            proof = self._verify_terminal_failure(payload, request)
            confirmed = proof is not None and proof.get("error_code") == code
            with self.lock:
                if self.pending == request:
                    if confirmed and self._awaiting_gui_ack is None:
                        self._confirmed_failed = proof
                        self.started_at = 0
                    elif self._confirmed_failed is not None:
                        return
                else:
                    return
            message = (
                "Potwierdzona nieudana tura: " + code +
                ". Bez ponawiania wiadomości możesz wybrać Zamknij nieudaną turę."
                if confirmed else
                "Runtime zgłosił błąd: " + code +
                ". Brak potwierdzenia terminalnego wyniku; zachowano request_id."
            )
            self.core.emit("chat", "chat_state", message)
            return
        # No unaccepted candidate or user prompt is sent into the shared log registry.
        self._require_same_endpoint()
        checked = run([python_executable(self.core.settings), "-X", "utf8", "-m",
                       "tools.jazn_run_studio.validation_worker"], cwd=self.core.root,
                      data=json.dumps({"payload": payload, "request_id": request,
                                       "session_id": self.session_id,
                                       "daemon_url": self.daemon_url}, ensure_ascii=False).encode("utf-8"), timeout=30)
        if checked.returncode or len(checked.stdout) > 2097152:
            raise ValueError("Final validator failed")
        result = json.loads(checked.stdout)
        if result.get("accepted") is True and result.get("live_authority_verified") is True:
            with self.lock:
                if self.pending != request:
                    raise ValueError("Request changed during validation")
                if (self._pending_daemon_instance_id is not None
                        and result.get("daemon_instance_id") != self._pending_daemon_instance_id):
                    self.core.emit("chat", "chat_state", "Brak zaakceptowanej wypowiedzi z przypisanej instancji; zachowano request_id.")
                    return
                if (self._pending_user_text_sha256 is not None
                        and result.get("user_text_sha256") != self._pending_user_text_sha256):
                    self.core.emit("chat", "chat_state",
                        "Niezgodny hash wiadomości; zachowano request_id.")
                    return
                if self._awaiting_gui_ack == request:
                    return  # Duplicate transport completion, not a second visible turn.
                self._awaiting_gui_ack = request
            # No durable checkpoint is cleared here: a GUI/crash interruption
            # must retain the exact request_id for daemon-result recovery.
            self.core.emit("chat", "chat_final", result)
        else:
            self.core.emit("chat", "chat_state", "Brak zaakceptowanej wypowiedzi. Zachowano request_id: " + request)

    def acknowledge_final(self, request_id: str) -> None:
        """Clear a pending turn only after the accepted final reaches the GUI."""
        with self.lock:
            if not request_id or self.pending != request_id or self._awaiting_gui_ack != request_id:
                raise StudioError("Brak zaakceptowanego wyniku do potwierdzenia")
            previous_started = self.started_at
            self.pending = None
            self.started_at = 0.0
            try:
                self._save()
            except OSError:
                # An unsuccessful checkpoint update may never unlock another send.
                self.pending = request_id
                self.started_at = previous_started
                raise
            self._awaiting_gui_ack = None
            self._pending_user_text_sha256 = None
            self._pending_daemon_instance_id = None

    def can_resolve_terminal_failure(self) -> bool:
        with self.lock:
            return bool(self.pending and self._awaiting_gui_ack is None
                        and self._confirmed_failed is not None
                        and self._confirmed_failed.get("request_id") == self.pending)

    def resolve_terminal_failure(self, request_id: str) -> None:
        """Operator-only archive of an authenticated terminal failure, not a final ACK."""
        from re import fullmatch

        with self.lock:
            proof = self._confirmed_failed
            if (not request_id or fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id) is None
                    or self.pending != request_id or self._awaiting_gui_ack is not None
                    or proof is None or proof.get("request_id") != request_id
                    or proof.get("session_id") != self.session_id
                    or proof.get("daemon_url") != self.daemon_url):
                raise StudioError("Brak potwierdzonej terminalnej porażki dla tej tury")
            proof = dict(proof)

        # Never hold the shared client lock across a slow subprocess/HTTP
        # validation. GUI status polling also acquires this lock.
        self._failure_metrics: dict[str, float] = {}
        checked = self._verify_terminal_failure({}, request_id, expected_proof=proof)
        with self.lock:
            if (self.pending != request_id or self._awaiting_gui_ack is not None
                    or self._confirmed_failed != proof or self.session_id != proof["session_id"]):
                raise StudioError("Stan tury zmienił się podczas weryfikacji; nie zamknięto checkpointu")
            self._require_same_endpoint()
            if (checked != proof or (self._pending_daemon_instance_id is not None
                    and proof.get("daemon_instance_id") != self._pending_daemon_instance_id)
                    or (self._pending_user_text_sha256 is not None
                    and proof.get("user_text_sha256") != self._pending_user_text_sha256)):
                self._confirmed_failed = None
                raise StudioError("Utracono niezależny dowód terminalnej porażki; zachowano request_id")
            archive = _path_without_links(
                self.checkpoint.with_name("chat-terminal-failure-" + request_id + ".json")
            )
            if archive.is_file():
                try:
                    existing = json.loads(archive.read_text(encoding="utf-8"))
                except (OSError, ValueError, UnicodeError) as exc:
                    raise StudioError("Nie można zweryfikować archiwum błędu") from exc
                if any(existing.get(key) != value for key, value in proof.items()):
                    raise StudioError("Archiwum nie odpowiada bieżącej turze")
            else:
                data = {"schema_version": "jss_chat_failed_ack/v1", **proof,
                        "turn_metrics": self._failure_metrics,
                        "operator_acknowledged_at_utc": datetime.now(timezone.utc).isoformat(),
                        "automatic_replay_performed": False,
                        "accepted_finalization_claimed": False,
                        "contains_user_text": False}
                fd, name = tempfile.mkstemp(dir=archive.parent, prefix=".chat-failed-")
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as stream:
                        json.dump(data, stream, ensure_ascii=False)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(name, archive)
                finally:
                    Path(name).unlink(missing_ok=True)
            old_started = self.started_at
            self.pending, self.started_at = None, 0.0
            try:
                self._save()
            except OSError:
                self.pending, self.started_at = request_id, old_started
                raise
            self._confirmed_failed = None
            self._pending_user_text_sha256 = None
            self._pending_daemon_instance_id = None

    def resume(self) -> None:
        with self.lock:
            if self._preparing_request is not None:
                raise StudioError("Trwa weryfikacja przed submit; nie rozpoczęto odpytywania")
            request = self.pending
        if not request:
            raise StudioError("Brak oczekującego request_id")
        argv = self.resume_command(request)
        job = self.core._reserve("chat:resume")
        def worker() -> None:
            try:
                job.state = "running"
                done = run(argv, cwd=self.core.root, timeout=30)
                if len(done.stdout) > 2097152:
                    raise ValueError("poll_output_limit")
                payload = json.loads(done.stdout)
                if not isinstance(payload, dict):
                    raise ValueError("invalid_resume_payload")
                self.receive(payload)
                job.returncode = done.returncode
                if done.returncode:
                    code = payload.get("error_code")
                    label = str(code or "")
                    if not (label.isascii() and 1 <= len(label) <= 100
                            and label.replace("_", "").isalnum()):
                        label = ""
                    suffix = ":" + label if label else ""
                    job.state, job.error = "failed", f"resume_exit:{done.returncode}{suffix}"
                elif self.pending is None or self._awaiting_gui_ack == request:
                    job.state = "succeeded"
                elif payload.get("done") is False or payload.get("phase_result_ready") is False:
                    job.state = "succeeded"  # Successful poll; pending request is not a failure.
                    self.core.emit("chat:resume", "chat_state", "Wynik nadal oczekuje. Zachowano request_id; wznów tę samą turę.")
                else:
                    job.state, job.error = "failed", "resume_result_unaccepted"
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                job.state, job.error = "failed", type(exc).__name__
            finally:
                job.finished = time.time()
                # This is redacted, bounded state-only telemetry, not protocol
                # stdout or user text. It also makes chat:resume discoverable
                # in the operator's Output / Logi source selector.
                self.core.emit(
                    "chat:resume", "log",
                    f"{job.state}: {job.error or 'no_error'}",
                )
                job.done.set()
                self.core.emit("chat:resume", "state", job.snapshot())
        threading.Thread(target=worker, daemon=True).start()
