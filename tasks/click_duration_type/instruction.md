# Feature: First-Class Duration and Time Delta Parameter Type in Click

## Overview

Command-line interfaces frequently accept time duration arguments and options (for example, `--timeout 30s`, `--retry-after 5m`, `--ttl 1h30m`, `--window 2d`). In Click 8.1.8, while date/time conversion is supported via `click.DateTime` and numeric ranges via `click.IntRange`, developers have no built-in parameter type to parse and validate time durations. Consequently, developers must either parse raw seconds as integers or write repetitive regex parsing callbacks.

This task introduces a first-class `Duration` parameter type in Click that converts human-readable duration strings and supported ISO-8601 duration strings into Python standard-library `datetime.timedelta` objects, with optional minimum and maximum duration bounds.

## Requirements

### 1. Public API Exposure

Expose the new parameter type in Click's public interface:
- Class `click.Duration` (subclass of `click.ParamType`, also accessible as `click.types.Duration`).
- Singleton instance `click.DURATION` (alias for `click.Duration()`).
- Export `Duration` and `DURATION` in `src/click/__init__.py`.

The class name is `Duration` with `name = "duration"`.

### 2. Constructor Signature and Bounds

`Duration(min: Optional[timedelta] = None, max: Optional[timedelta] = None)`

- `min`: Optional minimum duration bound (`datetime.timedelta`). If provided, any parsed duration strictly less than `min` must be rejected with a `BadParameter` error.
- `max`: Optional maximum duration bound (`datetime.timedelta`). If provided, any parsed duration strictly greater than `max` must be rejected with a `BadParameter` error.
- If `min` or `max` is provided, it must be an instance of `datetime.timedelta`. Non-timedelta values must raise a `TypeError`.
- If both `min` and `max` are provided, `min > max` must raise a `ValueError`.
- Values exactly equal to `min` or `max` are valid and accepted.

### 3. Human-Readable Duration Syntax

The parameter type must parse case-insensitive duration strings composed of numeric values followed by standard unit identifiers:

| Unit | Meaning | Time Conversion |
|---|---|---|
| `w` or `W` | weeks | 7 days (604,800 seconds) |
| `d` or `D` | days | 24 hours (86,400 seconds) |
| `h` or `H` | hours | 60 minutes (3,600 seconds) |
| `m` or `M` | minutes | 60 seconds |
| `s` or `S` | seconds | 1 second |

#### Parsing Rules:
- **Single Unit Form:** e.g., `'10s'`, `'5m'`, `'2h'`, `'1d'`, `'1w'`.
- **Compound Unit Form:** e.g., `'1h30m'`, `'2d12h'`, `'1w2d'`.
- **Fractional Units:** Floating-point numbers with decimals are allowed, e.g., `'1.5h'` (1 hour 30 minutes), `'0.5s'` (500,000 microseconds). Calculations must preserve microsecond precision.
- **Descending Order:** Component units must appear in strictly descending order (`w` -> `d` -> `h` -> `m` -> `s`). Out-of-order components (such as `'30m1h'`) must be rejected.
- **No Duplicates:** Repeated units (such as `'10s5s'`) must be rejected.
- **Fully Anchored:** The entire input string must be consumed. Unknown units (e.g., `'10x'`), embedded whitespace (e.g., `'1h 30m'`), or trailing characters must be rejected.
- **Zero Duration:** `'0s'`, `'0m'`, `'0h'`, `'0d'`, `'0w'` are valid and evaluate to `timedelta(0)`.
- **Non-Negative Only:** Negative numbers or leading minus signs (e.g., `'-5s'`) are invalid and must be rejected. Empty strings must be rejected.

### 4. ISO-8601 Duration Syntax (Subset)

The parameter type must also support the standard ISO-8601 duration subset:
- Form: `P[nW][nD][T[nH][nM][nS]]` (case-insensitive, starting with `P`).
- Supported examples:
  - `'PT30S'` (30 seconds)
  - `'PT15M'` (15 minutes)
  - `'PT1H30M'` (1 hour 30 minutes)
  - `'P1D'` (1 day)
  - `'P1DT12H'` (1 day 12 hours)
  - `'P1W'` (1 week)
- If `T` is present, at least one time component (`H`, `M`, or `S`) must follow.
- Calendar-based month (`M` before `T` or without `T`) or year (`Y`) components have variable duration and are **not** supported; inputs containing them (e.g., `'P1Y'`, `'P1M'`) must be rejected.
- Empty ISO strings (`'P'`, `'PT'`) must be rejected.

### 5. Existing Timedelta Passthrough

If the value passed to `convert()` is already an instance of `datetime.timedelta`, it must be returned directly (subject to `min` and `max` bound checks).

### 6. Error Handling

When an invalid duration string is provided or bounds are violated, Click's standard `self.fail(message, param, ctx)` must be called, which raises a `BadParameter` exception with an informative message.
