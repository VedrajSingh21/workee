"""
Workee Local-First Developer Intelligence Package.

Provides safe, read-only local project scanning, technology/version detection,
extensible AST analysis, and evidence-backed project explanation.
"""

from .analyzers import BaseLanguageAnalyzer, PythonLanguageAnalyzer, get_language_analyzer
from .explainer import ProjectExplainer
from .filesystem import FilesystemScanResult, FilesystemScanner, resolve_scan_root
from .formatter import format_explain_report, format_scan_report
from .models import (
    DirectorySummary,
    EntryPointInfo,
    EnvironmentInfo,
    EpistemicItem,
    GitSummary,
    LanguageStats,
    ModuleAnalysisSummary,
    ProjectExplanationReport,
    ProjectMetadata,
    ProjectScanReport,
    TechnologyDetection,
)
from .scanner import ProjectScanner
from .tech_detector import TechDetector

__all__ = [
    "BaseLanguageAnalyzer",
    "DirectorySummary",
    "EntryPointInfo",
    "EnvironmentInfo",
    "EpistemicItem",
    "FilesystemScanResult",
    "FilesystemScanner",
    "GitSummary",
    "LanguageStats",
    "ModuleAnalysisSummary",
    "ProjectExplainer",
    "ProjectExplanationReport",
    "ProjectMetadata",
    "ProjectScanReport",
    "ProjectScanner",
    "PythonLanguageAnalyzer",
    "TechDetector",
    "format_explain_report",
    "format_scan_report",
    "get_language_analyzer",
    "resolve_scan_root",
]
