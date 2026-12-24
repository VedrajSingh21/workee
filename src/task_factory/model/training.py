"""Deterministic supervised training and held-out evaluation for Workee Core."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import random
from typing import Any

from .router import CoreRouter, FORMAT, ROLES, RoutePrediction, data_fingerprint, dataset, feature_counts, softmax, vectorize

SEED = 42
EPOCHS = 85
LR = 0.65
L2 = 0.0001


def validate_partitions() -> dict[str, list[dict[str, Any]]]:
    partitions = {name: dataset(name) for name in ("train","validation","test")}
    seen: set[str] = set()
    ids: set[str] = set()
    for rows in partitions.values():
        if not rows or set(r["role"] for r in rows) != set(ROLES):
            raise ValueError("Every partition must cover all roles.")
        for row in rows:
            normalized = " ".join(row["text"].casefold().split())
            if normalized in seen or row["id"] in ids:
                raise ValueError("Duplicate across data partitions.")
            seen.add(normalized)
            ids.add(row["id"])
    return partitions


def evaluate(model: CoreRouter, rows: list[dict[str, Any]]) -> dict[str, Any]:
    return evaluate_predictions([model.predict(row["text"]) for row in rows],rows)


def evaluate_predictions(predictions: list[RoutePrediction],rows: list[dict[str,Any]]) -> dict[str,Any]:
    if not rows or len(predictions)!=len(rows):
        raise ValueError("Prediction count must match evaluation partition.")
    matrix = {role: {pred:0 for pred in ROLES} for role in ROLES}
    accepted = correct_accepted = correct = nonother = 0
    accepted_nonother = 0
    other_accepted = 0
    for pred,row in zip(predictions,rows,strict=True):
        y = row["role"]
        matrix[y][pred.role] += 1
        correct += int(y == pred.role)
        nonother += int(y != "other")
        accepted += int(pred.accepted)
        if pred.accepted:
            correct_accepted += int(y == pred.role)
            accepted_nonother += int(y != "other")
            other_accepted += int(y == "other")
    f1 = []
    for label in ROLES:
        tp = matrix[label][label]
        fp = sum(matrix[row][label] for row in ROLES) - tp
        fn = sum(matrix[label].values()) - tp
        f1.append(2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0.0)
    return {
        "examples":len(rows), "correct":correct, "accuracy":round(correct/len(rows),6),
        "macro_f1":round(sum(f1)/len(f1),6), "accepted":accepted,
        "accepted_correct":correct_accepted, "accepted_precision":round(correct_accepted/accepted,6) if accepted else None,
        "nonother_coverage":round(accepted_nonother/nonother,6) if nonother else None,
        "out_of_scope_actions_proposed":other_accepted,"confusion_matrix":matrix,
    }


def train() -> dict[str, Any]:
    partitions = validate_partitions()
    rows = partitions["train"]
    df: Counter[str] = Counter()
    for row in rows:
        df.update(feature_counts(row["text"]).keys())
    vocab = sorted(token for token, count in df.items() if count >= 2)
    mapping = {t:i for i,t in enumerate(vocab)}
    idf = [math.log((1+len(rows))/(1+df[token]))+1 for token in vocab]
    vectors = [vectorize(r["text"],mapping,idf) for r in rows]
    labels = [ROLES.index(r["role"]) for r in rows]
    weights = [[0.0] * len(vocab) for _ in ROLES]
    biases = [0.0] * len(ROLES)
    rng = random.Random(SEED)
    order = list(range(len(rows)))
    losses=[]
    for epoch in range(EPOCHS):
        rng.shuffle(order)
        loss=0.0
        rate=LR / (1 + 0.035*epoch)
        for i in order:
            vec,y = vectors[i],labels[i]
            probs = softmax([b+sum(w[j]*v for j,v in vec.items()) for b,w in zip(biases,weights,strict=True)])
            loss -= math.log(max(probs[y],1e-12))
            for k in range(len(ROLES)):
                error = probs[k] - (k == y)
                biases[k] -= rate*error
                for j,v in vec.items():
                    weights[k][j] -= rate*(error*v+L2*weights[k][j])
        losses.append(round(loss/len(rows),6))
    artifact: dict[str, Any] = {
        "format":FORMAT,"roles":list(ROLES),"vocabulary":vocab,
        "idf":[round(x,8) for x in idf],
        "weights":[[round(x,8) for x in w] for w in weights],
        "biases":[round(b,8) for b in biases],"threshold":1.0,
        "metadata":{"algorithm":"sparse TF-IDF multiclass logistic regression","seed":SEED,"epochs":EPOCHS,
                    "training_examples":len(rows),"dataset_sha256":data_fingerprint(),"loss_first":losses[0],"loss_final":losses[-1]},
    }
    # Choose threshold based on validation only; test set remains held out.
    best_threshold=1.0
    best_coverage=-1
    for threshold in (0.40,0.50,0.60,0.70,0.80,0.85,0.90,0.95,0.99,1.0):
        artifact["threshold"]=threshold
        result=evaluate(CoreRouter(artifact),partitions["validation"])
        if (result["accepted_precision"] or 0)>=0.90 and result["out_of_scope_actions_proposed"]==0 and result["accepted"]>best_coverage:
            best_coverage=result["accepted"]
            best_threshold=threshold
    artifact["threshold"]=best_threshold
    model=CoreRouter(artifact)
    artifact["metadata"]["validation"]=evaluate(model,partitions["validation"])
    artifact["metadata"]["heldout_test"]=evaluate(model,partitions["test"])
    return artifact


def save_model(path: Path, artifact: dict[str, Any]) -> str:
    # Never silently overwrite an existing model.
    path.parent.mkdir(parents=True,exist_ok=True)
    raw=(json.dumps(artifact,ensure_ascii=False,separators=(",",":"))+"\n").encode()
    with path.open("xb") as f:
        f.write(raw)
    return hashlib.sha256(raw).hexdigest()
