#!/bin/zsh
# After the region-wide gear sampling (s05a) finishes: rebuild gear products, reload the database, COGs, catalog, API, tests.
cd "${0:A:h}/../.."
export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin
LOG=Data/_verify/gear_chain.log
echo "$(date '+%H:%M:%S') waiting for s05a" > $LOG
while pgrep -f "rw.sh --steps s05a" > /dev/null || pgrep -f "run_all.py --steps s05a" > /dev/null; do sleep 20; done
echo "$(date '+%H:%M:%S') s05a finished" >> $LOG
tail -8 Data/_verify/s05a_regionwide.log >> $LOG
if grep -q INCOMPLETE Data/_verify/s05a_regionwide.log; then   # s05a also raises now (PIPE-01) echo "s05a incomplete; stopping" >> $LOG; exit 1; fi
echo "== s05 s05a s05c, s30 (+s32 s34 s35), s31" >> $LOG
Scripts/pipeline/rw.sh --steps s05 s30 s31 --loud >> $LOG 2>&1 || { echo "$(date '+%H:%M:%S') pipeline FAILED; stopping" >> $LOG; exit 1; }   # TEST-01
echo "$(date '+%H:%M:%S') pipeline done" >> $LOG
(cd infra && docker compose --profile dashboard restart martin >> ../$LOG 2>&1)
/bin/zsh Scripts/tests/run_area_checks.sh >> $LOG 2>&1; rc=$?
echo "$(date '+%H:%M:%S') ALL DONE ($([[ $rc == 0 ]] && echo ok || echo FAILED))" >> $LOG
exit $rc
