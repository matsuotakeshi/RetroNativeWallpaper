"""Windows notification area icon for the wallpaper supervisor."""

import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path
import sys

from ui_text import tr as _tr


TRAY_MESSAGE = 0x8001  # WM_APP + 1
ICON_ID = 1
NIM_ADD, NIM_MODIFY, NIM_DELETE, NIM_SETFOCUS, NIM_SETVERSION = range(5)
NOTIFYICON_VERSION_4 = 4
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_SHOWTIP = 1, 2, 4, 0x80
TPM_RIGHTBUTTON, TPM_BOTTOMALIGN, TPM_NONOTIFY, TPM_RETURNCMD = 2, 0x20, 0x80, 0x100
WM_CONTEXTMENU = 0x007B
NIN_SELECT, NIN_KEYSELECT = 0x0400, 0x0401


class NotifyIconData(ct.Structure):
    _fields_ = [
        ("size", wt.DWORD),
        ("window", wt.HWND),
        ("identifier", wt.UINT),
        ("flags", wt.UINT),
        ("callback", wt.UINT),
        ("icon", wt.HICON),
        ("tip", wt.WCHAR * 128),
        ("state", wt.DWORD),
        ("state_mask", wt.DWORD),
        ("info", wt.WCHAR * 256),
        ("version", wt.UINT),
        ("info_title", wt.WCHAR * 64),
        ("info_flags", wt.DWORD),
        ("guid", ct.c_ubyte * 16),
        ("balloon_icon", wt.HICON),
    ]


class NotifyIconIdentifier(ct.Structure):
    _fields_ = [
        ("size", wt.DWORD),
        ("window", wt.HWND),
        ("identifier", wt.UINT),
        ("guid", ct.c_ubyte * 16),
    ]


class NotificationIcon:
    def __init__(self, window, user, commands):
        self.user = user
        self.commands = commands
        self.window = window
        self.registered = self.version4 = self.menu_open = False
        shell = ct.WinDLL("shell32", use_last_error=True)
        for lib, name, result, args in (
            (shell, "Shell_NotifyIconW", wt.BOOL, [wt.DWORD, ct.POINTER(NotifyIconData)]),
            (
                shell,
                "Shell_NotifyIconGetRect",
                wt.LONG,
                [ct.POINTER(NotifyIconIdentifier), ct.POINTER(wt.RECT)],
            ),
            (
                shell,
                "ExtractIconExW",
                wt.UINT,
                [wt.LPCWSTR, ct.c_int, ct.c_void_p, ct.POINTER(wt.HICON), wt.UINT],
            ),
            (user, "LoadIconW", wt.HICON, [wt.HINSTANCE, ct.c_void_p]),
            (user, "DestroyIcon", wt.BOOL, [wt.HICON]),
            (user, "GetCursorPos", wt.BOOL, [ct.POINTER(wt.POINT)]),
            (user, "CreatePopupMenu", wt.HMENU, []),
            (user, "DestroyMenu", wt.BOOL, [wt.HMENU]),
            (user, "AppendMenuW", wt.BOOL, [wt.HMENU, wt.UINT, ct.c_size_t, wt.LPCWSTR]),
            (user, "SetForegroundWindow", wt.BOOL, [wt.HWND]),
            (
                user,
                "TrackPopupMenu",
                wt.UINT,
                [wt.HMENU, wt.UINT, ct.c_int, ct.c_int, ct.c_int, wt.HWND, ct.c_void_p],
            ),
            (user, "GetSystemMetrics", ct.c_int, [ct.c_int]),
        ):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = result, args
        self.notify = shell.Shell_NotifyIconW
        self.icon_rect = shell.Shell_NotifyIconGetRect
        path = (
            sys.executable
            if getattr(sys, "frozen", False)
            else Path(__file__).with_name("retro_native_saver.ico")
        )
        icon = wt.HICON()
        self.owned_icon = bool(
            shell.ExtractIconExW(str(path), 0, None, ct.byref(icon), 1) == 1 and icon.value
        )
        self.data = NotifyIconData(
            size=ct.sizeof(NotifyIconData),
            window=window,
            identifier=ICON_ID,
            flags=NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP,
            callback=TRAY_MESSAGE,
            tip="RetroNativeWallpaper",
            version=NOTIFYICON_VERSION_4,
            icon=icon.value if self.owned_icon else user.LoadIconW(None, 32512),
        )

    def register(self):
        data = ct.byref(self.data)
        self.registered = bool(self.notify(NIM_ADD, data) or self.notify(NIM_MODIFY, data))
        if self.registered:
            self.version4 = bool(self.notify(NIM_SETVERSION, data))
        return self.registered

    def close(self):
        if self.registered:
            self.notify(NIM_DELETE, ct.byref(self.data))
        if self.owned_icon:
            self.user.DestroyIcon(self.data.icon)

    def on_message(self, wparam, lparam):
        if self.version4:
            show = ((lparam >> 16) & 0xFFFF) == ICON_ID and (lparam & 0xFFFF) in (
                WM_CONTEXTMENU,
                NIN_SELECT,
                NIN_KEYSELECT,
            )
        else:
            show = wparam == ICON_ID and lparam in (0x0202, 0x0205)  # WM_LBUTTONUP, WM_RBUTTONUP
        if show and not self.menu_open:
            self.open_menu()

    def open_menu(self):
        menu = self.user.CreatePopupMenu()
        if not menu:
            return
        self.menu_open = True
        try:
            items = (
                ("settings", _tr("設定を開く…")),
                ("reload", _tr("設定を再読み込み")),
                ("shuffle", _tr("全タイルをシャッフル")),
                ("stop", _tr("壁紙を停止…")),
            )
            for command_id, (_, label) in enumerate(items, 1):
                if not self.user.AppendMenuW(menu, 0, command_id, label):
                    return
            icon = NotifyIconIdentifier(
                size=ct.sizeof(NotifyIconIdentifier), window=self.window, identifier=ICON_ID
            )
            bounds = wt.RECT()
            point = wt.POINT()
            if (
                not self.icon_rect(ct.byref(icon), ct.byref(bounds))
                and bounds.right > bounds.left
                and bounds.bottom > bounds.top
            ):
                point.x, point.y = (bounds.left + bounds.right) // 2, bounds.top
            elif not self.user.GetCursorPos(ct.byref(point)):
                return
            align = 0x8 if self.user.GetSystemMetrics(40) else 0  # SM_MENUDROPALIGNMENT
            self.user.SetForegroundWindow(self.window)
            command = self.user.TrackPopupMenu(
                menu,
                align | TPM_BOTTOMALIGN | TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON,
                point.x,
                point.y,
                0,
                self.window,
                None,
            )
            self.user.PostMessageW(self.window, 0, 0, 0)  # WM_NULL lets the next menu take focus.
            self.notify(NIM_SETFOCUS, ct.byref(self.data))
            if 1 <= command <= len(items):
                self.commands.put(items[command - 1][0])
        finally:
            self.menu_open = False
            self.user.DestroyMenu(menu)
