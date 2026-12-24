from __future__ import annotations

import argparse
from importlib.resources import files
import json
from pathlib import Path
import sys

from .router import CoreRouter, dataset
from .training import evaluate, save_model, train


def handle_model(args: argparse.Namespace) -> int:
    try:
        if args.model_action=="report":
            model=CoreRouter.load()
            result={"name":"Workee Core","kind":"local trained role-routing classifier","metadata":model.metadata,"threshold":model.threshold}
        elif args.model_action=="neural-report":
            result=json.loads(files("task_factory.model").joinpath("artifacts/neural/metrics.json").read_text(encoding="utf-8"))
        elif args.model_action=="route":
            result=CoreRouter.load(args.artifact).predict(args.request).to_dict()
        elif args.model_action=="train":
            artifact=train()
            digest=save_model(args.output,artifact)
            result={"saved":str(args.output),"sha256":digest,"metadata":artifact["metadata"],"threshold":artifact["threshold"]}
        elif args.model_action=="evaluate":
            result=evaluate(CoreRouter.load(args.artifact),dataset("test"))
        elif args.model_action in ("neural-route","neural-evaluate"):
            from .neural import NeuralRouter
            adapter=args.adapter or Path(str(files("task_factory.model").joinpath("artifacts/neural")))
            neural_model=NeuralRouter(args.base,adapter)
            if args.model_action=="neural-evaluate":
                from .training import evaluate_predictions
                rows=dataset("test")
                predictions=[p for i in range(0,len(rows),8) for p in neural_model.predict_many([r["text"] for r in rows[i:i+8]])]
                result=evaluate_predictions(predictions,rows)
            else:
                result=neural_model.predict(args.request).to_dict()
        else:
            raise ValueError("Invalid model command.")
        print(json.dumps(result,indent=2,ensure_ascii=False));return 0
    except (OSError,ValueError,TypeError,KeyError,ImportError,RuntimeError) as exc:
        print(f"ERROR: {exc}",file=sys.stderr);return 1
