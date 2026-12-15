"""Build and run cocotb testbenches against filesets declared in mipsy.core."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

import yaml
from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[1]
STUB_DIR = ROOT / "tests" / "stubs"
VHDL_STD = "08"
DEFAULT_LIBRARY = "top"


def core_filesets() -> dict[str, tuple[Path, dict]]:
    filesets: dict[str, tuple[Path, dict]] = {}
    for core_file in sorted(ROOT.glob("*.core")):
        for name, fileset in yaml.safe_load(core_file.read_text())["filesets"].items():
            if name in filesets:
                raise ValueError(f"fileset {name} is declared in {filesets[name][0].name} and {core_file.name}")
            filesets[name] = (core_file, fileset)
    return filesets


def fileset_libraries(*filesets: str | Path) -> list[tuple[str, list[Path]]]:
    """Return the files of the named filesets, so the core stays the only source list."""
    declared = core_filesets()
    libraries: list[tuple[str, list[Path]]] = []
    for name in filesets:
        if isinstance(name, Path):
            library, files = DEFAULT_LIBRARY, [name]
        else:
            core_file, fileset = declared[name]
            library = fileset.get("logical_name", DEFAULT_LIBRARY)
            files = [core_file.parent / (entry if isinstance(entry, str) else next(iter(entry))) for entry in fileset["files"]]
        if libraries and libraries[-1][0] == library:
            libraries[-1][1].extend(files)
        else:
            libraries.append((library, files))
    return libraries


def run_cocotb(
    *,
    toplevel: str,
    test_module: str,
    filesets: list[str | Path],
    parameters: Mapping[str, object] | None = None,
    extra_env: Mapping[str, str] | None = None,
) -> None:
    """Build `toplevel` from `filesets` and run the cocotb tests in `test_module`.

    copra's autostub module runs alongside the tests and writes typing stubs for
    the DUT to tests/stubs/<toplevel>.pyi.
    """
    sim = os.getenv("SIM", "ghdl")
    build_dir = ROOT / "build" / "sim" / toplevel
    params = dict(parameters or {})
    std_args = [f"--std={VHDL_STD}"]
    libraries = fileset_libraries(*filesets)
    toplevel_library = libraries[-1][0]

    runner = get_runner(sim)
    for position, (library, sources) in enumerate(libraries):
        runner.build(
            sources=sources,
            hdl_library=library,
            hdl_toplevel=toplevel if position == len(libraries) - 1 else None,
            build_dir=build_dir,
            build_args=std_args,
            parameters=params,
            always=True,
        )
    runner.test(
        hdl_toplevel=toplevel,
        hdl_toplevel_library=toplevel_library,
        hdl_toplevel_lang="vhdl",
        test_module=["copra.integration.autostub", test_module],
        # GHDL's LLVM/GCC backends leave the elaborated binary in build_dir and
        # `ghdl -r` runs from test_dir, so the two must match.
        test_dir=build_dir,
        build_dir=build_dir,
        test_args=std_args,
        parameters=params,
        extra_env={
            "COPRA_STUB_DIR": str(STUB_DIR),
            "COPRA_STUB_FILENAME": f"{toplevel}.pyi",
            **(extra_env or {}),
        },
    )
