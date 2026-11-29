"""
Coding Task Factory domain exceptions.
"""


class TaskFactoryError(Exception):
    """Base exception for all Coding Task Factory errors."""
    pass


class RepositoryNotApprovedError(TaskFactoryError):
    """Raised when an unapproved repository ID or arbitrary URL is provided."""
    pass


class InvalidCommitShaError(TaskFactoryError):
    """Raised when a commit pin is not a valid 40-character hexadecimal Git SHA."""
    pass


class GitOperationError(TaskFactoryError):
    """Raised when an isolated Git subprocess execution fails."""

    def __init__(self, command: list[str], returncode: int, stderr: str, stdout: str = ""):
        self.command = command
        self.returncode = returncode
        self.stderr = stderr.strip()
        self.stdout = stdout.strip()
        super().__init__(
            f"Git command failed (exit code {returncode}): {' '.join(command)}\n"
            f"Error output: {self.stderr}"
        )


class GitTimeoutError(TaskFactoryError):
    """Raised when a Git command exceeds its execution timeout."""

    def __init__(self, command: list[str], timeout: float):
        self.command = command
        self.timeout = timeout
        super().__init__(f"Git command timed out after {timeout}s: {' '.join(command)}")


class CommitShaMismatchError(TaskFactoryError):
    """Raised when the resolved checkout SHA does not match the requested SHA."""
    pass


class WorkspaceCollisionError(TaskFactoryError):
    """Raised when target intake directory contains an unexpected or unrelated repository."""
    pass


class UnsafeCheckoutError(WorkspaceCollisionError):
    """Raised when an existing checkout directory has uncommitted modifications, staged changes, or untracked files."""
    pass


class ProvenanceError(TaskFactoryError):
    """Raised when provenance generation or serialization fails."""
    pass


class SpecificationError(TaskFactoryError):
    """Base exception for task specification generation errors."""
    pass


class SpecificationValidationError(SpecificationError):
    """Raised when input discovery report or evidence fails validation."""
    pass


class SolutionError(TaskFactoryError):
    """Base exception for reference solution generation errors."""
    pass


class SolutionValidationError(SolutionError):
    """Raised when solution inputs, patch structure, or constraints fail validation."""
    pass


class PatchApplicationError(SolutionError):
    """Raised when a generated patch fails to apply cleanly to the baseline checkout."""
    pass


class UnsupportedSolutionRepositoryError(SolutionError):
    """Raised when solution generation is requested for an unsupported repository."""
    pass
