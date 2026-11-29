"""
Unit tests for Discovery Engine rules and hypothesis generation.
"""

from pathlib import Path
import pytest

from task_factory.analyzers.click_analyzer import ClickAnalyzer
from task_factory.discovery.rules import HypothesisRuleEngine
from task_factory.discovery.signals import SignalExtractor

CLICK_INTAKE_DIR = Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "intake" / "click"
CLICK_COMMIT = "934813e4d421071a1b3db3973c02fe2721359a6e"


@pytest.mark.skipif(
    not CLICK_INTAKE_DIR.exists() or not (CLICK_INTAKE_DIR / "src" / "click").exists(),
    reason="Click intake checkout not present",
)
def test_hypothesis_generation():
    analyzer = ClickAnalyzer()
    analysis = analyzer.analyze(CLICK_INTAKE_DIR, "click", CLICK_COMMIT)

    extractor = SignalExtractor()
    signals = extractor.extract_signals(analysis)

    rule_engine = HypothesisRuleEngine()
    hypotheses = rule_engine.generate_hypotheses(signals)

    hyp_ids = [h.hypothesis_id for h in hypotheses]
    assert "HYP_OPTION_DEPENDENT" in hyp_ids
    assert "HYP_DEPRECATION_METADATA" in hyp_ids
    assert "HYP_MUTUALLY_EXCLUSIVE" in hyp_ids
    assert "HYP_OPTION_NEGATABLE" in hyp_ids
    assert "HYP_GROUP_FUZZY_SUGGESTION" in hyp_ids
    assert "HYP_COSMETIC_COMMAND_ALIASES" in hyp_ids
    assert "HYP_UNBOUNDED_ASYNC_RUNTIME" in hyp_ids

    # Verify deterministic sorting
    assert hyp_ids == sorted(hyp_ids)
