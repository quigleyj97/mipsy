# Thin wrappers around pipenv, FuseSoC and the OSS CAD Suite.
# The OSS CAD Suite bin/ directory (yosys, ghdl, nextpnr-ecp5, ecppack,
# openFPGALoader) must be on PATH.

PIPENV  ?= pipenv
FUSESOC := $(PIPENV) run fusesoc --cores-root .
BUILD   := build
BITFILE  = $(firstword $(wildcard $(BUILD)/mipsy_*/ulx3s/*.bit))

.PHONY: setup test stubs bitstream prog clean

setup:
	$(PIPENV) install

# Runs the cocotb testbenches; copra writes DUT stubs to tests/stubs/ as a side effect.
test:
	$(PIPENV) run pytest

stubs: test

# FuseSoC scans --cores-root recursively; FUSESOC_IGNORE keeps it out of the
# generated cores under build/.
bitstream:
	mkdir -p $(BUILD) && touch $(BUILD)/FUSESOC_IGNORE
	$(FUSESOC) run --target=ulx3s mipsy

prog:
	@test -n "$(BITFILE)" || { echo "No bitstream: run 'make bitstream' first"; exit 1; }
	openFPGALoader --board ulx3s $(BITFILE)

clean:
	rm -rf $(BUILD) tests/stubs/*.pyi
