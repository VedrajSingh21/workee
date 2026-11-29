"""
Unit tests for Discovery Engine signal extraction.
"""

from pathlib import Path
import pytest

from task_factory.analyzers.click_analyzer import ClickAnalyzer
from task_factory.discovery.signals import SignalExtractor


CLICK_INTAKE_DIR = Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "intake" / "click"
CLICK_COMMIT = "934813e4d421071a1b3db3973c02fe2721359a6e"


@pytest.mark.skipif(
    not CLICK_INTAKE_DIR.exists() or not (CLICK_INTAKE_DIR / "src" / "click").exists(),
    reason="Click intake checkout not present",
)
def test_signal_extraction_from_click_analysis():
    analyzer = ClickAnalyzer()
    analysis = analyzer.analyze(CLICK_INTAKE_DIR, "click", CLICK_COMMIT)

    extractor = SignalExtractor()
    signals = extractor.extract_signals(analysis)

    assert len(signals) >= 20
    sig_ids = [s.signal_id for s in signals]

    # Verify extension point signals
    assert "SIG_EP_click_Option_declaration_and_attributes" in sig_ids
    assert "SIG_EP_click_Command_parse_args" in sig_ids
    assert "SIG_EP_click_Group_command_resolution" in sig_ids

    # Verify constructor signals
    assert "SIG_INIT_Option" in sig_ids
    assert "SIG_INIT_Command" in sig_ids

    # Verify deterministic sorting
    assert sig_ids == sorted(sig_ids)
