#!/usr/bin/env bash
# Mac 和 Linux 通用。首次运行会创建虚拟环境并安装依赖。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

pick_python() {
  local candidate
  for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
      if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
        echo "$candidate"
        return 0
      fi
    fi
  done
  return 1
}

PY="$(pick_python || true)"
if [[ -z "${PY}" ]]; then
  echo "需要 Python 3.10 或更高版本。Mac 可用 Homebrew 安装 python@3.12，Linux 安装 python3。"
  exit 1
fi

if [[ ! -d .venv ]]; then
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

if ! python -c 'import pandas, fastapi, baostock' >/dev/null 2>&1; then
  python -m pip install -U pip
  python -m pip install -e ".[apattern]"
fi

if [[ -f .env.apattern ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env.apattern
  set +a
fi

cmd="${1:-serve}"
if [[ $# -gt 0 ]]; then
  shift
fi
exec python -m app.apattern "$cmd" "$@"
