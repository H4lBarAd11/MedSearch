# MedSearch — how the installers' MedSearch is built (PyInstaller).
# Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
"""Builds the app the installers carry. One folder: one-file mode unpacks at every start."""
import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
VERSION = (ROOT / "VERSION").read_text().strip()
WINDOWS = sys.platform == "win32"

datas = [
    (str(ROOT / "templates"), "templates"),
    (str(ROOT / "static"), "static"),
    (str(ROOT / "VERSION"), "."),
]
# The model runner, from packaging/build-llama.sh or .ps1; without it, no built-in model is offered.
RUNNER = ROOT / "build" / "llama" / ("llama-server.exe" if WINDOWS else "llama-server")
binaries = [(str(RUNNER), "llama")] if RUNNER.exists() else []
if RUNNER.exists():
    datas.append((str(RUNNER.parent / "LICENSE"), "llama"))
if WINDOWS:
    datas.append((str(ROOT / "icon.ico"), "."))
    # PyInstaller does not see imports inside functions.
    hidden = ["cli", "pypdf", "tray", "splash_win", "webview.platforms.winforms",
              "webview.platforms.edgechromium",
              # The ARM build starts .NET itself (app.py, _start_dotnet_on_arm).
              "pythonnet", "clr_loader", "clr_loader.hostfxr"]
else:
    datas.append((str(ROOT / "menubar_icon.png"), "."))
    # PyInstaller does not see imports inside functions.
    hidden = ["cli", "pypdf", "statusbar", "splash", "webview.platforms.cocoa"]

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    # MarkupSafe's speed-up is built for one kind of Mac, which a universal app cannot hold.
    excludes=["tkinter", "PIL", "pytest", "markupsafe._speedups"],
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MedSearch",
    console=False,
    upx=False,
    argv_emulation=False,
    # "universal2" for the Release.
    target_arch=os.environ.get("MEDSEARCH_TARGET_ARCH") or None,
    icon=str(ROOT / "icon.ico") if WINDOWS else None,
)
# `medsearch` in a terminal: a windowed program has no console to print to. On a Mac, MedSearch --cli.
programs = [exe]
if WINDOWS:
    programs.append(EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="medsearch-cli",
        console=True,
        upx=False,
        target_arch=os.environ.get("MEDSEARCH_TARGET_ARCH") or None,
        icon=str(ROOT / "icon.ico"),
    ))
coll = COLLECT(*programs, a.binaries, a.datas, name="MedSearch", upx=False)

if not WINDOWS:
    app = BUNDLE(
        coll,
        name="MedSearch.app",
        icon=str(ROOT / "icon.icns"),
        bundle_identifier="com.halbarad.medsearch",
        version=VERSION,
        info_plist={
            "CFBundleName": "MedSearch",
            "CFBundleDisplayName": "MedSearch",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": "12.0",
            "NSHighResolutionCapable": True,
            # Asked only if a local AI model on another computer is used.
            "NSLocalNetworkUsageDescription":
                "MedSearch connects to the AI model on your own computer, if you choose one in Settings.",
        },
    )
