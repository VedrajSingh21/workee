"""
Agent package exports.
"""

from .actions import ActionExecutionError, ActionRegistry, ActionResult
from .agent import AgentSession, run_agent_repl
from .intent import IntentAnalysis, IntentAnalyzer
from .knowledge import KnowledgeBase, KnowledgeEntry, KnowledgeStorageError, PersistentKnowledgeStore, get_knowledge_base
from .knowledge_models import EpistemicStatus, KnowledgeLayer, KnowledgePack, KnowledgeRecord, contains_secret, redact_secrets_in_text, sanitize_untrusted_text
from .progress import PipelineProgressReport, StageStatus, evaluate_pipeline_progress
from .providers import (
    BaseLanguageModelProvider,
    ChatMessage,
    GeminiProvider,
    MockProvider,
    ProviderError,
    ProviderResponse,
    ToolCall,
    ToolDefinition,
    convert_chat_messages_to_gemini_contents,
    convert_tool_definition_to_gemini_declaration,
    extract_context_from_messages,
    extract_gemini_system_instruction,
    extract_gemini_text_content,
    get_provider,
    parse_gemini_function_calls,
)
from .repo_intelligence import (
    ImprovementFinding,
    ModuleSummary,
    RepositoryIndex,
    analyze_repository_improvements,
    build_repository_index,
    clear_repository_index_cache,
    get_or_build_repository_index,
    is_repository_index_stale,
)
from .retrieval import ContextRetriever, RetrievalDiagnostics, RetrievalResult, SemanticEmbedder
from .workspace import WorkspaceContext, detect_workspace, inspect_workspace_architecture

__all__ = [
    "ActionExecutionError",
    "ActionRegistry",
    "ActionResult",
    "AgentSession",
    "BaseLanguageModelProvider",
    "ChatMessage",
    "ContextRetriever",
    "EpistemicStatus",
    "GeminiProvider",
    "ImprovementFinding",
    "IntentAnalysis",
    "IntentAnalyzer",
    "KnowledgeBase",
    "KnowledgeEntry",
    "KnowledgeLayer",
    "KnowledgePack",
    "KnowledgeRecord",
    "KnowledgeStorageError",
    "MockProvider",
    "ModuleSummary",
    "PersistentKnowledgeStore",
    "PipelineProgressReport",
    "ProviderError",
    "ProviderResponse",
    "RepositoryIndex",
    "RetrievalDiagnostics",
    "RetrievalResult",
    "SemanticEmbedder",
    "StageStatus",
    "ToolCall",
    "ToolDefinition",
    "WorkspaceContext",
    "analyze_repository_improvements",
    "build_repository_index",
    "clear_repository_index_cache",
    "contains_secret",
    "convert_chat_messages_to_gemini_contents",
    "convert_tool_definition_to_gemini_declaration",
    "detect_workspace",
    "evaluate_pipeline_progress",
    "extract_context_from_messages",
    "extract_gemini_system_instruction",
    "extract_gemini_text_content",
    "get_knowledge_base",
    "get_or_build_repository_index",
    "get_provider",
    "inspect_workspace_architecture",
    "is_repository_index_stale",
    "parse_gemini_function_calls",
    "redact_secrets_in_text",
    "run_agent_repl",
    "sanitize_untrusted_text",
]
