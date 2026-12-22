from __future__ import annotations

from pathlib import Path

from task_factory.intelligence import (
    CodeQualityAnalyzer,
    JSASTParser,
    LocalTestGenerator,
    ProjectScanner,
)


def test_js_ast_parser_extracts_symbols_imports_and_complexity() -> None:
    source = """
    // function ignoredInComment() {}
    import { readFile } from 'node:fs';
    const path = require('node:path');

    export interface UserConfig {
        name: string;
    }

    export class AuthService {
        login(user: string) {
            return Boolean(user);
        }
        logout() {}
    }

    export async function processOrder(items: any[], discount: number) {
        if (!items) return 0;
        if (discount > 0 && items.length > 0) {
            for (const it of items) {
                if (it.active || it.vip) {
                    return 1;
                }
            }
        }
        return 2;
    }

    export const formatName = (first: string, last: string) => {
        return `${first} ${last}`;
    };
    """
    inv = JSASTParser().parse_source(source, "src/auth.ts", "src.auth", "TypeScript")
    assert inv.parsing_status == "SUCCESS"
    assert [i.module for i in inv.imports] == ["node:fs", "node:path"]
    assert "UserConfig" in inv.interfaces_and_types
    assert len(inv.classes) == 1
    assert inv.classes[0].name == "AuthService"
    assert "login" in inv.classes[0].methods
    fn_names = {f.name: f for f in inv.functions}
    assert "ignoredInComment" not in fn_names
    assert "processOrder" in fn_names
    assert fn_names["processOrder"].is_exported is True
    assert fn_names["processOrder"].is_async is True
    assert fn_names["processOrder"].complexity_branches >= 5
    assert "formatName" in fn_names
    assert fn_names["formatName"].parameters == ["first", "last"]


def test_js_ast_parser_detects_unbalanced_braces() -> None:
    inv = JSASTParser().parse_source("export function broken() {\n  return 1;\n", "broken.js", "broken", "JavaScript")
    assert inv.parsing_status == "SYNTAX_ERROR"
    assert inv.syntax_error is not None
    assert "Unbalanced braces" in inv.syntax_error


def test_scanner_quality_and_test_gen_for_js_ts_project(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text('{"name": "js-app", "version": "1.0.0"}', encoding="utf-8")
    (tmp_path / "src").mkdir()
    complex_branches = "\n".join(f"  if (x === {i}) return {i};" for i in range(12))
    (tmp_path / "src" / "math.js").write_text(
        f"export function heavyCalc(x) {{\n{complex_branches}\n  return 0;\n}}\n\n"
        "export class Calculator {\n  add(a, b) { return a + b; }\n}\n",
        encoding="utf-8",
    )

    scan = ProjectScanner().scan(tmp_path)
    langs = {lang.language: lang for lang in scan.technologies.languages}
    assert langs["JavaScript"].ast_supported is True
    js_mod = next(m for m in scan.modules if m.rel_path == "src/math.js")
    assert "heavyCalc" in js_mod.functions
    assert "Calculator" in js_mod.classes

    q_report = CodeQualityAnalyzer().analyze(tmp_path, scan, provider_name="mock", suggest_fixes=False)
    assert any("High-complexity JS/TS function 'heavyCalc'" in f.title for f in q_report.findings)

    t_report = LocalTestGenerator().generate(tmp_path, scan, write_files=True, run_tests=True)
    assert len(t_report.generated_files) == 1
    gf = t_report.generated_files[0]
    assert gf.test_file_name == "test_generated_math.test.mjs"
    assert "heavyCalc" in gf.content
    assert "Calculator" in gf.content
    assert (tmp_path / "tests" / "generated" / "test_generated_math.test.mjs").is_file()
    assert t_report.execution.status == "SKIPPED"
