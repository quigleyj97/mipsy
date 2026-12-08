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
