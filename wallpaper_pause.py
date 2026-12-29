"""Optional playback rules based on the foreground application and Windows session."""

import ctypes as ct
from ctypes import wintypes as wt
from dataclasses import dataclass
from pathlib import PureWindowsPath

from settings_store import (
    WALLPAPER_DESKTOP_ONLY,
    WALLPAPER_FOREGROUND_APPS,
    WALLPAPER_PAUSE_APPS,
    WALLPAPER_PAUSE_BATTERY,
    WALLPAPER_PAUSE_REMOTE,
    get_value,
)
from wallpaper_visibility import MonitorInfo, dimensions


@dataclass(frozen=True)
class PlaybackRules:
    desktop_only: bool
    battery: bool
    remote: bool
    apps: frozenset[str]

    @classmethod
    def from_config(cls, config):
        desktop, battery, remote, use_apps, names = (
            field.parse(get_value(config, field))
            for field in (
                WALLPAPER_DESKTOP_ONLY,
                WALLPAPER_PAUSE_BATTERY,
                WALLPAPER_PAUSE_REMOTE,
                WALLPAPER_PAUSE_APPS,
                WALLPAPER_FOREGROUND_APPS,
            )
        )
        return cls(
            desktop, battery, remote, frozenset(name.casefold() for name in names if use_apps)
        )

    def sample(self, state, layout):
        """Return the session-wide reason and the focused wallpaper monitor index."""
        if self.battery and state.on_battery():
            return "battery power", None
        if self.remote and state.in_remote_session():
            return "remote desktop", None
        if self.desktop_only or self.apps:
            foreground = state.foreground()
            if foreground and not state.is_desktop(foreground, layout):
                if self.apps:
                    name = state.process_name(foreground)
                    if name is not None and name.casefold() in self.apps:
                        return f"foreground application: {name}", None
                if self.desktop_only:
                    monitor = state.monitor_rect(foreground)
                    if monitor in layout.monitors:
                        return None, layout.monitors.index(monitor)
        return None, None


def apply_session_pause(reason, paused_at, launch_deadlines, active, kernel, monotonic):
    """Change the borrowed playback event and exclude paused time from startup deadlines.

    The supervisor owns the event and commits the new reason only on success.
    Changing one nonempty reason to another must not reset the pause start.
    """
    update = kernel.ResetEvent if reason else kernel.SetEvent
    if not update(active):
        raise RuntimeError("Could not change the wallpaper playback state.")
    print(f"[wallpaper] {'paused: ' + reason if reason else 'resumed'}", flush=True)
    if reason and paused_at is None:
        paused_at = monotonic()
    elif not reason and paused_at is not None:
        delay = monotonic() - paused_at
        launch_deadlines[:] = [deadline + delay for deadline in launch_deadlines]
        paused_at = None
    return paused_at


def reconcile_monitor_pauses(current, paused_monitors, tile_indices, tile_events, set_visibility):
    """Apply only changed pause membership; the caller commits state after success."""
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


class PowerStatus(ct.Structure):
    _fields_ = [
        ("ac_line", wt.BYTE),
        ("battery_flag", wt.BYTE),
        ("battery_percent", wt.BYTE),
        ("energy_saver", wt.BYTE),
        ("battery_lifetime", wt.DWORD),
        ("battery_full_lifetime", wt.DWORD),
    ]


class WindowsPlaybackState:
    def __init__(self, user, kernel):
        self.user = user
        self.kernel = kernel
        self.wts = ct.WinDLL("wtsapi32", use_last_error=True)
        for library, name, result, parameters in (
            (user, "GetForegroundWindow", wt.HWND, []),
            (user, "GetSystemMetrics", ct.c_int, [ct.c_int]),
            (user, "IsIconic", wt.BOOL, [wt.HWND]),
            (user, "IsWindowVisible", wt.BOOL, [wt.HWND]),
            (user, "MonitorFromWindow", wt.HANDLE, [wt.HWND, wt.DWORD]),
            (user, "GetMonitorInfoW", wt.BOOL, [wt.HANDLE, ct.POINTER(MonitorInfo)]),
            (kernel, "GetSystemPowerStatus", wt.BOOL, [ct.POINTER(PowerStatus)]),
            (kernel, "OpenProcess", wt.HANDLE, [wt.DWORD, wt.BOOL, wt.DWORD]),
            (
                kernel,
                "QueryFullProcessImageNameW",
                wt.BOOL,
                [wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD)],
            ),
            (
                self.wts,
                "WTSQuerySessionInformationW",
                wt.BOOL,
                [wt.HANDLE, wt.DWORD, ct.c_int, ct.POINTER(ct.c_void_p), ct.POINTER(wt.DWORD)],
            ),
            (self.wts, "WTSFreeMemory", None, [ct.c_void_p]),
        ):
            function = getattr(library, name)
            function.restype, function.argtypes = result, parameters

    def on_battery(self):
        status = PowerStatus()
        return bool(self.kernel.GetSystemPowerStatus(ct.byref(status)) and status.ac_line == 0)

    def in_remote_session(self):
        data, size = ct.c_void_p(), wt.DWORD()
        # Query the protocol of this session, not an RDP client window on the desktop.
        if self.wts.WTSQuerySessionInformationW(
            None, 0xFFFFFFFF, 16, ct.byref(data), ct.byref(size)
        ):
            try:
                if data and size.value >= ct.sizeof(wt.USHORT):
                    return ct.cast(data, ct.POINTER(wt.USHORT)).contents.value == 2
            finally:
                self.wts.WTSFreeMemory(data)
        return bool(self.user.GetSystemMetrics(0x1000))  # SM_REMOTESESSION

    def foreground(self):
        window = self.user.GetForegroundWindow()
        # The shell can leave a minimized application as the foreground HWND.
        if window and self.user.IsWindowVisible(window) and not self.user.IsIconic(window):
            return window
        return None

    def window_pid(self, hwnd):
        pid = wt.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ct.byref(pid))
        return pid.value

    def is_desktop(self, hwnd, layout):
        if not hwnd or hwnd in (layout.shell, layout.parent, layout.icons):
            return True
        if self.window_pid(hwnd) != layout.shell_pid:
            return False
        name = ct.create_unicode_buffer(64)
        return bool(
            self.user.GetClassNameW(hwnd, name, len(name))
            and name.value
            in ("Progman", "WorkerW", "SHELLDLL_DefView", "Shell_TrayWnd", "Shell_SecondaryTrayWnd")
        )

    def process_name(self, hwnd):
        pid = self.window_pid(hwnd)
        handle = self.kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            path = ct.create_unicode_buffer(32768)
            length = wt.DWORD(len(path))
            if self.kernel.QueryFullProcessImageNameW(handle, 0, path, ct.byref(length)):
                return PureWindowsPath(path.value).name
        finally:
            self.kernel.CloseHandle(handle)
        return None

    def monitor_rect(self, hwnd):
        handle = self.user.MonitorFromWindow(hwnd, 0)  # MONITOR_DEFAULTTONULL
        info = MonitorInfo(size=ct.sizeof(MonitorInfo))
        if handle and self.user.GetMonitorInfoW(handle, ct.byref(info)):
            return dimensions(info.monitor)
        return None
