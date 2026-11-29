# Feature: Fuzzy Subcommand Suggestions on Unknown Commands in Click

## Overview

When a user mistypes a subcommand in Click 8.1.8 (for example, entering `cli statsu` instead of `cli status`), Click's `MultiCommand.resolve_command` immediately aborts with an unassisted error: `Error: No such command 'statsu'.` In contrast, Click's `OptionParser._match_long_opt` already provides fuzzy correction suggestions for option typos (e.g. `Did you mean --dry-run?`). The lack of command suggestions harms user experience, especially in CLI suites with numerous subcommands.

Extend Click's `MultiCommand.resolve_command` to suggest close matching subcommands using Python's standard `difflib` library when an unrecognized command name is encountered.

---

## Specification & API Requirements

### 1. `MultiCommand.resolve_command` Suggestion Semantics

When an unknown subcommand name is provided to a `Group` or `MultiCommand`:
- Retrieve registered subcommands from `self.list_commands(ctx)`.
- Candidate names must be sorted alphabetically before computing close matches to ensure deterministic ordering and tie-breaking across all environments.
- **Hidden Subcommand Isolation:** Any subcommand where `cmd = self.get_command(ctx, name)` has `cmd.hidden == True` must be strictly excluded from the candidate list so internal or administrative commands are never leaked to users.
- Use `difflib.get_close_matches(cmd_name, registered_candidates, n=3, cutoff=0.6)`.

### 2. Formatted Error Output

If close matches are found:
- If exactly 1 match: append `Did you mean: <match>?` to the error message.
  Example:
  `Error: No such command 'deplo'. Did you mean: deploy?`
- If multiple matches (2 or 3): append `Did you mean one of these?\n    <match1>\n    <match2>` to the error message.
- If no matches exceed the 0.6 cutoff threshold: emit standard unassisted error:
  `Error: No such command 'xyz999'.`

### 3. Preserved Behavior & Compatibility

- **Exact Matches:** Exact command matches must execute immediately without invoking similarity checks or incurring overhead.
- **Empty Command Lists:** Groups with zero registered subcommands must emit the standard `No such command` error cleanly without exceptions.
- **Option Typo Separation:** Click's existing option typo mechanism (`OptionParser._match_long_opt`) must remain completely unaffected.
- **Lightweight Import Boundary:** Preserve Click's light-import boundary (`tests/test_imports.py`) by avoiding top-level imports of `difflib` in `src/click/core.py`.
