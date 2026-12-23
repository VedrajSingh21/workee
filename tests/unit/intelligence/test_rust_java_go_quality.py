from pathlib import Path

from task_factory.intelligence import ProjectScanner
from task_factory.intelligence.analyzers import get_language_analyzer
from task_factory.intelligence.java_ast import JavaASTParser
from task_factory.intelligence.quality import CodeQualityAnalyzer
from task_factory.intelligence.rust_ast import RustASTParser


def test_rust_inventory(tmp_path: Path) -> None:
    source = '''
use std::{io, fs};
pub use crate::utils as helper;
// fn ignored() {}
/* nested /* fn phantom() {} */ struct Ghost; */
pub struct Item<'a> { name: &'a str }
enum Kind { A, B }
trait Render { fn draw(&self); }
impl<'a> Item<'a> {
    pub fn make(name: &'a str) -> Self { Self { name } }
}
fn main() {
    let text = r#"struct Hidden; fn fake() { }"#;
    let letter = 'x';
}
'''
    (tmp_path / "main.rs").write_text(source, encoding="utf-8")
    inv = RustASTParser().parse_file(tmp_path / "main.rs", "main.rs", "main")
    assert inv.parsing_status == "SUCCESS"
    assert inv.imports == ["std::{io,fs}", "crate::utils as helper"]
    assert inv.types == ["Item", "Kind", "Render"]
    assert inv.functions == ["draw", "make", "main"]
    assert "fn make(name: &'a str)" in inv.function_signatures
    analyzer = get_language_analyzer("Rust")
    assert analyzer is not None
    assert analyzer.analyze_files(tmp_path, ["main.rs"])[0].functions == inv.functions


def test_java_inventory(tmp_path: Path) -> None:
    source = '''
package demo;
import java.util.List;
import static java.util.Collections.emptyList;
interface Runner { void run(); }
public class Demo {
    Demo() {}
    private final String text = "class Fake {} void nope() {}";
    // void hidden() {}
    @Override
    public <T> List<T> values(T value) throws Exception {
        helper();
        if (value == null) { return emptyList(); }
        return List.of(value);
    }
    private void helper() {}
    static class Nested { public void work() {} }
}
'''
    (tmp_path / "Demo.java").write_text(source, encoding="utf-8")
    inv = JavaASTParser().parse_source(source, "Demo.java", "Demo")
    assert inv.parsing_status == "SUCCESS"
    assert inv.imports == ["java.util.List", "static java.util.Collections.emptyList"]
    assert inv.types == ["Runner", "Demo", "Nested"]
    assert inv.functions == ["run", "Demo", "values", "helper", "work"]
    assert "values(T value)" in inv.function_signatures
    report = ProjectScanner().scan(tmp_path)
    assert any(lang.language == "Java" and lang.ast_supported for lang in report.technologies.languages)
    assert report.modules[0].classes == inv.types


def test_structural_parser_limits_and_syntax(tmp_path: Path) -> None:
    for parser, extension in [(RustASTParser(), "rs"), (JavaASTParser(), "java")]:
        path = tmp_path / f"file.{extension}"
        assert parser.parse_file(path, path.name, "file").parsing_status == "READ_ERROR"
        path.write_text("struct Bad {", encoding="utf-8")
        assert parser.parse_file(path, path.name, "file").parsing_status == "SYNTAX_ERROR"
        parser.max_file_size = 1
        assert parser.parse_file(path, path.name, "file").parsing_status == "SKIPPED_TOO_LARGE"


def test_go_quality_report(tmp_path: Path) -> None:
    source = '''package main
import ("os"; "os/exec")
func main() {
    exec.Command("sh", "-c", input)
    exec.Command("git", "status")
    f, _ := os.Open("test.txt")
    _ = os.Remove("test.txt")
    _, err := os.Open("test.txt")
    _ = count()
    // exec.Command("bash", "-c", input)
    fmt.Println(`exec.Command("sh", "-c", input)`)
}
'''
    path = tmp_path / "main.go"
    path.write_text(source + "\n" * 501, encoding="utf-8")
    (tmp_path / "other.java").write_text("class C {}", encoding="utf-8")
    scan = ProjectScanner().scan(tmp_path)
    quality = CodeQualityAnalyzer().analyze(tmp_path, scan, suggest_fixes=False)
    go_findings = [finding for finding in quality.findings if finding.file_path == "main.go"]
    assert [f.line_start for f in go_findings if f.category == "security"] == [4]
    assert [f.line_start for f in go_findings if f.category == "error_handling"] == [6, 7]
    assert any("Oversized Go module" in f.title for f in go_findings)
    assert not any("Python" in f.title or "Python source" in f.evidence for f in quality.findings)
    assert path.read_text(encoding="utf-8") == source + "\n" * 501


def test_rust_type_alias_and_union() -> None:
    source = """
type Id = u64;
pub union Word { value: u32, bytes: [u8; 4] }
// type Fake = usize;
"""
    inv = RustASTParser().parse_source(source, "types.rs", "types")
    assert inv.parsing_status == "SUCCESS"
    assert inv.types == ["Id", "Word"]


def test_java_annotations_with_named_arguments() -> None:
    source = """
class Controller {
    @RequestMapping(path="/items", method=RequestMethod.GET)
    public List<Item> items() { return List.of(); }
    @pkg.Route(path="/foo", nested=@Meta(value=1))
    public void foo() {}
    private final Object field = factory();
}
"""
    inv = JavaASTParser().parse_source(source, "Controller.java", "Controller")
    assert inv.parsing_status == "SUCCESS"
    assert inv.functions == ["items", "foo"]
    assert inv.function_signatures == ["items()", "foo()"]


def test_go_shell_command_comments(tmp_path: Path) -> None:
    source = """package main
import "os/exec"
func main() {
    exec.Command(
        // explicit shell interpreter
        "sh",
        /* command flag */ "-c", input,
    )
    exec.Command(/* comment */ "bash", // comment
        "-c", input)
    exec.Command(/* comment */ "git", "status")
    _ = `exec.Command(/* comment */ "sh", "-c", input)`
    // exec.Command(/* comment */ "sh", "-c", input)
}
"""
    (tmp_path / "main.go").write_text(source, encoding="utf-8")
    report = CodeQualityAnalyzer().analyze(
        tmp_path, ProjectScanner().scan(tmp_path), suggest_fixes=False,
    )
    findings = [finding for finding in report.findings if finding.category == "security"]
    assert [finding.line_start for finding in findings] == [4, 9]


def test_java_enum_constants_not_methods() -> None:
    source = """
enum E {
    A(1), B(2) { @Override public void run() {} }, C(3);
    E(int x) {}
    public void run() {}
    enum Inner { X(1), Y(2); Inner(int x) {} }
}
"""
    inv = JavaASTParser().parse_source(source, "E.java", "E")
    assert inv.parsing_status == "SUCCESS"
    assert inv.types == ["E", "Inner"]
    assert inv.functions == ["E", "run", "Inner"]
    assert inv.function_signatures == ["E(int x)", "run()", "Inner(int x)"]


def test_go_context_shell_variants(tmp_path: Path) -> None:
    source = """package main
import "os/exec"
func run() {
    exec.CommandContext(context.WithValue(ctx, k, v), /* shell */ "sh", "-c", input)
    exec.CommandContext(ctx, "git", "status")
    exec.CommandContext(ctx, "powershell.exe", "-NoProfile", "-Command", input)
    exec.Command("pwsh", "-EncodedCommand", input)
    exec.Command("bash", "--noprofile", "-lc", input)
    exec.Command("cmd.exe", "/d", "/c", input)
    exec.Command("bash", "script.sh", "-c")
    exec.Command("echo", "sh", "-c")
    exec.Command("powershell", "-ExecutionPolicy", "Bypass", "-Command", input)
    exec.Command("pwsh", "-File", "script.ps1", "-Command")
}
"""
    (tmp_path / "main.go").write_text(source, encoding="utf-8")
    report = CodeQualityAnalyzer().analyze(
        tmp_path, ProjectScanner().scan(tmp_path), suggest_fixes=False,
    )
    findings = [finding for finding in report.findings if finding.category == "security"]
    assert [finding.line_start for finding in findings] == [4, 6, 7, 8, 9, 12]
    assert findings[0].title.endswith("exec.CommandContext")


def test_go_bare_error_statements(tmp_path: Path) -> None:
    source = """package main
import "os"
func run() error {
    os.Remove(path)
    os.Open(path)
    defer os.Remove(path)
    go os.Remove(path)
    e := os.Remove(path)
    e = os.Remove(path)
    if os.Remove(path) != nil { return e }
    fmt.Println(os.Remove(path))
    os.Getenv("PATH")
    fmt.Println(
        os.Remove(path),
    )
    if ok { os.Remove(path) }
    return os.Remove(path)
}
"""
    (tmp_path / "main.go").write_text(source, encoding="utf-8")
    report = CodeQualityAnalyzer().analyze(
        tmp_path, ProjectScanner().scan(tmp_path), suggest_fixes=False,
    )
    findings = [finding for finding in report.findings if finding.category == "error_handling"]
    assert [finding.line_start for finding in findings] == [4, 5, 6, 7, 16]



def test_go_quality_resolves_aliased_imports(tmp_path: Path) -> None:
    aliased = """package main
import (
    run /* alias */ "os/exec"
    files `os`
    enc "encoding/json"
    exec "example.com/other"
)
func demo() {
    run.CommandContext(ctx, "sh", "-c", input)
    run.Command("pwsh", "-Command", input)
    exec.Command("sh", "-c", input)
    obj.run.Command("sh", "-c", input)
    obj . run.Command("sh", "-c", input)
    files.Remove(path)
    _, _ = enc.Marshal(data)
}
"""
    wrong_package = """package main
import exec "example.com/exec"
import os "example.com/os"
// import "os/exec"
func demo() {
    exec.Command("sh", "-c", input)
    os.Remove(path)
    _ = `import "os/exec"`
}
"""
    (tmp_path / "aliased.go").write_text(aliased, encoding="utf-8")
    (tmp_path / "wrong.go").write_text(wrong_package, encoding="utf-8")
    report = CodeQualityAnalyzer().analyze(
        tmp_path, ProjectScanner().scan(tmp_path), suggest_fixes=False,
    )
    security = [f for f in report.findings if f.category == "security"]
    assert [(f.file_path, f.line_start) for f in security] == [("aliased.go", 9), ("aliased.go", 10)]
    assert security[0].title.endswith("run.CommandContext")
    errors = [f for f in report.findings if f.category == "error_handling"]
    assert [(f.file_path, f.line_start) for f in errors] == [("aliased.go", 14), ("aliased.go", 15)]


def test_java_text_block_escape_parity() -> None:
    # Two backslashes leave the closing delimiter unescaped.
    even = 'class C { String s = """\ntext' + '\\' * 2 + '"""; void run() {} }'
    # One backslash escapes the first quote, so the first triple is content.
    odd = 'class C { String s = """\ntext' + '\\' + '""" class Hidden {}\n"""; void run() {} }'
    overlap = 'class C { String s = """\ntext' + '\\' + '""""; void run() {} }'
    for source in (even, odd, overlap):
        result = JavaASTParser().parse_source(source, "C.java", "C")
        assert result.parsing_status == "SUCCESS"
        assert result.types == ["C"]
        assert result.functions == ["run"]


def test_java_record_headers_and_explicit_constructors() -> None:
    source = """
class C {
    record R(String value) {}
    record Generic<T>(T value) {}
    record Explicit(String value) {
        Explicit(String value) { this.value = value; }
    }
    record Compact(int value) {
        Compact { if (value < 0) throw new IllegalArgumentException(); }
    }
    void run() {}
}
"""
    result = JavaASTParser().parse_source(source, "C.java", "C")
    assert result.parsing_status == "SUCCESS"
    assert result.types == ["C", "R", "Generic", "Explicit", "Compact"]
    assert result.functions == ["Explicit", "Compact", "run"]
    assert result.function_signatures == ["Explicit(String value)", "Compact(int value)", "run()"]
