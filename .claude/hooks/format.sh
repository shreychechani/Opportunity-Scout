#!/usr/bin/env bash
# After Claude edits a Python file, format it with ruff. Never blocks: formatting is a nicety.
input=$(cat)
file=$(printf '%s' "$input" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))' 2>/dev/null)
case "$file" in
  *.py) uv run ruff format --quiet "$file" >/dev/null 2>&1 || true ;;
esac
exit 0
