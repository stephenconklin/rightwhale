#!/bin/zsh
# Area analysis: engine tests -> recompute the catalog (s35) -> rebuild the API -> API tests. Usage: Scripts/tests/run_area_checks.sh
cd "${0:A:h}/../.."
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
echo "== engine tests"; Scripts/tests/py.sh Scripts/tests/test_area_analysis.py 2>&1 | grep -E "PASS|FAIL|NOTE|checks|Error|line "
echo "== s35"; Scripts/pipeline/rw.sh --steps s35 --loud 2>&1 | grep -E "area catalog|check|FAIL|^=="
echo "== api build"; (cd infra && docker compose --profile dashboard up -d --build api 2>&1 | tail -1); sleep 4
echo "== api tests"; Scripts/tests/py.sh Scripts/tests/test_area_api.py 2>&1 | grep -E "PASS|FAIL|checks|Error"
echo "== all done"
