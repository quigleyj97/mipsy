from __future__ import annotations

import re
from pathlib import Path

PKG_FILE = Path(__file__).resolve().parents[1] / "rtl" / "mipsy_pkg.vhd"


def read_constants(prefix: str, subtype: str) -> dict[str, int]:
    pattern = re.compile(
        rf'^\s*constant\s+{prefix}_(\w+)\s*:\s*{subtype}\s*:=\s*"([01]+)"\s*;', re.MULTILINE
    )
    consts = {name: int(bits, 2) for name, bits in pattern.findall(PKG_FILE.read_text())}
    if not consts:
        raise ValueError(f"{PKG_FILE.name}: no {prefix}_* constants of type {subtype}")
    if len(set(consts.values())) != len(consts):
        raise ValueError(f"{PKG_FILE.name}: two {prefix}_* constants share an encoding")
    return consts
