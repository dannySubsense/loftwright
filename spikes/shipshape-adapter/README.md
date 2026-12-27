# Shipshape / Rhino geometry adapter spike

Local Phase 0 proof of concept. See [ADR-001](ADR-001-shipshape-geometry-adapter.md).

Run from this directory:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv-spike/bin/python -m pytest tests/test_adapter.py -q
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv-spike/bin/python -m batten_spike.demo
```

Regenerate the original fixtures:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv-spike/bin/python -m batten_spike.fixtures
```

Recreate the primary environment if needed:

```sh
uv venv --python 3.13 .venv-spike
uv pip install --python .venv-spike/bin/python -r requirements-lock.txt
```

`.venv-rhino8` contains rhino3dm 8.35.0 and is used only for the capability comparison:

```sh
.venv-spike/bin/python evidence/probe_capabilities.py
.venv-rhino8/bin/python evidence/probe_capabilities.py
```

The adapter targets rhino3dm 9.2.0. All geometry fixtures are original.
