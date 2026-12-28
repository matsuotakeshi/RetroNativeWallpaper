"""Estimate which desktop work areas are covered by visible application windows."""

import ctypes as ct
from ctypes import wintypes as wt


def covered_area(bounds, windows):
    left, top, right, bottom = bounds
    clipped = []
    for x1, y1, x2, y2 in windows:
        x1, y1, x2, y2 = max(left, x1), max(top, y1), min(right, x2), min(bottom, y2)
        if x1 < x2 and y1 < y2:
            clipped.append((x1, y1, x2, y2))
    edges = sorted({x for x1, _, x2, _ in clipped for x in (x1, x2)})
    area = 0
    for start, end in zip(edges, edges[1:]):
        intervals = sorted((y1, y2) for x1, y1, x2, y2 in clipped if x1 <= start < x2)
        lower = top
        for y1, y2 in intervals:
            area += (end - start) * max(0, y2 - max(y1, lower))
            lower = max(lower, y2)
    return area


def covered_monitors(work_areas, windows):
    # Tolerate borders, rounded corners and thin gaps between snapped windows.
    return {
        index
        for index, bounds in enumerate(work_areas)
        if 100 * covered_area(bounds, windows)
        >= 95 * ((bounds[2] - bounds[0]) * (bounds[3] - bounds[1]))
    }


class MonitorInfo(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("monitor", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]


def dimensions(rect):
    return rect.left, rect.top, rect.right, rect.bottom


class DesktopVisibility:
    def __init__(self, user, enum_callback):
        self.user = user
        self.enum_callback = enum_callback
        self.attribute = ct.WinDLL("dwmapi").DwmGetWindowAttribute
        self.attribute.argtypes = [wt.HWND, wt.DWORD, ct.c_void_p, wt.DWORD]
        self.attribute.restype = wt.LONG
        for name, result, args in (
            ("MonitorFromRect", wt.HANDLE, [ct.POINTER(wt.RECT), wt.DWORD]),
            ("GetMonitorInfoW", wt.BOOL, [wt.HANDLE, ct.POINTER(MonitorInfo)]),
            ("IsIconic", wt.BOOL, [wt.HWND]),
            ("IsWindowVisible", wt.BOOL, [wt.HWND]),
            ("GetWindowRect", wt.BOOL, [wt.HWND, ct.POINTER(wt.RECT)]),
            (
                "GetLayeredWindowAttributes",
                wt.BOOL,
                [wt.HWND, ct.POINTER(wt.COLORREF), ct.POINTER(wt.BYTE), ct.POINTER(wt.DWORD)],
            ),
        ):
            function = getattr(user, name)
            function.restype, function.argtypes = result, args

    def work_area(self, monitor):
        bounds = wt.RECT(*monitor)
        handle = self.user.MonitorFromRect(ct.byref(bounds), 0)
        info = MonitorInfo(size=ct.sizeof(MonitorInfo))
        if handle and self.user.GetMonitorInfoW(handle, ct.byref(info)):
            work = dimensions(info.work)
            if work[0] < work[2] and work[1] < work[3]:
                return work
        return monitor

    def covered(self, monitors, excluded):
        windows = []

        @self.enum_callback
        def inspect(hwnd, _):
            if hwnd in excluded or not self.user.IsWindowVisible(hwnd) or self.user.IsIconic(hwnd):
                return True
            name = ct.create_unicode_buffer(64)
            if self.user.GetClassNameW(hwnd, name, len(name)) and name.value in {
                "Progman",
                "WorkerW",
                "Shell_TrayWnd",
                "Shell_SecondaryTrayWnd",
            }:
                return True
            cloaked = wt.DWORD()
            if (
                not self.attribute(hwnd, 14, ct.byref(cloaked), ct.sizeof(cloaked))
                and cloaked.value
            ):
                return True
            style = self.user.GetWindowLongW(hwnd, -20)
            if style & 0x00080000:  # WS_EX_LAYERED
                alpha, flags = wt.BYTE(), wt.DWORD()
                if (
                    not self.user.GetLayeredWindowAttributes(
                        hwnd, None, ct.byref(alpha), ct.byref(flags)
                    )
                    or flags.value & 1
                    or (flags.value & 2 and alpha.value < 255)
                ):
                    return True
            bounds = wt.RECT()
            if not self.attribute(
                hwnd, 9, ct.byref(bounds), ct.sizeof(bounds)
            ) or self.user.GetWindowRect(hwnd, ct.byref(bounds)):
                windows.append(dimensions(bounds))
            return True

        if not self.user.EnumWindows(inspect, 0):
            return set()
        return covered_monitors([self.work_area(monitor) for monitor in monitors], windows)
