#!/bin/zsh
# Run a Python script with QGIS's bundled Python (same environment as the pipeline). Usage: Scripts/tests/py.sh script.py [args]
Q=/Applications/QGIS-final-4_4_0.app/Contents
export QGIS_PREFIX_PATH=/Applications/QGIS-final-4_4_0.app PYTHONHOME=$Q/Frameworks
export PYTHONPATH=$Q/Resources/qgis/python:$Q/Frameworks/lib/python3.12/site-packages
export PROJ_DATA=$Q/Resources/qgis/proj GDAL_DATA=$Q/Resources/qgis/gdal QT_QPA_PLATFORM=offscreen
export PGSERVICEFILE="${0:A:h}/../../infra/pg_service.conf"
exec $Q/MacOS/python3.12 "$@"
