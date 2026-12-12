#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

RESET_VECTOR = 0xBFC0_0000


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
    from mips_asm import assemble, firmware_package

    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("package", type=Path)
    arguments = parser.parse_args()
    words = assemble(arguments.source.read_text(), RESET_VECTOR)
    text = firmware_package(words)
    if not arguments.package.exists() or arguments.package.read_text() != text:
        arguments.package.write_text(text)


if __name__ == "__main__":
    main()
