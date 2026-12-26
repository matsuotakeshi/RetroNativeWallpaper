# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

root = Path(SPECPATH)
icon = str(root / "retro_native_saver.ico")
runtime = Analysis(
    [str(root / "native_wallpaper.py")],
    datas=[
        (str(root / "config.example.json"), "."),
        (str(root / "systems.example"), "systems.example"),
    ],
)
settings = Analysis([str(root / "wallpaper_settings.py")])

wallpaper_exe = EXE(
    PYZ(runtime.pure),
    runtime.scripts,
    exclude_binaries=True,
    name="RetroNativeWallpaper",
    icon=icon,
    console=False,
)
settings_exe = EXE(
    PYZ(settings.pure),
    settings.scripts,
    exclude_binaries=True,
    name="RetroNativeWallpaperSettings",
    icon=icon,
    console=False,
)

COLLECT(
    wallpaper_exe,
    settings_exe,
    runtime.binaries,
    runtime.datas,
    settings.binaries,
    settings.datas,
    name="RetroNativeWallpaper",
)
