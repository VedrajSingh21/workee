# Feature: Declarative Dependent Options (requires) in Click

## Overview

In command-line interfaces built with Click, certain options only make sense when used in combination with other options (for example, `--output-format` requiring `--output-file`, or `--auth-token` requiring `--auth-url`). In Click 8.1.8, authors must manually write imperative checks in callback functions or command bodies, creating boilerplate, inconsistent error handling, and lacking declarative discoverability.

Extend Click's `Option` and `Command` classes to provide first-class, declarative support for dependent options via a new `requires` parameter on `@click.option()`.

---

## Specification & API Requirements

### 1. `Option` Constructor API

Update `click.Option` to accept an optional parameter:

```python
@click.option(..., requires=None)
```

- **Type Requirement:** `requires` must be a sequence of strings (e.g., list, tuple).
  - Passing a bare string (such as `requires="--output"`) must raise `TypeError("requires must be a sequence of strings, not a bare string.")`.
  - Non-string elements in the sequence must raise `TypeError("requires elements must be strings.")`.
  - Target names referring to the option itself (by canonical name or flag alias) must raise `ValueError("Option '<label>' cannot declare a dependency on itself ('<target>').")`.
- **Target Resolution:** Each target string in `requires` can refer to:
  - An option's CLI flag string (e.g., `"--output"`, `"-o"`).
  - An option's parameter destination name (e.g., `"output"`).
- Target names must refer to existing `click.Option` instances on the command. If a target refers to a parameter that does not exist on the command, raise `ValueError("Option '<opt_label>' declared prerequisite '<target>' which does not exist on command '<cmd>'.")`.
  - This validation must occur unconditionally across all declared options during command parsing/setup, regardless of whether the option was invoked by the user.

### 2. Active Parameter Sources & Presence Validation

When an option declared with `requires` is explicitly supplied by the user from any of the following active sources:
- `ParameterSource.COMMANDLINE` (flags passed directly on the command line)
- `ParameterSource.ENVIRONMENT` (environment variables)
- `ParameterSource.PROMPT` (values entered by the user via interactive prompt)

Click must verify that all partner options listed in `requires` are also present from one of the active parameter sources.

**Exempt Sources:**
- If an option's value is merely resolved from default values (`ParameterSource.DEFAULT` or `default_map`) without explicit user input, prerequisite presence is **not** enforced.
- If neither the triggering option nor the partner option is provided, command execution proceeds normally.

### 3. Parser Order Independence & Resilient Parsing

- **Order Independence:** The prerequisite check must succeed regardless of the order in which options appear on the command line (e.g., `--output out.txt --format json` vs `--format json --output out.txt`).
- **Resilient Parsing:** When `ctx.resilient_parsing` is enabled (such as during shell completion), prerequisite validation is bypassed to allow partial or progressive completion.

### 4. Error Handling

If a triggering option is explicitly provided but a required partner option is missing:
- Raise `click.exceptions.BadOptionUsage(opt_label, f"Option '{opt_label}' requires partner option '{partner_label}'.", ctx=ctx)`.
- In standard standalone execution, this aborts with exit code 2 and outputs the formatted error message to `stderr`.
