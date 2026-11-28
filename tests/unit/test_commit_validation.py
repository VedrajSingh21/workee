"""
Unit tests for immutable Git commit SHA validation.
"""

import pytest

from task_factory.errors import InvalidCommitShaError
from task_factory.models import validate_commit_sha


def test_valid_lowercase_commit_sha():
    """Valid 40-character lowercase hexadecimal SHA is accepted and returned."""
    sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
    assert validate_commit_sha(sha) == sha


def test_valid_uppercase_and_mixed_commit_sha():
    """Valid uppercase or mixed-case hexadecimal SHA is normalized to lowercase."""
    upper_sha = "934813E4D421071A1B3DB3973C02FE2721359A6E"
    expected = "934813e4d421071a1b3db3973c02fe2721359a6e"
    assert validate_commit_sha(upper_sha) == expected

    mixed_sha = "934813e4D421071a1B3db3973C02fe2721359A6e"
    assert validate_commit_sha(mixed_sha) == expected


def test_short_sha_rejected():
    """Abbreviated / short SHAs (< 40 characters) are rejected."""
    short_shas = [
        "934813e",
        "934813e4d421",
        "5d8e9d4",
        "a" * 39,
        "1" * 7,
    ]
    for short_sha in short_shas:
        with pytest.raises(InvalidCommitShaError) as exc_info:
            validate_commit_sha(short_sha)
        assert "exactly 40 hexadecimal characters" in str(exc_info.value)


def test_long_sha_rejected():
    """SHAs longer than 40 characters are rejected."""
    long_sha = "a" * 41
    with pytest.raises(InvalidCommitShaError) as exc_info:
        validate_commit_sha(long_sha)
    assert "exactly 40 hexadecimal characters" in str(exc_info.value)


def test_branch_names_and_tags_rejected():
    """Branch names and release tags are rejected."""
    mutable_refs = [
        "main",
        "master",
        "v8.1.8",
        "8.1.8",
        "HEAD",
        "refs/heads/main",
        "origin/main",
        "feature/options",
        "release-2.0",
    ]
    for ref in mutable_refs:
        with pytest.raises(InvalidCommitShaError):
            validate_commit_sha(ref)


def test_non_hexadecimal_characters_rejected():
    """40-character strings with non-hexadecimal characters are rejected."""
    invalid_chars = [
        "934813e4d421071a1b3db3973c02fe2721359a6g",  # 'g' is non-hex
        "z" * 40,
        "934813e4d421071a1b3db3973c02fe2721359a6!",
        "934813e4-4210-11a1-b3db-3973c02fe2721359",  # uuid-style hyphens
    ]
    for invalid in invalid_chars:
        with pytest.raises(InvalidCommitShaError) as exc_info:
            validate_commit_sha(invalid)
        assert "non-hexadecimal" in str(exc_info.value)


def test_empty_and_whitespace_values_rejected():
    """Empty strings and strings containing whitespace are rejected."""
    invalid_whitespaces = [
        "",
        "   ",
        "\t\n",
        " 934813e4d421071a1b3db3973c02fe2721359a6e",
        "934813e4d421071a1b3db3973c02fe2721359a6e ",
        "934813e4d421071a1b3db 3973c02fe2721359a6e",  # internal space
    ]
    for invalid in invalid_whitespaces:
        with pytest.raises(InvalidCommitShaError):
            validate_commit_sha(invalid)


def test_non_string_values_rejected():
    """Non-string arguments raise InvalidCommitShaError."""
    for invalid in [None, 1234567890123456789012345678901234567890, [], {}]:
        with pytest.raises(InvalidCommitShaError) as exc_info:
            validate_commit_sha(invalid)  # type: ignore
        assert "must be a string" in str(exc_info.value)
