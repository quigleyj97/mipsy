"""Run selected cocotb tests against one deliberate RTL fault at a time."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]


class Mutation(NamedTuple):
    name: str
    bench: str
    test: str
    unit: str
    original: str
    replacement: str


MUTATIONS = (
    Mutation("link PC+4", "core", "forwarding_priority", "core",
             "unsigned(ex.pc) + 8", "unsigned(ex.pc) + 4"),
    Mutation("unsigned SLTIU immediate", "core", "arithmetic_boundaries", "decoder",
             "ALU_SLTU, sign_extended_immediate", "ALU_SLTU, zero_extended_immediate"),
    Mutation("stale forwarding", "core", "forwarding_priority", "core",
             "when ex.rs_from_memory = '1' else", "when ex.rs_from_memory = '1' and ex.rs_from_writeback = '0' else"),
    Mutation("missing load interlock", "core", "load_use_and_branch_on_load", "core",
             "id_needs_operands_now or is_load(ex.memory_operation)", "id_needs_operands_now"),
    Mutation("ignored global bit", "tlb", "process_and_global_matches", "tlb",
             "frames_and_flags(position)(GLOBAL_FLAG) = '1'", "false"),
    Mutation("early Random wrap", "cop0", "tlb_operations", "cop0",
             "to_unsigned(8, 6)", "to_unsigned(9, 6)"),
    Mutation("delay slot EPC", "core", "precise_exceptions", "core",
             "unsigned(ex_exception_instruction_address) - 4", "unsigned(ex_exception_instruction_address) - 0"),
    Mutation("faulting store commits", "core", "precise_exceptions", "core",
             "ex_byte_enable when ex_commits", "ex_byte_enable when ex_early_commits"),
    Mutation("instruction translation survives TLB write", "core", "remembered_instruction_translations_are_replaced",
             "core", "reset or tlb_write_enable or process_id_write_enable", "reset or process_id_write_enable"),
    Mutation("instruction translation survives EntryHi write", "core", "remembered_instruction_translations_are_replaced",
             "core", "reset or tlb_write_enable or process_id_write_enable", "reset or tlb_write_enable"),
    Mutation("instruction translation survives TLBR", "core", "remembered_instruction_translations_are_replaced",
             "cop0", "and (cop0_operation = COP0_TLBR", "and (false"),
    Mutation("instruction translation survives TLB shutdown", "core",
             "tlb_shutdown_discards_remembered_instruction_translation",
             "micro_tlb", "(entry_matches(0) or entry_matches(1)) and not tlb_shutdown", "entry_matches(0) or entry_matches(1)"),
)


def run(bench: str, tests: set[str], mutation: Mutation | None = None) -> set[str]:
    with tempfile.TemporaryDirectory(prefix="mipsy-mutation-") as directory:
        work = Path(directory)
        for core_file in ROOT.glob("*.core"):
            shutil.copy(core_file, work)
        shutil.copytree(ROOT / "rtl", work / "rtl")
        (work / "tests" / "stubs").mkdir(parents=True)
        for source in (ROOT / "tests").glob("*.py"):
            shutil.copy(source, work / "tests")
        if mutation:
            target = work / "rtl" / f"{mutation.unit}.vhdl"
            source = target.read_text()
            if source.count(mutation.original) != 1:
                raise RuntimeError(f"{mutation.name} needs a unique match in {target.name}")
            target.write_text(source.replace(mutation.original, mutation.replacement))

        # Run the identical subset before and after mutation. One endian mode
        # suffices for these faults and keeps this optional target quick.
        node = f"tests/test_{bench}.py::test_{bench}"
        if bench == "core":
            node += "[big_endian]"
        env = os.environ.copy()
        env["COCOTB_TEST_FILTER"] = rf"^{bench}_tb\.({'|'.join(sorted(tests))})$"
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", node], cwd=work, env=env, check=False,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120,
        )
        # Compilation errors, skipped tests and simulator crashes are not detections.
        ran, failed = set(), set()
        for xml in (work / "build").rglob("*.result.xml"):
            for case in ET.parse(xml).iter("testcase"):
                if case.get("classname") != f"{bench}_tb" or case.find("skipped") is not None:
                    continue
                name = case.attrib["name"]
                ran.add(name)
                failure = case.find("failure")
                if case.find("error") is not None or (failure is not None and failure.get("type") != "AssertionError"):
                    raise RuntimeError(result.stdout)
                if failure is not None:
                    failed.add(name)
        if ran != tests or result.returncode != int(bool(failed)):
            raise RuntimeError(f"Expected {tests}, ran {ran}, pytest exited {result.returncode}\n{result.stdout}")
        return failed


def main() -> None:
    for bench in sorted({item.bench for item in MUTATIONS}):
        tests = {item.test for item in MUTATIONS if item.bench == bench}
        failed = run(bench, tests)
        if failed:
            raise SystemExit(f"Unmodified {bench} failed {failed}")
        print(f"Baseline passed for {bench}", flush=True)

    survivors = []
    for mutation in MUTATIONS:
        detected = run(mutation.bench, {mutation.test}, mutation)
        if not detected:
            survivors.append(mutation.name)
        print(f"{'Detected' if detected else 'SURVIVED'}  {mutation.name}  ({mutation.test})", flush=True)
    if survivors:
        raise SystemExit(f"Undetected mutations: {', '.join(survivors)}")


if __name__ == "__main__":
    main()
