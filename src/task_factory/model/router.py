"""Portable learned task router. The model suggests read-only roles, never authority.

Runtime uses only Python's standard library. The training vocabulary and model
weights are exported as inspectable JSON, not executable pickle.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from importlib.resources import files
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any

ROLES = ("architecture", "quality", "tests", "gaps", "audience", "team", "improve", "other")
ROLE_ACTION = {
    "architecture": "explain_project",
    "quality": "quality_check",
    "tests": "generate_local_tests",
    "gaps": "gap_and_feature_analysis",
    "audience": "simulate_audience",
    "team": "team_audit",
    "improve": "plan_improvement",
}
ROLE_OWNER = {
    "architecture": "Architect Agent", "quality": "Security & Quality Agent",
    "tests": "Test Engineer Agent", "gaps": "Product & Gap Agent",
    "audience": "Product & Gap Agent (simulated audience)",
    "team": "AI CTO + specialist team", "improve": "AI CTO", "other": "No action",
}
MAX_TEXT = 2000
FORMAT = "workee-core-linear-v1"


def feature_counts(text: str) -> Counter[str]:
    text = re.sub(r"https?://\S+", " url ", text[:MAX_TEXT].casefold())
    words = re.findall(r"[a-z0-9_]+", text)
    output: Counter[str] = Counter("w:" + w for w in words)
    output.update("b:" + a + "_" + b for a, b in zip(words, words[1:], strict=False))
    # Character features help unseen inflections and minor typos.
    for word in words:
        if len(word) >= 3:
            wrapped = "^" + word + "$"
            output.update("c:" + wrapped[i:i+3] for i in range(len(wrapped)-2))
    return output


def softmax(scores: list[float]) -> list[float]:
    maximum = max(scores)
    exponentials = [math.exp(x - maximum) for x in scores]
    total = sum(exponentials)
    return [x / total for x in exponentials]


def vectorize(text: str, vocabulary: dict[str, int], idf: list[float]) -> dict[int, float]:
    values = {vocabulary[token]: (1 + math.log(count)) * idf[vocabulary[token]]
              for token, count in feature_counts(text).items() if token in vocabulary}
    norm = math.sqrt(sum(x * x for x in values.values()))
    return {idx: val / norm for idx, val in values.items()} if norm else {}


def _canonical_text_bytes(raw: bytes) -> bytes:
    """Canonical LF bytes for model JSON and JSONL provenance.

    Git's Windows checkout conversion may introduce CRLF even in otherwise
    identical training records. Normalize only the textual model resources,
    never the binary safetensors weights. Escaped JSON newlines are unchanged.
    """
    return raw.replace(b"\r\n", b"\n")


def artifact_bytes() -> bytes:
    return _canonical_text_bytes(files("task_factory.model").joinpath("artifacts/core.json").read_bytes())


def dataset_bytes(split: str) -> bytes:
    if split not in ("train", "validation", "test"):
        raise ValueError("Unknown dataset partition.")
    return _canonical_text_bytes(files("task_factory.model").joinpath(f"data/{split}.jsonl").read_bytes())


def dataset(split: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in dataset_bytes(split).decode("utf-8").splitlines() if line.strip()]


@dataclass(frozen=True)
class RoutePrediction:
    role: str
    action: str | None
    owner: str
    confidence: float
    accepted: bool
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "predicted_role": self.role, "proposed_action": self.action,
            "agent": self.owner, "confidence": round(self.confidence, 6),
            "accepted": self.accepted, "reason": self.reason,
            "execution_authority": "NONE",
        }


class CoreRouter:
    def __init__(self, artifact: dict[str, Any]):
        if artifact.get("format") != FORMAT or tuple(artifact.get("roles", [])) != ROLES:
            raise ValueError("Unsupported Workee Core model artifact.")
        vocab = artifact.get("vocabulary", [])
        if not isinstance(vocab, list) or not 1 <= len(vocab) <= 30_000 or len(set(vocab)) != len(vocab):
            raise ValueError("Invalid vocabulary.")
        self.vocabulary = {token: i for i, token in enumerate(vocab)}
        self.idf = artifact["idf"]
        self.weights = artifact["weights"]
        self.biases = artifact["biases"]
        self.threshold = float(artifact["threshold"])
        sizes_ok = len(self.idf) == len(vocab) and len(self.weights) == len(ROLES) and len(self.biases) == len(ROLES) and all(len(w) == len(vocab) for w in self.weights)
        if not sizes_ok or not 0 <= self.threshold <= 1:
            raise ValueError("Invalid model dimensions or threshold.")
        if not all(math.isfinite(v) for v in self.idf + self.biases + [x for row in self.weights for x in row]):
            raise ValueError("Non-finite model weight.")
        self.metadata = artifact.get("metadata", {})

    @classmethod
    def load(cls, path: Path | None = None) -> CoreRouter:
        raw = path.read_bytes() if path is not None else artifact_bytes()
        if len(raw) > 16_000_000:
            raise ValueError("Model artifact too large.")
        return cls(json.loads(raw))

    def probabilities(self, text: str) -> tuple[list[float], int]:
        vec = vectorize(text, self.vocabulary, self.idf)
        logits = [b + sum(row[i] * v for i, v in vec.items()) for b, row in zip(self.biases, self.weights, strict=True)]
        return softmax(logits), len(vec)

    def predict(self, text: str) -> RoutePrediction:
        probabilities, count = self.probabilities(text)
        best = max(range(len(ROLES)), key=lambda idx: probabilities[idx])
        role, confidence = ROLES[best], probabilities[best]
        accepted = count > 0 and confidence >= self.threshold and role in ROLE_ACTION
        reason = "learned read-only route" if accepted else ("out of scope" if role == "other" else "insufficient confidence")
        return RoutePrediction(role, ROLE_ACTION[role] if accepted else None, ROLE_OWNER[role],
                               confidence, accepted, reason)


def data_fingerprint() -> str:
    return hashlib.sha256(b"".join(dataset_bytes(part) for part in ("train","validation","test"))).hexdigest()
