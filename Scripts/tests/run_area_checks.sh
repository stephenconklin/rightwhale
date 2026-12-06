#!/bin/zsh
# Area analysis: engine tests -> recompute the catalog (s35) -> rebuild the API -> API tests. Usage: Scripts/tests/run_area_checks.sh
# Exits non-zero if any part fails (code review TEST-01): the grep filters only what is printed, $pipestatus[1] keeps
# each command's own exit status.
cd "${0:A:h}/../.."
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
fail=0
echo "== engine tests"; Scripts/tests/py.sh Scripts/tests/test_area_analysis.py 2>&1 | grep -E "PASS|FAIL|NOTE|checks|Error|line "
(( pipestatus[1] )) && { fail=1; echo "!! engine tests failed"; }
echo "== s35"; Scripts/pipeline/rw.sh --steps s35 --loud 2>&1 | grep -E "area catalog|check|FAIL|^=="
(( pipestatus[1] )) && { fail=1; echo "!! s35 failed"; }
echo "== api build"; (cd infra && docker compose --profile dashboard up -d --build api 2>&1 | tail -1)
(( pipestatus[1] )) && { fail=1; echo "!! api build failed"; }
for i in {1..30}; do curl -sf -o /dev/null http://127.0.0.1:8080/api/health && break; sleep 1; done   # wait until the API answers
echo "== api tests"; Scripts/tests/py.sh Scripts/tests/test_area_api.py 2>&1 | grep -E "PASS|FAIL|checks|Error"
(( pipestatus[1] )) && { fail=1; echo "!! api tests failed"; }
echo "== all done: $([[ $fail == 0 ]] && echo ok || echo FAILED)"
exit $fail
