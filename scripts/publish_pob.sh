#!/usr/bin/env bash
# Compatibility entry point. Approved main is picked up by Azure automatically.
# No cloud credentials, no request to overwrite the public corpus.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$HERE"
case "${POB_SKIP_WEBSITE_SYNC:-0}" in
  0) args=() ;;
  1) args=(--reader-only) ;;
  *) echo "Use 0 or 1 for the website verification setting." >&2; exit 2 ;;
esac
revision="${TARGET_SHA:-$(git rev-parse HEAD)}"
[[ "$revision" =~ ^[a-f0-9]{40}$ ]] || { echo "Expected a full Git SHA." >&2; exit 2; }
allowlist=()
while (( $# )); do
  case "$1" in
    --timeout|--interval)
      [[ $# -gt 1 && "$2" =~ ^[0-9]{1,4}$ ]] || exit 2
      allowlist+=("$1" "$2"); shift 2 ;;
    *) echo "Only --timeout and --interval are accepted." >&2; exit 2 ;;
  esac
done
exec python3 -B tools/verify_azure_reader_receipt.py --revision "$revision" ${args[@]+"${args[@]}"} ${allowlist[@]+"${allowlist[@]}"}
