# mipsy

## Prerequisites

- [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build) with its `bin/` on `PATH`
  (ghdl, yosys, nextpnr-ecp5, ecppack, openFPGALoader)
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
