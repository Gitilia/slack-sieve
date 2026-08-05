#!/usr/bin/env bash
# Local / Gitea python-ci lane (ruff + pytest hard gates).
set -euo pipefail

export PYTHONPATH=.

python3 -m ruff check . --isolated
python3 -m pytest -q
