#!/usr/bin/env bash
# 一键运行 Skill 全部测试；可在任意目录执行。额外参数原样传给 unittest（如 -v）。
set -euo pipefail
SKILL_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$SKILL_ROOT/.."
PYTHONPATH="$SKILL_ROOT/scripts/runtime:$SKILL_ROOT/tests" exec python3 -m unittest discover -s "$SKILL_ROOT/tests" "$@"
