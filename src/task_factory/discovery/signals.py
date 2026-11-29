"""
Signal extractor converting AST analysis and extension points into discovery signals.
"""

from __future__ import annotations

from task_factory.analyzers.models import AnalysisResult, ExtensionPointInfo, ModuleInventory
from task_factory.discovery.models import DiscoverySignal


class SignalExtractor:
    """
    Extracts deterministic discovery signals from an existing AnalysisResult.
    """

    def extract_signals(self, analysis: AnalysisResult) -> list[DiscoverySignal]:
        signals: list[DiscoverySignal] = []

        # 1. Signals from cataloged extension points
        for ep in analysis.extension_points:
            signal_id = f"SIG_EP_{ep.name.replace('.', '_')}"
            facts = [
                f"Category: {ep.category}",
                f"Classification: {ep.classification}",
                f"Description: {ep.description}",
                f"Relevant symbols/params: {', '.join(ep.relevant_parameters_or_methods)}",
            ]
            if ep.relevant_tests:
                facts.append(f"Mapped tests: {', '.join(ep.relevant_tests)}")

            signals.append(
                DiscoverySignal(
                    signal_id=signal_id,
                    signal_type="EXTENSION_POINT",
                    source_symbol=ep.name,
                    target_class_or_function=ep.target_class_or_function,
                    source_location=ep.declaration_location,
                    supporting_facts=facts,
                    analyzer_provenance=f"{analysis.analyzer_name} v{analysis.analyzer_version}",
                )
            )

        # 2. Signals from core AST modules (specifically Option, Parameter, Command, Context, Group)
        for mod in analysis.modules:
            for cls_sym in mod.classes:
                if cls_sym.visibility != "PUBLIC":
                    continue

                # Constructor extension surface signal
                init_m = next((m for m in cls_sym.methods if m.name == "__init__"), None)
                if init_m:
                    param_names = [p.name for p in init_m.signature.parameters if p.name != "self"]
                    signal_id = f"SIG_INIT_{cls_sym.name}"
                    signals.append(
                        DiscoverySignal(
                            signal_id=signal_id,
                            signal_type="CONSTRUCTOR_SIGNATURE",
                            source_symbol=f"{mod.module_name}.{cls_sym.name}.__init__",
                            target_class_or_function=f"{mod.module_name}.{cls_sym.name}",
                            source_location=init_m.location,
                            supporting_facts=[
                                f"Bases: {', '.join(cls_sym.bases)}",
                                f"Declared parameters: {', '.join(param_names)}",
                                f"Has **kwargs: {'attrs' in param_names or 'kwargs' in param_names}",
                            ],
                            analyzer_provenance=f"{analysis.analyzer_name} v{analysis.analyzer_version}",
                        )
                    )

                # Callback or lifecycle methods
                for m in cls_sym.methods:
                    if m.name in (
                        "type_cast_value",
                        "process_value",
                        "handle_parse_result",
                        "parse_args",
                        "get_parameter_source",
                        "set_parameter_source",
                        "get_command",
                        "list_commands",
                        "format_help",
                    ):
                        signal_id = f"SIG_METHOD_{cls_sym.name}_{m.name}"
                        signals.append(
                            DiscoverySignal(
                                signal_id=signal_id,
                                signal_type="LIFECYCLE_METHOD",
                                source_symbol=f"{mod.module_name}.{cls_sym.name}.{m.name}",
                                target_class_or_function=f"{mod.module_name}.{cls_sym.name}.{m.name}",
                                source_location=m.location,
                                supporting_facts=[
                                    f"Method kind: {m.kind}",
                                    f"Parameters: {', '.join(p.name for p in m.signature.parameters)}",
                                ],
                                analyzer_provenance=f"{analysis.analyzer_name} v{analysis.analyzer_version}",
                            )
                        )

        # Sort signals deterministically by signal_id
        signals.sort(key=lambda s: s.signal_id)
        return signals
