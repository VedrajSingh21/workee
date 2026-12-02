"""
Layered Native Knowledge Base & Local Persistence Store for RepoMind.
Separates authoritative product knowledge, engineering reference knowledge,
repository-derived facts, bounded session knowledge, user-retained preferences,
and extensible domain packs.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .knowledge_models import (
    AUTHORITATIVE_LAYERS,
    EpistemicStatus,
    KnowledgeLayer,
    KnowledgePack,
    KnowledgeRecord,
    contains_secret,
    redact_secrets_in_text,
)
from .knowledge_packs import (
    build_domain_expansion_packs,
    build_engineering_knowledge_pack,
    build_product_knowledge_pack,
    build_track1_task_factory_pack,
)
from .repo_intelligence import RepositoryIndex

# Backward-compatible alias
KnowledgeEntry = KnowledgeRecord


class KnowledgeStorageError(Exception):
    """Raised when a persistent knowledge operation is rejected by policy."""


class PersistentKnowledgeStore:
    """
    Manages safe local-first JSON persistence for user-retained and repository-derived
    knowledge records, handling corrupted files gracefully and blocking secrets.
    """

    SCHEMA_VERSION = "2.0.0"

    def __init__(self, store_path: Path):
        self.store_path = store_path

    def save(self, records: Iterable[KnowledgeRecord]) -> int:
        """Persists non-ephemeral, non-authoritative records atomically to disk."""
        serializable: List[Dict[str, Any]] = []
        for rec in records:
            # Never persist ephemeral session memory or duplicate builtin packs unnecessarily
            if rec.layer == KnowledgeLayer.SESSION:
                continue
            if rec.provenance == "builtin_pack":
                continue
            if contains_secret(rec.details) or contains_secret(rec.summary):
                continue
            serializable.append(rec.to_dict())

        payload = {
            "schema_version": self.SCHEMA_VERSION,
            "updated_at": time.time(),
            "record_count": len(serializable),
            "records": serializable,
        }
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.store_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp_path.replace(self.store_path)
        return len(serializable)

    def load(self) -> tuple[List[KnowledgeRecord], List[str]]:
        """
        Safely loads persisted records from disk.
        Returns (valid_records, warnings) without crashing on corrupted files.
        """
        if not self.store_path.is_file():
            return [], []

        warnings: List[str] = []
        try:
            raw_text = self.store_path.read_text(encoding="utf-8")
            data = json.loads(raw_text)
        except Exception as exc:
            return [], [f"Ignored corrupted knowledge store '{self.store_path}': {exc}"]

        if not isinstance(data, dict) or not isinstance(data.get("records"), list):
            return [], [f"Ignored malformed knowledge store schema in '{self.store_path}'."]

        loaded: List[KnowledgeRecord] = []
        for idx, item in enumerate(data["records"]):
            if not isinstance(item, dict) or "key" not in item or "title" not in item:
                warnings.append(f"Skipped invalid record at index {idx}.")
                continue
            try:
                rec = KnowledgeRecord.from_dict(item)
                if contains_secret(rec.details) or contains_secret(rec.summary):
                    warnings.append(f"Blocked secret-bearing record '{rec.key}' during load.")
                    continue
                loaded.append(rec)
            except Exception as exc:
                warnings.append(f"Skipped malformed record at index {idx}: {exc}")

        return loaded, warnings


class KnowledgeBase:
    """
    Layered knowledge repository owned by RepoMind.
    Supports modular packs, controlled updates, duplicate detection,
    staleness diagnostics, and local persistence.
    """

    def __init__(self, store_path: Optional[Path] = None):
        self._records: Dict[str, KnowledgeRecord] = {}
        self._packs: Dict[str, KnowledgePack] = {}
        self._content_hashes: Dict[str, str] = {}
        self._store = PersistentKnowledgeStore(store_path) if store_path else None
        self._load_warnings: List[str] = []
        self._load_builtin_packs()
        if self._store:
            self.load_persisted()

    def _load_builtin_packs(self) -> None:
        self.register_pack(build_product_knowledge_pack())
        self.register_pack(build_track1_task_factory_pack())
        self.register_pack(build_engineering_knowledge_pack())
        for pack in build_domain_expansion_packs():
            self.register_pack(pack)

    def register_pack(self, pack: KnowledgePack) -> None:
        """Registers a modular, versioned KnowledgePack and indexes its records."""
        self._packs[pack.pack_id] = pack
        for rec in pack.records:
            self.upsert_record(rec, allow_overwrite_authoritative=True)

    def upsert_record(
        self,
        record: KnowledgeRecord,
        allow_overwrite_authoritative: bool = False,
    ) -> tuple[bool, str]:
        """
        Controlled insertion/update with secret blocking, authoritative protection,
        and content-hash deduplication. Returns (accepted, reason).
        """
        if contains_secret(record.details) or contains_secret(record.summary) or contains_secret(record.title):
            raise KnowledgeStorageError(
                f"Rejected knowledge record '{record.key}': secrets or credentials must never be stored in the knowledge base."
            )

        existing = self._records.get(record.key)
        if existing is not None:
            if existing.layer in AUTHORITATIVE_LAYERS and record.layer not in AUTHORITATIVE_LAYERS and not allow_overwrite_authoritative:
                return False, f"Cannot silently overwrite authoritative {existing.layer.value} record '{record.key}'."
            if existing.layer in AUTHORITATIVE_LAYERS and existing.provenance == "builtin_pack" and not allow_overwrite_authoritative:
                return False, f"Cannot silently overwrite built-in authoritative record '{record.key}'."

        # Duplicate content check across different keys in the same layer
        dup_key = self._content_hashes.get(record.content_hash)
        if dup_key is not None and dup_key != record.key:
            dup_rec = self._records.get(dup_key)
            if dup_rec and dup_rec.layer == record.layer:
                return False, f"Duplicate content detected with existing record '{dup_key}'."

        self._records[record.key] = record
        self._content_hashes[record.content_hash] = record.key
        return True, "ok"

    def retain_user_knowledge(
        self,
        key: str,
        title: str,
        summary: str,
        details: str,
        keywords: Optional[List[str]] = None,
        source: str = "user_approved",
    ) -> KnowledgeRecord:
        """Stores an explicitly user-approved preference or project note safely."""
        clean_summary = redact_secrets_in_text(summary)
        clean_details = redact_secrets_in_text(details)
        if contains_secret(summary) or contains_secret(details):
            raise KnowledgeStorageError("Credentials/secrets cannot be saved as retained user knowledge.")

        now = time.time()
        rec = KnowledgeRecord(
            key=key,
            layer=KnowledgeLayer.USER_RETAINED,
            category="user_preference",
            domain="user",
            title=title,
            summary=clean_summary,
            details=clean_details,
            keywords=keywords or [title.lower(), "preference"],
            source=source,
            version="1.0.0",
            confidence=0.75,
            is_verified=False,
            epistemic_status=EpistemicStatus.INFERRED.value,
            provenance="user_approved",
            created_at=now,
            updated_at=now,
            pack_id="user_retained",
        )
        ok, reason = self.upsert_record(rec, allow_overwrite_authoritative=False)
        if not ok:
            raise KnowledgeStorageError(reason)
        if self._store:
            self._store.save(self._records.values())
        return rec

    def sync_repository_index(self, index: RepositoryIndex) -> int:
        """Refreshes Layer C repository-derived records from a verified RepositoryIndex."""
        # Remove old repository-index-derived records first so deleted/renamed modules don't go stale,
        # while preserving explicit/learned repository-layer notes.
        stale_keys = [
            k for k, r in self._records.items()
            if r.layer == KnowledgeLayer.REPOSITORY and r.provenance == "repository_index"
        ]
        for k in stale_keys:
            old = self._records.pop(k)
            self._content_hashes.pop(old.content_hash, None)

        repo_records = index.to_knowledge_records()
        added = 0
        for rec in repo_records:
            ok, _ = self.upsert_record(rec, allow_overwrite_authoritative=False)
            if ok:
                added += 1

        if self._store:
            self._store.save(self._records.values())
        return added

    def load_persisted(self) -> int:
        """Loads persisted non-authoritative records safely from PersistentKnowledgeStore."""
        if not self._store:
            return 0
        recs, warnings = self._store.load()
        self._load_warnings = warnings
        count = 0
        for rec in recs:
            ok, _ = self.upsert_record(rec, allow_overwrite_authoritative=False)
            if ok:
                count += 1
        return count

    def save_persisted(self) -> int:
        """Persists eligible records if store is configured."""
        if not self._store:
            return 0
        return self._store.save(self._records.values())

    def export_json(self, output_path: Path, layer: Optional[KnowledgeLayer] = None) -> Path:
        """Exports filtered or full knowledge records to a structured JSON file."""
        items = [
            r.to_dict()
            for r in self._records.values()
            if layer is None or r.layer == layer
        ]
        payload = {
            "schema_version": PersistentKnowledgeStore.SCHEMA_VERSION,
            "exported_at": time.time(),
            "record_count": len(items),
            "packs": [
                {"pack_id": p.pack_id, "name": p.name, "version": p.version, "layer": p.layer.value}
                for p in self._packs.values()
            ],
            "records": items,
        }
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return output_path

    # Backward-compatible API methods
    def add_entry(self, entry: KnowledgeRecord) -> None:
        self.upsert_record(entry, allow_overwrite_authoritative=True)

    def get_entry(self, key: str) -> Optional[KnowledgeRecord]:
        return self._records.get(key)

    def all_entries(self, layer: Optional[KnowledgeLayer] = None) -> List[KnowledgeRecord]:
        if layer is None:
            return list(self._records.values())
        return [r for r in self._records.values() if r.layer == layer]

    def check_stale_records(self, now: Optional[float] = None) -> List[KnowledgeRecord]:
        """Returns any records whose TTL has expired."""
        current = now if now is not None else time.time()
        return [r for r in self._records.values() if r.is_stale(current)]

    def get_stats(self) -> Dict[str, Any]:
        """Returns structured layer counts, pack versions, and persistence warnings."""
        by_layer: Dict[str, int] = {}
        for r in self._records.values():
            by_layer[r.layer.value] = by_layer.get(r.layer.value, 0) + 1
        stale = self.check_stale_records()
        return {
            "total_records": len(self._records),
            "by_layer": by_layer,
            "packs": [
                {
                    "pack_id": p.pack_id,
                    "name": p.name,
                    "version": p.version,
                    "layer": p.layer.value,
                    "records": len(p.records),
                }
                for p in self._packs.values()
            ],
            "stale_records_count": len(stale),
            "store_path": str(self._store.store_path) if self._store else None,
            "load_warnings": list(self._load_warnings),
        }

    def search(
        self,
        query: str,
        category: Optional[str] = None,
        layer: Optional[KnowledgeLayer] = None,
        limit: int = 5,
        min_score: float = 1.0,
    ) -> List[KnowledgeRecord]:
        """Searches knowledge records for relevant entries."""
        tokens = re.findall(r"\b[a-zA-Z0-9_+.-]+\b", query.lower())
        if not tokens:
            return []

        scored: List[tuple[float, KnowledgeRecord]] = []
        for rec in self._records.values():
            if category and rec.category != category:
                continue
            if layer and rec.layer != layer:
                continue
            s = rec.matches(tokens)
            if s >= min_score:
                scored.append((s, rec))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [rec for _, rec in scored[:limit]]


_GLOBAL_KNOWLEDGE_BASE: Optional[KnowledgeBase] = None


def get_knowledge_base(store_path: Optional[Path] = None) -> KnowledgeBase:
    """Returns the singleton KnowledgeBase instance (or creates one backed by store_path)."""
    global _GLOBAL_KNOWLEDGE_BASE
    if store_path is not None:
        return KnowledgeBase(store_path=store_path)
    if _GLOBAL_KNOWLEDGE_BASE is None:
        _GLOBAL_KNOWLEDGE_BASE = KnowledgeBase()
    return _GLOBAL_KNOWLEDGE_BASE
