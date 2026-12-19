"""Run one silent libretro title behind the primary desktop's icons."""

import argparse
import ctypes as ct
from ctypes import wintypes as wt
import json
import math
from pathlib import Path
import subprocess
import sys
import time

from desktop_launch import _object_name
from independent_slots import run_slot
from process_cleanup import close_job
from system_config import read_system_config
from worker_workspace import WorkerWorkspace


def load_saver():
    # The standalone CLI keeps its console even when saver logging is disabled.
    stdout, stderr = sys.stdout, sys.stderr
    try:
        import native_saver
        return native_saver
    finally:
        sys.stdout, sys.stderr = stdout, stderr


saver = load_saver()
USER = ct.WinDLL("user32", use_last_error=True)
KERNEL = saver.kernel32
WINDOW_ENUM = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
SIGNATURES = {
    "GetShellWindow": (wt.HWND,),
    "GetClassNameW": (ct.c_int, wt.HWND, wt.LPWSTR, ct.c_int),
    "FindWindowExW": (wt.HWND, wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR),
    "GetWindowLongW": (wt.LONG, wt.HWND, ct.c_int),
    "EnumWindows": (wt.BOOL, WINDOW_ENUM, wt.LPARAM),
    "SendMessageTimeoutW": (wt.LPARAM, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM,
                            wt.UINT, wt.UINT, ct.POINTER(ct.c_size_t)),
    "GetWindowThreadProcessId": (wt.DWORD, wt.HWND, ct.POINTER(wt.DWORD)),
    "ScreenToClient": (wt.BOOL, wt.HWND, ct.POINTER(wt.POINT)),
    "GetClientRect": (wt.BOOL, wt.HWND, ct.POINTER(wt.RECT)),
    "IsWindow": (wt.BOOL, wt.HWND),
    "SetWindowPos": (wt.BOOL, wt.HWND, wt.HWND, ct.c_int, ct.c_int,
                     ct.c_int, ct.c_int, wt.UINT),
    "SetLayeredWindowAttributes": (wt.BOOL, wt.HWND, wt.DWORD, wt.BYTE, wt.DWORD),
    "SetProcessDpiAwarenessContext": (wt.BOOL, wt.HANDLE),
    "OpenInputDesktop": (wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD),
    "CloseDesktop": (wt.BOOL, wt.HANDLE),
    "GetUserObjectInformationW": (wt.BOOL, wt.HANDLE, ct.c_int, ct.c_void_p,
                                  wt.DWORD, ct.POINTER(wt.DWORD)),
    "GetSystemMetrics": (ct.c_int, ct.c_int),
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


def require_default_input_desktop():
    desktop = USER.OpenInputDesktop(0, False, 1)  # DESKTOP_READOBJECTS
    if not desktop:
        raise RuntimeError("OpenInputDesktop failed. An unlocked desktop is required.")
    try:
        name = _object_name(USER, desktop)
        if name.casefold() != "default":
            raise RuntimeError(f"The input desktop is {name}. An unlocked desktop is required.")
    finally:
        USER.CloseDesktop(desktop)


def primary_rect():
    # The primary monitor begins at (0, 0) in virtual screen coordinates.
    return USER.GetSystemMetrics(0), USER.GetSystemMetrics(1)


def window_pid(hwnd):
    pid = wt.DWORD()
    USER.GetWindowThreadProcessId(hwnd, ct.byref(pid))
    return pid.value


def desktop_layer():
    shell = USER.GetShellWindow()
    name = ct.create_unicode_buffer(64)
    if not shell or not USER.GetClassNameW(shell, name, len(name)) or name.value != "Progman":
        raise RuntimeError("Explorer's Progman desktop was not found.")
    result = ct.c_size_t()
    # Explorer's private desktop-layer request. Never send it to an arbitrary window.
    if not USER.SendMessageTimeoutW(shell, 0x052C, 0xD, 1, 0x0002, 1000, ct.byref(result)):
        raise ct.WinError(ct.get_last_error())
    if USER.GetWindowLongW(shell, GWL_EXSTYLE) & WS_EX_NOREDIRECTIONBITMAP:
        icons = USER.FindWindowExW(shell, None, "SHELLDLL_DefView", None)
        if not icons or not USER.FindWindowExW(shell, icons, "WorkerW", None):
            raise RuntimeError("Explorer's layered icon and wallpaper windows were not found.")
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
        raise RuntimeError("Explorer's separate WorkerW wallpaper window was not identified.")
    return workers[0], None


def primary_child_rect(parent, width, height):
    origin = wt.POINT(0, 0)
    bounds = wt.RECT()
    if not USER.ScreenToClient(parent, ct.byref(origin)) or not USER.GetClientRect(parent, ct.byref(bounds)):
        raise ct.WinError(ct.get_last_error())
    if (width < 1 or height < 1 or origin.x < bounds.left or origin.y < bounds.top
            or origin.x + width > bounds.right or origin.y + height > bounds.bottom):
        raise RuntimeError("Explorer's wallpaper window does not cover the primary monitor.")
    return origin.x, origin.y, width, height


class WallpaperWindow(saver.GDIWindow):
    def __init__(self, *, insert_after, **kwargs):
        super().__init__(preview_mode=True, **kwargs)
        self._class_name = "RetroNativeWallpaperWindow"
        self.insert_after = insert_after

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
        if self.insert_after and not USER.SetLayeredWindowAttributes(self.hwnd, 0, 255, LWA_ALPHA):
            raise ct.WinError(ct.get_last_error())
        # The disabled window is shown only after an actual game frame is painted.

    def present(self):
        super().present()
        if not getattr(self, "wallpaper_visible", False) and getattr(self, "_startup_unfaded_slots", ()):
            flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
            if not USER.SetWindowPos(self.hwnd, self.insert_after, 0, 0, 0, 0, flags):
                raise ct.WinError(ct.get_last_error())
            self.wallpaper_visible = True
            print(f"[wallpaper] first frame shown hwnd={self.hwnd}", flush=True)


def worker(spec_path):
    # Keep the same DPI context for the geometry calculated by the owner.
    USER.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    def create_window(**kwargs):
        return WallpaperWindow(insert_after=spec["insert_after"], **kwargs)

    run_slot(saver, spec_path, window_factory=create_window)


def run_wallpaper(system, rom, seconds):
    require_default_input_desktop()
    USER.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    parent, icons = desktop_layer()
    dimensions = primary_rect()
    rect = primary_child_rect(parent, *dimensions)
    job = saver._create_worker_job_object()
    if not job:
        raise RuntimeError("Could not create the wallpaper worker Job.")
    workspace = None
    proc = None
    assigned = False
    try:
        workspace = WorkerWorkspace()
        spec_path = workspace.path / "wallpaper.json"
        gate = workspace.path / "start"
        cfg = {"cycle_enabled": False, "fade_enabled": False,
               "overlay": {"enabled": False}, "independent_max_fps": 30}
        spec = dict(system=system, rom=str(rom), index=0, cfg=cfg, parent=parent,
                    insert_after=icons, rect=rect, duration=0, gate=str(gate),
                    hide_cursor=False, content_dir=str(workspace.path))
        spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        command = [sys.executable, "-u", str(Path(__file__).resolve()), "--worker", str(spec_path)]
        proc = subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        assigned = saver._assign_worker_to_job(job, proc)
        if not assigned:
            raise RuntimeError("Could not assign the wallpaper worker to its Job.")
        gate.touch()
        print(f"[wallpaper] primary={dimensions} worker={proc.pid} parent={parent} "
              f"icon_layer={icons}; Ctrl+C stops the wallpaper", flush=True)
        deadline = time.monotonic() + seconds if seconds is not None else math.inf
        while time.monotonic() < deadline:
            status = proc.poll()
            if status is not None:
                raise RuntimeError(f"The wallpaper worker exited (code {status}).")
            if not USER.IsWindow(parent) or (icons and not USER.IsWindow(icons)):
                print("[wallpaper] Explorer desktop changed; stopping", flush=True)
                break
            if primary_rect() != dimensions:
                print("[wallpaper] primary display changed; stopping", flush=True)
                break
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            if workspace is not None:
                workspace.cleanup(KERNEL, job, proc, assigned)
        finally:
            close_job(KERNEL, job)
    print("[wallpaper] stopped", flush=True)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        worker(Path(sys.argv[2]))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system-config", required=True, type=Path)
    parser.add_argument("--rom", required=True, type=Path)
    parser.add_argument("--seconds", type=float, help="Stop automatically after this many seconds")
    args = parser.parse_args()
    if args.seconds is not None and (not math.isfinite(args.seconds) or args.seconds <= 0):
        parser.error("--seconds must be a finite positive number")
    system = read_system_config(args.system_config.resolve())
    if system.get("render_backend", "software") != "software":
        parser.error("The wallpaper prototype requires a software-rendered core.")
    if not args.rom.is_file():
        parser.error(f"ROM not found: {args.rom}")
    system["isolated_save_dir"] = True
    run_wallpaper(system, args.rom.resolve(), args.seconds)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if "--worker" in sys.argv[1:2]:
            import traceback
            traceback.print_exc()
            saver.hard_exit_process(1)
        sys.exit(f"[wallpaper] {exc}")
