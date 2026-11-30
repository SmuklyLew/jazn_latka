"""Verify local memory record bytes and their declared source bindings.

Not a verifier of external source contents or truth status. The independently
reviewed snapshot manifest/current history anchor binds the database bytes;
this audit detects discrepancies inside those bytes. Never upgrades a
derived source to primary, reconstructs a missing source or promotes a record.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from latka_jazn.core.dedicated_private_context import private_database_path
from latka_jazn.db.runtime_sqlite import readonly_sqlite_uri
from latka_jazn.memory.memory_tier_support import evidence_from_dict, record_from_dict


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def audit_closed_record_provenance(path: Path) -> dict[str, Any]:
    """Read closed, stable database bytes, with no sidecars or writable open.

    Caller owns offline fences and compares file bytes before and after.
    Report only counts and domain-separated hashes, never private content.
    """
    path = Path(path).absolute()
    private_database_path(path.parent, path)
    if any(path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("memory_restore_provenance_sidecar_unverified")
    with closing(sqlite3.connect(readonly_sqlite_uri(path) + "&immutable=1", uri=True, timeout=5.0)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        tables = {row[0] for row in con.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        required = {"memory_records", "memory_evidence"}
        if not required.intersection(tables):
            return {"state": "not_present", "external_source_bytes_verified": False}
        if not required.issubset(tables):
            return {"state": "incomplete_schema", "external_source_bytes_verified": False}
        counts: Counter[str] = Counter()
        digest = hashlib.sha256(b"jazn_local_record_provenance/v1\n")
        for row in con.execute(
            """SELECT memory_id,tier,kind,content,content_sha256,domain,mode,truth_status,record_json
               FROM memory_records ORDER BY memory_id"""
        ):
            outcome = "record_or_source_binding_conflict"
            links: list[list[str]] = []
            try:
                payload = json.loads(row["record_json"])
                if not isinstance(payload, dict):
                    raise ValueError("record shape")
                record = record_from_dict(payload)
                if (record.memory_id, record.tier.value, record.kind.value, record.content,
                    record.content_sha256, record.domain, record.mode, record.truth_status.value) != tuple(row)[:8]:
                    raise ValueError("record projection mismatch")
                expected = {item.evidence_key: item for item in record.evidence}
                if len(expected) != len(record.evidence):
                    raise ValueError("duplicate record source")
                observed: set[str] = set()
                for source in con.execute(
                    "SELECT evidence_key,source_type,source_id,evidence_json FROM memory_evidence "
                    "WHERE memory_id=? ORDER BY evidence_key", (record.memory_id,),
                ):
                    value = json.loads(source["evidence_json"])
                    if not isinstance(value, dict):
                        raise ValueError("source shape")
                    item = evidence_from_dict(value)
                    if (item.evidence_key != source["evidence_key"]
                            or (item.source_type, item.source_id) != (source["source_type"], source["source_id"])
                            or item.evidence_key not in expected or item.evidence_key in observed):
                        raise ValueError("source binding mismatch")
                    observed.add(item.evidence_key)
                    links.append([item.evidence_key, _hash(source["evidence_json"])])
                    # The normal writer can merge metadata under the same
                    # evidence key while retaining the historical index row.
                    # Preserve and report that distinction, not a rewrite.
                    if item != expected[item.evidence_key]:
                        counts["source_metadata_differs"] += 1
                if observed != set(expected):
                    raise ValueError("source set mismatch")
                outcome = "local_source_bindings_verified" if expected else "no_declared_source"
            except (ValueError, TypeError, KeyError, OverflowError, AttributeError):
                pass
            counts[outcome] += 1
            digest.update(json.dumps([
                _hash(row["memory_id"]), _hash(row["content"]), _hash(row["record_json"]), links, outcome,
            ], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n")
        counts["orphan_source_rows"] = con.execute(
            """SELECT COUNT(*) FROM memory_evidence e LEFT JOIN memory_records r
               ON r.memory_id=e.memory_id WHERE r.memory_id IS NULL"""
        ).fetchone()[0]
        return {
            "state": "observed", "counts": dict(counts), "local_binding_sha256": digest.hexdigest(),
            "external_source_bytes_verified": False, "history_continuity_verified": False,
            "publication_allowed": False,
        }
