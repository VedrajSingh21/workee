"""
Unit tests for specification input validation.
"""

from pathlib import Path
import pytest

from task_factory.errors import SpecificationValidationError
from task_factory.specification.validator import SpecificationInputValidator

CLICK_INTAKE_DIR = Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "intake" / "click"
CLICK_COMMIT = "934813e4d421071a1b3db3973c02fe2721359a6e"


@pytest.fixture
def valid_report():
    return {
        "schema_version": "1.0",
        "repository_id": "click",
        "commit_sha": CLICK_COMMIT,
        "opportunities": [
            {
                "opportunity_id": "HYP_TEST_01",
                "status": "ACCEPTED",
                "target_api": "click.Option",
                "source_evidence": [
                    {
                        "file_path": "src/click/core.py",
                        "line_range": "L10-L20",
                        "description": "Valid evidence",
                    }
                ],
            }
        ],
    }


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_valid_discovery_report(valid_report):
    validator = SpecificationInputValidator()
    # Should complete without error
    validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR, "click", CLICK_COMMIT)


def test_invalid_report_type():
    validator = SpecificationInputValidator()
    with pytest.raises(SpecificationValidationError, match="must be a JSON object"):
        validator.validate_discovery_report("not a dict", CLICK_INTAKE_DIR)


def test_unsupported_schema_version(valid_report):
    validator = SpecificationInputValidator()
    valid_report["schema_version"] = "99.0"
    with pytest.raises(SpecificationValidationError, match="Unsupported discovery schema version"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


def test_unsupported_repository(valid_report):
    validator = SpecificationInputValidator()
    valid_report["repository_id"] = "zod"
    with pytest.raises(SpecificationValidationError, match="Only 'click'"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


def test_invalid_commit_sha(valid_report):
    validator = SpecificationInputValidator()
    valid_report["commit_sha"] = "invalid_short_sha"
    with pytest.raises(SpecificationValidationError):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


def test_commit_mismatch(valid_report):
    validator = SpecificationInputValidator()
    with pytest.raises(SpecificationValidationError, match="does not match expected commit"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR, expected_commit_sha="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")


def test_missing_checkout_directory(valid_report, tmp_path):
    validator = SpecificationInputValidator()
    nonexistent = tmp_path / "does_not_exist"
    with pytest.raises(SpecificationValidationError, match="Intake checkout directory does not exist"):
        validator.validate_discovery_report(valid_report, nonexistent)


def test_duplicate_opportunity_ids(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"].append({
        "opportunity_id": "HYP_TEST_01",  # duplicate!
        "status": "REJECTED",
    })
    with pytest.raises(SpecificationValidationError, match="Duplicate opportunity_id"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


def test_invalid_opportunity_status(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"][0]["status"] = "INVALID_STATUS"
    with pytest.raises(SpecificationValidationError, match="Invalid status"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_accepted_opportunity_missing_source_evidence(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"][0]["source_evidence"] = []
    with pytest.raises(SpecificationValidationError, match="has no source evidence"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_evidence_absolute_path_rejected(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"][0]["source_evidence"][0]["file_path"] = "/etc/passwd"
    with pytest.raises(SpecificationValidationError, match="must be repository-relative"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_evidence_path_traversal_rejected(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"][0]["source_evidence"][0]["file_path"] = "../secret.py"
    with pytest.raises(SpecificationValidationError, match="escapes repository root"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_evidence_nonexistent_file_rejected(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"][0]["source_evidence"][0]["file_path"] = "src/click/nonexistent_file.py"
    with pytest.raises(SpecificationValidationError, match="does not exist in checkout"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_evidence_invalid_line_range_format(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"][0]["source_evidence"][0]["line_range"] = "line 10 to 20"
    with pytest.raises(SpecificationValidationError, match="invalid format"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_evidence_inverted_line_range(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"][0]["source_evidence"][0]["line_range"] = "L50-L20"
    with pytest.raises(SpecificationValidationError, match="invalid range bounds"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_evidence_line_range_exceeding_file_length(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"][0]["source_evidence"][0]["line_range"] = "L999999-L999999"
    with pytest.raises(SpecificationValidationError, match="exceeds file length"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_accepted_opportunity_missing_target_api(valid_report):
    validator = SpecificationInputValidator()
    del valid_report["opportunities"][0]["target_api"]
    with pytest.raises(SpecificationValidationError, match="missing valid 'target_api'"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_accepted_opportunity_unqualified_target_api(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"][0]["target_api"] = "Option"
    with pytest.raises(SpecificationValidationError, match="must be fully qualified"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_accepted_opportunity_nonexistent_package(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"][0]["target_api"] = "nonexistent_pkg.Option"
    with pytest.raises(SpecificationValidationError, match="Target package directory"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_accepted_opportunity_nonexistent_target_api_symbol(valid_report):
    validator = SpecificationInputValidator()
    valid_report["opportunities"][0]["target_api"] = "click.FictitiousSymbol"
    with pytest.raises(SpecificationValidationError, match="was not found in package"):
        validator.validate_discovery_report(valid_report, CLICK_INTAKE_DIR)
