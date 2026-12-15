#!/usr/bin/env python3
"""FuseSoC generator: synthesize VHDL into a yosys JSON netlist.

The `ulx3s` target uses edalize's generic flow (nextpnr -> ecppack) and takes
its netlist from this generator rather than from edalize's yosys step, because:

- edalize's yosys step only reads Verilog, and runs its script through yosys'
  ``tcl`` command. OSS CAD Suite yosys is built without Tcl.
- The yosys GHDL plugin (``yosys -m ghdl``) in current OSS CAD Suite builds
  aborts on any design with a flip-flop (netlists.adb assertion).

So this runs ``ghdl --synth --out=verilog`` on the named filesets of the calling
core, then ``yosys synth_<arch>`` on the result, and writes a core that holds
the JSON netlist.

Generator parameters:
    core:     core file, relative to the calling core's root (e.g. mipsy.core)
    filesets: filesets to synthesize, in dependency order
    top:      top-level entity
    arch:     yosys synth_<arch> target (default "ecp5")
    std:      VHDL standard passed to GHDL (default "08")
    generics: optional mapping of top-level generic -> value
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml


def fileset_files(
    core_file: Path, filesets: list[str], included: set[str] | None = None
) -> list[tuple[str, Path]]:
    included = set() if included is None else included
    core = yaml.safe_load(core_file.read_text())
    files: list[tuple[str, Path]] = []
    for name in filesets:
        fileset = core["filesets"][name]
        for dependency in fileset.get("depend", []):
            if dependency in included:
                continue
            included.add(dependency)
            dependency_file = next(
                path for path in core_file.parent.glob("*.core")
                if yaml.safe_load(path.read_text())["name"] == dependency
            )
            dependency_filesets = yaml.safe_load(dependency_file.read_text())["targets"]["default"]["filesets"]
            files.extend(fileset_files(dependency_file, dependency_filesets, included))
        library = fileset.get("logical_name", "work")
        for entry in fileset["files"]:
            # Entries are either "path" or {"path": {per-file options}}.
            path = entry if isinstance(entry, str) else next(iter(entry))
            files.append((library, core_file.parent / path))
    return files


def main() -> None:
    config = yaml.safe_load(Path(sys.argv[1]).read_text())
    files_root = Path(config["files_root"])
    params = config["parameters"]

    top: str = params["top"]
    arch: str = params.get("arch", "ecp5")
    std = str(params.get("std", "08"))
    generics = [f"-g{k}={v}" for k, v in params.get("generics", {}).items()]
    sources = fileset_files(files_root / params["core"], params["filesets"])

    verilog = Path(f"{top}.v")
    netlist = Path(f"{top}.json")
    for library, path in sources:
        subprocess.run(["ghdl", "-a", f"--std={std}", f"--work={library}", str(path)], check=True)
    with verilog.open("w") as out:
        subprocess.run(
            ["ghdl", "--synth", f"--std={std}", "--out=verilog", *generics, top],
            stdout=out,
            check=True,
        )
    subprocess.run(
        [
            "yosys", "-q", "-l", "yosys.log", "-p",
            f"read_verilog {verilog}; synth_{arch} -top {top} -json {netlist}",
        ],
        check=True,
    )

    generated = {
        "name": config["vlnv"],
        "filesets": {"netlist": {"files": [str(netlist)], "file_type": "jsonNetlist"}},
        "targets": {"default": {"filesets": ["netlist"]}},
    }
    core_name = config["vlnv"].split(":")[2] or top
    Path(f"{core_name}.core").write_text("CAPI=2:\n" + yaml.safe_dump(generated, sort_keys=False))


if __name__ == "__main__":
    main()
