"""Explicit pytest entry point for make stepbystep, outside test_*.py discovery."""

from harness import ROOT, run_cocotb


def test_stepbystep() -> None:
    if not (ROOT / "tests/stepbystep/r3000/transcode_json.py").is_file():
        raise RuntimeError("Run git submodule update --init tests/stepbystep/r3000")
    run_cocotb(
        toplevel="mips_core",
        test_module="stepbystep.r3000_tb",
        filesets=["rtl"],
        parameters={"BIG_ENDIAN": False, "PROFILE": "PROFILE_PLAYSTATION"},
        extra_env={"PYTHONDONTWRITEBYTECODE": "1"},
    )
