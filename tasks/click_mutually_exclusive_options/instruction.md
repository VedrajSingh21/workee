# Feature: Declarative Mutually Exclusive Options in Click

## Overview

In command-line interfaces built with Click, options often represent mutually exclusive actions or configurations (for example, choosing between output formats `--json` and `--csv`, or passing mutually incompatible flags like `--sync` and `--async-mode`).

Extend Click's `Option` and `Command` classes to provide first-class, declarative support for mutually exclusive options via a new `mutually_exclusive` parameter on `@click.option()`.

---

## Specification & API Requirements

### 1. `Option` Constructor API

Update `click.Option` to accept an optional parameter:

```python
@click.option(..., mutually_exclusive=None)
```

- **Type Requirement:** `mutually_exclusive` must be a sequence of strings (e.g., list, tuple).
  - Passing a bare string (such as `mutually_exclusive="--csv"`) must raise `TypeError("mutually_exclusive must be a sequence of strings, not a bare string.")`.
  - Non-string elements in the sequence must raise `TypeError("mutually_exclusive elements must be strings.")`.
  - Target names referring to the option itself (by canonical name or flag alias) must raise `ValueError("Option '<label>' cannot be mutually exclusive with itself.")`.
- **Target Resolution:** Each target string in `mutually_exclusive` can refer to:
  - An option's CLI flag (e.g., `"--csv"`, `"-c"`, `"--no-sync"`).
  - An option's parameter destination name (e.g., `"csv"`).
- Target names must refer to existing `click.Option` instances on the command. If a target refers to an argument or a non-existent parameter:
  - If target is an argument: raise `ValueError("Parameter '<target>' is an Argument. Mutually exclusive targets must be Options.")`.
  - If target does not exist: raise `ValueError("Option '<label>' declared mutually exclusive target '<target>' which does not exist on command '<cmd>'.")`.

### 2. Conflict Graph Semantics

- **Symmetric & Pairwise:** Declaring an option mutually exclusive with another creates a symmetric pairwise exclusion. Declaring `A` mutually exclusive with `B` automatically makes `B` mutually exclusive with `A`. Duplicate or reciprocal declarations must be handled gracefully.
- **Non-Transitive:** Mutual exclusion is strictly non-transitive. If `A` is mutually exclusive with `B`, and `B` is mutually exclusive with `C`, `A` and `C` are **not** mutually exclusive and can be provided together.

### 3. Active Parameter Sources & Detection

A conflict occurs if two or more mutually exclusive options are present during invocation from any of the following active parameter sources:
- `ParameterSource.COMMANDLINE` (flags passed directly on the command line)
- `ParameterSource.ENVIRONMENT` (explicit environment variables or auto-prefixed environment variables)
- `ParameterSource.PROMPT` (values entered by the user via interactive prompt)

**Exempt Sources:**
- `ParameterSource.DEFAULT` and `ParameterSource.DEFAULT_MAP` do **not** trigger a conflict if the user did not explicitly supply the option.
- Count flags (`count=True`) with a default value of `0`, and multiple options (`multiple=True`) with an empty tuple do not trigger conflicts unless explicitly provided.
- Options configured with `expose_value=False` must still trigger conflicts if provided by the user.

### 4. Interactive Prompt Suppression

When an option is configured with `prompt=True`:
- If any of its mutually exclusive partners has already been provided via the command line or environment variables, the prompt for this option must be suppressed.
- If no conflicting partner was provided, prompting proceeds normally.

### 5. Deterministic Error Reporting

When conflicting options are provided by the user, Click must raise a `click.UsageError`:
- If two options conflict:
  `Option '<anchor>' is mutually exclusive with option '<partner>'.`
- If an option conflicts with multiple partners:
  `Option '<anchor>' is mutually exclusive with options '<partner1>', '<partner2>'.`
- The anchor option is chosen deterministically: prioritize the option appearing earliest on the command line (`param_order`), followed by declaration order on the command. Conflicting partners must be listed in alphabetical order by their canonical flag.
