"""Build and run cocotb testbenches against filesets declared in mipsy.core."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

import yaml
from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parents[1]
CORE_FILE = ROOT / "mipsy.core"
STUB_DIR = ROOT / "tests" / "stubs"
VHDL_STD = "08"


def fileset_sources(*filesets: str | Path) -> list[Path]:
    """Return the files of the named filesets, so the core stays the only source list."""
    core = yaml.safe_load(CORE_FILE.read_text())
    files: list[Path] = []
    for name in filesets:
        if isinstance(name, Path):
            files.append(name)
            continue
        for entry in core["filesets"][name]["files"]:
            path = entry if isinstance(entry, str) else next(iter(entry))
            files.append(ROOT / path)
    return files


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

    runner = get_runner(sim)
    runner.build(
        sources=fileset_sources(*filesets),
        hdl_toplevel=toplevel,
        build_dir=build_dir,
        build_args=std_args,
        parameters=params,
        always=True,
    )
    runner.test(
        hdl_toplevel=toplevel,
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
