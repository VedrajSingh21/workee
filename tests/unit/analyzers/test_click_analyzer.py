"""Tests for the Click-specific repository analyzer."""

from pathlib import Path
import pytest

from task_factory.analyzers.click_analyzer import ClickAnalyzer
from task_factory.errors import TaskFactoryError
from task_factory.models import ProvenanceRecord


REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
CLICK_INTAKE_DIR = REPO_ROOT / "workspace" / "intake" / "click"
CLICK_COMMIT = "934813e4d421071a1b3db3973c02fe2721359a6e"


@pytest.fixture
def mock_provenance():
    return ProvenanceRecord(
        schema_version="1.0",
        repository_id="click",
        canonical_repo_url="https://github.com/pallets/click.git",
        repository_owner_name="pallets/click",
        requested_commit_sha=CLICK_COMMIT,
        resolved_commit_sha=CLICK_COMMIT,
        checkout_path="workspace/intake/click",
        detached_head=True,
        intake_timestamp_utc="2026-11-28T16:00:00Z",
        git_version="git version 2.43.0",
        intake_status="SUCCESS",
    )


def test_click_analyzer_missing_checkout(mock_provenance, tmp_path):
    """Test that analyzer raises an error if checkout path does not exist."""
    nonexistent = tmp_path / "does_not_exist"
    analyzer = ClickAnalyzer()
    with pytest.raises(TaskFactoryError) as exc_info:
        analyzer.analyze(nonexistent, "click", CLICK_COMMIT)
    assert "Checkout directory does not exist" in str(exc_info.value)


def test_click_analyzer_missing_src_dir(mock_provenance, tmp_path):
    """Test that analyzer raises an error if click source directory is missing."""
    empty_checkout = tmp_path / "checkout"
    empty_checkout.mkdir()
    analyzer = ClickAnalyzer()
    with pytest.raises(TaskFactoryError) as exc_info:
        analyzer.analyze(empty_checkout, "click", CLICK_COMMIT)
    assert "Click source directory not found" in str(exc_info.value)


@pytest.mark.skipif(
    not CLICK_INTAKE_DIR.exists() or not (CLICK_INTAKE_DIR / "src" / "click").exists(),
    reason="Click intake checkout not present at workspace/intake/click",
)
def test_click_analyzer_full_analysis(mock_provenance):
    """Test full analysis of real Click checkout."""
    analyzer = ClickAnalyzer()
    result = analyzer.analyze(CLICK_INTAKE_DIR, "click", CLICK_COMMIT)

    assert result.analyzer_name == "click_analyzer"
    assert result.repository.repository_id == "click"
    assert result.repository.commit_sha == CLICK_COMMIT
    assert result.repository.language == "Python"
    assert len(result.errors) == 0

    assert result.summary["total_modules"] == 16
    assert result.summary["total_classes"] >= 60
    assert result.summary["total_functions_and_methods"] >= 400
    assert result.summary["public_symbols_count"] >= 50

    # Verify key modules exist
    module_names = [m.module_name for m in result.modules]
    assert "click.core" in module_names
    assert "click.parser" in module_names
    assert "click.decorators" in module_names
    assert "click.types" in module_names
    assert "click.__init__" in module_names

    # Verify key public API symbols
    pub_names = result.public_api_symbols
    assert "click.Option" in pub_names
    assert "click.Parameter" in pub_names
    assert "click.Command" in pub_names
    assert "click.Group" in pub_names
    assert "click.Context" in pub_names
    assert "click.option" in pub_names
    assert "click.command" in pub_names

    # Verify extension points
    ep_names = [ep.name for ep in result.extension_points]
    assert "click.Option.declaration_and_attributes" in ep_names
    assert "click.Parameter.processing_and_callbacks" in ep_names
    assert "click.Command.parse_args" in ep_names
    assert "click.Group.command_resolution" in ep_names
    assert "click.Context.parameter_sources" in ep_names
    assert "click.ParamType.custom_types" in ep_names
    assert "click.parser.OptionParser.internal_parsing" in ep_names

    # Verify test directories
    assert "tests" in result.repository.test_directories
    assert result.summary["extension_points_count"] == 7


@pytest.mark.skipif(
    not CLICK_INTAKE_DIR.exists() or not (CLICK_INTAKE_DIR / "src" / "click").exists(),
    reason="Click intake checkout not present at workspace/intake/click",
)
def test_click_baseline_purity_no_candidate_contamination(mock_provenance):
    """
    Regression test verifying baseline purity:
    Ensures that Candidate 1 feature additions (such as 'mutually_exclusive')
    are NOT present in the baseline Click 8.1.8 analysis.
    """
    analyzer = ClickAnalyzer()
    result = analyzer.analyze(CLICK_INTAKE_DIR, "click", CLICK_COMMIT)

    # 1. Option constructor parameters in baseline must NOT contain mutually_exclusive
    opt_ep = next((ep for ep in result.extension_points if ep.name == "click.Option.declaration_and_attributes"), None)
    assert opt_ep is not None
    assert "mutually_exclusive" not in opt_ep.relevant_parameters_or_methods
    assert "mutually_exclusive" not in opt_ep.description

    # 2. Public API symbols must not include candidate-specific symbols
    for s in result.public_api_symbols:
        assert "mutually_exclusive" not in s

    # 3. Core module AST classes and functions must not contain mutually_exclusive
    core_mod = next((m for m in result.modules if m.module_name == "click.core"), None)
    assert core_mod is not None
    opt_cls = next((c for c in core_mod.classes if c.name == "Option"), None)
    assert opt_cls is not None
    init_method = next((m for m in opt_cls.methods if m.name == "__init__"), None)
    assert init_method is not None
    param_names = [p.name for p in init_method.signature.parameters]
    assert "mutually_exclusive" not in param_names


@pytest.mark.skipif(
    not CLICK_INTAKE_DIR.exists() or not (CLICK_INTAKE_DIR / "src" / "click").exists(),
    reason="Click intake checkout not present at workspace/intake/click",
)
def test_click_public_api_exact_inventory_consistency(mock_provenance):
    """
    Asserts exact public API inventory:
    - Exactly 60 distinct public API symbols.
    - Exactly 29 classes and 31 functions.
    - Zero overlap, zero missing.
    """
    analyzer = ClickAnalyzer()
    result = analyzer.analyze(CLICK_INTAKE_DIR, "click", CLICK_COMMIT)

    assert len(result.public_api_symbols) == 60
    assert result.summary["public_symbols_count"] == 60

    all_classes = set()
    all_functions = set()
    for m in result.modules:
        for c in m.classes:
            all_classes.add(f"click.{c.name}")
        for fn in m.functions:
            all_functions.add(f"click.{fn.name}")

    public_set = set(result.public_api_symbols)
    pub_classes = public_set & all_classes
    pub_functions = public_set & all_functions

    assert len(pub_classes) == 29
    assert len(pub_functions) == 31
    assert pub_classes.isdisjoint(pub_functions)
    assert pub_classes | pub_functions == public_set
