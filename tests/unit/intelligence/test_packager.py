from __future__ import annotations

import json
from pathlib import Path

from task_factory.cli import main
from task_factory.intelligence import TaskPackageBuilder


def test_task_package_builder_creates_complete_reproducible_package(tmp_path: Path) -> None:
    repo = tmp_path / "demo_repo"
    (repo / "src").mkdir(parents=True)
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "demo-repo"\nversion = "0.1.0"\n'
        'dependencies = ["requests>=2.31.0"]\n',
        encoding="utf-8",
    )
    (repo / "src" / "service.py").write_text(
        "def divide(a: int, b: int) -> float:\n"
        "    try:\n"
        "        return a / b\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "packages"
    builder = TaskPackageBuilder()
    result = builder.build(str(repo), output_dir=out_dir)

    pkg = Path(result.package_dir)
    assert pkg.exists()
    assert (pkg / "instruction.md").is_file()
    assert (pkg / "task.toml").is_file()
    assert (pkg / "solution" / "solve.sh").is_file()
    assert (pkg / "environment" / "requirements.txt").is_file()
    assert (pkg / "environment" / "Dockerfile").is_file()
    assert (pkg / "provenance.json").is_file()
    assert list((pkg / "tests").glob("test_*.py"))

    prov = json.loads((pkg / "provenance.json").read_text(encoding="utf-8"))
    assert prov["task_id"] == result.task_id
    assert "requests>=2.31.0" in (pkg / "environment" / "requirements.txt").read_text(encoding="utf-8")
    # Ensure scanned repo was not modified
    assert not (repo / "workee_packages").exists()


def test_cli_package_json_output(tmp_path: Path, capsys) -> None:
    repo = tmp_path / "empty_or_min"
    repo.mkdir()
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")

    out_dir = tmp_path / "out_pkgs"
    rc = main(["package", str(repo), "--output-dir", str(out_dir), "--json"])
    captured = capsys.readouterr()

    assert rc == 0
    payload = json.loads(captured.out)
    assert Path(payload["package_dir"]).exists()
    assert (Path(payload["package_dir"]) / "instruction.md").is_file()
    assert (Path(payload["package_dir"]) / "task.toml").is_file()
