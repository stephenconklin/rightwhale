#!/bin/zsh
# Launcher: run the pipeline with QGIS's bundled Python, headless. Usage: Scripts/pipeline/rw.sh [--verify] [--steps s02 s03] [--from s06]
# QGIS_APP: the QGIS app bundle (macOS); on Linux run run_all.py with the system QGIS Python instead (PIPE-14)
QGIS_APP=${QGIS_APP:-/Applications/QGIS-final-4_4_0.app}
Q=$QGIS_APP/Contents
export QGIS_PREFIX_PATH=$QGIS_APP
export PYTHONHOME=$Q/Frameworks
export PYTHONPATH=$Q/Resources/qgis/python:$Q/Resources/qgis/python/plugins:$Q/Frameworks/lib/python3.12/site-packages
export PROJ_DATA=$Q/Resources/qgis/proj
export GDAL_DATA=$Q/Resources/qgis/gdal
export QT_QPA_PLATFORM=offscreen
exec $Q/MacOS/python3.12 "${0:A:h}/run_all.py" "$@"
