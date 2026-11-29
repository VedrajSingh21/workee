"""
Unit tests for deterministic task ID fingerprinting.
"""

from task_factory.specification.fingerprint import compute_task_id, normalize_scope_string


def test_normalize_scope_string():
    raw = "  Click.core.Option   Requires   Parameter \n\n Validating   "
    expected = "click.core.option requires parameter validating"
    assert normalize_scope_string(raw) == expected


def test_compute_task_id_deterministic():
    id1 = compute_task_id("click", "934813e4d421071a1b3db3973c02fe2721359a6e", "HYP_OPTION_DEPENDENT", "click.Option", "requires param")
    id2 = compute_task_id("click", "934813e4d421071a1b3db3973c02fe2721359a6e", "HYP_OPTION_DEPENDENT", "click.Option", "requires param")
    assert id1 == id2
    assert id1.startswith("task-click-option-dependent-")
    assert len(id1) > 20


def test_compute_task_id_changes_on_attribute_diff():
    id_base = compute_task_id("click", "934813e4d421071a1b3db3973c02fe2721359a6e", "HYP_OPTION_DEPENDENT", "click.Option", "scope a")
    id_diff_commit = compute_task_id("click", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "HYP_OPTION_DEPENDENT", "click.Option", "scope a")
    id_diff_opp = compute_task_id("click", "934813e4d421071a1b3db3973c02fe2721359a6e", "HYP_OTHER", "click.Option", "scope a")
    id_diff_scope = compute_task_id("click", "934813e4d421071a1b3db3973c02fe2721359a6e", "HYP_OPTION_DEPENDENT", "click.Option", "scope b")

    assert id_base != id_diff_commit
    assert id_base != id_diff_opp
    assert id_base != id_diff_scope
