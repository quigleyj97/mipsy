# Thin wrappers around pipenv, FuseSoC, the OSS CAD Suite and Vivado.
# The OSS CAD Suite bin/ directory (yosys, ghdl, nextpnr-ecp5, ecppack,
# openFPGALoader) must be on PATH. Vivado is found through VIVADO_ROOT and is
# only put on PATH for the AX7203 rules.

PIPENV      ?= pipenv
VIVADO_ROOT ?= $(HOME)/AMD/2026.2/Vivado
FUSESOC     := $(PIPENV) run fusesoc --cores-root .
VIVADO_PATH := PATH="$(VIVADO_ROOT)/bin:$$PATH"
BUILD       := build
ULX3S_BIT    = $(firstword $(wildcard $(BUILD)/mipsy_*/ulx3s/*.bit))
AX7203_BIT   = $(firstword $(wildcard $(BUILD)/mipsy_*/ax7203/*.bit))

.PHONY: setup test stepbystep mutate stubs firmware build-dir bitstream \
        bitstream-ulx3s bitstream-ax7203 prog-ulx3s prog-ax7203 clean

setup:
	$(PIPENV) install

# Runs the cocotb testbenches; copra writes DUT stubs to tests/stubs/ as a side effect.
test:
	$(PIPENV) run pytest

stepbystep:
	$(PIPENV) run pytest -q -s --tb=short tests/stepbystep_suite.py

mutate:
	$(PIPENV) run python scripts/mutation_test.py

stubs: test

firmware:
	$(PIPENV) run python scripts/build_firmware.py firmware/blink.s firmware/mipsy_firmware_pkg.vhd

# FuseSoC scans --cores-root recursively; FUSESOC_IGNORE keeps it out of the
# generated cores under build/.
build-dir:
	mkdir -p $(BUILD) && touch $(BUILD)/FUSESOC_IGNORE

bitstream: bitstream-ulx3s bitstream-ax7203

bitstream-ulx3s: firmware build-dir
	$(FUSESOC) run --target=ulx3s mipsy

bitstream-ax7203: firmware build-dir
	$(VIVADO_PATH) $(FUSESOC) run --target=ax7203 mipsy

prog-ulx3s:
	@test -n "$(ULX3S_BIT)" || { echo "No bitstream: run 'make bitstream-ulx3s' first"; exit 1; }
	openFPGALoader --board ulx3s $(ULX3S_BIT)

# Loads the bitstream into the FPGA over JTAG through Vivado's hardware server
# (volatile: the board reverts to its flash image on power cycle).
prog-ax7203:
	@test -n "$(AX7203_BIT)" || { echo "No bitstream: run 'make bitstream-ax7203' first"; exit 1; }
	$(VIVADO_PATH) vivado -mode batch -nojournal -nolog \
		-source scripts/vivado_program.tcl -tclargs $(AX7203_BIT)

clean:
	rm -rf $(BUILD) tests/stubs/*.pyi firmware/mipsy_firmware_pkg.vhd
