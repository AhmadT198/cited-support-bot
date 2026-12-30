#!/usr/bin/env bash
# The service's tests in four groups at once, each with a database of its own.
cd "$(dirname "$0")/.."
status=0; pids=()
groups=("tests/test_drive.py tests/test_app.py" "tests/test_documents.py tests/test_saved.py tests/test_telegram.py"
        "tests/test_parsing.py tests/test_web_page.py")
rest=$(ls tests/test_*.py | grep -vF "$(printf '%s\n' ${groups[*]})")
groups+=("$rest")
logs=$(mktemp -d)
for i in "${!groups[@]}"; do
  TEST_DB="bot_test_$i" uv run pytest -q ${groups[$i]} > "$logs/$i" 2>&1 & pids+=($!)
done
for i in "${!pids[@]}"; do wait "${pids[$i]}" || { status=1; cat "$logs/$i"; }; tail -1 "$logs/$i"; done
rm -r "$logs"; exit $status
