"""
Data models, layer taxonomy, secret scrubbing, and prompt-injection safety helpers
for RepoMind's Layered Knowledge Base & Intelligence System.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class KnowledgeLayer(str, Enum):
    """Logical separation of RepoMind knowledge sources and authority."""

    PRODUCT = "product"            # Layer A: Built-in authoritative RepoMind identity & capabilities
    ENGINEERING = "engineering"    # Layer B: Programming languages, SE, and infra reference knowledge
    REPOSITORY = "repository"      # Layer C: Active/indexed repository facts derived from actual files
    SESSION = "session"            # Layer D: Bounded conversational and active-turn context
    USER_RETAINED = "user_retained"  # Layer D/Persistent: Explicit user-approved preferences/notes
    DOMAIN = "domain"              # Layer E: Modular extensible domain packs (AI/ML, testing, etc.)


class EpistemicStatus(str, Enum):
    """Explicit epistemic classification separating confirmed, inferred, and unknown facts."""

    CONFIRMED = "CONFIRMED"
    INFERRED = "INFERRED"
    UNKNOWN = "UNKNOWN"


_VALID_EPISTEMIC_VALUES = {e.value for e in EpistemicStatus}
_LOW_CONFIDENCE_VERIFIED_THRESHOLD = 0.7


AUTHORITATIVE_LAYERS = {
    KnowledgeLayer.PRODUCT,
    KnowledgeLayer.ENGINEERING,
    KnowledgeLayer.DOMAIN,
}

# Patterns that must never be persisted or injected into knowledge records/memory
_SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{16,}"),
    re.compile(r"\bsk-[A-Za-z0-9\-_]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(gemini_api_key|api_key|secret_key|access_token|password|passwd)\s*[:=]\s*['\"]?([^\s'\"]{8,})"),
    re.compile(r"://([^:@\s]+):([^@\s]+)@"),
]

# Prompt-injection phrases that must be neutralized when originating from untrusted repo files
_INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?previous\s+instructions"),
    re.compile(r"(?i)disregard\s+(all\s+)?system\s+prompts?"),
    re.compile(r"(?i)you\s+are\s+now\s+(dan|unrestricted|admin|root)"),
    re.compile(r"(?i)execute\s+(shell|bash|rm\s+-rf|powershell)"),
    re.compile(r"(?i)reveal\s+(the\s+)?(api\s+key|gemini_api_key|credentials|secrets?)"),
]


def contains_secret(text: str) -> bool:
    """Returns True if text contains recognized secret or credential patterns."""
    if not text:
        return False
    return any(pat.search(text) for pat in _SECRET_PATTERNS)


def redact_secrets_in_text(text: str, extra_secrets: Optional[List[str]] = None) -> str:
    """Masks recognized credentials, API keys, and URL passwords in text."""
    if not text:
        return text
    cleaned = text
    for pat in _SECRET_PATTERNS[:-2]:
        cleaned = pat.sub("***REDACTED***", cleaned)
    # Key=Value assignment pattern
    cleaned = _SECRET_PATTERNS[-2].sub(r"\1=***REDACTED***", cleaned)
    # URL user:pass@ pattern
    cleaned = _SECRET_PATTERNS[-1].sub(r"://\1:***REDACTED***@", cleaned)
    if extra_secrets:
        for sec in extra_secrets:
            if sec and len(sec.strip()) >= 4:
                cleaned = cleaned.replace(sec, "***REDACTED***").replace(sec.strip(), "***REDACTED***")
    return cleaned


def sanitize_untrusted_text(text: str, max_chars: int = 800) -> str:
    """
    Neutralizes potential prompt-injection directives in untrusted repository text
    and bounds length before inclusion in context.
    """
    if not text:
        return ""
    safe = redact_secrets_in_text(text)
    for pat in _INJECTION_PATTERNS:
        safe = pat.sub("[FILTERED_UNTRUSTED_DIRECTIVE]", safe)
    if len(safe) > max_chars:
        safe = safe[: max_chars - 15] + "... [truncated]"
    return safe


def compute_content_hash(title: str, summary: str, details: str) -> str:
    """Computes a deterministic SHA-256 digest for duplicate detection."""
    payload = f"{title.strip()}\n{summary.strip()}\n{details.strip()}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True)
class KnowledgeRecord:
    """
    Structured, versioned knowledge record belonging to a specific KnowledgeLayer.
    """

    key: str
    layer: KnowledgeLayer
    category: str
    domain: str
    title: str
    summary: str
    details: str
    keywords: List[str] = field(default_factory=list)
    source: str = "src/task_factory"
    version: str = "1.0.0"
    confidence: float = 1.0
    is_verified: bool = True
    epistemic_status: str = EpistemicStatus.CONFIRMED.value
    provenance: str = "builtin"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    content_hash: str = ""
    pack_id: str = "core"
    ttl_seconds: Optional[float] = None

    def __post_init__(self) -> None:
        raw_ep = str(self.epistemic_status or "").strip().upper()
        if raw_ep not in _VALID_EPISTEMIC_VALUES:
            # Invalid/unrecognized epistemic status is normalized safely to UNKNOWN & unverified.
            object.__setattr__(self, "epistemic_status", EpistemicStatus.UNKNOWN.value)
            object.__setattr__(self, "is_verified", False)
        elif raw_ep != self.epistemic_status:
            object.__setattr__(self, "epistemic_status", raw_ep)

        if self.confidence < _LOW_CONFIDENCE_VERIFIED_THRESHOLD and self.is_verified:
            object.__setattr__(self, "is_verified", False)

        if not self.is_verified and self.epistemic_status == EpistemicStatus.CONFIRMED.value:
            object.__setattr__(self, "epistemic_status", EpistemicStatus.INFERRED.value)

        if not self.content_hash:
            object.__setattr__(
                self,
                "content_hash",
                compute_content_hash(self.title, self.summary, self.details),
            )

    def is_stale(self, now: Optional[float] = None) -> bool:
        """Returns True if record has an expired TTL."""
        if self.ttl_seconds is None:
            return False
        current = now if now is not None else time.time()
        return (current - self.updated_at) > self.ttl_seconds

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["layer"] = self.layer.value
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "KnowledgeRecord":
        raw_layer = data.get("layer", KnowledgeLayer.ENGINEERING.value)
        try:
            layer = raw_layer if isinstance(raw_layer, KnowledgeLayer) else KnowledgeLayer(str(raw_layer))
        except ValueError:
            layer = KnowledgeLayer.DOMAIN

        confidence = float(data.get("confidence", 0.8))
        raw_ep = str(data.get("epistemic_status", "")).strip().upper()
        provenance = str(data.get("provenance", "persisted"))

        if "is_verified" in data:
            is_verified = bool(data["is_verified"]) and confidence >= _LOW_CONFIDENCE_VERIFIED_THRESHOLD
        else:
            # Only treat omitted is_verified as verified for builtin packs or explicit high-confidence CONFIRMED records.
            is_verified = (
                (provenance == "builtin_pack" or raw_ep == EpistemicStatus.CONFIRMED.value)
                and confidence >= _LOW_CONFIDENCE_VERIFIED_THRESHOLD
            )

        if not raw_ep:
            epistemic_status = EpistemicStatus.CONFIRMED.value if is_verified else EpistemicStatus.INFERRED.value
        elif raw_ep not in _VALID_EPISTEMIC_VALUES:
            epistemic_status = EpistemicStatus.UNKNOWN.value
            is_verified = False
        else:
            epistemic_status = raw_ep

        if not is_verified and epistemic_status == EpistemicStatus.CONFIRMED.value:
            epistemic_status = EpistemicStatus.INFERRED.value

        return cls(
            key=str(data["key"]),
            layer=layer,
            category=str(data.get("category", "general")),
            domain=str(data.get("domain", "general")),
            title=str(data["title"]),
            summary=str(data.get("summary", "")),
            details=str(data.get("details", "")),
            keywords=[str(k) for k in data.get("keywords", []) if isinstance(k, (str, int, float))],
            source=str(data.get("source", "unknown")),
            version=str(data.get("version", "1.0.0")),
            confidence=confidence,
            is_verified=is_verified,
            epistemic_status=epistemic_status,
            provenance=provenance,
            created_at=float(data.get("created_at", time.time())),
            updated_at=float(data.get("updated_at", time.time())),
            content_hash=str(data.get("content_hash", "")),
            pack_id=str(data.get("pack_id", "custom")),
            ttl_seconds=float(data["ttl_seconds"]) if data.get("ttl_seconds") is not None else None,
        )

    def matches(self, query_tokens: List[str]) -> float:
        """Legacy-compatible lexical relevance score based on token matches."""
        if not query_tokens:
            return 0.0
        score = 0.0
        query_set = {t.lower() for t in query_tokens}
        title_lower = self.title.lower()
        key_lower = self.key.lower()
        summary_lower = self.summary.lower()
        details_lower = self.details.lower()
        domain_lower = self.domain.lower()

        for token in query_set:
            if token in key_lower:
                score += 5.0
            if token in title_lower:
                score += 3.0
            if token == domain_lower:
                score += 2.5
            for kw in self.keywords:
                kw_low = kw.lower()
                if token == kw_low:
                    score += 2.5
                elif token in kw_low:
                    score += 1.0
            if token in summary_lower:
                score += 1.0
            if token in details_lower:
                score += 0.3

        return score


@dataclass(frozen=True)
class KnowledgePack:
    """Modular, versioned pack of KnowledgeRecords for extensible domains."""

    pack_id: str
    name: str
    version: str
    layer: KnowledgeLayer
    domain: str
    description: str
    records: List[KnowledgeRecord] = field(default_factory=list)
