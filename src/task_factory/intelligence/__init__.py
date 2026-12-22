"""
Workee Local-First Developer Intelligence Package.

Provides safe, read-only local project scanning, technology/version detection,
extensible AST analysis, and evidence-backed project explanation.
"""

from .analyzers import (
    BaseLanguageAnalyzer,
    JSTSLanguageAnalyzer,
    PythonLanguageAnalyzer,
    get_language_analyzer,
)
from .js_ast import JSASTParser, JSModuleInventory
from .audience import (
    SIMULATION_DISCLAIMER,
    SimulatedAudienceEngine,
    SimulatedAudienceReport,
    SimulatedPersonaFeedback,
    format_audience_report,
)
from .explainer import ProjectExplainer
from .filesystem import FilesystemScanResult, FilesystemScanner, resolve_scan_root
from .formatter import format_explain_report, format_scan_report
from .gaps_and_features import (
    FeatureRecommendation,
    GapAndFeatureAnalyzer,
    GapAndFeatureReport,
    TechnicalGap,
    format_gaps_report,
)
from .github_ingest import GitHubIngestError, clone_github_sandbox, is_github_url, validate_github_url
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
from .llm_reviewer import LLMCodeQualityReviewer, resolve_quality_provider
from .patch_verifier import SuggestedPatch, synthesize_and_verify_patches
from .quality import (
    CodeQualityAnalyzer,
    CodeQualityReport,
    QualityFinding,
    TestExecutionSummary,
    UnusualFileFinding,
    format_quality_markdown,
    format_quality_report,
)
from .scanner import ProjectScanner
from .tech_detector import TechDetector
from .test_gen import (
    GeneratedTestFile,
    LocalTestGenerator,
    TestGenerationReport,
    TestRunResult,
    format_test_gen_report,
)
from .packager import (
    TaskPackageBuilder,
    TaskPackageResult,
    format_package_report,
)
from .pr_reviewer import (
    PRReviewEngine,
    PRReviewReport,
    format_pr_review_markdown,
)
from .team import (
    AgentRoleSummary,
    AgentTeamOrchestrator,
    TeamReport,
    format_team_report,
)
from .fixer import (
    AgenticFixEngine,
    FixSessionReport,
    format_fix_report,
)

__all__ = [
    "AgentRoleSummary",
    "AgentTeamOrchestrator",
    "AgenticFixEngine",
    "BaseLanguageAnalyzer",
    "CodeQualityAnalyzer",
    "CodeQualityReport",
    "DirectorySummary",
    "EntryPointInfo",
    "EnvironmentInfo",
    "EpistemicItem",
    "FeatureRecommendation",
    "FilesystemScanResult",
    "FilesystemScanner",
    "FixSessionReport",
    "GapAndFeatureAnalyzer",
    "GapAndFeatureReport",
    "GeneratedTestFile",
    "GitHubIngestError",
    "GitSummary",
    "JSASTParser",
    "JSModuleInventory",
    "JSTSLanguageAnalyzer",
    "LLMCodeQualityReviewer",
    "LanguageStats",
    "LocalTestGenerator",
    "ModuleAnalysisSummary",
    "PRReviewEngine",
    "PRReviewReport",
    "ProjectExplainer",
    "ProjectExplanationReport",
    "ProjectMetadata",
    "ProjectScanReport",
    "ProjectScanner",
    "PythonLanguageAnalyzer",
    "QualityFinding",
    "SIMULATION_DISCLAIMER",
    "SimulatedAudienceEngine",
    "SimulatedAudienceReport",
    "SimulatedPersonaFeedback",
    "SuggestedPatch",
    "TaskPackageBuilder",
    "TaskPackageResult",
    "TeamReport",
    "TechDetector",
    "TechnicalGap",
    "TechnologyDetection",
    "TestExecutionSummary",
    "TestGenerationReport",
    "TestRunResult",
    "UnusualFileFinding",
    "clone_github_sandbox",
    "format_audience_report",
    "format_explain_report",
    "format_fix_report",
    "format_gaps_report",
    "format_package_report",
    "format_pr_review_markdown",
    "format_quality_markdown",
    "format_quality_report",
    "format_scan_report",
    "format_team_report",
    "format_test_gen_report",
    "get_language_analyzer",
    "is_github_url",
    "resolve_quality_provider",
    "resolve_scan_root",
    "synthesize_and_verify_patches",
    "validate_github_url",
]
