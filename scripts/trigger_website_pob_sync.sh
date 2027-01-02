#!/usr/bin/env bash
# Compatibility entry point. The Azure website's existing release lane owns
# rebuilds. This command checks the receipt; it never dispatches a release.
set -euo pipefail
cd "$(dirname "$0")/.."
exec bash scripts/publish_pob.sh "$@"
