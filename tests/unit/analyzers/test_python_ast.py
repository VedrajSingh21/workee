"""
Unit tests for Python AST parsing and symbol extraction.
"""

from pathlib import Path

import pytest

from task_factory.analyzers.python_ast import PythonASTParser


@pytest.fixture
def parser():
    return PythonASTParser()


def test_function_and_class_extraction(tmp_path: Path, parser: PythonASTParser):
    """Verifies standard function and class extraction with methods and signatures."""
    code = '''
"""Module docstring."""

class Greeter:
    """Greeter class docstring."""
    greeting: str = "Hello"

    def __init__(self, name: str) -> None:
        self.name = name

    def greet(self) -> str:
        """Returns the greeting."""
        return f"{self.greeting}, {self.name}!"

def standalone_func(x: int, y: int = 10) -> int:
    """Adds x and y."""
    return x + y
'''
    f = tmp_path / "sample.py"
    f.write_text(code, encoding="utf-8")

    mod = parser.parse_file(f, "sample.py", "sample")

    assert mod.parsing_status == "SUCCESS"
    assert mod.file_path == "sample.py"
    assert mod.module_name == "sample"
    assert len(mod.classes) == 1
    assert len(mod.functions) == 1

    # Class verification
    cls_sym = mod.classes[0]
    assert cls_sym.name == "Greeter"
    assert cls_sym.qualified_name == "Greeter"
    assert cls_sym.docstring == "Greeter class docstring."
    assert "greeting" in cls_sym.class_variables
    assert len(cls_sym.methods) == 2

    init_method = cls_sym.methods[0]
    assert init_method.name == "__init__"
    assert init_method.qualified_name == "Greeter.__init__"
    assert init_method.kind == "METHOD"
    assert init_method.visibility == "PUBLIC"
    assert len(init_method.signature.parameters) == 2  # self, name
    assert init_method.signature.parameters[1].name == "name"
    assert init_method.signature.parameters[1].type_annotation == "str"

    greet_method = cls_sym.methods[1]
    assert greet_method.name == "greet"
    assert greet_method.qualified_name == "Greeter.greet"
    assert greet_method.docstring == "Returns the greeting."

    # Function verification
    fn_sym = mod.functions[0]
    assert fn_sym.name == "standalone_func"
    assert fn_sym.qualified_name == "standalone_func"
    assert fn_sym.kind == "FUNCTION"
    assert len(fn_sym.signature.parameters) == 2
    assert fn_sym.signature.parameters[0].name == "x"
    assert fn_sym.signature.parameters[0].has_default is False
    assert fn_sym.signature.parameters[1].name == "y"
    assert fn_sym.signature.parameters[1].has_default is True
    assert fn_sym.signature.parameters[1].default_repr == "10"


def test_all_parameter_categories(tmp_path: Path, parser: PythonASTParser):
    """Verifies extraction of positional-only, positional, vararg, kw-only, and var-kw."""
    code = '''
def complex_sig(pos_only, /, standard=1, *args, kw_only=True, **kwargs):
    pass
'''
    f = tmp_path / "params.py"
    f.write_text(code, encoding="utf-8")

    mod = parser.parse_file(f, "params.py", "params")
    assert len(mod.functions) == 1
    sig = mod.functions[0].signature

    assert len(sig.parameters) == 5

    # 1. Positional-only
    p0 = sig.parameters[0]
    assert p0.name == "pos_only"
    assert p0.kind == "POSITIONAL_ONLY"
    assert p0.has_default is False

    # 2. Positional or keyword
    p1 = sig.parameters[1]
    assert p1.name == "standard"
    assert p1.kind == "POSITIONAL_OR_KEYWORD"
    assert p1.has_default is True
    assert p1.default_repr == "1"

    # 3. Variadic positional (*args)
    p2 = sig.parameters[2]
    assert p2.name == "args"
    assert p2.kind == "VAR_POSITIONAL"

    # 4. Keyword-only
    p3 = sig.parameters[3]
    assert p3.name == "kw_only"
    assert p3.kind == "KEYWORD_ONLY"
    assert p3.has_default is True
    assert p3.default_repr == "True"

    # 5. Variadic keyword (**kwargs)
    p4 = sig.parameters[4]
    assert p4.name == "kwargs"
    assert p4.kind == "VAR_KEYWORD"


def test_decorators_and_inheritance(tmp_path: Path, parser: PythonASTParser):
    """Verifies decorator extraction and base class inheritance."""
    code = '''
@decorator_a
@decorator_b(option=True)
class Child(BaseA, module.BaseB):
    @classmethod
    def create(cls):
        pass

    @staticmethod
    def util():
        pass
'''
    f = tmp_path / "decorators.py"
    f.write_text(code, encoding="utf-8")

    mod = parser.parse_file(f, "decorators.py", "decorators")
    cls_sym = mod.classes[0]

    assert cls_sym.name == "Child"
    assert cls_sym.bases == ["BaseA", "module.BaseB"]
    assert "decorator_a" in cls_sym.decorators
    assert any("decorator_b" in d for d in cls_sym.decorators)

    methods = {m.name: m for m in cls_sym.methods}
    assert methods["create"].kind == "CLASS_METHOD"
    assert methods["util"].kind == "STATIC_METHOD"


def test_imports_extraction(tmp_path: Path, parser: PythonASTParser):
    """Verifies relative and absolute imports with aliases."""
    code = '''
import os
import sys as system
from pathlib import Path, PurePath as PPath
from .core import Option as Option, Command
from ..utils import echo
'''
    f = tmp_path / "imports.py"
    f.write_text(code, encoding="utf-8")

    mod = parser.parse_file(f, "imports.py", "imports")
    assert len(mod.imports) == 5

    imp_os = mod.imports[0]
    assert imp_os.module is None
    assert imp_os.names == ["os"]
    assert imp_os.is_relative is False

    imp_sys = mod.imports[1]
    assert imp_sys.alias_map == {"sys": "system"}

    imp_pathlib = mod.imports[2]
    assert imp_pathlib.module == "pathlib"
    assert imp_pathlib.alias_map == {"PurePath": "PPath"}

    imp_rel = mod.imports[3]
    assert imp_rel.module == "core"
    assert imp_rel.is_relative is True
    assert imp_rel.level == 1
    assert "Option" in imp_rel.names


def test_syntax_error_handled_gracefully(tmp_path: Path, parser: PythonASTParser):
    """Syntax errors do not crash the parser; status and error details are recorded."""
    code = '''
def broken_syntax(
    return "missing closing paren"
'''
    f = tmp_path / "broken.py"
    f.write_text(code, encoding="utf-8")

    mod = parser.parse_file(f, "broken.py", "broken")
    assert mod.parsing_status == "SYNTAX_ERROR"
    assert mod.syntax_error is not None
    assert "SyntaxError" in mod.syntax_error
    assert len(mod.classes) == 0
    assert len(mod.functions) == 0


def test_file_size_limit(tmp_path: Path):
    """Files exceeding size limit are skipped with clear status."""
    small_parser = PythonASTParser(max_file_size=50)
    code = "# Long file exceeding 50 bytes\n" * 5

    f = tmp_path / "large.py"
    f.write_text(code, encoding="utf-8")

    mod = small_parser.parse_file(f, "large.py", "large")
    assert mod.parsing_status == "SKIPPED"
    assert "exceeds limit" in str(mod.syntax_error)


def test_empty_file_handling(tmp_path: Path, parser: PythonASTParser):
    """Empty files parse cleanly with 0 symbols and SUCCESS status."""
    f = tmp_path / "empty.py"
    f.write_text("", encoding="utf-8")

    mod = parser.parse_file(f, "empty.py", "empty")
    assert mod.parsing_status == "SUCCESS"
    assert len(mod.classes) == 0
    assert len(mod.functions) == 0
    assert len(mod.imports) == 0


def test_visibility_classification_evidence(tmp_path: Path, parser: PythonASTParser):
    """Private vs public naming conventions are recorded with explicit evidence."""
    code = '''
def _internal_helper():
    pass

def public_action():
    pass

class _InternalClass:
    def __init__(self):
        pass

    def _private_method(self):
        pass
'''
    f = tmp_path / "vis.py"
    f.write_text(code, encoding="utf-8")

    mod = parser.parse_file(f, "vis.py", "vis")
    funcs = {fn.name: fn for fn in mod.functions}

    assert funcs["_internal_helper"].visibility == "INTERNAL"
    assert any("leading underscore" in ev for ev in funcs["_internal_helper"].visibility_evidence)

    assert funcs["public_action"].visibility == "PUBLIC"
    assert any("no leading underscore" in ev for ev in funcs["public_action"].visibility_evidence)

    cls_sym = mod.classes[0]
    assert cls_sym.visibility == "INTERNAL"
    methods = {m.name: m for m in cls_sym.methods}
    assert methods["_private_method"].visibility == "INTERNAL"
