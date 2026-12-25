# mipsy

[![Tests](https://github.com/quigleyj97/mipsy/actions/workflows/tests.yml/badge.svg)](https://github.com/quigleyj97/mipsy/actions/workflows/tests.yml)
[![ULX3S synthesis](https://github.com/quigleyj97/mipsy/actions/workflows/ulx3s.yml/badge.svg)](https://github.com/quigleyj97/mipsy/actions/workflows/ulx3s.yml)

## Prerequisites

- [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) with its `bin/` on `PATH`
  (ghdl, yosys, nextpnr-ecp5, ecppack, openFPGALoader)
- (optional) A valid AMD Vivado install. The Makefile assumes the install is at
  `$HOME/AMD/2026.2/Vivado`, set `VIVADO_ROOT` to select a different install
  directory
- [mise](https://mise.jdx.dev/) (or any Python 3.12 with pipenv)

[mise.toml](mise.toml) pins Python 3.12 and sets `PIPENV_VENV_IN_PROJECT`, so the
virtualenv lands in `.venv/` where editors find it.

```sh
mise trust && mise install   # Python 3.12
pip install pipenv           # if mise's Python 3.12 doesn't have it yet
make setup                   # pipenv install: fusesoc, cocotb, copra, pytest, pyyaml
```

## Testing

Run `make test` for the GHDL and cocotb suite. To run just the core in both
byte orders and the standalone COP0 and TLB tests, use
`pipenv run pytest tests/test_core.py tests/test_cop0.py tests/test_tlb.py`.

Run `make mutate` to check that selected tests catch deliberate RTL faults.
It verifies the unmodified design first, then builds each change in a fresh
temporary directory. Core mutations use big-endian mode. A surviving fault,
a missing source match, or a simulation error fails the command. The fault
list and the test expected to detect each one are in
[`scripts/mutation_test.py`](scripts/mutation_test.py).

## Building bitstreams

This project supports 2 targets:

- ULX3S (yosys)
- Alinx AX7203 (Vivado)

The ULX3S bitstream has been tested on real hardware and is known to work. The
Alinx bitstream, on the other hand, is mostly theoretical and has not been
tested on real hardware (although it does build without issue in Vivado 2026.2).

`make bitstream` builds both, but expects the OSS toolchain to be on the $PATH
and Vivado available on-host. `make bitstream-ulx3s` targets just the ULX3S and
works with a FOSS build chain.
