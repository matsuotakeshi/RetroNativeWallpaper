"""Per-user sign-in registration for the standalone Windows wallpaper."""

import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import subprocess
import sys

from ui_text import tr as _tr


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
ENTRY_NAME = "RetroNativeWallpaper"
LAUNCH_FLAG = "--launch-wallpaper"


def startup_command(profile):
    executable = Path(sys.executable).resolve()
    if getattr(sys, "frozen", False):
        command = [str(executable.with_name("RetroNativeWallpaperSettings.exe"))]
    else:
        command = [
            str(executable.with_name("pythonw.exe")),
            str(Path(__file__).with_name("wallpaper_settings.py").resolve()),
        ]
    return [*command, LAUNCH_FLAG, "--profile", str(profile.resolve())]


def wallpaper_command(profile):
    executable = Path(sys.executable).resolve()
    if getattr(sys, "frozen", False):
        command = [str(executable.with_name("RetroNativeWallpaper.exe"))]
    else:
        command = [
            str(executable.with_name("python.exe")),
            str(Path(__file__).with_name("native_wallpaper.py").resolve()),
        ]
    return [*command, "--profile", str(profile.resolve())]


def launch_wallpaper(profile):
    command = wallpaper_command(profile)
    subprocess.Popen(
        command,
        cwd=Path(command[0]).parent,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
    )


def windows_arguments(command):
    split = ct.WinDLL("shell32", use_last_error=True).CommandLineToArgvW
    split.argtypes = [wt.LPCWSTR, ct.POINTER(ct.c_int)]
    split.restype = ct.POINTER(wt.LPWSTR)
    free = ct.WinDLL("kernel32", use_last_error=True).LocalFree
    free.argtypes, free.restype = [ct.c_void_p], ct.c_void_p
    argc = ct.c_int()
    argv = split(command, ct.byref(argc))
    if not argv:
        raise ct.WinError(ct.get_last_error())
    try:
        return argv[: argc.value]
    finally:
        free(argv)


def _registration(key, profile):
    import winreg

    try:
        value, kind = winreg.QueryValueEx(key, ENTRY_NAME)
    except FileNotFoundError:
        return "missing"
    if kind != winreg.REG_SZ or not value:
        return "foreign"
    command = windows_arguments(value)
    if len(command) not in (4, 5) or command[-3:-1] != [LAUNCH_FLAG, "--profile"]:
        return "foreign"
    if not all(Path(path).is_absolute() for path in (*command[:-3], command[-1])):
        return "foreign"
    programs = tuple(Path(path).name.casefold() for path in command[:-3])
    if programs not in (
        ("retronativewallpapersettings.exe",),
        ("pythonw.exe", "wallpaper_settings.py"),
    ):
        return "foreign"
    if command == startup_command(profile):
        return "current"
    return "other"


def registration_status(profile):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return _registration(key, profile)
    except FileNotFoundError:
        return "missing"


def register_startup(profile):
    import winreg

    command = startup_command(profile)
    executables = [*command[:-3], *wallpaper_command(profile)[:-2]]
    for file in executables:
        if not Path(file).is_file():
            raise FileNotFoundError(_tr("起動に必要なファイルが見つかりません。\n{v0}", v0=file))
    value = subprocess.list2cmdline(command)
    if len(value.encode("utf-16-le")) // 2 > 260:
        raise ValueError(
            _tr(
                "自動起動のコマンドが長すぎます。壁紙の配置先またはプロファイルのパスを短くしてください。"
            )
        )
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE
    ) as key:
        if _registration(key, profile) == "foreign":
            raise ValueError(_tr("同じ名前で別のアプリが登録されています。"))
        winreg.SetValueEx(key, ENTRY_NAME, 0, winreg.REG_SZ, value)


def unregister_startup(profile):
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE
        ) as key:
            status = _registration(key, profile)
            if status == "foreign":
                raise ValueError(_tr("同じ名前で別のアプリが登録されています。"))
            if status != "missing":
                winreg.DeleteValue(key, ENTRY_NAME)
    except FileNotFoundError:
        pass


def add_startup_controls(parent, profile):
    import tkinter as tk
    from tkinter import messagebox, ttk

    frame = ttk.LabelFrame(parent, text=_tr("サインイン時の自動起動"), padding=8)
    frame.pack(fill="x", pady=(8, 0))
    text = tk.StringVar(frame)

    def refresh():
        try:
            status = registration_status(profile)
        except (OSError, ImportError) as exc:
            text.set(_tr("自動起動の登録状態を読み取れません。\n{v0}", v0=exc))
            status = None
        else:
            text.set(
                {
                    "missing": _tr("未登録"),
                    "current": _tr("この壁紙とプロファイルで登録済み"),
                    "other": _tr("別の配置先またはプロファイルで登録済み"),
                    "foreign": _tr("同じ名前で別のアプリが登録されています。"),
                }[status]
            )
        register.configure(state="normal" if status in ("missing", "other") else "disabled")
        remove.configure(state="normal" if status in ("current", "other") else "disabled")

    def change(action):
        try:
            action(profile)
        except (OSError, ValueError) as exc:
            messagebox.showerror(_tr("自動起動の登録を変更できません。"), str(exc), parent=frame)
        finally:
            refresh()

    register = ttk.Button(frame, text=_tr("登録"), command=lambda: change(register_startup))
    remove = ttk.Button(frame, text=_tr("登録を削除"), command=lambda: change(unregister_startup))
    register.pack(side="left")
    remove.pack(side="left", padx=8)
    ttk.Label(frame, textvariable=text, wraplength=610).pack(side="left")
    refresh()
