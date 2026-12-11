#!/bin/zsh
# One-time git setup for the RightWhale project. Run in Terminal:
#   zsh ~/Documents/ConklinGeospatial/Projects/GITHub/RightWhale/Scripts/git_setup.sh
# Then create an EMPTY private repo on github.com (New repository -> name: rightwhale -> Private -> no README),
# and push with the two commands printed at the end.
set -e
cd ~/Documents/ConklinGeospatial/Projects/GITHub/RightWhale
if [ -d .git ]; then echo "already a git repository"; exit 0; fi
git init -b main
git add .
echo "---- files to be committed (check that no data or credentials are listed) ----"
git status --short | head -80
echo "---- size of the first commit ----"
git count-objects -vH 2>/dev/null | grep size-pack || true
git commit -q -m "RightWhale: scripted pipeline (s00-s13), verification, docs, QGIS project and styles"
echo
echo "Committed. Now create the empty private repo on GitHub, then run:"
echo "  git remote add origin https://github.com/stephenconklin/rightwhale.git"
echo "  git push -u origin main"
