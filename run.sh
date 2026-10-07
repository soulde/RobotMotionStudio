#!/usr/bin/env bash
set -euo pipefail

project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v uv >/dev/null 2>&1; then
    echo "错误：未找到 uv。请先安装 uv：https://docs.astral.sh/uv/getting-started/installation/" >&2
    exit 1
fi

cd "$project_dir"
exec uv run --locked python -m robot_motion_studio "$@"
