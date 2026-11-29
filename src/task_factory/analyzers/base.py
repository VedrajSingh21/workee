"""
Abstract base class and interface for repository analyzers.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from task_factory.analyzers.models import AnalysisResult


class BaseRepositoryAnalyzer(ABC):
    """
    Extensible interface for language-specific repository AST and API analyzers.

    Enables uniform orchestration across future analyzers (TypeScript, C++, etc.).
    """

    @property
    @abstractmethod
    def language(self) -> str:
        """Target programming language supported by this analyzer."""
        ...

    @property
    @abstractmethod
    def analyzer_name(self) -> str:
        """Identifier name of the analyzer implementation."""
        ...

    @property
    @abstractmethod
    def analyzer_version(self) -> str:
        """Semantic version of the analyzer implementation."""
        ...

    @abstractmethod
    def analyze(self, checkout_dir: Path, repo_id: str, commit_sha: str) -> AnalysisResult:
        """
        Statically analyzes a verified, pinned repository checkout.

        Args:
            checkout_dir: Path to the clean, detached Git checkout directory.
            repo_id: Approved repository identifier (e.g. 'click').
            commit_sha: Verified 40-character hexadecimal commit SHA.

        Returns:
            Structured AnalysisResult containing inventories and extension points.
        """
        ...
