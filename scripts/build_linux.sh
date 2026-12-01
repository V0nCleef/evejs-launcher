#!/usr/bin/env bash
# Build/package with owned scratch and current + one archive rollback.
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."
BUILD_PYTHON="${EVEJS_BUILD_PYTHON:-python3}"
exec "$BUILD_PYTHON" tools/build_managed.py --platform linux "$@"
