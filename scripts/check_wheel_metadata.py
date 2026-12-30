"""Validate release wheel license metadata and notice contents before installation."""
from __future__ import annotations

import argparse
import tomllib
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
LICENSE_FILES = (
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "src/task_factory/model/artifacts/neural/LICENSE",
    "src/task_factory/model/artifacts/neural/NOTICE",
)


def require(condition: bool, description: str) -> None:
    if not condition:
        raise ValueError(description)


def check(wheel: Path) -> None:
    with ZipFile(wheel) as archive:
        names = archive.namelist()
        metadata_path = [name for name in names if name.endswith(".dist-info/METADATA")]
        require(len(metadata_path) == 1, "Expected exactly one wheel METADATA file")
        metadata = BytesParser().parsebytes(archive.read(metadata_path[0]))
        require(metadata["Name"] == "coding-task-factory", "Unexpected distribution name")
        expected_version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
        require(metadata["Version"] == expected_version, "Wheel version differs from source project metadata")
        require(wheel.name == f"coding_task_factory-{expected_version}-py3-none-any.whl", "Wheel filename differs from source version")

        require(metadata["License-Expression"] == "MIT AND Apache-2.0", "Missing SPDX license expression")
        require(metadata["License"] is None, "Found legacy license metadata")
        require(not any(c.startswith("License ::") for c in metadata.get_all("Classifier", [])),
                "Found deprecated license classifier")
        require(set(metadata.get_all("License-File", [])) == set(LICENSE_FILES),
                "Missing or unexpected license metadata files")
        prefix = metadata_path[0].rsplit("/", 1)[0] + "/licenses/"
        for file in LICENSE_FILES:
            require(archive.read(prefix + file) == (ROOT / file).read_bytes(),
                    f"Packaged notice differs from source: {file}")
        # The adapter and its original adjacent provenance files must still ship.
        adapter = "task_factory/model/artifacts/neural/"
        for file in ("LICENSE", "NOTICE", "adapter_model.safetensors"):
            require(adapter + file in names, f"Missing neural adapter file: {file}")
    print(f"Validated version, SPDX expression and {len(LICENSE_FILES)} license files in {wheel.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel_dir", type=Path)
    args = parser.parse_args()
    wheels = sorted(args.wheel_dir.glob("*.whl"))
    require(len(wheels) == 1, "Expected exactly one wheel in the release directory")
    check(wheels[0])


if __name__ == "__main__":
    main()
