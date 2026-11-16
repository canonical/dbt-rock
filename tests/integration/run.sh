#!/usr/bin/env bash
set -euo pipefail

rockcraft pack
rockcraft test "$@"
