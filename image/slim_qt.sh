#!/bin/bash
# Keeps the parts of the Qt toolkit that STUMF's native app uses (windows, drawing, SVG, network, Wayland and X11) and drops the rest.
set -euo pipefail
q="${1:?folder}/PySide6"
cd "$q"
rm -rf Qt/qml Qt/translations Qt/resources Qt/metatypes Qt/libexec Qt/modules examples typesystems glue include doc scripts support assistant designer linguist lrelease lupdate qmlformat qmllint qmlls rcc uic balsam* qmltyperegistrar qmlimportscanner qmlcachegen svgtoqml 2>/dev/null || true
for m in Qml Quick QuickControls2 QuickTest QuickWidgets Designer Help Sql Test Xml UiTools Concurrent PrintSupport; do rm -f "Qt$m".abi3.so "Qt$m".pyi; done
rm -f *.pyi
cd Qt/lib
rm -f libQt6{Qml,Quick,Designer,Help,Sql,Test,Labs,ShaderTools,UiTools,WebSockets,EglFS,Bodymovin}*.so* 2>/dev/null || true
cd ../plugins
rm -rf qmltooling qmllint qmlls sqldrivers designer egldeviceintegrations assetimporters 2>/dev/null || true
rm -f platformthemes/libqgtk3.so      # the colors of the system's programs (session/start) stay out of STUMF's own windows
rm -f platforms/libq{eglfs,linuxfb,vnc,minimal,minimalegl,vkkhrdisplay}*.so 2>/dev/null || true
du -sh "$q" | cut -f1
