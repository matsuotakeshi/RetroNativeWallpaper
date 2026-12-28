"""Run silent libretro games behind the icons on connected desktop monitors."""

import argparse
from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as wt
from dataclasses import dataclass
from itertools import zip_longest
import json
import math
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import random
import signal
import subprocess
import sys
import threading
import time
import uuid

from app_version import APP_VERSION
from desktop_launch import _object_name
from diagnostic_io import _DiagnosticStream
from independent_slots import duration_seconds, run_slot
from launch_options import load_config
from process_cleanup import close_job
from rom_catalog import scan_roms
from wallpaper_layout import build_wallpaper_slots, cover_wallpaper_cell, wallpaper_grids
from tile_layout import Geometry, MAX_TILES, resize_tile
from wallpaper_config import configured_games, default_profile, initialize_profile, profile_path
from wallpaper_lists import WallpaperListDialog, WallpaperLists
from wallpaper_pause import PlaybackRules, WindowsPlaybackState
from wallpaper_tray import NotificationIcon, TRAY_MESSAGE
from wallpaper_visibility import DesktopVisibility
from worker_workspace import WorkerWorkspace


def load_saver():
    key = "RNS_EMBEDDED_RUNTIME"
    previous = os.environ.get(key)
    os.environ[key] = "wallpaper"
    try:
        import native_saver

        return native_saver
    finally:
        if previous is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = previous


saver = load_saver()
USER = ct.WinDLL("user32", use_last_error=True)
KERNEL = saver.kernel32
WINDOW_ENUM = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class PaintStruct(ct.Structure):
    _fields_ = [
        ("dc", wt.HDC),
        ("erase", wt.BOOL),
        ("bounds", wt.RECT),
        ("restore", wt.BOOL),
        ("update", wt.BOOL),
        ("reserved", wt.BYTE * 32),
    ]


SIGNATURES = {
    "GetShellWindow": (wt.HWND,),
    "GetClassNameW": (ct.c_int, wt.HWND, wt.LPWSTR, ct.c_int),
    "FindWindowExW": (wt.HWND, wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR),
    "GetWindowLongW": (wt.LONG, wt.HWND, ct.c_int),
    "EnumWindows": (wt.BOOL, WINDOW_ENUM, wt.LPARAM),
    "SendMessageTimeoutW": (
        wt.LPARAM,
        wt.HWND,
        wt.UINT,
        wt.WPARAM,
        wt.LPARAM,
        wt.UINT,
        wt.UINT,
        ct.POINTER(ct.c_size_t),
    ),
    "GetWindowThreadProcessId": (wt.DWORD, wt.HWND, ct.POINTER(wt.DWORD)),
    "ScreenToClient": (wt.BOOL, wt.HWND, ct.POINTER(wt.POINT)),
    "GetClientRect": (wt.BOOL, wt.HWND, ct.POINTER(wt.RECT)),
    "IsWindow": (wt.BOOL, wt.HWND),
    "SetWindowPos": (wt.BOOL, wt.HWND, wt.HWND, ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.UINT),
    "SetLayeredWindowAttributes": (wt.BOOL, wt.HWND, wt.COLORREF, wt.BYTE, wt.DWORD),
    "BeginPaint": (wt.HDC, wt.HWND, ct.POINTER(PaintStruct)),
    "EndPaint": (wt.BOOL, wt.HWND, ct.POINTER(PaintStruct)),
    "SetProcessDpiAwarenessContext": (wt.BOOL, wt.HANDLE),
    "OpenInputDesktop": (wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD),
    "CloseDesktop": (wt.BOOL, wt.HANDLE),
    "GetUserObjectInformationW": (
        wt.BOOL,
        wt.HANDLE,
        ct.c_int,
        ct.c_void_p,
        wt.DWORD,
        ct.POINTER(wt.DWORD),
    ),
    "MessageBoxW": (ct.c_int, wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT),
    "SystemParametersInfoW": (wt.BOOL, wt.UINT, wt.UINT, ct.c_void_p, wt.UINT),
    "UnregisterClassW": (wt.BOOL, wt.LPCWSTR, wt.HINSTANCE),
    "RegisterWindowMessageW": (wt.UINT, wt.LPCWSTR),
    "SetTimer": (ct.c_size_t, wt.HWND, ct.c_size_t, wt.UINT, ct.c_void_p),
    "KillTimer": (wt.BOOL, wt.HWND, ct.c_size_t),
    "EndMenu": (wt.BOOL,),
    "GetMessageW": (ct.c_int, ct.POINTER(saver.MSG), wt.HWND, wt.UINT, wt.UINT),
    "IsWindowVisible": (wt.BOOL, wt.HWND),
    "IsIconic": (wt.BOOL, wt.HWND),
    "ShowWindowAsync": (wt.BOOL, wt.HWND, ct.c_int),
    "SetForegroundWindow": (wt.BOOL, wt.HWND),
    "RegisterHotKey": (wt.BOOL, wt.HWND, ct.c_int, wt.UINT, wt.UINT),
    "UnregisterHotKey": (wt.BOOL, wt.HWND, ct.c_int),
}
for name, (result, *args) in SIGNATURES.items():
    function = getattr(USER, name)
    function.argtypes = args
    function.restype = result

GWL_EXSTYLE = -20
WS_EX_NOREDIRECTIONBITMAP = 0x00200000
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
WS_DISABLED = 0x08000000
SWP_SHOWWINDOW = 0x0040
SWP_NOACTIVATE = 0x0010
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
LWA_ALPHA = 2
STOP_DIALOG_TITLE = "RetroNativeWallpaper の停止確認"
MB_ICONERROR = 0x0010
MB_YESNO = 0x0004
MB_ICONQUESTION = 0x0020
MB_DEFBUTTON2 = 0x0100
MB_SETFOREGROUND = 0x00010000
IDYES = 6
SPI_GETSCREENSAVERRUNNING = 0x0072
PBT_APMSUSPEND = 0x0004
WM_TIMER = 0x0113
WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x4000
WALLPAPER_HOTKEYS = {1: ("R", "reload"), 2: ("L", "lists")}
WM_DPICHANGED = 0x02E0
SYNCHRONIZE = 0x00100000
WAIT_TIMEOUT = 258
DESKTOP_POLL_SECONDS = 0.25
DESKTOP_SETTLE_SECONDS = 0.5
REBUILD_DESKTOP = object()
ERROR_ALREADY_EXISTS = 183
create_mutex = ct.WinDLL("kernel32", use_last_error=True).CreateMutexW
create_mutex.argtypes, create_mutex.restype = [ct.c_void_p, wt.BOOL, wt.LPCWSTR], wt.HANDLE

for name, result, args in (
    ("AttachConsole", wt.BOOL, [wt.DWORD]),
    ("GetConsoleWindow", wt.HWND, []),
    ("CreateEventW", wt.HANDLE, [ct.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]),
    ("OpenEventW", wt.HANDLE, [wt.DWORD, wt.BOOL, wt.LPCWSTR]),
    ("SetEvent", wt.BOOL, [wt.HANDLE]),
    ("ResetEvent", wt.BOOL, [wt.HANDLE]),
    ("WaitForSingleObject", wt.DWORD, [wt.HANDLE, wt.DWORD]),
):
    function = getattr(KERNEL, name)
    function.restype, function.argtypes = result, args


def input_desktop_name():
    desktop = USER.OpenInputDesktop(0, False, 1)  # DESKTOP_READOBJECTS
    if not desktop:
        return None
    try:
        return _object_name(USER, desktop)
    finally:
        USER.CloseDesktop(desktop)


class WallpaperPowerWindow(saver.GDIWindow):
    """Receive power and layout broadcasts for the lifetime of the supervisor."""

    def __init__(self, commands):
        super().__init__(preview_mode=True, hide_cursor=False)
        self._class_name = f"RetroNativeWallpaperPower_{uuid.uuid4().hex}"
        self.display_inactive = False
        self.suspended = False
        self.layout_revision = 0
        self.taskbar_created = USER.RegisterWindowMessageW("TaskbarCreated")
        self.commands = commands
        self.registered_hotkeys = set()

    def _show_created_window(self):
        guid = (ct.c_ubyte * 16).from_buffer_copy(saver.SESSION_DISPLAY_GUID)
        self.power_notification = saver.user32.RegisterPowerSettingNotification(
            self.hwnd, ct.byref(guid), 0
        )
        if not self.power_notification:
            raise RuntimeError("Could not register for display power notifications.")
        modifiers = MOD_CONTROL | MOD_ALT | MOD_SHIFT | MOD_NOREPEAT
        for hotkey_id, (key, _) in WALLPAPER_HOTKEYS.items():
            if USER.RegisterHotKey(self.hwnd, hotkey_id, modifiers, ord(key)):
                self.registered_hotkeys.add(hotkey_id)

    def _proc(self, hwnd, msg, wparam, lparam):
        if msg == saver.WM_DESTROY:
            for hotkey_id in self.registered_hotkeys:
                USER.UnregisterHotKey(hwnd, hotkey_id)
            self.registered_hotkeys.clear()
            self._unregister_power_notification()
            return 0
        if msg == WM_HOTKEY and wparam in self.registered_hotkeys:
            self.commands.put(WALLPAPER_HOTKEYS[wparam][1])
            return 0
        if msg in (saver.WM_DISPLAYCHANGE, WM_DPICHANGED) or (
            self.taskbar_created and msg == self.taskbar_created
        ):
            self.layout_revision += 1
            return 0
        if msg == saver.WM_POWERBROADCAST:
            if wparam == saver.PBT_POWERSETTINGCHANGE and lparam:
                setting = ct.cast(lparam, ct.POINTER(saver.PowerBroadcastSetting)).contents
                if bytes(setting.guid) == saver.SESSION_DISPLAY_GUID and setting.length == 4:
                    self.display_inactive = setting.state in (0, 2)
            elif wparam == PBT_APMSUSPEND:
                self.suspended = True
            elif wparam in (saver.PBT_APMRESUMEAUTOMATIC, saver.PBT_APMRESUMESUSPEND):
                self.suspended = False
            return 1
        return super()._proc(hwnd, msg, wparam, lparam)

    def close(self):
        super().close()
        USER.UnregisterClassW(self._class_name, KERNEL.GetModuleHandleW(None))

    def pause_reason(self):
        self.pump()
        if self.display_inactive or self.suspended:
            return "display power"
        running = wt.BOOL()
        name = input_desktop_name()
        if not name or name.casefold() != "default":
            return "screen saver or inactive desktop"
        if (
            USER.SystemParametersInfoW(SPI_GETSCREENSAVERRUNNING, 0, ct.byref(running), 0)
            and running.value
        ):
            return "screen saver"
        return None


class WallpaperTrayWindow(saver.GDIWindow):
    """Own the popup on its own message loop while the wallpaper stays responsive."""

    def __init__(self, commands):
        super().__init__(preview_mode=True, hide_cursor=False)
        self._class_name = f"RetroNativeWallpaperTray_{uuid.uuid4().hex}"
        self.commands = commands
        self.icon = None
        self.closing = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.taskbar_created = USER.RegisterWindowMessageW("TaskbarCreated")

    def _register_icon(self):
        if self.icon.register():
            USER.KillTimer(self.hwnd, 1)
        else:
            USER.SetTimer(self.hwnd, 1, 1000, None)

    def _show_created_window(self):
        self.icon = NotificationIcon(self.hwnd, USER, self.commands)
        self._register_icon()

    def _proc(self, hwnd, msg, wparam, lparam):
        if msg == saver.WM_CLOSE:
            self.closing.set()
            USER.EndMenu()
            saver.user32.PostQuitMessage(0)
            return 0
        if self.icon is not None:
            if msg == TRAY_MESSAGE:
                self.icon.on_message(wparam, lparam)
                return 0
            if (self.taskbar_created and msg == self.taskbar_created) or (
                msg == WM_TIMER and wparam == 1
            ):
                self._register_icon()
                return 0
        return super()._proc(hwnd, msg, wparam, lparam)

    def run(self):
        try:
            self.create()
            message = saver.MSG()
            while not self.closing.is_set():
                result = USER.GetMessageW(ct.byref(message), None, 0, 0)
                if result == -1:
                    raise ct.WinError(ct.get_last_error())
                if not result:
                    break
                saver.user32.TranslateMessage(ct.byref(message))
                saver.user32.DispatchMessageW(ct.byref(message))
        except OSError as exc:
            print(f"[wallpaper] notification area unavailable: {exc}", file=sys.stderr, flush=True)
        finally:
            if self.hwnd:
                USER.KillTimer(self.hwnd, 1)
            if self.icon is not None:
                self.icon.close()
            super().close()
            USER.UnregisterClassW(self._class_name, KERNEL.GetModuleHandleW(None))

    def stop(self):
        self.closing.set()
        if self.hwnd:
            saver.user32.PostMessageW(self.hwnd, saver.WM_CLOSE, 0, 0)
        self.thread.join(timeout=3)


def desktop_monitors(multi_monitor=True):
    # The primary monitor contains the virtual desktop origin; other monitors
    # can start at negative coordinates. Keep that monitor first for ROM order.
    monitors = sorted(
        set(saver.get_monitor_rects()),
        key=lambda r: (not (r[0] <= 0 < r[2] and r[1] <= 0 < r[3]), r),
    )
    return monitors if multi_monitor else monitors[:1]


def window_pid(hwnd):
    pid = wt.DWORD()
    USER.GetWindowThreadProcessId(hwnd, ct.byref(pid))
    return pid.value


class DesktopUnavailable(RuntimeError):
    pass


def desktop_layer(shell, *, request):
    name = ct.create_unicode_buffer(64)
    if not shell or not USER.GetClassNameW(shell, name, len(name)) or name.value != "Progman":
        raise DesktopUnavailable("Explorer's Progman desktop was not found.")
    if request:
        result = ct.c_size_t()
        # Only request layers while attaching, never while polling a running layout.
        if not USER.SendMessageTimeoutW(shell, 0x052C, 0xD, 1, 0x0002, 1000, ct.byref(result)):
            raise ct.WinError(ct.get_last_error())
    if USER.GetWindowLongW(shell, GWL_EXSTYLE) & WS_EX_NOREDIRECTIONBITMAP:
        icons = USER.FindWindowExW(shell, None, "SHELLDLL_DefView", None)
        if not icons or not USER.FindWindowExW(shell, icons, "WorkerW", None):
            raise DesktopUnavailable(
                "Explorer's layered icon and wallpaper windows were not found."
            )
        return shell, icons

    workers = []

    @WINDOW_ENUM
    def inspect(hwnd, _):
        if USER.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None):
            worker = USER.FindWindowExW(None, hwnd, "WorkerW", None)
            if worker and window_pid(worker) == window_pid(shell):
                workers.append(worker)
        return True

    if not USER.EnumWindows(inspect, 0) or len(workers) != 1:
        raise DesktopUnavailable("Explorer's separate WorkerW wallpaper window was not identified.")
    return workers[0], None


def monitor_child_rect(parent, monitor):
    left, top, right, bottom = monitor
    origin = wt.POINT(left, top)
    width, height = right - left, bottom - top
    bounds = wt.RECT()
    if not USER.ScreenToClient(parent, ct.byref(origin)) or not USER.GetClientRect(
        parent, ct.byref(bounds)
    ):
        raise ct.WinError(ct.get_last_error())
    if (
        width < 1
        or height < 1
        or origin.x < bounds.left
        or origin.y < bounds.top
        or origin.x + width > bounds.right
        or origin.y + height > bounds.bottom
    ):
        raise DesktopUnavailable(f"Explorer's wallpaper window does not cover monitor {monitor}.")
    return origin.x, origin.y, width, height


@dataclass(frozen=True)
class DesktopLayout:
    shell: int
    shell_pid: int
    parent: int
    icons: int | None
    monitors: tuple
    child_rects: tuple


def read_desktop_layout(multi_monitor, *, request=False):
    shell = USER.GetShellWindow()
    try:
        parent, icons = desktop_layer(shell, request=False)
    except DesktopUnavailable:
        if not request:
            raise
        parent, icons = desktop_layer(shell, request=True)
    monitors = tuple(desktop_monitors(multi_monitor))
    if not 1 <= len(monitors) <= MAX_TILES:
        raise DesktopUnavailable(
            f"The wallpaper requires between 1 and {MAX_TILES} active monitors."
        )
    return DesktopLayout(
        shell,
        window_pid(shell),
        parent,
        icons,
        monitors,
        tuple(monitor_child_rect(parent, monitor) for monitor in monitors),
    )


def layout_changed(layout, revision, power, multi_monitor):
    if power.layout_revision != revision:
        return True
    try:
        return read_desktop_layout(multi_monitor) != layout
    except (DesktopUnavailable, OSError):
        return True


def wait_for_desktop(power, stop, multi_monitor, deadline):
    previous = None
    waiting_for = None
    while time.monotonic() < deadline and not stop.poll():
        reason = power.pause_reason()
        if not reason:
            try:
                layout = read_desktop_layout(multi_monitor, request=True)
            except (DesktopUnavailable, OSError) as exc:
                reason = str(exc)
            else:
                current = (layout, power.layout_revision)
                now = time.monotonic()
                if current != previous:
                    previous, stable_since = current, now
                elif now - stable_since >= DESKTOP_SETTLE_SECONDS:
                    if now < deadline and not stop.poll():
                        return current
                    return None
        if reason:
            previous = None
            if reason != waiting_for:
                print(f"[wallpaper] waiting for desktop: {reason}", flush=True)
            waiting_for = reason
        time.sleep(min(DESKTOP_POLL_SECONDS, max(0, deadline - time.monotonic())))
    return None


class WallpaperWindow(saver.GDIWindow):
    def __init__(self, *, insert_after, tile_index, geometry, aspect_path, brightness, **kwargs):
        super().__init__(preview_mode=True, **kwargs)
        self._class_name = "RetroNativeWallpaperWindow"
        self.insert_after = insert_after
        self.tile_index = tile_index
        self.geometry = geometry
        self.aspect_path = aspect_path
        self.aspect_reported = False
        self.layout_ready = False
        self.wallpaper_visible = False
        self.first_frame_submitted = False
        self.brightness_alpha = round(255 * (100 - brightness) / 100)

    def _prepare_window_geometry(self):
        geometry = super()._prepare_window_geometry()
        if geometry is None:
            return None
        x, y, width, height, style, extended, parent = geometry
        style = (style & ~saver.WS_VISIBLE) | WS_DISABLED
        extended |= WS_EX_NOACTIVATE
        if self.insert_after:
            extended |= WS_EX_LAYERED
        return x, y, width, height, style, extended, parent

    def _show_created_window(self):
        # Keep the tile hidden until the first game frame is ready to publish.
        if self.insert_after and not USER.SetLayeredWindowAttributes(self.hwnd, 0, 255, LWA_ALPHA):
            raise ct.WinError(ct.get_last_error())

    def begin_composite(self):
        if self.aspect_reported and self.geometry.rectangle(self.tile_index) is not None:
            resize_tile(saver, self, self.geometry, self.tile_index)
            self.layout_ready = True
        super().begin_composite()

    def draw_frame_to_rect(
        self, frame_bytes, src_w, src_h, src_pitch, pixel_format, display_aspect, *rect, **kwargs
    ):
        aspect = (
            display_aspect
            if math.isfinite(display_aspect) and display_aspect > 0
            else src_w / src_h
        )
        if not self.aspect_reported:
            temporary = self.aspect_path.with_suffix(".tmp")
            temporary.write_text(str(aspect), encoding="ascii")
            temporary.replace(self.aspect_path)
            self.aspect_reported = True
        if self.layout_ready:
            super().draw_frame_to_rect(
                frame_bytes, src_w, src_h, src_pitch, pixel_format, aspect, *rect, **kwargs
            )

    def _fit_inside(self, src_w, src_h, display_aspect, x, y, w, h):
        return cover_wallpaper_cell(display_aspect, x, y, w, h)

    def present(self):
        if not self.layout_ready:
            return
        if self.brightness_alpha:
            self.draw_fade_black(self.brightness_alpha)
        if not self.wallpaper_visible:
            flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
            if not USER.SetWindowPos(self.hwnd, self.insert_after, 0, 0, 0, 0, flags):
                raise ct.WinError(ct.get_last_error())
            self.wallpaper_visible = True
        # Explorer's layered children need redirection enabled before painting
        # and an update region after being shown. Keep that backing image when
        # the game pauses so no emulated frame is needed to repaint.
        USER.InvalidateRect(self.hwnd, None, False)

    def _proc(self, hwnd, msg, wparam, lparam):
        if msg == saver.WM_PAINT and self.wallpaper_visible:
            paint = PaintStruct()
            dc = USER.BeginPaint(hwnd, ct.byref(paint))
            if dc:
                try:
                    rect = paint.bounds
                    if rect.right > rect.left and rect.bottom > rect.top and self.mem_dc:
                        if saver.gdi32.BitBlt(
                            dc,
                            rect.left,
                            rect.top,
                            rect.right - rect.left,
                            rect.bottom - rect.top,
                            self.mem_dc,
                            rect.left,
                            rect.top,
                            saver.SRCCOPY,
                        ):
                            self._frame_submitted()
                finally:
                    USER.EndPaint(hwnd, ct.byref(paint))
            return 0
        return super()._proc(hwnd, msg, wparam, lparam)

    def _frame_submitted(self):
        from startup_timing import presented

        presented(self, getattr(self, "_startup_pending_present", ()))
        self._startup_pending_present = []
        if not self.first_frame_submitted:
            self.first_frame_submitted = True
            sys.stdout.write(
                f"[wallpaper] tile={self.tile_index + 1} first frame shown hwnd={self.hwnd}\n"
            )
            sys.stdout.flush()


def worker(spec_path):
    # Keep the same DPI context for the geometry calculated by the owner.
    USER.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    geometry = Geometry(spec["wallpaper_geometry"])
    active = None
    visible = None

    def create_window(**kwargs):
        return WallpaperWindow(
            insert_after=spec["insert_after"],
            tile_index=spec["index"],
            geometry=geometry,
            aspect_path=spec_path.with_suffix(".aspect"),
            brightness=spec["brightness"],
            **kwargs,
        )

    def wait_until_active(win, present_frame=None):
        waited = False
        while True:
            waiting_for = active
            status = KERNEL.WaitForSingleObject(waiting_for, 0)
            # Allow a covered tile to measure its first frame so it cannot block
            # layout on a different monitor. Sleep before the next emulated frame.
            if status == 0 and win.aspect_reported:
                waiting_for = visible
                status = KERNEL.WaitForSingleObject(waiting_for, 0)
            if status == 0:
                return waited
            if status != WAIT_TIMEOUT:
                raise ct.WinError(ct.get_last_error())
            waited = True
            win.pump()
            if win.should_close or not USER.IsWindow(spec["parent"]):
                saver.hard_exit_process(0)
            if waiting_for == visible and present_frame is not None:
                # Layout may arrive after the first frame put this tile to sleep.
                # Present the cached frame without calling the emulation core.
                rect = geometry.rectangle(win.tile_index)
                if rect is not None and (
                    not win.wallpaper_visible or rect != tuple(win.embedded_rect)
                ):
                    present_frame()
            if KERNEL.WaitForSingleObject(waiting_for, 50) not in (0, WAIT_TIMEOUT):
                raise ct.WinError(ct.get_last_error())

    try:
        active = KERNEL.OpenEventW(SYNCHRONIZE, False, spec["playback_event"])
        if not active:
            raise RuntimeError("Could not open the wallpaper playback event.")
        visible = KERNEL.OpenEventW(SYNCHRONIZE, False, spec["visibility_event"])
        if not visible:
            raise RuntimeError("Could not open the wallpaper visibility event.")
        with wallpaper_logging(spec.get("log")):
            run_slot(
                saver, spec_path, window_factory=create_window, wait_until_active=wait_until_active
            )
    finally:
        if active:
            KERNEL.CloseHandle(active)
        if visible:
            KERNEL.CloseHandle(visible)
        geometry.close()


def confirm_stop(approved):
    # Keep the confirmation on its own thread so the owner can still supervise
    # the workers and honor an automatic stop while the dialog is open.
    response = USER.MessageBoxW(
        None,
        "動く壁紙を停止して、元の壁紙に戻しますか？",
        STOP_DIALOG_TITLE,
        MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2 | MB_SETFOREGROUND,
    )
    if response == IDYES:
        approved.set()
    elif response == 0:
        print(
            f"[wallpaper] could not show stop confirmation (Win32 error "
            f"{ct.get_last_error()}); continuing",
            file=sys.stderr,
            flush=True,
        )


class WallpaperControls:
    def __init__(self, profile):
        self.profile = profile
        self.commands = SimpleQueue()
        self.settings_process = None
        self.reload_requested = False
        self.shuffle_requested = False
        self.lists_requested = False
        self.requested = False
        self.approved = threading.Event()
        self.dialog = None

    def request(self, _signum, _frame):
        self.requested = True

    def dialog_open(self):
        return self.dialog is not None and self.dialog.is_alive()

    def open_settings(self):
        if self.settings_process is not None and self.settings_process.poll() is None:
            pid = self.settings_process.pid

            @WINDOW_ENUM
            def activate(hwnd, _):
                if window_pid(hwnd) != pid or not USER.IsWindowVisible(hwnd):
                    return True
                if USER.IsIconic(hwnd):
                    USER.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
                USER.SetForegroundWindow(hwnd)
                return False

            USER.EnumWindows(activate, 0)
            return
        executable = Path(sys.executable)
        if getattr(sys, "frozen", False):
            command = [str(executable.with_name("RetroNativeWallpaperSettings.exe"))]
        else:
            command = [str(executable), str(Path(__file__).with_name("wallpaper_settings.py"))]
        try:
            self.settings_process = subprocess.Popen(
                [*command, "--profile", str(self.profile)],
                cwd=self.profile,
                env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError as exc:
            from ui_text import tr

            self.report_error(tr("設定画面を開けませんでした。"), exc)

    @staticmethod
    def report_error(message, exc):
        threading.Thread(
            target=USER.MessageBoxW,
            args=(
                None,
                f"{message}\n\n{exc}",
                "RetroNativeWallpaper",
                MB_ICONERROR | MB_SETFOREGROUND,
            ),
            daemon=True,
        ).start()

    def poll(self):
        while not self.approved.is_set():
            try:
                command = self.commands.get_nowait()
            except Empty:
                break
            if command == "stop":
                self.requested = True
            elif command == "reload":
                self.reload_requested = True
            elif command == "shuffle":
                self.shuffle_requested = True
            elif command == "lists":
                self.lists_requested = True
            elif command == "settings":
                self.open_settings()
        if self.requested and not self.approved.is_set():
            self.requested = False
            if not self.dialog_open():
                self.dialog = threading.Thread(
                    target=confirm_stop, args=(self.approved,), daemon=True
                )
                self.dialog.start()
        return self.approved.is_set()

    def take_reload(self):
        if self.dialog_open():
            return False
        requested, self.reload_requested = self.reload_requested, False
        return requested

    def take_lists(self):
        if self.dialog_open():
            return False
        requested, self.lists_requested = self.lists_requested, False
        return requested

    def take_shuffle(self):
        if self.dialog_open():
            return False
        requested, self.shuffle_requested = self.shuffle_requested, False
        return requested


def wallpaper_title_key(system, rom):
    # Ignore common filename metadata, such as region and revision tags.
    title = rom.stem.split(" (", 1)[0].split(" [", 1)[0]
    return system["id"], title.casefold()


def wallpaper_rotation_pick(catalog, playing, failed_roms):
    used = {rom for _, rom in playing} | failed_roms
    titles = {wallpaper_title_key(system, rom) for system, rom in playing}
    candidates = [
        (system, rom)
        for system, rom in catalog
        if rom not in used and wallpaper_title_key(system, rom) not in titles
    ]
    return random.choice(candidates) if candidates else None


def wallpaper_shuffle_candidates(catalog, playing, failed_roms):
    used = {rom for _, rom in playing}
    titles = {wallpaper_title_key(system, rom) for system, rom in playing}
    candidates = list(catalog)
    random.shuffle(candidates)
    for system, rom in candidates:
        title = wallpaper_title_key(system, rom)
        if rom in used or rom in failed_roms or title in titles:
            continue
        used.add(rom)
        titles.add(title)
        yield system, rom


def wallpaper_fill_candidates(games, limit, scanned, lists):
    systems = {system["_config_path"]: system for system, _ in games if system.get("rom_dir")}
    seen = {wallpaper_title_key(system, rom) for system, rom in games}
    used_paths = {rom for _, rom in games}
    catalogs = [
        scanned[key]
        if key in scanned
        else lists.catalog_games(
            system, sorted(scan_roms(system), key=lambda path: str(path).casefold())
        )
        for key, system in systems.items()
    ]
    extras = []
    for group in zip_longest(*catalogs):
        for game in group:
            if game is None:
                continue
            system, rom = game
            title = wallpaper_title_key(system, rom)
            if title in seen:
                continue
            path = rom.resolve()
            if path in used_paths:
                continue
            seen.add(title)
            used_paths.add(path)
            extras.append((system, path))
            if len(extras) == limit:
                return extras
    return extras


@contextmanager
def wallpaper_logging(path):
    if not path:
        yield
        return
    with Path(path).open("a", encoding="utf-8", buffering=1) as log:
        stdout, stderr = sys.stdout, sys.stderr
        sys.stdout = _DiagnosticStream(stdout, log, "OUT")
        sys.stderr = _DiagnosticStream(stderr, log, "ERR")
        try:
            yield
        finally:
            sys.stdout, sys.stderr = stdout, stderr


def display_settings(config):
    from settings_store import FIELDS

    values = (
        ("independent_max_fps", 30),
        ("tile_rows", 0),
        ("max_slots_per_monitor", MAX_TILES),
        ("wallpaper_brightness", 100),
        ("wallpaper_pause_when_covered", True),
    )
    return [FIELDS[(key,)].parse(config.get(key, default)) for key, default in values]


def wallpaper_cycle_settings(config):
    from settings_store import FIELDS, get_value

    enabled = FIELDS[("cycle_enabled",)].parse(config.get("cycle_enabled", False))
    values = {"cycle_enabled": enabled}
    if enabled:
        for name in ("cycle_seconds", "independent_jitter_seconds"):
            field = FIELDS[(name,)]
            values[name] = field.parse(get_value(config, field))
    return values


def run_wallpaper(
    games,
    deadline,
    profile,
    config,
    scanned,
    log_path,
    reload_settings,
    power,
    stop,
    layout,
    revision,
    *,
    first_layout,
):
    parent, icons = layout.parent, layout.icons
    multi_monitor = bool(config.get("multi_monitor", True))
    monitors, child_rects = layout.monitors, layout.child_rects
    console = bool(KERNEL.GetConsoleWindow())
    worker_flags = subprocess.CREATE_NEW_PROCESS_GROUP if console else subprocess.CREATE_NO_WINDOW
    sizes = [(width, height) for _, _, width, height in child_rects]
    fps, rows, cap, brightness, pause_when_covered = display_settings(config)
    cycle = wallpaper_cycle_settings(config)
    fixed_roms = {rom for _, rom in games} if not scanned else set()
    rules = PlaybackRules.from_config(config)
    state = (
        WindowsPlaybackState(USER, KERNEL)
        if rules.desktop_only or rules.apps or rules.battery or rules.remote
        else None
    )
    grid_settings = {"max_rows": min(rows or 4, 4), "per_monitor": cap}
    capacity = cap * len(monitors)
    if len(games) > capacity:
        if not scanned:
            if first_layout:
                raise ValueError(
                    "The requested ROM count exceeds max_slots_per_monitor across these displays."
                )
            print(
                f"[wallpaper] showing {capacity} of {len(games)} requested ROMs on the current displays",
                flush=True,
            )
        games = games[:capacity]
    job = saver._create_worker_job_object()
    if not job:
        raise RuntimeError("Could not create the wallpaper worker Job.")
    workspace = None
    workers = []
    pending_worker = None
    list_dialog = None
    geometry = None
    active = None
    tile_events = []
    try:
        workspace = WorkerWorkspace()
        geometry = Geometry()
        playback_event = f"Local\\RNSWallpaperPlayback_{uuid.uuid4().hex}"
        active = KERNEL.CreateEventW(None, True, False, playback_event)
        if not active:
            raise RuntimeError("Could not create the wallpaper playback event.")
        session_reason = power.pause_reason()
        rule_reason, focused_monitor = (
            rules.sample(state, layout)
            if state is not None and not session_reason
            else (None, None)
        )
        pause_reason = session_reason or rule_reason
        paused_at = time.monotonic() if pause_reason else None
        if not pause_reason and not KERNEL.SetEvent(active):
            raise RuntimeError("Could not start wallpaper playback.")
        cfg = dict(
            config,
            fade_enabled=False,
            independent_max_fps=fps,
            save_dir=str(profile / "save"),
            overlay={"enabled": False, **config.get("overlay", {})},
        )
        cfg.update(cycle)
        for key in ("system_dir", "assets_dir"):
            if cfg.get(key):
                cfg[key] = str((profile / cfg[key]).resolve())
        aspect_paths = []
        game_by_tile = []
        launch_deadlines = []
        rotation_paths = []
        rotation_catalogs = {}
        rotation_lists = None
        replacing = None
        shuffle_tiles = []
        shuffle_candidates = iter(())
        next_rotation = 0.0
        startup_timeout = max(1, float(config.get("worker_start_hang_timeout_seconds", 45)))
        failed = set()
        failed_roms = set()
        tile_indices = [[] for _ in monitors]
        visibility = DesktopVisibility(USER, WINDOW_ENUM) if pause_when_covered else None
        paused_monitors = {}

        def set_visibility(handle, obscured):
            update = KERNEL.ResetEvent if obscured else KERNEL.SetEvent
            if not update(handle):
                raise ct.WinError(ct.get_last_error())

        def refresh_monitor_pauses():
            nonlocal paused_monitors
            current = {}
            if visibility is not None:
                current = dict.fromkeys(
                    visibility.covered(monitors, {layout.shell, parent, icons, power.hwnd}),
                    "covered",
                )
            if focused_monitor is not None:
                current.setdefault(focused_monitor, "foreground window")
            for monitor_index in sorted(current.keys() ^ paused_monitors.keys()):
                obscured = monitor_index in current
                for index in tile_indices[monitor_index]:
                    set_visibility(tile_events[index], obscured)
                change = (
                    f"paused: {current[monitor_index]}"
                    if obscured
                    else "resumed: uncovered"
                    if paused_monitors[monitor_index] == "covered"
                    else "resumed: desktop visible"
                )
                print(f"[wallpaper] monitor={monitor_index + 1} {change}", flush=True)
            paused_monitors = current

        track_monitors = visibility is not None or rules.desktop_only
        if track_monitors and not pause_reason:
            refresh_monitor_pauses()

        def launch(system, rom, monitor_index, *, index=None):
            nonlocal pending_worker
            reuse = index is not None
            if not reuse:
                index = len(workers)
            spec_path = workspace.path / f"tile-{index + 1}.json"
            gate = spec_path.with_suffix(".start")
            aspect_path = spec_path.with_suffix(".aspect")
            rotation_path = spec_path.with_suffix(".rotate")
            x, y, _, _ = child_rects[monitor_index]
            visibility_event = f"{playback_event}_Tile{index + 1}"
            if reuse:
                for path in (gate, aspect_path, rotation_path):
                    path.unlink(missing_ok=True)
                set_visibility(tile_events[index], monitor_index in paused_monitors)
            else:
                tile_event = KERNEL.CreateEventW(
                    None, True, monitor_index not in paused_monitors, visibility_event
                )
                if not tile_event:
                    raise ct.WinError(ct.get_last_error())
                tile_events.append(tile_event)
            rotate = bool(
                cycle["cycle_enabled"] and rom not in fixed_roms and system.get("rom_dir")
            )
            spec = dict(
                system=system,
                rom=str(rom),
                index=index,
                cfg=dict(cfg, cycle_enabled=rotate),
                parent=parent,
                insert_after=icons,
                rect=(x, y, 1, 1),
                wallpaper_geometry=geometry.tag,
                title=rom.stem,
                log=log_path,
                brightness=brightness,
                playback_event=playback_event,
                visibility_event=visibility_event,
                duration=duration_seconds(cfg, system=system) if rotate else 0,
                rotation_due=str(rotation_path) if rotate else None,
                gate=str(gate),
                hide_cursor=False,
                content_dir=str(workspace.path),
            )
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            command = [sys.executable]
            if not getattr(sys, "frozen", False):
                command.extend(("-u", str(Path(__file__).resolve())))
            command.extend(("--worker", str(spec_path)))
            pending_worker = subprocess.Popen(command, creationflags=worker_flags)
            if not saver._assign_worker_to_job(job, pending_worker):
                raise RuntimeError(f"Could not assign wallpaper tile {index + 1} to its Job.")
            if reuse:
                workers[index] = pending_worker
                game_by_tile[index] = (system, rom)
                launch_deadlines[index] = time.monotonic() + startup_timeout
            else:
                workers.append(pending_worker)
                aspect_paths.append(aspect_path)
                rotation_paths.append(rotation_path)
                game_by_tile.append((system, rom))
                launch_deadlines.append(time.monotonic() + startup_timeout)
                tile_indices[monitor_index].append(index)
            pending_worker = None
            gate.touch()  # The core starts only after its worker belongs to the Job.

        def rotation_catalog(system):
            nonlocal rotation_lists
            key = system["_config_path"]
            if key not in rotation_catalogs:
                catalog = scanned.get(key)
                if catalog is None:
                    if rotation_lists is None:
                        rotation_lists = WallpaperLists(profile)
                    catalog = rotation_lists.catalog_games(system, scan_roms(system))
                rotation_catalogs[key] = [(machine, rom.resolve()) for machine, rom in catalog]
            return rotation_catalogs[key]

        seeds_per_monitor, extra_seeds = divmod(len(games), len(monitors))
        start = 0
        for monitor_index in range(len(monitors)):
            end = start + seeds_per_monitor + (monitor_index < extra_seeds)
            for system, rom in games[start:end]:
                launch(system, rom, monitor_index)
            start = end
        print(
            f"[wallpaper] monitors={list(monitors)} shell_pid={layout.shell_pid} parent={parent} icon_layer={icons}; "
            f"brightness={brightness}%; Ctrl+C confirms stop; Ctrl+Alt+Shift+R reloads settings and systems; "
            "Ctrl+Alt+Shift+L opens ROM lists",
            flush=True,
        )
        if pause_reason:
            print(f"[wallpaper] paused: {pause_reason}", flush=True)
        next_monitor_check = time.monotonic() + DESKTOP_POLL_SECONDS
        layout_published = False
        grids = None
        while time.monotonic() < deadline and not stop.poll():
            previous_session_reason = session_reason
            session_reason = power.pause_reason()
            now = time.monotonic()
            check_monitors = now >= next_monitor_check
            if power.layout_revision != revision or check_monitors or not USER.IsWindow(parent):
                if layout_changed(layout, revision, power, multi_monitor):
                    print("[wallpaper] desktop layout changed; rebuilding wallpaper", flush=True)
                    return REBUILD_DESKTOP
                next_monitor_check = now + DESKTOP_POLL_SECONDS
            if (
                state is not None
                and not session_reason
                and (check_monitors or previous_session_reason)
            ):
                rule_reason, focused_monitor = rules.sample(state, layout)
            reason = session_reason or rule_reason
            if track_monitors and not reason and (check_monitors or pause_reason):
                refresh_monitor_pauses()
            if reason != pause_reason:
                update = KERNEL.ResetEvent if reason else KERNEL.SetEvent
                if not update(active):
                    raise RuntimeError("Could not change the wallpaper playback state.")
                print(f"[wallpaper] {'paused: ' + reason if reason else 'resumed'}", flush=True)
                if reason and paused_at is None:
                    paused_at = time.monotonic()
                elif not reason and paused_at is not None:
                    delay = time.monotonic() - paused_at
                    launch_deadlines[:] = [deadline + delay for deadline in launch_deadlines]
                    paused_at = None
                pause_reason = reason
            if list_dialog is not None:
                list_dialog.pump()
                if list_dialog.closed:
                    list_dialog = None
            if stop.take_reload():
                try:
                    updated = reload_settings()
                except (OSError, RuntimeError, ValueError, TypeError, KeyError) as exc:
                    print(f"[wallpaper] reload failed; continuing: {exc}", flush=True)
                    from ui_text import tr

                    stop.report_error(tr("設定を読み込めません"), exc)
                else:
                    print("[wallpaper] reloading settings and system selection", flush=True)
                    return updated
            if not session_reason and layout_published and stop.take_lists():
                if list_dialog is None:
                    visible = [
                        game_by_tile[index]
                        for index, proc in enumerate(workers)
                        if proc.poll() is None and aspect_paths[index].is_file()
                    ]
                    try:
                        list_dialog = WallpaperListDialog(profile, visible)
                    except (OSError, RuntimeError, ValueError) as exc:
                        print(f"[wallpaper] could not open ROM lists: {exc}", flush=True)
                else:
                    list_dialog.root.lift()
                    list_dialog.root.focus_force()
            if pause_reason:
                time.sleep(0.1)
                continue
            now = time.monotonic()
            for index, proc in enumerate(workers):
                status = proc.poll()
                if (
                    status is None
                    and not layout_published
                    and now >= launch_deadlines[index]
                    and not aspect_paths[index].is_file()
                ):
                    proc.kill()
                    proc.wait(timeout=5)
                    status = "first-frame timeout"
                if status is not None and index not in failed:
                    power.pump()
                    if layout_changed(layout, revision, power, multi_monitor):
                        print(
                            "[wallpaper] desktop layout changed; rebuilding wallpaper", flush=True
                        )
                        return REBUILD_DESKTOP
                    system, rom = game_by_tile[index]
                    failed_roms.add(rom)
                    if replacing is not None and replacing[0] == index:
                        _, monitor_index, previous, manual = replacing
                        print(
                            f"[wallpaper] rotation failed for tile {index + 1} / {rom.name}; "
                            f"restoring {previous[1].name} (code {status})",
                            flush=True,
                        )
                        launch(*previous, monitor_index, index=index)
                        if manual:
                            shuffle_tiles.append(index)
                        replacing = None
                        continue
                    if not scanned:
                        raise RuntimeError(f"Wallpaper tile {index + 1} exited (code {status}).")
                    failed.add(index)
                    for indices in tile_indices:
                        if index in indices:
                            indices.remove(index)
                            break
                    print(
                        f"[wallpaper] skipped {system['id']} / {rom.name} (code {status})",
                        flush=True,
                    )
                    layout_published = False
            living = [index for index in range(len(workers)) if index not in failed]
            if not living:
                raise RuntimeError("No enabled game could be started.")
            if not layout_published and all(aspect_paths[index].is_file() for index in living):
                aspects = {
                    index: float(aspect_paths[index].read_text(encoding="ascii"))
                    for index in living
                }
                if grids is None:
                    seed_aspects = [
                        [aspects[index] for index in indices] for indices in tile_indices
                    ]
                    limit = MAX_TILES - len(failed)
                    grids = wallpaper_grids(sizes, seed_aspects, limit, **grid_settings)
                    wanted = sum(columns * rows for columns, rows in grids)
                    if wanted > len(living):
                        extras = wallpaper_fill_candidates(
                            games, wanted - len(living), scanned, WallpaperLists(profile)
                        )
                        available = len(living) + len(extras)
                        if available < len(monitors):
                            # With fewer titles than displays, reuse titles only
                            # for the otherwise empty monitors.
                            extras.extend([game_by_tile[living[0]]] * (len(monitors) - available))
                            available = len(monitors)
                        if available < wanted:
                            grids = wallpaper_grids(sizes, seed_aspects, available, **grid_settings)
                        candidates = iter(extras)
                        for monitor_index, (columns, rows) in enumerate(grids):
                            missing = columns * rows - len(tile_indices[monitor_index])
                            for _ in range(missing):
                                system, rom = next(candidates)
                                launch(system, rom, monitor_index)
                    if len(workers) - len(failed) > len(aspects):
                        continue  # Wait for the extra games before sizing the cells.
                for monitor_index, indices in enumerate(tile_indices):
                    if not indices:
                        donor = max(tile_indices, key=len)
                        if len(donor) > 1:
                            moved = donor.pop()
                            indices.append(moved)
                            set_visibility(tile_events[moved], monitor_index in paused_monitors)
                        elif len(workers) < MAX_TILES:
                            system, rom = game_by_tile[living[0]]
                            launch(system, rom, monitor_index)
                if len(workers) - len(failed) > len(aspects):
                    continue
                rects = [(0, 0, 1, 1)] * len(workers)
                for monitor_index, (columns, rows) in enumerate(grids):
                    x, y, width, height = child_rects[monitor_index]
                    indices = tile_indices[monitor_index]
                    if not indices:
                        continue
                    rows = min(rows, len(indices))
                    monitor_aspects = [aspects[index] for index in indices]
                    for index, (left, top, w, h) in zip(
                        indices,
                        build_wallpaper_slots(width, height, monitor_aspects, rows=rows),
                        strict=True,
                    ):
                        rects[index] = (x + left, y + top, w, h)
                    print(
                        f"[wallpaper] monitor={monitor_index + 1} size={width}x{height} "
                        f"grid={columns}x{rows} tiles={[index + 1 for index in indices]} "
                        f"aspects={[round(a, 3) for a in monitor_aspects]}",
                        flush=True,
                    )
                geometry.publish(rects)
                layout_published = True
                replacing = None
            if not layout_published:
                time.sleep(0.1)
                continue
            if stop.take_shuffle():
                playing = [game_by_tile[index] for index in living]
                shuffle_tiles = [
                    index for index in living if game_by_tile[index][1] not in fixed_roms
                ]
                random.shuffle(shuffle_tiles)
                if shuffle_tiles:
                    systems = (
                        [catalog[0][0] for catalog in scanned.values()]
                        if scanned
                        else [system for system, _ in playing if system.get("rom_dir")]
                    )
                    catalogs = {
                        system["_config_path"]: rotation_catalog(system) for system in systems
                    }
                    shuffle_candidates = wallpaper_shuffle_candidates(
                        (game for catalog in catalogs.values() for game in catalog),
                        playing,
                        failed_roms,
                    )
                    print(
                        f"[wallpaper] shuffle requested for {len(shuffle_tiles)} tiles", flush=True
                    )

            while shuffle_tiles and shuffle_tiles[-1] in failed:
                shuffle_tiles.pop()
            replacement = None
            manual = bool(shuffle_tiles)
            if manual:
                index = shuffle_tiles.pop()
                monitor_index = next(
                    i for i, indices in enumerate(tile_indices) if index in indices
                )
                replacement = next(shuffle_candidates, None)
                if replacement is None:
                    shuffle_tiles.clear()
                    print("[wallpaper] shuffle: no more unused titles", flush=True)
            elif cycle["cycle_enabled"] and now >= next_rotation:
                next_rotation = now + 1.0
                playing = [game_by_tile[index] for index in living]
                # Serve the longest-waiting tile first when several are due.
                due = sorted(
                    (rotation_paths[index].stat().st_mtime_ns, index, monitor_index)
                    for monitor_index, indices in enumerate(tile_indices)
                    if monitor_index not in paused_monitors
                    for index in indices
                    if rotation_paths[index].is_file()
                )
                for _, index, monitor_index in due:
                    system = game_by_tile[index][0]
                    replacement = wallpaper_rotation_pick(
                        rotation_catalog(system), playing, failed_roms
                    )
                    if replacement is not None:
                        break
            if replacement is not None:
                current = game_by_tile[index]
                replacing = (index, monitor_index, current, manual)
                print(
                    f"[wallpaper] rotating tile {index + 1}: {current[1].name} -> {replacement[1].name}",
                    flush=True,
                )
                workers[index].kill()
                workers[index].wait(timeout=5)
                launch(*replacement, monitor_index, index=index)
                layout_published = False
            time.sleep(0.1)
    finally:
        try:
            if workspace is not None:
                workspace.cleanup(
                    KERNEL, job, pending_worker, assigned=False, keep_locked_files=True
                )
        finally:
            try:
                close_job(KERNEL, job)
            finally:
                if geometry is not None:
                    geometry.close()
                if active:
                    KERNEL.CloseHandle(active)
                for handle in tile_events:
                    KERNEL.CloseHandle(handle)
                if list_dialog is not None:
                    list_dialog.close()


def setup_wallpaper_streams():
    """Reuse a terminal when launched from one, without allocating a console on the desktop."""
    if not getattr(sys, "frozen", False):
        return
    if sys.argv[1:2] != ["--worker"]:
        KERNEL.AttachConsole(-1)  # ATTACH_PARENT_PROCESS
    # PyInstaller's windowed bootloader may leave the standard streams unset.
    output = "CONOUT$" if KERNEL.GetConsoleWindow() else os.devnull
    if sys.stdout is None:
        sys.stdout = open(output, "w", encoding="utf-8", buffering=1)
    if sys.stderr is None:
        sys.stderr = open(output, "w", encoding="utf-8", buffering=1)


def main():
    setup_wallpaper_streams()
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        worker(Path(sys.argv[2]))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--version", action="version", version=f"RetroNativeWallpaper {APP_VERSION}"
    )
    parser.add_argument(
        "--profile", type=Path, default=default_profile(), help="Wallpaper settings folder"
    )
    parser.add_argument(
        "--system-config",
        default=[],
        type=Path,
        action="append",
        help="One shared system JSON or one per ROM in the same order",
    )
    parser.add_argument(
        "--rom",
        default=[],
        type=Path,
        action="append",
        help="Specify games to keep in the layout; empty cells use the same systems",
    )
    parser.add_argument("--seconds", type=float, help="Stop automatically after this many seconds")
    args = parser.parse_args()
    if args.seconds is not None and (not math.isfinite(args.seconds) or args.seconds <= 0):
        parser.error("--seconds must be a finite positive number")
    instance = create_mutex(None, False, "Local\\RetroNativeWallpaper.Supervisor")
    if not instance:
        raise ct.WinError(ct.get_last_error())
    duplicate = ct.get_last_error() == ERROR_ALREADY_EXISTS
    try:
        if duplicate:
            from ui_text import tr

            print(f"[wallpaper] {tr('壁紙はすでに起動しています。')}", file=sys.stderr, flush=True)
            return
        supervise(args)
    finally:
        KERNEL.CloseHandle(instance)


def supervise(args):
    profile = args.profile.resolve()
    config_path = initialize_profile(profile)
    from ui_text import configure

    def reload_settings():
        config = load_config(config_path)
        display_settings(config)
        wallpaper_cycle_settings(config)
        PlaybackRules.from_config(config)
        if not isinstance(config.get("overlay", {}), dict):
            raise ValueError("overlay must be a JSON object.")
        games, scanned = configured_games(profile, config, args.system_config, args.rom, MAX_TILES)
        return config, games, scanned

    settings = reload_settings()
    deadline = time.monotonic() + args.seconds if args.seconds is not None else math.inf
    USER.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    stop = WallpaperControls(profile)
    power = WallpaperPowerWindow(stop.commands)
    configure(settings[0])
    tray = WallpaperTrayWindow(stop.commands)
    previous_handler = signal.signal(signal.SIGINT, stop.request)
    first_layout = True
    try:
        print(f"[wallpaper] RetroNativeWallpaper {APP_VERSION}", flush=True)
        power.create()
        tray.thread.start()
        while settings is not None and time.monotonic() < deadline and not stop.poll():
            config, games, scanned = settings
            configure(config)
            log_path = None
            if config.get("log_output_enabled") is True:
                logs = profile_path(profile, "logs")
                logs.mkdir(exist_ok=True)
                log_path = str(logs / f"wallpaper-{os.getpid()}-{time.time_ns()}.log")
            with wallpaper_logging(log_path):
                if first_layout:
                    for hotkey_id in WALLPAPER_HOTKEYS.keys() - power.registered_hotkeys:
                        key, action = WALLPAPER_HOTKEYS[hotkey_id]
                        print(
                            f"[wallpaper] could not register Ctrl+Alt+Shift+{key} ({action})",
                            file=sys.stderr,
                            flush=True,
                        )
                attachment = wait_for_desktop(
                    power, stop, bool(config.get("multi_monitor", True)), deadline
                )
                if attachment is None:
                    print("[wallpaper] stopped", flush=True)
                    break
                outcome = run_wallpaper(
                    games,
                    deadline,
                    profile,
                    config,
                    scanned,
                    log_path,
                    reload_settings,
                    power,
                    stop,
                    *attachment,
                    first_layout=first_layout,
                )
                first_layout = False
                if outcome is not REBUILD_DESKTOP:
                    settings = outcome
                if outcome is None:
                    print("[wallpaper] stopped", flush=True)
    finally:
        try:
            if tray.thread.ident is not None:
                tray.stop()
        finally:
            try:
                power.close()
            finally:
                signal.signal(signal.SIGINT, previous_handler)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if "--worker" in sys.argv[1:2]:
            import traceback

            traceback.print_exc()
            saver.hard_exit_process(1)
        if getattr(sys, "frozen", False) and len(sys.argv) == 1:
            USER.MessageBoxW(
                None,
                f"{exc}\n\n設定は RetroNativeWallpaperSettings.exe で確認できます。",
                "RetroNativeWallpaper",
                MB_ICONERROR | MB_SETFOREGROUND,
            )
        sys.exit(f"[wallpaper] {exc}")
