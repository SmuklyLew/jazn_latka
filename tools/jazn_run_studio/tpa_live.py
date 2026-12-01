"""Assisted acceptance client over canonical services, only in a fresh staging.

No lifecycle implementation lives here: Controller delegates start/status/stop
and restart to run.py/main.py; ChatClient owns the normal durable transport.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Protocol
import queue
import socket
import sys
import time
import threading
from uuid import uuid4

from .chat import ChatClient
from .core import Controller, Settings
from .external import run as run_external
from .probes import ollama, ollama_api_base
from .tpa_catalog import LIVE_CASES, TARGETS, scenario
from .tpa_reports import redact
from .tpa_reports import safe_child
from .tpa_paths import TOKEN_ENV, validate_staging
from .tpa_execution_plan import PhaseDeadline, PHASE_TIMEOUTS


def frame(value: dict) -> None:
    print(json.dumps(value, ensure_ascii=False), flush=True)


def _set_staged_environment(folder: Path) -> None:
    """Keep mutable daemon state inside the verified staged SYSTEM ROOT.

    The TPA evidence/claim directory belongs to the original operator ROOT,
    whereas the daemon workspace is owned exclusively by folder/SYSTEM.
    MEMORY stays disabled; nothing here attaches production memory.
    """
    stage = safe_child(folder, "SYSTEM")
    os.environ.update(
        JAZN_RUNTIME_WORKSPACE_DIR=str(safe_child(stage, "workspace_runtime")),
        JAZN_MEMORY_ROOT=str(safe_child(folder, "memory")),
        JAZN_OPERATOR_STATE_ROOT=str(safe_child(folder, "operator")),
        JAZN_MEMORY_MODE="off",
        JAZN_STUDIO_ACCEPTANCE_PROFILE="isolated",
    )


def cleanup(folder: Path, python: str) -> dict:
    """Read-only identity observation before stopping only a run-owned staging."""
    owner = safe_child(folder, "owner.json")
    for name in ("SYSTEM", "runtime", "memory", "operator"):
        safe_child(folder, name)
    if not owner.exists():
        return {"ok": True, "reason": "daemon_not_started"}
    if not owner.is_file() or owner.stat().st_size > 4096:
        raise ValueError("Nieprawidłowy dowód własności testowego daemona")
    saved = json.loads(owner.read_text(encoding="utf-8"))
    stage = folder / "SYSTEM"
    if not isinstance(saved, dict) or saved.get("root") != str(stage.resolve()) or not stage.is_dir():
        raise ValueError("Niezgodny katalog właściciela daemona")
    _set_staged_environment(folder)
    core = Controller(stage, Settings(python=python, daemon_url=saved["url"]))
    try:
        job = core.start_action("status")
        if not job.done.wait(45):
            return {"ok": False, "reason": "Nie zakończono weryfikacji tożsamości; odmowa zatrzymania."}
        # The status command emits its projection after potentially thousands
        # of log lines. Completion does not mean that the first 64 events
        # contain it. Drain bounded batches from this fresh Controller.
        evidence = cleanup_status_evidence(core)
        if (evidence.get("inactive_confirmed") is True
                and (job.state == "succeeded" or (
                    job.error == "process_exit:1" and job.returncode == 1
                ))):
            return {"ok": True, "reason": "own_daemon_inactive"}
        if not (job.state == "succeeded" and evidence.get("root_matches") is True and evidence.get("process_identity_confirmed") is True
                and evidence.get("endpoint_identity_matches") is True
                and evidence.get("version_matches") is True and evidence.get("heartbeat_fresh") is True
                and isinstance(evidence.get("instance_id"), str) and bool(evidence["instance_id"])
                and isinstance(saved.get("instance_id"), str) and bool(saved["instance_id"])
                and evidence.get("instance_id") == saved["instance_id"]):
            return {"ok": False, "reason": "Nie potwierdzono własnej instancji; odmowa stop obcego daemona."}
        stopped = core.start_action("stop")
        return {"ok": stopped.done.wait(45) and stopped.state == "succeeded", "reason": stopped.error or "canonical_stop"}
    finally:
        core.close()


# Per-channel fairness: a busy producer cannot hold a single consumer pass
# indefinitely, and critical events cannot starve ordinary diagnostic events.
TPA_EVENTS_PER_CHANNEL = 64


def drain(core: Controller, *, per_channel: int = TPA_EVENTS_PER_CHANNEL) -> list[tuple]:
    if per_channel < 1 or per_channel > 1024:
        raise ValueError("Nieprawidłowy limit partii zdarzeń TPA")
    events = []
    for channel in (core.critical_events, core.events):
        for _ in range(per_channel):
            try:
                events.append(channel.get_nowait())
            except queue.Empty:
                break
    return events


def cleanup_status_evidence(core: Controller) -> dict:
    """Read the status projection after job.done, not arbitrary event evidence.

    A fresh Controller has a 5000-entry ordinary queue. 128 bounded shares
    cover that capacity and allow for critical events, without endless waits.
    Missing/ambiguous evidence must still block cleanup.
    """
    observed = None
    for _ in range(128):
        events = drain(core)
        if not events:
            return observed or {}
        for source, kind, value in events:
            if source == "status" and kind == "evidence" and isinstance(value, dict):
                if observed is not None and observed != value:
                    return {}
                observed = value
    return {}


def capture_action(core: Controller, key: str, tick, records: list[dict]) -> dict:
    """Consume public events while the controller still owns its raw buffer.

    Controller deliberately clears Job.output before publishing completion.
    Retain redacted event evidence, never depend on that private buffer.
    """
    job = core.start_action(key)
    seen: list[tuple] = []

    def collect() -> int:
        events = drain(core)
        for event in events:
            seen.append(event)
            source, kind, value = event
            if source == job.key and kind == "log":
                frame({"event": "progress", "text": core.redactor.text(str(value))})
        return len(events)

    while not job.done.wait(0.1):
        collect()
        tick()
    time.sleep(0.03)
    # Completion may race a burst of diagnostics. Drain in bounded batches,
    # rechecking deadline/cancellation rather than looping until an endlessly
    # producing queue becomes empty.
    for _ in range(64):
        count = collect()
        tick()
        # Either queue may remain backlogged after a full 64-event share.
        if count < TPA_EVENTS_PER_CHANNEL:
            break
    raw = "\n".join(str(v) for source, kind, v in seen if source == job.key and kind == "log")
    try:
        diagnostic = redact(json.loads(raw), core.redactor)
    except ValueError:
        diagnostic = core.redactor.text(raw[-8000:])
    records.append({"action": key, "state": job.state, "exit_code": job.returncode, "observed": diagnostic})
    if job.state != "succeeded":
        raise ValueError("Kanoniczna operacja " + key + ": " + str(job.error)
                         + "; " + (core.redactor.text(raw[-1200:]) or "nie ustalono szczegółów; sprawdź log własnego daemona"))
    return next((v for _, kind, v in seen if kind == "evidence"), {})


def generation_failure(source: str, kind: str, value: object) -> str | None:
    """Classify terminal chat failures without exposing text, tokens or request IDs.

    Only an accepted chat_final can complete a live turn. A rejected final or
    failed transport must never be turned into a generic 120-second timeout.
    """
    if source != "chat":
        return None
    if kind == "state" and isinstance(value, dict) and value.get("state") == "failed":
        return "chat_transport_failed"
    if kind == "chat_state" and isinstance(value, str):
        reasons = (
            ("Potwierdzona nieudana tura:", "daemon_turn_failed"),
            ("Transport zamknięty z błędem", "chat_transport_closed"),
        )
        return next((code for prefix, code in reasons if value.startswith(prefix)), None)
    return None


def generation_warning(source: str, kind: str, value: object) -> str | None:
    """Nonterminal chat diagnostics are observations, not permission to fail/replay."""
    if source == "chat" and kind == "chat_state" and isinstance(value, str):
        if value.startswith("Runtime zgłosił błąd:"):
            return "runtime_error_unconfirmed"
        if value.startswith("Brak zaakceptowanej wypowiedzi."):
            return "unaccepted_candidate"
    return None


def append_phase_event(folder: Path, phase_name: str, observed_at: float) -> None:
    """Fsync a bounded, secret-free live phase before publishing it to the GUI.

    This deliberately leaves evidence inside the TPA-owned isolated staging
    when the host crashes before the final RunStore snapshot is written.
    """
    if phase_name not in PHASE_TIMEOUTS:
        raise ValueError("Nieznana faza TPA")
    path = safe_child(folder, "phase-events.jsonl")
    record = json.dumps({"event": "phase", "phase": phase_name, "monotonic": observed_at}, sort_keys=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(record + "\n")
        stream.flush()
        os.fsync(stream.fileno())


class ReceiptCore(Protocol):
    @property
    def root(self) -> Path: ...


class ReceiptClient(Protocol):
    def resume_command(self, request_id: str, /) -> list[str]: ...


def await_daemon_receipt(core: ReceiptCore, client: ReceiptClient, request_id: str, tick, *, timeout_seconds: float = 45.0) -> dict:
    """Prove daemon-side admission before intentionally killing the transport.

    A flushed stdin pipe is not an acknowledgement that a request exists in the
    durable daemon job store. Poll only the original request_id; never replay
    the user's text. The read-only daemon-result command does not consume or
    acknowledge the final, which remains bound to the GUI's eventual ACK.
    """
    until = time.monotonic() + timeout_seconds
    attempts = 0
    while time.monotonic() < until:
        tick()
        attempts += 1
        try:
            probe = run_external(client.resume_command(request_id), cwd=core.root, timeout=12)
            response = json.loads(probe.stdout)
        except (OSError, ValueError, TimeoutError) as exc:
            raise ValueError("Nie można zweryfikować przyjęcia tury: " + type(exc).__name__) from exc
        if not isinstance(response, dict) or response.get("request_id") != request_id:
            raise ValueError("Odpowiedź daemona nie jest związana z request_id")
        if response.get("accepted") is True and response.get("job_status") in {
            "queued", "running", "awaiting_host_finalization", "completed",
        }:
            return {"request_id": request_id, "job_status": response["job_status"],
                    "confirmed": True, "probe_attempts": attempts}
        if response.get("error_code") != "chat_job_not_found":
            raise ValueError("Daemon odrzucił potwierdzenie tury: "
                             + str(response.get("error_code") or response.get("job_status") or "unexpected_result"))
        time.sleep(0.15)
    raise TimeoutError("Daemon nie potwierdził przyjęcia oryginalnego request_id")


def exercise(root: Path, folder: Path, case_id: str, python: str, model: str, *, api_base: str | None = None) -> dict:
    if case_id not in LIVE_CASES or folder.is_symlink() or any(folder.iterdir()):
        raise ValueError("Odbiór wymaga nowego własnego katalogu i znanego scenariusza")
    base = ollama_api_base(api_base if api_base is not None else "http://127.0.0.1:11434")
    if model:
        try:
            present = (ollama(model) if api_base is None else ollama(model, api_base=base)).get("selected_model_present") is True
        except OSError:
            return {"status": "BLOCKED", "reason": "Lokalna Ollama nie odpowiada. Uruchom usługę właściwym workflow Studio, sprawdź model i ponów odbiór; nie uruchomiono daemona testowego.",
                    "evidence": {"service_reachable": False, "cleanup": {"ok": True}, "turns": []}}
        if not present:
            return {"status": "BLOCKED", "reason": "Wybrany model nie jest dostępny w lokalnej Ollamie; nie pobrano modelu.",
                    "evidence": {"service_reachable": True, "selected_model_present": False, "cleanup": {"ok": True}, "turns": []}}
    elif case_id != "gui-daemon":
        return {"status": "BLOCKED", "reason": "Wybierz istniejący lokalny model Ollama do rzeczywistego odbioru rozmowy.", "evidence": {"turns": []}}
    from latka_jazn.tools.release_staging import create_system_smoke_staging
    stage = folder / "SYSTEM"
    frame({"event": "progress", "text": "Tworzę zweryfikowany staging SYSTEM; MEMORY pozostaje wyłączona."})
    create_system_smoke_staging(root, stage)
    with socket.socket() as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        port = port_probe.getsockname()[1]
    _set_staged_environment(folder)
    os.environ.update(JAZN_MODEL_ADAPTER="ollama" if model else "null",
                      JAZN_OLLAMA_MODEL=model, JAZN_OLLAMA_BASE_URL=base)
    core = Controller(stage, Settings(python=python, model=model, daemon_url=f"http://127.0.0.1:{port}"))
    phase_clock = PhaseDeadline()
    evidence: dict = {"case_id": case_id, "root": str(stage), "url": core.settings.daemon_url,
                      "turns": [], "memory_mode": "off", "ollama_api_base": base,
                      "canonical_transport": "Controller/ChatClient"}
    status = "BLOCKED"
    reason = "Nie zakończono odbioru."

    def tick() -> None:
        if (folder / "cancel.flag").exists():
            raise InterruptedError("Anulowano odbiór; zatrzymuję wyłącznie własne zasoby.")
        phase_clock.check()

    def phase(name: str) -> None:
        phase_clock.enter(name)
        observed_at = time.monotonic()
        evidence["phase"] = name
        evidence.setdefault("phases", []).append({"phase": name, "monotonic": observed_at})
        try:
            append_phase_event(folder, name, observed_at)
        except (OSError, ValueError) as exc:
            # Never skip the owned-daemon cleanup because an evidence disk failed.
            evidence["phase_journal_error"] = type(exc).__name__
        frame({"event": "phase", "phase": name})

    def action(key: str) -> dict:
        phase({"status": "heartbeat"}.get(key, key))
        return capture_action(core, key, tick, evidence.setdefault("actions", []))

    def connected() -> ChatClient:
        phase("readiness")
        client = ChatClient(core)
        core.chat = client
        client.connect()
        while client.job is None or client.job.proc is None:
            tick()
            if client.job is not None and client.job.done.is_set():
                raise ValueError("Nie uruchomiono kanonicznego transportu rozmowy")
            time.sleep(0.1)
        return client

    def disconnect(client: ChatClient) -> None:
        if client.job is not None and not client.job.done.is_set():
            core.stop_owned("chat")
            while not client.job.done.wait(0.1):
                tick()

    def final(client: ChatClient, *, resume: bool = False) -> dict:
        phase("generation")
        last_poll = 0.0
        while True:
            tick()
            if resume and time.monotonic() - last_poll > 1:
                pending_poll = core.jobs.get("chat:resume")
                if pending_poll is None or pending_poll.done.is_set():
                    client.resume()  # Same durable request, never resend text.
                    last_poll = time.monotonic()
            events = drain(core)
            # Accepted finals have priority when final and transport-close arrive
            # in one event batch. Never discard a valid accepted final.
            for source, kind, value in events:
                if source == "chat" and kind == "chat_final":
                    phase("finalization")
                    frame({"event": "accepted_final", **value})
                    acknowledgements: queue.Queue[str] = queue.Queue(maxsize=1)
                    threading.Thread(target=lambda: acknowledgements.put(sys.stdin.readline()), daemon=True).start()
                    try:
                        ack = json.loads(acknowledgements.get(timeout=float(PHASE_TIMEOUTS["finalization"] or 30)))
                    except queue.Empty as exc:
                        raise TimeoutError("Brak ACK w fazie finalization") from exc
                    tick()
                    if ack.get("displayed_request_id") != value["request_id"]:
                        raise ValueError("Brak potwierdzenia wyświetlenia wyniku w panelu TPA")
                    client.acknowledge_final(value["request_id"])
                    core.confirm_visible_turn(value)
                    evidence.setdefault("displayed_request_ids", []).append(value["request_id"])
                    return value
            for source, kind, value in events:
                if resume and source == "chat:resume" and kind == "state" and isinstance(value, dict):
                    if value.get("state") == "failed":
                        raise ValueError("Wznowienie tego samego request_id zakończyło się błędem.")
                failure = generation_failure(source, kind, value)
                if failure:
                    evidence["generation_failure"] = failure
                    raise ValueError("Nie uzyskano zaakceptowanej tury: " + failure
                                     + ". Zachowano request_id; bez ponowienia wiadomości.")
                warning = generation_warning(source, kind, value)
                if warning:
                    evidence["generation_warning"] = warning
            time.sleep(0.1)

    try:
        owned = {"root": str(stage.resolve()), "url": core.settings.daemon_url, "instance_id": None}
        (folder / "owner.json").write_text(json.dumps(owned), encoding="utf-8")
        action("start")
        observed = action("status")
        evidence["identity"] = observed
        owned = {"root": str(stage.resolve()), "url": core.settings.daemon_url,
                 "instance_id": observed.get("instance_id")}
        (folder / "owner.json").write_text(json.dumps(owned), encoding="utf-8")
        if not all(observed.get(k) is True for k in ("root_matches", "version_matches", "process_identity_confirmed", "endpoint_identity_matches", "heartbeat_fresh")):
            raise ValueError("Nie potwierdzono pełnej tożsamości testowego daemona.")
        if case_id == "gui-daemon":
            status = "PASS" if observed.get("conversation_ready") is True else "BLOCKED"
            reason = "Tożsamość i gotowość testowego daemona potwierdzone." if status == "PASS" else "Tożsamość potwierdzona, ale conversation_ready nie jest true; odbiór nie został zaliczony."
        else:
            client = connected()
            session_id = client.session_id
            code = "TPA" + uuid4().hex[:8].upper()
            request = client.send("Zapamiętaj na potrzeby tej testowej rozmowy kod " + code + ". Potwierdź krótko.")
            if case_id == "chat-resume":
                evidence["admission"] = await_daemon_receipt(core, client, request, tick)
                disconnect(client)
                value = final(client, resume=True)
                if value["request_id"] != request:
                    raise ValueError("Wznowiono inną turę")
                evidence["turns"].append(value)
            else:
                evidence["turns"].append(final(client))
                if case_id in {"chat-reconnect", "daemon-restart"}:
                    disconnect(client)
                    if case_id == "daemon-restart":
                        owned["instance_id"] = None
                        (folder / "owner.json").write_text(json.dumps(owned), encoding="utf-8")
                        action("restart")
                        next_identity = action("status")
                        if (not next_identity.get("instance_id") or next_identity.get("instance_id") == observed.get("instance_id")
                                or not all(next_identity.get(k) is True for k in ("root_matches", "version_matches", "process_identity_confirmed", "endpoint_identity_matches", "heartbeat_fresh"))):
                            raise ValueError("Restart nie dał nowej własnej instancji")
                        owned["instance_id"] = next_identity.get("instance_id")
                        (folder / "owner.json").write_text(json.dumps(owned), encoding="utf-8")
                        evidence["restarted_identity"] = next_identity
                    client = connected()
                if client.session_id != session_id:
                    raise ValueError("Sesja zmieniła się po ponownym połączeniu")
                client.send("Jaki kod podałem wcześniej w tej rozmowie? Podaj dokładnie sam kod.")
                second = final(client)
                evidence["turns"].append(second)
                if code not in second["text"]:
                    raise ValueError("Druga odpowiedź nie odtworzyła syntetycznego kodu; ciągłość niepotwierdzona.")
                for key in ("request_id", "turn_id", "trace_id"):
                    if len({v[key] for v in evidence["turns"]}) != 2:
                        raise ValueError("Nieprawidłowe rozdzielenie identyfikatorów tur")
            evidence["session_id"] = session_id
            status, reason = "PASS", "Rzeczywisty odbiór przez kanoniczny transport i walidator, z wyświetleniem oraz ACK w TPA."
    except InterruptedError as exc:
        status, reason = "CANCELLED", str(exc)
    except TimeoutError as exc:
        status, reason = "TIMEOUT", str(exc)
        evidence["timeout_phase"] = phase_clock.phase
    except (OSError, ValueError, RuntimeError) as exc:
        reason = core.redactor.text(str(exc))[:1500]
        status = "FAIL" if evidence["turns"] else "BLOCKED"
    finally:
        phase("cleanup")
        core.close()
        for job in tuple(core.jobs.values()):
            if job.key == "chat":
                job.done.wait(5)
        try:
            clean = cleanup(folder, python)
        except (OSError, ValueError, RuntimeError) as exc:
            clean = {"ok": False, "reason": type(exc).__name__}
        evidence["cleanup"] = clean
        if not clean["ok"]:
            status = "BLOCKED"
            reason += " Nie potwierdzono sprzątnięcia własnego daemona: " + clean["reason"]
        if evidence.get("phase_journal_error"):
            status = "BLOCKED"
            reason += " Nie zapisano trwałego dziennika faz TPA."
    return {"status": status, "reason": reason, "evidence": evidence}


def main() -> int:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--authority-root", type=Path, default=None)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--model", default="")
    parser.add_argument("--ollama-api-base", default=os.environ.get("JAZN_OLLAMA_BASE_URL"))
    parser.add_argument("--cleanup", action="store_true")
    parser.add_argument("--sandbox", action="store_true")
    args = parser.parse_args()
    try:
        authority = args.authority_root if args.authority_root is not None else args.root
        folder = validate_staging(authority, args.folder, args.run_id, args.case,
                                  os.environ.get(TOKEN_ENV, ""), cleaning=args.cleanup,
                                  execution_root=args.root)
    except (OSError, ValueError) as exc:
        frame({"event": "result", "status": "BLOCKED", "reason": "Odmowa walidacji katalogu odbioru: " + str(exc),
               "pre_start_rejected": not args.cleanup,
               "evidence": {"cleanup": {"ok": not args.cleanup, "reason": "daemon_not_started" if not args.cleanup else "validation_rejected"}}})
        return 1
    if args.cleanup:
        result = cleanup(folder, sys.executable)
    elif args.sandbox:
        result = sandbox(args.root, folder, args.case, sys.executable, args.model)
    elif args.ollama_api_base is None:
        result = exercise(args.root, folder, args.case, sys.executable, args.model)
    else:
        result = exercise(args.root, folder, args.case, sys.executable, args.model, api_base=args.ollama_api_base)
    frame({"event": "result", **result})
    # The cleanup contract reports {"ok": bool}, not {"status": "PASS"}.
    # Keep process exit codes aligned with their respective result schemas.
    if args.cleanup:
        return 0 if result.get("ok") is True else 1
    return 0 if result.get("status") == "PASS" else 1


def sandbox(root: Path, folder: Path, case_id: str, python: str, model: str) -> dict:
    """Open the actual Studio over a fresh synthetic project, then verify cleanup."""
    import subprocess
    from .core import save_settings
    from latka_jazn.tools.release_staging import create_system_smoke_staging
    scenario(case_id)
    if any(folder.iterdir()):
        raise ValueError("Obszar testowy musi być nowy")
    stage = folder / "SYSTEM"
    create_system_smoke_staging(root, stage)
    inputs = folder / "inputs"
    inputs.mkdir()
    (inputs / "source.txt").write_text("TPA SYNTHETIC SOURCE\nKod testowy: TPA-SYNTHETIC-2026. To dane fikcyjne do testów importu i pakowania.\n", encoding="utf-8")
    (inputs / "invalid.json").write_text('{"synthetic": invalid JSON', encoding="utf-8")
    (folder / "outputs").mkdir()
    instructions = "\n\n".join(scenario(case_id)["guide"])
    (folder / "PROCEDURA.txt").write_text(instructions + "\n\nŹródło: inputs/source.txt\nBłąd walidacji: inputs/invalid.json\nEksporty: outputs/\nProjekt i baseline utwórz publicznym workflow; nie kopiuj baz użytkownika.\n", encoding="utf-8")
    frame({"event": "progress", "text": "Obszar odbioru: " + str(folder) + "; procedura: PROCEDURA.txt, syntetyczne dane: inputs/, wyniki: outputs/."})
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    _set_staged_environment(folder)
    settings = Settings(python=python, model=model, daemon_url=f"http://127.0.0.1:{port}")
    save_settings(stage, settings, None)
    (folder / "owner.json").write_text(json.dumps({"root": str(stage.resolve()), "url": settings.daemon_url, "instance_id": None}), encoding="utf-8")
    section, studio = TARGETS.get(case_id, ("Pulpit", ""))
    env = dict(os.environ)
    env.update(JAZN_TPA_TARGET_SECTION=section, JAZN_TPA_TARGET_STUDIO=studio)
    # An explicit operator action opens a visible interactive window.
    env.pop("QT_QPA_PLATFORM", None)
    proc = subprocess.Popen([python, "-X", "utf8", str(stage / "run_studio.py"), "--root", str(stage)],
                            cwd=stage, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, shell=False,
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    frame({"event": "operator_wait", "phase": "operator", "pid": proc.pid})
    cancelled = False
    try:
        while proc.poll() is None:
            if (folder / "cancel.flag").exists():
                cancelled = True
                proc.terminate()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(5)
                break
            time.sleep(0.1)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(5)
        clean = cleanup(folder, python)
    return {"status": "CANCELLED" if cancelled else "PASS" if proc.returncode == 0 and clean["ok"] else "BLOCKED",
            "reason": "Otwarto i zamknięto rzeczywisty izolowany obszar Studio. Ocena przepływów wymaga checklisty i dowodów; nie jest to pełny odbiór.",
            "evidence": {"sandbox": True, "exit_code": proc.returncode, "cleanup": clean, "section": section, "studio": studio}}


if __name__ == "__main__":
    raise SystemExit(main())
