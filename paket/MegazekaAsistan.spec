# PyInstaller tanımı: tek klasör (onedir) Windows paketi.
#   .venv/Scripts/pyinstaller --noconfirm --distpath dist --workpath build paket/MegazekaAsistan.spec
# Çıktı: dist/MegazekaAsistan/MegazekaAsistan.exe (+ _internal/). Modeller pakete girmez; ilk açılışta indirilir.
import os

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

datas = collect_data_files("faster_whisper")          # Silero VAD onnx dosyası (assets/)
binaries = collect_dynamic_libs("ctranslate2")         # ctranslate2.dll, libiomp5md.dll vb.

# Arayüz yalnız QtCore/QtGui/QtWidgets kullanıyor; ağır Qt modüllerini dışarıda bırak.
QT_DISI = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQuickWidgets", "PySide6.Qt3DCore",
    "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf",
    "PySide6.QtPdfWidgets", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtBluetooth",
    "PySide6.QtPositioning", "PySide6.QtLocation", "PySide6.QtSensors", "PySide6.QtSerialPort",
    "PySide6.QtGraphs", "PySide6.QtSpatialAudio", "PySide6.QtTextToSpeech", "PySide6.QtVirtualKeyboard",
]

a = Analysis(
    ["giris.py"],
    pathex=[os.path.join(SPECPATH, "..")],  # cwd ne olursa olsun repo kökü
    binaries=binaries,
    datas=datas,
    hiddenimports=["megazeka_asistan.arayuz", "megazeka_asistan.api_sunucu"],
    excludes=QT_DISI + ["tkinter", "matplotlib", "torch", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MegazekaAsistan",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="MegazekaAsistan")
