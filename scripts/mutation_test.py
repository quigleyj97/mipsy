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
             "id_pc_plus_4 when RESULT_LINK", "id_pc when RESULT_LINK"),
    Mutation("link follows branch address", "core", "control_transfer_in_taken_delay_slot", "core",
             "id_pc_plus_4 when RESULT_LINK", "std_ulogic_vector(unsigned(ex.pc) + 8) when RESULT_LINK"),
    Mutation("branch target follows branch address", "core", "control_transfer_in_taken_delay_slot", "core",
             "unsigned(pc) + unsigned(id_immediate", "unsigned(id_pc_plus_4) + unsigned(id_immediate"),
    Mutation("jump region follows branch address", "core", "control_transfer_in_taken_delay_slot", "core",
             "pc(31 downto 28) & id_instruction", "id_pc_plus_4(31 downto 28) & id_instruction"),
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
    Mutation("held load data dropped", "core_with_wait_states", "pipeline_dependencies", "core",
             "response_read_data <= held_read_data when data_response_held = '1' else data_read_data;",
             "response_read_data <= data_read_data;"),
    Mutation("held bus error dropped", "core_with_wait_states", "data_bus_errors", "core",
             "response_bus_error <= held_data_bus_error when data_response_held = '1' else data_bus_error;",
             "response_bus_error <= data_bus_error;"),
    Mutation("held instruction dropped", "core_with_wait_states", "pipeline_dependencies", "core",
             "fetched_instruction <= held_instruction when instruction_response_held = '1' else instruction_data;",
             "fetched_instruction <= instruction_data;"),
    Mutation("fetch requested during hold", "core_with_wait_states", "pipeline_dependencies", "core",
             "instruction_request <= '0' when pipeline_hold or fetch_translation_missing else '1';",
             "instruction_request <= '0' when fetch_translation_missing else '1';"),
    Mutation("commit during hold", "core_with_wait_states", "pipeline_dependencies", "core",
             "ex_commits <= '1' when ex.valid = '1' and not ex_exception and not pipeline_hold else '0';",
             "ex_commits <= '1' when ex.valid = '1' and not ex_exception else '0';"),
    Mutation("decode without instruction", "core_with_wait_states", "pipeline_dependencies", "core",
             " or instruction_available = '0' or ", " or "),
    Mutation("KSEG1 cached", "core", "cacheable_requests", "core",
             "address(30) = '1' or address(29) = '1'", "address(30) = '1'"),
    Mutation("micro-TLB N bit ignored", "core", "cacheable_requests", "core",
             "micro_tlb_noncacheable;", "'0';"),
    Mutation("stale micro-TLB frame fetched", "core", "cacheable_requests", "core",
             "instruction_request <= '0' when pipeline_hold or fetch_translation_missing else '1';",
             "instruction_request <= '0' when pipeline_hold else '1';"),
    Mutation("PlayStation KSEG2 stripped", "core_playstation", "playstation_address_map", "core",
             "if HAS_TLB or address(31 downto 30) = \"10\" then", "if HAS_TLB or address(31) = '1' then"),
    Mutation("PlayStation KUSEG uncached above 512 MB", "core_playstation", "playstation_address_map", "core",
             "elsif address(31) = '0' then", "elsif false then"),
    Mutation("PlayStation garbage registers need COP0", "core_playstation", "playstation_cop0", "decoder",
             "elsif PROFILE = PROFILE_PLAYSTATION and unsigned(rd) >= 16 then", "elsif false then"),
    Mutation("PlayStation LWC0 reserved", "core_playstation", "playstation_cop0", "decoder",
             'when "110000" | "111000" =>\n                if PROFILE = PROFILE_PLAYSTATION then',
             'when "110000" | "111000" =>\n                if false then'),
    Mutation("PlayStation TLB registers readable", "decoder_playstation", "directed_examples", "decoder",
             "if not HAS_TLB and (rd = COP0_REGISTER_INDEX", "if false and (rd = COP0_REGISTER_INDEX"),
    Mutation("PlayStation TLB operations decoded", "decoder_playstation", "directed_examples", "decoder",
             "if HAS_TLB then", "if true then"),
    Mutation("PlayStation R2000 processor ID", "cop0_playstation", "reset_and_write_masks", "cop0",
             "return PLAYSTATION_PROCESSOR_ID;", "return PROCESSOR_ID;"),
    Mutation("COP2 read not held while busy", "core_playstation", "coprocessor2_transfers_and_commands", "core",
             "cop2_busy = '1' or ex.cop2_operation = COP2_ISSUE_COMMAND", "ex.cop2_operation = COP2_ISSUE_COMMAND"),
    Mutation("COP2 read right after command", "core_playstation", "coprocessor2_transfers_and_commands", "core",
             "(cop2_busy = '1' or ex.cop2_operation = COP2_ISSUE_COMMAND)", "cop2_busy = '1'"),
    Mutation("COP2 access right after LWC2", "core_playstation", "coprocessor2_transfers_and_commands", "core",
             "id_accesses_cop2 and ex.cop2_operation = COP2_LOAD", "false"),
    Mutation("interrupted COP2 command dropped", "core_playstation", "interrupted_coprocessor2_command", "core",
             "(ex_commits = '1' or ex_interrupted_command)", "ex_commits = '1'"),
    Mutation("COP2 usable without CU2", "core_playstation", "coprocessor2_unusable", "core",
             "elsif ex.cop2_operation /= COP2_NONE and cop2_usable = '0' then", "elsif false then"),
    Mutation("BC2T taken", "core_playstation", "coprocessor2_transfers_and_commands", "core",
             "id_branch_taken <= id_instruction(16) = '0';", "id_branch_taken <= true;"),
    Mutation("SWC2 stores a GPR", "core_playstation", "coprocessor2_transfers_and_commands", "core",
             "ex_store_value <= cop2_read_data when ex.cop2_operation = COP2_STORE else ex_rt_value;",
             "ex_store_value <= ex_rt_value;"),
    Mutation("LWC2 writes after bus error", "core_playstation", "random_coprocessor2_programs", "core",
             "mem.cop2_operation = COP2_LOAD and not mem_bus_error", "mem.cop2_operation = COP2_LOAD"),
    Mutation("no load delay", "core_playstation", "load_delay_slots", "core",
             "ex_result_delayed <= PROFILE = PROFILE_PLAYSTATION", "ex_result_delayed <= false and PROFILE = PROFILE_PLAYSTATION"),
    Mutation("load result forwarded to delay slot", "core_playstation", "load_delay_slots", "core",
             "rs_from_load_delay => matches(id_rs, id_load_delay_register),", "rs_from_load_delay => '0',"),
    Mutation("LWL merges old value", "core_playstation", "load_delay_slots", "core",
             "matches(id_rt, id_load_delay_register) and not id_is_unaligned_load",
             "matches(id_rt, id_load_delay_register)"),
    Mutation("LWL merge not held", "core_playstation", "load_delay_slots", "core",
             "(id_reads_register_written_by_execute and ex_result_delayed and id_merges_pending_load)", "false"),
    Mutation("held branch sees new value", "core_playstation", "load_delay_slots", "core",
             "id_rs_operand <= load_delay_value when ex.valid = '0'", "id_rs_operand <= load_delay_value when false"),
    Mutation("first of two loads visible", "core_playstation", "consecutive_loads", "core",
             "if load_delay_valid = '0' or load_delay_register /= ex.write_register then", "if true then"),
    Mutation("second load keeps unrelated old value", "core_playstation", "consecutive_loads", "core",
             "if load_delay_valid = '0' or load_delay_register /= ex.write_register then",
             "if load_delay_valid = '0' then"),
    Mutation("address error coprocessor missing", "core", "synchronous_exceptions", "core",
             "ex_exception_coprocessor <= ex.coprocessor_number;\n            if is_load",
             "ex_exception_coprocessor <= \"00\";\n            if is_load"),
    Mutation("REGIMM condition ignores bit 16", "core", "every_regimm_encoding", "decoder",
             "if rt(16) = '1' then", "if false then"),
    Mutation("REGIMM encodings link", "core", "every_regimm_encoding", "decoder",
             "                            branch(BRANCH_LTZ);", "                            branch(BRANCH_LTZ, true);"),
    Mutation("PlayStation isolated access blocked", "core_playstation", "isolated_accesses_reach_bus", "core",
             "isolation_blocks_data_bus <= '0' when FORWARDS_ISOLATED_ACCESSES else cache_isolated;",
             "isolation_blocks_data_bus <= cache_isolated;"),
    Mutation("PlayStation isolated flag missing", "core_playstation", "isolated_accesses_reach_bus", "core",
             "data_isolated <= '1' when FORWARDS_ISOLATED_ACCESSES and cache_isolated = '1'",
             "data_isolated <= '1' when false"),
    Mutation("R2000 isolated access forwarded", "core", "isolated_cache", "core",
             "isolation_blocks_data_bus <= '0' when FORWARDS_ISOLATED_ACCESSES else cache_isolated;",
             "isolation_blocks_data_bus <= '0';"),
    Mutation("BT set outside delay slot", "cop0_playstation", "branch_taken_and_target", "cop0",
             "cause_branch_taken <= exception_in_delay_slot and exception_branch_taken;",
             "cause_branch_taken <= exception_branch_taken;"),
    Mutation("TAR written for untaken branch", "cop0_playstation", "branch_taken_and_target", "cop0",
             "if exception_in_delay_slot = '1' and exception_branch_taken = '1' then",
             "if exception_in_delay_slot = '1' then"),
    Mutation("untaken branch recorded as taken", "core_playstation", "delay_slot_exceptions_record_branch", "core",
             "id_delay_slot_branch_taken <= '1' when id_redirect else '0';",
             "id_delay_slot_branch_taken <= id_valid and id_is_control_transfer;"),
    Mutation("TAR holds delay slot address", "core_playstation", "delay_slot_exceptions_record_branch", "core",
             "id_delay_slot_branch_target <= id_target;", "id_delay_slot_branch_target <= pc;"),
    Mutation("bus error branch taken from execute", "core_playstation", "delay_slot_exceptions_record_branch", "core",
             "ex_exception_branch_taken <= mem.delay_slot_branch_taken;",
             "ex_exception_branch_taken <= ex.delay_slot_branch_taken;"),
    Mutation("breakpoints ignore kernel enable", "cop0_playstation", "breakpoints", "cop0",
             "status_register(1) = '0' and debug_control_register(DEBUG_KERNEL_ENABLE) = '1'",
             "status_register(1) = '0'"),
    Mutation("program counter mask ignored", "cop0_playstation", "breakpoints", "cop0",
             "and breakpoint_program_counter_mask_register) = x\"00000000\"", "and x\"FFFFFFFF\") = x\"00000000\""),
    Mutation("data address mask ignored", "cop0_playstation", "breakpoints", "cop0",
             "and breakpoint_data_address_mask_register) = x\"00000000\"", "and x\"FFFFFFFF\") = x\"00000000\""),
    Mutation("read breakpoint matches writes", "cop0_playstation", "breakpoints", "cop0",
             "when data_address_matches and breakpoint_data_read = '1'", "when data_address_matches"),
    Mutation("breakpoint traps without TR", "cop0_playstation", "breakpoints", "cop0",
             "instruction_breakpoint_trap <= instruction_breakpoint_match and debug_control_register(DEBUG_TRAP_ENABLE);",
             "instruction_breakpoint_trap <= instruction_breakpoint_match;"),
    Mutation("data bits recorded under PC trap", "cop0_playstation", "breakpoints", "cop0",
             "if data_read_breakpoint_match = '1' and instruction_breakpoint_trap = '0' then",
             "if data_read_breakpoint_match = '1' then"),
    Mutation("DCIC write mask ignored", "cop0_playstation", "reset_and_write_masks", "cop0",
             "next_debug_control := write_data and DEBUG_CONTROL_WRITABLE_BITS;", "next_debug_control := write_data;"),
    Mutation("PC breakpoint never traps", "core_playstation", "debug_breakpoints", "core",
             "elsif instruction_breakpoint_trap = '1' then", "elsif false then"),
    Mutation("data breakpoint never traps", "core_playstation", "debug_breakpoints", "core",
             "elsif data_breakpoint_trap = '1' then", "elsif false then"),
    Mutation("debug vector ignores BEV", "core_playstation", "debug_breakpoints", "core",
             "BOOT_DEBUG_EXCEPTION_VECTOR when", "DEBUG_EXCEPTION_VECTOR when"),
    Mutation("debug break uses general vector", "core_playstation", "debug_breakpoints", "core",
             "DEBUG_EXCEPTION_VECTOR when ex_exception_debug_vector else",
             "GENERAL_EXCEPTION_VECTOR when ex_exception_debug_vector else"),
    Mutation("trapped breakpoint not recorded", "core_playstation", "debug_breakpoints", "core",
             "breakpoint_record <= '1' when ex_commits = '1' or (ex_exception_taken = '1' and ex_exception_debug_vector) else '0';",
             "breakpoint_record <= ex_commits;"),
    Mutation("store breakpoint never matches", "core_playstation", "debug_breakpoints", "core",
             "breakpoint_data_write <= '1' when ex.valid = '1' and ex_is_store else '0';", "breakpoint_data_write <= '0';"),
)

TESTBENCHES = {
    "core": ("tests/test_core.py::test_core[big_endian]", "core_tb"),
    "core_with_wait_states": ("tests/test_core.py::test_core_with_wait_states[big_endian]", "core_tb"),
    "core_playstation": ("tests/test_core.py::test_core_playstation[no_wait_states]", "core_tb"),
    "decoder_playstation": ("tests/test_decoder.py::test_decoder_playstation", "decoder_tb"),
    "cop0_playstation": ("tests/test_cop0.py::test_cop0_playstation", "cop0_tb"),
}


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
        node, testbench = TESTBENCHES.get(bench, (f"tests/test_{bench}.py::test_{bench}", f"{bench}_tb"))
        env = os.environ.copy()
        env["COCOTB_TEST_FILTER"] = rf"^{testbench}\.({'|'.join(sorted(tests))})$"
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", node], cwd=work, env=env, check=False,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=120,
        )
        # Compilation errors, skipped tests and simulator crashes are not detections.
        ran, failed = set(), set()
        for xml in (work / "build").rglob("*.result.xml"):
            for case in ET.parse(xml).iter("testcase"):
                if case.get("classname") != testbench or case.find("skipped") is not None:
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
