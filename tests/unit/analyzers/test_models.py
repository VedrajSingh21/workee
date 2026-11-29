"""
Unit tests for analyzer data models.
"""

from task_factory.analyzers.models import (
    AnalysisResult,
    ClassSymbol,
    ExtensionPointInfo,
    FunctionSymbol,
    ImportInfo,
    ModuleInventory,
    ParameterInfo,
    RepositoryInventory,
    SignatureInfo,
    SourceLocation,
)


def test_models_to_dict_structure():
    """Verifies that all analyzer models serialize to dictionary cleanly and accurately."""
    loc = SourceLocation(
        file_path="src/click/core.py",
        lineno=100,
        end_lineno=110,
        col_offset=0,
        end_col_offset=20,
    )
    assert loc.to_dict() == {
        "file_path": "src/click/core.py",
        "lineno": 100,
        "end_lineno": 110,
        "col_offset": 0,
        "end_col_offset": 20,
    }

    param = ParameterInfo(
        name="mutually_exclusive",
        kind="KEYWORD_ONLY",
        has_default=True,
        default_repr="None",
        type_annotation="Sequence[str] | None",
    )
    sig = SignatureInfo(parameters=[param], return_annotation="None")
    sig_dict = sig.to_dict()
    assert len(sig_dict["parameters"]) == 1
    assert sig_dict["parameters"][0]["name"] == "mutually_exclusive"

    fn = FunctionSymbol(
        name="test_func",
        qualified_name="Option.test_func",
        module_path="src/click/core.py",
        kind="METHOD",
        visibility="PUBLIC",
        visibility_evidence=["Documented in API"],
        signature=sig,
        decorators=["classmethod"],
        docstring="Docstring",
        location=loc,
        parent_symbol="Option",
        is_async=False,
    )
    fn_dict = fn.to_dict()
    assert fn_dict["name"] == "test_func"
    assert fn_dict["parent_symbol"] == "Option"

    cls_sym = ClassSymbol(
        name="Option",
        qualified_name="click.Option",
        module_path="src/click/core.py",
        visibility="PUBLIC",
        visibility_evidence=["Re-exported in click/__init__.py"],
        bases=["Parameter"],
        decorators=[],
        docstring="Option class doc",
        location=loc,
        methods=[fn],
        class_variables=["param_type_name"],
    )
    cls_dict = cls_sym.to_dict()
    assert cls_dict["name"] == "Option"
    assert cls_dict["bases"] == ["Parameter"]
    assert len(cls_dict["methods"]) == 1

    imp = ImportInfo(
        module="core",
        names=["Option"],
        alias_map={"Option": "Opt"},
        is_relative=True,
        level=1,
    )
    assert imp.to_dict()["alias_map"] == {"Option": "Opt"}

    mod = ModuleInventory(
        file_path="src/click/core.py",
        module_name="click.core",
        imports=[imp],
        classes=[cls_sym],
        functions=[],
        parsing_status="SUCCESS",
        syntax_error=None,
        file_size_bytes=1024,
        line_count=50,
    )
    mod_dict = mod.to_dict()
    assert mod_dict["module_name"] == "click.core"

    ep = ExtensionPointInfo(
        name="click.Option.declaration",
        target_class_or_function="click.Option",
        category="OPTION_EXTENSION",
        classification="CONFIRMED_PUBLIC_API",
        description="Option declaration hook",
        declaration_location=loc,
        relevant_parameters_or_methods=["param_decls"],
        relevant_tests=["tests/test_options.py"],
    )
    ep_dict = ep.to_dict()
    assert ep_dict["classification"] == "CONFIRMED_PUBLIC_API"

    repo = RepositoryInventory(
        repository_id="click",
        canonical_repo_url="https://github.com/pallets/click.git",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        language="Python",
        python_version_support=">=3.7",
        source_directories=["src/click"],
        test_directories=["tests"],
        test_configuration={"framework": "pytest"},
    )
    assert repo.to_dict()["language"] == "Python"

    analysis = AnalysisResult(
        schema_version="1.0",
        analyzer_name="click_analyzer",
        analyzer_version="0.1.0",
        analysis_timestamp_utc="2026-11-28T22:00:00Z",
        repository=repo,
        modules=[mod],
        public_api_symbols=["click.Option"],
        extension_points=[ep],
        warnings=[],
        errors=[],
        summary={"total_modules": 1},
    )
    res_dict = analysis.to_dict()
    assert res_dict["schema_version"] == "1.0"
    assert res_dict["summary"]["total_modules"] == 1
