"""Pass/fail checks shared by the in-memory profile and the live-table verification."""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

OK = "PASS"
KO = "FAIL"


@dataclass(frozen=True)
class CheckResult:
    name: str
    expected: str
    actual: str
    ok: bool

    def as_row(self) -> dict[str, str]:
        return {
            "check": self.name,
            "expected": self.expected,
            "actual": self.actual,
            "result": OK if self.ok else KO,
        }


def check(name: str, expected: object, actual: object) -> CheckResult:
    """Compare two values with a string-friendly expected/actual rendering."""
    return CheckResult(
        name=name,
        expected=str(expected),
        actual=str(actual),
        ok=str(expected) == str(actual),
    )


def check_between(name: str, low: float, high: float, actual: float) -> CheckResult:
    return CheckResult(
        name=name,
        expected=f"{low:,.0f} .. {high:,.0f}",
        actual=f"{actual:,.0f}",
        ok=low <= actual <= high,
    )


def check_min(name: str, minimum: float, actual: float) -> CheckResult:
    return CheckResult(
        name=name,
        expected=f">= {minimum:,.0f}",
        actual=f"{actual:,.0f}",
        ok=actual >= minimum,
    )


def all_ok(results: list[CheckResult]) -> bool:
    return bool(results) and all(r.ok for r in results)


def to_frame(results: list[CheckResult]) -> pl.DataFrame:
    return pl.DataFrame([r.as_row() for r in results])


def render_markdown(results: list[CheckResult]) -> str:
    """GitHub-flavoured markdown table, ready for IPython.display.Markdown."""
    lines = [
        "| Check | Expected | Actual | Result |",
        "|---|---|---|---|",
    ]
    for result in results:
        icon = "✅" if result.ok else "❌"
        lines.append(
            f"| {result.name} | `{result.expected}` | `{result.actual}` | {icon} {OK if result.ok else KO} |"
        )
    failed = sum(1 for r in results if not r.ok)
    summary = (
        f"**{len(results)} checks, all passed.**"
        if failed == 0
        else f"**{failed} of {len(results)} checks failed.**"
    )
    lines.append("")
    lines.append(summary)
    return "\n".join(lines)


def markdown_table(frame: pl.DataFrame, max_rows: int = 20) -> str:
    """Small polars -> markdown helper (avoids a tabulate dependency)."""
    columns = frame.columns
    lines = [
        "| " + " | ".join(columns) + " |",
        "|" + "|".join("---" for _ in columns) + "|",
    ]
    for row in frame.head(max_rows).iter_rows():
        lines.append("| " + " | ".join(_fmt(value) for value in row) + " |")
    if frame.height > max_rows:
        lines.append(f"| _… {frame.height - max_rows} more rows_ |" + " |" * (len(columns) - 1))
    return "\n".join(lines)


def _fmt(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:,.4f}" if abs(value) < 1 else f"{value:,.2f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)
