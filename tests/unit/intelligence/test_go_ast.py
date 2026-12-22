from __future__ import annotations

from pathlib import Path

from task_factory.intelligence import ProjectScanner
from task_factory.intelligence.go_ast import GoASTParser


def test_go_ast_parser_and_scanner_integration(tmp_path: Path) -> None:
    (tmp_path / "go.mod").write_text("module example.com/worker\n\ngo 1.22\n", encoding="utf-8")
    (tmp_path / "main.go").write_text(
        'package main\n\n'
        'import (\n'
        '    "fmt"\n'
        '    "net/http"\n'
        ')\n\n'
        'type Server struct {\n'
        '    Port int\n'
        '}\n\n'
        'func (s *Server) Start() error {\n'
        '    fmt.Println(s.Port)\n'
        '    return nil\n'
        '}\n\n'
        'func main() {\n'
        '    _ = http.ErrServerClosed\n'
        '}\n',
        encoding="utf-8",
    )

    inv = GoASTParser().parse_file(tmp_path / "main.go", "main.go", "main")
    assert inv.parsing_status == "SUCCESS"
    assert inv.imports == ["fmt", "net/http"]
    assert inv.types == ["Server"]
    assert inv.functions == ["Server.Start", "main"]

    scan = ProjectScanner().scan(tmp_path)
    go_lang = next(lang for lang in scan.technologies.languages if lang.language == "Go")
    assert go_lang.ast_supported is True
    go_mod = next(m for m in scan.modules if m.language == "Go")
    assert "Server" in go_mod.classes
    assert "Server.Start" in go_mod.functions
