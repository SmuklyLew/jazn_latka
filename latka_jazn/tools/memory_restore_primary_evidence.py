"""CP9: compare original conversation bytes with L0 and actual tier records.

This is an offline, scoped evidence producer, not an operator approval or
restore state transition. The caller must independently retain all three
expected byte digests, exclude writers and select the correct restore files.
No original, archive or tier data is ever rewritten or promoted.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any
import zlib

from latka_jazn.core.dedicated_private_context import private_database_path
from latka_jazn.db.runtime_sqlite import readonly_sqlite_uri
from latka_jazn.memory.memory_tier_support import record_from_dict
from latka_jazn.memory.memory_tiers import SourceEvidence
from latka_jazn.memory.source_archive_gateway import SCHEMA_VERSION as ARCHIVE_GATEWAY_SCHEMA
from latka_jazn.tools.chat_export_models import ConversationGraph
from latka_jazn.tools.chat_export_reader import build_conversation_graph
from latka_jazn.tools.memory_generation_baseline import _read_file
from latka_jazn.tools.memory_restore_provenance_evidence import audit_closed_record_provenance

MAX_SOURCE_BYTES = 64 * 1024 * 1024
MAX_CONVERSATION_BYTES = 32 * 1024 * 1024


class PrimarySourceEvidenceError(ValueError):
    """Missing, unsupported or contradictory primary-source evidence."""


@dataclass(frozen=True, slots=True)
class ReviewedChatSource:
    """Independent byte commitments, not authentication or approval tokens."""
    source_sha256: str
    archive_sha256: str
    tier_sha256: str


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PrimarySourceEvidenceError("primary_source_duplicate_json_key")
        result[key] = value
    return result


def _invalid_constant(_: str) -> Any:
    raise PrimarySourceEvidenceError("primary_source_nonfinite_json")


def _parse(raw: bytes) -> Any:
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_pairs, parse_constant=_invalid_constant)


def _closed_path(path: Path) -> Path:
    path = Path(path).absolute()
    private_database_path(Path(path.anchor), path)
    if path != path.resolve(strict=True) or not path.is_file():
        raise PrimarySourceEvidenceError("primary_source_path_unverified")
    if any(path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise PrimarySourceEvidenceError("primary_source_sidecar_unverified")
    return path


def _open(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(readonly_sqlite_uri(path) + "&immutable=1", uri=True, timeout=5.0)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA trusted_schema=OFF")
        if ([row[0] for row in con.execute("PRAGMA integrity_check")] != ["ok"]
                or con.execute("PRAGMA foreign_key_check").fetchone() is not None):
            raise PrimarySourceEvidenceError("primary_source_database_integrity")
        return con
    except BaseException:
        con.close()
        raise


def _graphs(raw: bytes) -> dict[str, ConversationGraph]:
    payload = _parse(raw)
    if not isinstance(payload, list) or not payload:
        raise PrimarySourceEvidenceError("primary_source_export_shape")
    result: dict[str, ConversationGraph] = {}
    for item in payload:
        if not isinstance(item, dict) or not isinstance(item.get("mapping"), dict) or not item["mapping"]:
            raise PrimarySourceEvidenceError("primary_source_export_shape")
        mapping = item["mapping"]
        # Canonical reader tolerates some incomplete trees for import. A
        # primary-evidence proof must not silently accept a broken topology.
        parents: dict[str, str | None] = {}
        for node_id, node in mapping.items():
            if not isinstance(node, dict) or node.get("id") != node_id:
                raise PrimarySourceEvidenceError("primary_source_node_identity")
            parent = node.get("parent")
            children = node.get("children")
            if (parent is not None and (not isinstance(parent, str) or parent not in mapping)
                    or not isinstance(children, list) or not all(isinstance(c, str) and c in mapping for c in children)
                    or len(set(children)) != len(children)):
                raise PrimarySourceEvidenceError("primary_source_tree_conflict")
            parents[node_id] = parent
        for node_id, node in mapping.items():
            if (parents[node_id] is not None and node_id not in mapping[parents[node_id]]["children"]
                    or any(parents[child] != node_id for child in node["children"])):
                raise PrimarySourceEvidenceError("primary_source_tree_conflict")
        # Linear cycle check; disconnected roots are allowed, missing parents
        # are not. Preserve every branch, not merely the selected current path.
        done: set[str] = set()
        for node_id in parents:
            visiting: set[str] = set()
            cursor: str | None = node_id
            while cursor is not None and cursor not in done:
                if cursor in visiting:
                    raise PrimarySourceEvidenceError("primary_source_tree_cycle")
                visiting.add(cursor)
                cursor = parents[cursor]
            done.update(visiting)
        if item.get("current_node") is not None and item["current_node"] not in mapping:
            raise PrimarySourceEvidenceError("primary_source_current_node_missing")
        graph = build_conversation_graph(item)
        if graph.conversation_id in result:
            raise PrimarySourceEvidenceError("primary_source_duplicate_conversation")
        result[graph.conversation_id] = graph
    return result


def _verify_archive_conversation(con: sqlite3.Connection, graph: ConversationGraph, import_id: str) -> None:
    row = con.execute(
        """SELECT raw_tree_sha256,semantic_tree_sha256,payload_codec,payload_blob,
                  payload_size_uncompressed,payload_size_compressed,last_seen_import_id,node_count
           FROM conversations WHERE conversation_id=?""", (graph.conversation_id,),
    ).fetchone()
    if (row is None or row["last_seen_import_id"] != import_id
            or row["raw_tree_sha256"] != graph.raw_tree_sha256
            or row["semantic_tree_sha256"] != graph.semantic_tree_sha256
            or row["payload_codec"] != "zlib-json-v1" or row["node_count"] != graph.node_count
            or not isinstance(row["payload_blob"], bytes)
            or len(row["payload_blob"]) != row["payload_size_compressed"]
            or not 0 < row["payload_size_uncompressed"] <= MAX_CONVERSATION_BYTES):
        raise PrimarySourceEvidenceError("primary_source_archive_binding")
    decoder = zlib.decompressobj()
    raw = decoder.decompress(row["payload_blob"], MAX_CONVERSATION_BYTES + 1)
    if (len(raw) > MAX_CONVERSATION_BYTES or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
            or len(raw) != row["payload_size_uncompressed"]
            or _json_bytes(_parse(raw)) != _json_bytes(graph.source_payload)):
        raise PrimarySourceEvidenceError("primary_source_archive_payload_conflict")
    actual = con.execute(
        """SELECT node_id,parent_node_id,message_id,role,create_time,timestamp_status,
                  content_type,text_sha256,raw_payload_sha256,on_current_path,branch_id
           FROM nodes WHERE conversation_id=? ORDER BY node_id""", (graph.conversation_id,),
    ).fetchall()
    expected = [
        (node.node_id, node.parent_node_id, node.message_id, node.role, node.create_time,
         node.timestamp_status, node.content_type, node.text_sha256, node.raw_payload_sha256,
         int(node.on_current_path), node.branch_id)
        for node in sorted(graph.nodes, key=lambda node: node.node_id)
    ]
    if [tuple(row) for row in actual] != expected:
        raise PrimarySourceEvidenceError("primary_source_archive_node_conflict")


def _verify_link(evidence: SourceEvidence, graph: ConversationGraph, source_name: str) -> None:
    nodes = graph.node_index()
    ids = evidence.node_ids
    if not ids or len(set(ids)) != len(ids) or any(node_id not in nodes for node_id in ids):
        raise PrimarySourceEvidenceError("primary_source_excerpt_nodes")
    selected = [nodes[node_id] for node_id in ids]
    if any(child.parent_node_id != parent.node_id for parent, child in zip(selected, selected[1:])):
        raise PrimarySourceEvidenceError("primary_source_excerpt_branch")
    excerpt = _hash(_json_bytes([(node.node_id, node.text_sha256) for node in selected]))
    statuses = {node.timestamp_status for node in selected}
    status = next(iter(statuses)) if len(statuses) == 1 else "mixed"
    if (evidence.exact_excerpt_sha256 != excerpt or evidence.timestamp_status != status
            or evidence.metadata.get("target_node_id") != ids[-1]
            or evidence.metadata.get("semantic_tree_sha256") != graph.semantic_tree_sha256
            or evidence.metadata.get("source_name") != source_name
            or evidence.metadata.get("archive_schema_version") != ARCHIVE_GATEWAY_SCHEMA):
        raise PrimarySourceEvidenceError("primary_source_excerpt_conflict")


def audit_reviewed_chat_source(
    original: Path, archive: Path, tier: Path, *, review: ReviewedChatSource,
) -> dict[str, Any]:
    """Verify one bounded original JSON export and its actual stored links.

    Only the canonical chat_export_archive evidence type is supported here.
    Other source types/imports are counted as unresolved. Exact current L0
    payload is required; historical revisions, ZIP, documents and assets
    require their own contracts. No semantic truth or restore grant follows.
    """
    original, archive, tier = (_closed_path(path) for path in (original, archive, tier))
    if len({original, archive, tier}) != 3 or original.suffix.lower() != ".json":
        raise PrimarySourceEvidenceError("primary_source_unsupported")
    if original.stat().st_size > MAX_SOURCE_BYTES:
        raise PrimarySourceEvidenceError("primary_source_size_limit")
    source_stamp, raw = _read_file(original.parent, original, include_bytes=True)
    archive_stamp = _read_file(archive.parent, archive)[0]
    tier_stamp = _read_file(tier.parent, tier)[0]
    if (len(raw) > MAX_SOURCE_BYTES
            or (source_stamp.sha256, archive_stamp.sha256, tier_stamp.sha256)
            != (review.source_sha256, review.archive_sha256, review.tier_sha256)):
        raise PrimarySourceEvidenceError("primary_source_review_conflict")
    graphs = _graphs(raw)
    local = audit_closed_record_provenance(tier)
    counts = local.get("counts", {})
    if (local.get("state") != "observed" or counts.get("record_or_source_binding_conflict", 0)
            or counts.get("orphan_source_rows", 0) or counts.get("source_metadata_differs", 0)):
        raise PrimarySourceEvidenceError("primary_source_tier_binding")
    verified: set[str] = set()
    outcomes: Counter[str] = Counter()
    digest = hashlib.sha256(b"jazn_primary_chat_source/v1\n")
    with closing(_open(archive)) as l0, closing(_open(tier)) as records:
        imports = l0.execute(
            "SELECT import_id,status,size_bytes,source_name FROM import_sources WHERE sha256=?", (review.source_sha256,),
        ).fetchall()
        if len(imports) != 1 or imports[0]["status"] != "completed" or imports[0]["size_bytes"] != len(raw):
            raise PrimarySourceEvidenceError("primary_source_import_unverified")
        import_id = imports[0]["import_id"]
        for row in records.execute("SELECT memory_id,record_json FROM memory_records ORDER BY memory_id"):
            record = record_from_dict(json.loads(row["record_json"]))
            if not record.evidence:
                outcomes["records_without_source"] += 1
            for evidence in sorted(record.evidence, key=lambda item: item.evidence_key):
                if evidence.source_type != "chat_export_archive":
                    outcomes["other_source_type_unresolved"] += 1
                    continue
                if evidence.source_id != import_id and evidence.source_sha256 != review.source_sha256:
                    outcomes["other_import_unresolved"] += 1
                    continue
                if evidence.source_id != import_id or evidence.source_sha256 != review.source_sha256:
                    raise PrimarySourceEvidenceError("primary_source_import_binding")
                graph = graphs.get(evidence.conversation_id or "")
                if graph is None:
                    raise PrimarySourceEvidenceError("primary_source_conversation_missing")
                if graph.conversation_id not in verified:
                    _verify_archive_conversation(l0, graph, import_id)
                    verified.add(graph.conversation_id)
                _verify_link(evidence, graph, imports[0]["source_name"])
                outcomes["verified_chat_links"] += 1
                if evidence.segment_id is not None:
                    outcomes["segment_locator_unresolved"] += 1
                if any(node.assets for node in graph.nodes):
                    outcomes["conversation_assets_unresolved"] += 1
                digest.update(_json_bytes([_hash(record.memory_id.encode("utf-8")),
                                           record.content_sha256, evidence.evidence_key,
                                           graph.raw_tree_sha256, graph.semantic_tree_sha256]) + b"\n")
    if not outcomes["verified_chat_links"]:
        raise PrimarySourceEvidenceError("primary_source_no_matching_links")
    if (source_stamp, archive_stamp, tier_stamp) != tuple(
        _read_file(path.parent, _closed_path(path))[0] for path in (original, archive, tier)
    ):
        raise PrimarySourceEvidenceError("primary_source_changed")
    return {
        "schema": "jazn_primary_chat_source_observation/v1",
        "source_sha256": source_stamp.sha256, "archive_sha256": archive_stamp.sha256,
        "tier_sha256": tier_stamp.sha256, "verified_conversations": len(verified),
        "counts": dict(outcomes), "binding_sha256": digest.hexdigest(),
        "reviewed_chat_links_verified": True, "all_primary_sources_verified": False,
        "history_continuity_verified": False, "reconciliation_complete": False,
        "publication_allowed": False,
    }
