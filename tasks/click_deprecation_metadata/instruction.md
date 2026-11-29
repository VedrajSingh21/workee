# Feature: First-Class Parameter Deprecation Lifecycle in Click

## Overview

In command-line applications, APIs and parameter interfaces evolve over time. While Click 8.1.8 supports command-level deprecation via `Command(deprecated=True)`, individual options and arguments have no first-class deprecation mechanism. Authors retiring specific flags or arguments must write manual warning boilerplate in callbacks, and deprecated parameters appear indistinguishable from active ones in help documentation.

Extend Click's `Parameter` base class (and its subclasses `Option` and `Argument`) to introduce native deprecation tracking, runtime warning emission, and help-text annotations.

---

## Specification & API Requirements

### 1. `Parameter` Constructor API

Update `click.Parameter`, `click.Option`, and `click.Argument` to accept an optional parameter:

```python
deprecated: bool | str = False
```

- When `deprecated=True`, the parameter is flagged as deprecated with the default message.
- When `deprecated="Custom migration message"`, the custom message is stored and used in warnings and help output.
- Non-deprecated parameters default to `deprecated=False`.

### 2. Runtime Warning Emission

When a parameter declared with `deprecated` is explicitly consumed during command invocation from any of the following active parameter sources:
- `ParameterSource.COMMANDLINE`
- `ParameterSource.ENVIRONMENT`
- `ParameterSource.PROMPT`

Click must issue a Python `DeprecationWarning` using `warnings.warn(message, DeprecationWarning, stacklevel=2)`.
- If `deprecated=True`: the warning message should follow Click's standard parameter attribution:
  `The option '--old' is deprecated.` or `The argument 'NAME' is deprecated.`
- If `deprecated="Custom message"`: the warning message should be exactly the custom string provided by the author.

**Exempt Sources:**
- If the parameter value is resolved merely from default values (`ParameterSource.DEFAULT` or `default_map`) without explicit user input, no warning is emitted.
- If the parameter is not supplied in the invocation, no warning is emitted.

### 3. Help Record Formatting

In `--help` documentation output, options marked as deprecated must reflect this status:
- If `deprecated=True`: append `[deprecated]` to the parameter's help extra record.
- If `deprecated="Custom message"`: append `[deprecated: Custom message]` to the parameter's help extra record.
- Non-deprecated parameters must not display any deprecation notices.

### 4. Lightweight Import Boundary & Compatibility

- Preserves Click's light-import boundary (`tests/test_imports.py`): avoid importing `warnings` at the module root of `src/click/core.py`.
- Preserves existing `Command.deprecated` behavior without regression.
