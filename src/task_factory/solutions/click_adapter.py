"""
Click repository reference solution adapter.
Constructs minimal, reproducible, reviewable unified patches implementing
specified features against pinned Click 8.1.8 commit 934813e4.
"""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any

from task_factory.errors import SolutionValidationError

CLICK_ADAPTER_NAME = "click_solution_adapter"
CLICK_ADAPTER_VERSION = "0.1.0"
SUPPORTED_CLICK_COMMIT = "934813e4d421071a1b3db3973c02fe2721359a6e"


class ClickSolutionAdapter:
    """
    Dedicated reference implementation generator for Click (Python).
    Constructs surgical, mathematically exact unified patches matching
    Click 8.1.8 architecture, typing, and conventions.
    """

    @property
    def adapter_name(self) -> str:
        return CLICK_ADAPTER_NAME

    @property
    def adapter_version(self) -> str:
        return CLICK_ADAPTER_VERSION

    def generate_solution(
        self,
        task_spec: dict[str, Any],
        checkout_dir: Path,
    ) -> tuple[str, list[str], list[str], list[str]]:
        """
        Generates reference patch and metadata for a given Click task specification.
        Returns: (patch_content, modified_files, review_flags, unresolved_decisions)
        """
        task_id = task_spec.get("task_id", "")
        opp_id = task_spec.get("source_opportunity_id")
        base_commit = task_spec.get("base_commit", "")

        if base_commit.lower() != SUPPORTED_CLICK_COMMIT.lower():
            raise SolutionValidationError(
                f"ClickSolutionAdapter only supports commit '{SUPPORTED_CLICK_COMMIT}', got: '{base_commit}'."
            )

        core_path = checkout_dir / "src" / "click" / "core.py"
        if not core_path.is_file():
            raise SolutionValidationError(
                f"Baseline core.py not found in checkout at: {core_path}"
            )

        base_text = core_path.read_text(encoding="utf-8")

        if opp_id == "HYP_OPTION_DEPENDENT":
            return self._build_dependent_options_solution(base_text)
        elif opp_id == "HYP_DEPRECATION_METADATA":
            return self._build_deprecation_metadata_solution(base_text)
        elif opp_id == "HYP_GROUP_FUZZY_SUGGESTION":
            return self._build_fuzzy_suggestion_solution(base_text)
        else:
            raise SolutionValidationError(
                f"Unsupported opportunity ID for Click solution adapter: '{opp_id}' (Task: '{task_id}')."
            )

    def _make_unified_diff(self, orig: str, modified: str, file_rel_path: str = "src/click/core.py") -> str:
        """Constructs a deterministic git-style unified diff using standard-library difflib."""
        orig_lines = orig.splitlines(keepends=True)
        mod_lines = modified.splitlines(keepends=True)
        diff_lines = list(
            difflib.unified_diff(
                orig_lines,
                mod_lines,
                fromfile=f"a/{file_rel_path}",
                tofile=f"b/{file_rel_path}",
            )
        )
        return f"diff --git a/{file_rel_path} b/{file_rel_path}\n" + "".join(diff_lines)

    def _build_dependent_options_solution(
        self, base_text: str
    ) -> tuple[str, list[str], list[str], list[str]]:
        """Builds minimal patch for declarative dependent options (requires)."""
        target_import_dep = "from .exceptions import UsageError\n"
        replacement_import_dep = "from .exceptions import BadOptionUsage\nfrom .exceptions import UsageError\n"

        target_epilog = "    def format_epilog(self, ctx: Context, formatter: HelpFormatter) -> None:\n"

        validate_dep_code = """\
    def _validate_dependent_options(self, ctx: Context) -> None:
        \"\"\"Validate that declared option prerequisites are satisfied.\"\"\"
        if ctx.resilient_parsing:
            return

        params = self.get_params(ctx)
        flag_map: t.Dict[str, Option] = {}
        name_map: t.Dict[str, Parameter] = {}

        for p in params:
            if p.name:
                name_map[p.name] = p
            if isinstance(p, Option):
                for flag in p.opts:
                    flag_map[flag] = p
                for flag in p.secondary_opts:
                    flag_map[flag] = p

        # Check prerequisite existence unconditionally
        for p in params:
            if not isinstance(p, Option) or not p.requires:
                continue

            opt_label = p.opts[-1] if p.opts else p.name
            for target in p.requires:
                partner: t.Optional[Option] = None
                if target.startswith("-"):
                    if target in flag_map:
                        partner = flag_map[target]
                    elif target in name_map and isinstance(name_map[target], Option):
                        partner = t.cast(Option, name_map[target])
                else:
                    if target in name_map and isinstance(name_map[target], Option):
                        partner = t.cast(Option, name_map[target])
                    elif target in flag_map:
                        partner = flag_map[target]

                if partner is None:
                    raise ValueError(
                        f"Option '{opt_label}' declared prerequisite '{target}' which does not exist on command '{self.name}'."
                    )

        present_sources = {
            ParameterSource.COMMANDLINE,
            ParameterSource.ENVIRONMENT,
            ParameterSource.PROMPT,
        }

        # Check partner presence when triggering option is provided
        for p in params:
            if not isinstance(p, Option) or not p.requires:
                continue

            source = ctx.get_parameter_source(p.name)  # type: ignore
            if source not in present_sources:
                continue

            opt_label = p.opts[-1] if p.opts else p.name
            for target in p.requires:
                partner: t.Optional[Option] = None
                if target.startswith("-"):
                    if target in flag_map:
                        partner = flag_map[target]
                    elif target in name_map and isinstance(name_map[target], Option):
                        partner = t.cast(Option, name_map[target])
                else:
                    if target in name_map and isinstance(name_map[target], Option):
                        partner = t.cast(Option, name_map[target])
                    elif target in flag_map:
                        partner = flag_map[target]

                partner_source = ctx.get_parameter_source(partner.name)  # type: ignore
                if partner_source not in present_sources:
                    partner_label = partner.opts[-1] if partner.opts else partner.name
                    raise BadOptionUsage(
                        opt_label,
                        f"Option '{opt_label}' requires partner option '{partner_label}'.",
                        ctx=ctx,
                    )

    def format_epilog(self, ctx: Context, formatter: HelpFormatter) -> None:
"""

        target_command_parse = """\
        for param in iter_params_for_processing(param_order, self.get_params(ctx)):
            value, args = param.handle_parse_result(ctx, opts, args)

        if args and not ctx.allow_extra_args and not ctx.resilient_parsing:
"""

        replacement_command_parse = """\
        for param in iter_params_for_processing(param_order, self.get_params(ctx)):
            value, args = param.handle_parse_result(ctx, opts, args)

        self._validate_dependent_options(ctx)

        if args and not ctx.allow_extra_args and not ctx.resilient_parsing:
"""

        target_option_init = """\
        hidden: bool = False,
        show_choices: bool = True,
        show_envvar: bool = False,
        **attrs: t.Any,
    ) -> None:
"""

        replacement_option_init = """\
        hidden: bool = False,
        show_choices: bool = True,
        show_envvar: bool = False,
        requires: t.Optional[t.Sequence[str]] = None,
        **attrs: t.Any,
    ) -> None:
"""

        target_option_assign = """\
        self.show_choices = show_choices
        self.show_envvar = show_envvar

        if __debug__:
"""

        replacement_option_assign = """\
        self.show_choices = show_choices
        self.show_envvar = show_envvar

        if requires is not None:
            if isinstance(requires, str) or not isinstance(requires, t.Sequence):
                raise TypeError("requires must be a sequence of strings, not a bare string.")
            for target in requires:
                if not isinstance(target, str):
                    raise TypeError("requires elements must be strings.")
                if target == self.name or target in self.opts or target in self.secondary_opts:
                    opt_label = self.opts[-1] if self.opts else self.name
                    raise ValueError(
                        f"Option '{opt_label}' cannot declare a dependency on itself ('{target}')."
                    )

            self.requires: t.Optional[t.Tuple[str, ...]] = tuple(requires)
        else:
            self.requires = None

        if __debug__:
"""

        mod_text = base_text.replace(target_import_dep, replacement_import_dep, 1)
        mod_text = mod_text.replace(target_epilog, validate_dep_code, 1)
        mod_text = mod_text.replace(target_command_parse, replacement_command_parse, 1)
        mod_text = mod_text.replace(target_option_init, replacement_option_init, 1)
        mod_text = mod_text.replace(target_option_assign, replacement_option_assign, 1)

        patch = self._make_unified_diff(base_text, mod_text)
        modified_files = ["src/click/core.py"]
        review_flags = ["VERIFY_PARSER_ORDER_INDEPENDENCE", "CONFIRM_BAD_OPTION_USAGE_SUBCLASS"]
        unresolved_decisions = [
            "Prerequisite matching supports both parameter attribute names and CLI flag strings."
        ]
        return patch, modified_files, review_flags, unresolved_decisions

    def _build_deprecation_metadata_solution(
        self, base_text: str
    ) -> tuple[str, list[str], list[str], list[str]]:
        """Builds minimal patch for Parameter deprecation lifecycle."""
        target_param_init = """\
        envvar: t.Optional[t.Union[str, t.Sequence[str]]] = None,
        shell_complete: t.Optional[
            t.Callable[
                [Context, "Parameter", str],
                t.Union[t.List["CompletionItem"], t.List[str]],
            ]
        ] = None,
    ) -> None:
"""

        replacement_param_init = """\
        envvar: t.Optional[t.Union[str, t.Sequence[str]]] = None,
        shell_complete: t.Optional[
            t.Callable[
                [Context, "Parameter", str],
                t.Union[t.List["CompletionItem"], t.List[str]],
            ]
        ] = None,
        deprecated: t.Union[bool, str] = False,
    ) -> None:
"""

        target_param_assign = """\
        self.metavar = metavar
        self.envvar = envvar
        self._custom_shell_complete = shell_complete

        if __debug__:
"""

        replacement_param_assign = """\
        self.metavar = metavar
        self.envvar = envvar
        self._custom_shell_complete = shell_complete
        self.deprecated: t.Union[bool, str] = deprecated

        if __debug__:
"""

        target_param_parse = """\
            value, source = self.consume_value(ctx, opts)
            ctx.set_parameter_source(self.name, source)  # type: ignore

            try:
                value = self.process_value(ctx, value)
"""

        replacement_param_parse = """\
            value, source = self.consume_value(ctx, opts)
            ctx.set_parameter_source(self.name, source)  # type: ignore

            if self.deprecated and source in (
                ParameterSource.COMMANDLINE,
                ParameterSource.ENVIRONMENT,
                ParameterSource.PROMPT,
            ):
                import warnings
                if isinstance(self.deprecated, str):
                    message = self.deprecated
                else:
                    opt_label = self.opts[-1] if getattr(self, "opts", None) else self.name
                    message = f"The {self.param_type_name} '{opt_label}' is deprecated."
                warnings.warn(message, DeprecationWarning, stacklevel=2)

            try:
                value = self.process_value(ctx, value)
"""

        target_opt_init_p2 = """\
        hidden: bool = False,
        show_choices: bool = True,
        show_envvar: bool = False,
        **attrs: t.Any,
    ) -> None:
"""

        replacement_opt_init_p2 = """\
        hidden: bool = False,
        show_choices: bool = True,
        show_envvar: bool = False,
        deprecated: t.Union[bool, str] = False,
        **attrs: t.Any,
    ) -> None:
"""

        target_opt_super_p2 = """\
        default_is_missing = "default" not in attrs
        super().__init__(param_decls, type=type, multiple=multiple, **attrs)
"""

        replacement_opt_super_p2 = """\
        default_is_missing = "default" not in attrs
        super().__init__(
            param_decls,
            type=type,
            multiple=multiple,
            deprecated=deprecated,
            **attrs,
        )
"""

        target_help_extra = """\
        if self.required:
            extra.append(_("required"))

        if extra:
"""

        replacement_help_extra = """\
        if self.required:
            extra.append(_("required"))

        if self.deprecated:
            if isinstance(self.deprecated, str):
                extra.append(_("deprecated: {message}").format(message=self.deprecated))
            else:
                extra.append(_("deprecated"))

        if extra:
"""

        mod_text = base_text.replace(target_param_init, replacement_param_init, 1)
        mod_text = mod_text.replace(target_param_assign, replacement_param_assign, 1)
        mod_text = mod_text.replace(target_param_parse, replacement_param_parse, 1)
        mod_text = mod_text.replace(target_opt_init_p2, replacement_opt_init_p2, 1)
        mod_text = mod_text.replace(target_opt_super_p2, replacement_opt_super_p2, 1)
        mod_text = mod_text.replace(target_help_extra, replacement_help_extra, 1)

        patch = self._make_unified_diff(base_text, mod_text)
        modified_files = ["src/click/core.py"]
        review_flags = ["CONFIRM_WARNING_CATEGORY_VS_STDERR_FORMATTING"]
        unresolved_decisions = [
            "Warnings use standard library warnings.warn(..., DeprecationWarning, stacklevel=2)."
        ]
        return patch, modified_files, review_flags, unresolved_decisions

    def _build_fuzzy_suggestion_solution(
        self, base_text: str
    ) -> tuple[str, list[str], list[str], list[str]]:
        """Builds minimal patch for fuzzy subcommand suggestions."""
        target_fuzzy = """\
        if cmd is None and not ctx.resilient_parsing:
            if split_opt(cmd_name)[0]:
                self.parse_args(ctx, ctx.args)
            ctx.fail(_("No such command {name!r}.").format(name=original_cmd_name))
        return cmd_name if cmd else None, cmd, args[1:]
"""

        replacement_fuzzy = """\
        if cmd is None and not ctx.resilient_parsing:
            if split_opt(cmd_name)[0]:
                self.parse_args(ctx, ctx.args)
            import difflib
            registered = []
            for sub_name in sorted(self.list_commands(ctx)):
                sub_cmd = self.get_command(ctx, sub_name)
                if sub_cmd is not None and not sub_cmd.hidden:
                    registered.append(sub_name)
            matches = difflib.get_close_matches(original_cmd_name, registered, n=3, cutoff=0.6)
            if matches:
                if len(matches) == 1:
                    suggestion = _("Did you mean: {match}?").format(match=matches[0])
                else:
                    candidates = "\\n    ".join(matches)
                    suggestion = _("Did you mean one of these?\\n    {candidates}").format(candidates=candidates)
                ctx.fail(_("No such command {name!r}. {suggestion}").format(
                    name=original_cmd_name, suggestion=suggestion
                ))
            else:
                ctx.fail(_("No such command {name!r}.").format(name=original_cmd_name))
        return cmd_name if cmd else None, cmd, args[1:]
"""

        mod_text = base_text.replace(target_fuzzy, replacement_fuzzy, 1)

        patch = self._make_unified_diff(base_text, mod_text)
        modified_files = ["src/click/core.py"]
        review_flags = ["VERIFY_DIFFLIB_CUTOFF_THRESHOLD"]
        unresolved_decisions = [
            "Fuzzy suggestions use difflib.get_close_matches with n=3 and cutoff=0.6."
        ]
        return patch, modified_files, review_flags, unresolved_decisions
