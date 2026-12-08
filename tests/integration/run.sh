#!/usr/bin/env bash
set -euo pipefail

python3 -m unittest discover -s tests/integration -p 'test_*.py' -v
rockcraft pack
rockcraft test "$@"
