# Thin wrappers around pipenv, FuseSoC and the OSS CAD Suite.
# The OSS CAD Suite bin/ directory (yosys, ghdl, nextpnr-ecp5, ecppack,
# openFPGALoader) must be on PATH.

PIPENV  ?= pipenv
FUSESOC := $(PIPENV) run fusesoc --cores-root .
BUILD   := build
BITFILE  = $(firstword $(wildcard $(BUILD)/mipsy_*/ulx3s/*.bit))

.PHONY: setup test mutate stubs firmware bitstream prog clean

setup:
	$(PIPENV) install

# Runs the cocotb testbenches; copra writes DUT stubs to tests/stubs/ as a side effect.
test:
	$(PIPENV) run pytest

mutate:
	$(PIPENV) run python scripts/mutation_test.py

stubs: test

firmware:
	$(PIPENV) run python scripts/build_firmware.py firmware/blink.s firmware/mipsy_firmware_pkg.vhd

# FuseSoC scans --cores-root recursively; FUSESOC_IGNORE keeps it out of the
# generated cores under build/.
bitstream: firmware
	mkdir -p $(BUILD) && touch $(BUILD)/FUSESOC_IGNORE
	$(FUSESOC) run --target=ulx3s mipsy

prog:
	@test -n "$(BITFILE)" || { echo "No bitstream: run 'make bitstream' first"; exit 1; }
	openFPGALoader --board ulx3s $(BITFILE)

clean:
	rm -rf $(BUILD) tests/stubs/*.pyi firmware/mipsy_firmware_pkg.vhd
