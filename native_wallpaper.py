"""Run silent libretro games behind the icons on connected desktop monitors."""

import argparse
from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as wt
from itertools import zip_longest
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

from desktop_launch import _object_name
from diagnostic_io import _DiagnosticStream
from independent_slots import run_slot
from launch_options import load_config
from process_cleanup import close_job
from rom_catalog import scan_roms
from screen_layout import build_wallpaper_slots, cover_wallpaper_cell, wallpaper_grids
from tile_layout import Geometry, MAX_TILES, resize_tile
from wallpaper_config import configured_games, default_profile, initialize_profile, profile_path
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
    "MessageBoxW": (ct.c_int, wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT),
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


def desktop_monitors(multi_monitor=True):
    # The primary monitor contains the virtual desktop origin; other monitors
    # can start at negative coordinates. Keep that monitor first for ROM order.
    monitors = sorted(set(saver.get_monitor_rects()),
                      key=lambda r: (not (r[0] <= 0 < r[2] and r[1] <= 0 < r[3]), r))
    return monitors if multi_monitor else monitors[:1]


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


def monitor_child_rect(parent, monitor):
    left, top, right, bottom = monitor
    origin = wt.POINT(left, top)
    width, height = right - left, bottom - top
    bounds = wt.RECT()
    if not USER.ScreenToClient(parent, ct.byref(origin)) or not USER.GetClientRect(parent, ct.byref(bounds)):
        raise ct.WinError(ct.get_last_error())
    if (width < 1 or height < 1 or origin.x < bounds.left or origin.y < bounds.top
            or origin.x + width > bounds.right or origin.y + height > bounds.bottom):
        raise RuntimeError(f"Explorer's wallpaper window does not cover monitor {monitor}.")
    return origin.x, origin.y, width, height


class WallpaperWindow(saver.GDIWindow):
    def __init__(self, *, insert_after, tile_index, geometry, aspect_path, **kwargs):
        super().__init__(preview_mode=True, **kwargs)
        self._class_name = "RetroNativeWallpaperWindow"
        self.insert_after = insert_after
        self.tile_index = tile_index
        self.geometry = geometry
        self.aspect_path = aspect_path
        self.aspect_reported = False
        self.layout_ready = False
        self.wallpaper_visible = False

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

    def begin_composite(self):
        if self.aspect_reported and not self.layout_ready and self.geometry.rectangle(self.tile_index) is not None:
            resize_tile(saver, self, self.geometry, self.tile_index)
            self.layout_ready = True
        super().begin_composite()

    def draw_frame_to_rect(self, frame_bytes, src_w, src_h, src_pitch, pixel_format,
                           display_aspect, *rect, **kwargs):
        aspect = display_aspect if math.isfinite(display_aspect) and display_aspect > 0 else src_w / src_h
        if not self.aspect_reported:
            temporary = self.aspect_path.with_suffix(".tmp")
            temporary.write_text(str(aspect), encoding="ascii")
            temporary.replace(self.aspect_path)
            self.aspect_reported = True
        if self.layout_ready:
            super().draw_frame_to_rect(frame_bytes, src_w, src_h, src_pitch, pixel_format, aspect, *rect, **kwargs)

    def _fit_inside(self, src_w, src_h, display_aspect, x, y, w, h):
        return cover_wallpaper_cell(display_aspect, x, y, w, h)

    def present(self):
        if not self.layout_ready:
            return
        super().present()
        if not self.wallpaper_visible and getattr(self, "_startup_unfaded_slots", ()):
            flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
            if not USER.SetWindowPos(self.hwnd, self.insert_after, 0, 0, 0, 0, flags):
                raise ct.WinError(ct.get_last_error())
            self.wallpaper_visible = True
            sys.stdout.write(f"[wallpaper] tile={self.tile_index + 1} first frame shown hwnd={self.hwnd}\n")
            sys.stdout.flush()


def worker(spec_path):
    # Keep the same DPI context for the geometry calculated by the owner.
    USER.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    geometry = Geometry(spec["wallpaper_geometry"])

    def create_window(**kwargs):
        return WallpaperWindow(insert_after=spec["insert_after"], tile_index=spec["index"],
                               geometry=geometry, aspect_path=spec_path.with_suffix(".aspect"), **kwargs)

    try:
        with wallpaper_logging(spec.get("log")):
            run_slot(saver, spec_path, window_factory=create_window)
    finally:
        geometry.close()


def confirm_stop(approved):
    # Keep the confirmation on its own thread so the owner can still supervise
    # the workers and honor an automatic stop while the dialog is open.
    response = USER.MessageBoxW(
        None, "動く壁紙を停止して、元の壁紙に戻しますか？", STOP_DIALOG_TITLE,
        MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2 | MB_SETFOREGROUND,
    )
    if response == IDYES:
        approved.set()
    elif response == 0:
        print(f"[wallpaper] could not show stop confirmation (Win32 error "
              f"{ct.get_last_error()}); continuing", file=sys.stderr, flush=True)


def wallpaper_title_key(system, rom):
    # Ignore common filename metadata, such as region and revision tags.
    title = rom.stem.split(" (", 1)[0].split(" [", 1)[0]
    return system["id"], title.casefold()


def wallpaper_fill_candidates(games, limit, scanned):
    systems = {system["_config_path"]: system for system, _ in games if system.get("rom_dir")}
    seen = {wallpaper_title_key(system, rom) for system, rom in games}
    used_paths = {rom for _, rom in games}
    catalogs = [scanned[key] if key in scanned else sorted(
        scan_roms(system), key=lambda path: str(path).casefold()) for key, system in systems.items()]
    extras = []
    for group in zip_longest(*catalogs):
        for system, rom in zip(systems.values(), group):
            if rom is None or wallpaper_title_key(system, rom) in seen:
                continue
            path = rom.resolve()
            if path in used_paths:
                continue
            seen.add(wallpaper_title_key(system, rom))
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


def run_wallpaper(games, seconds, profile, config, scanned, log_path):
    from settings_store import FIELDS
    require_default_input_desktop()
    USER.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
    parent, icons = desktop_layer()
    multi_monitor = bool(config.get("multi_monitor", True))
    monitors = desktop_monitors(multi_monitor)
    if not 1 <= len(monitors) <= MAX_TILES:
        raise RuntimeError(f"The wallpaper requires between 1 and {MAX_TILES} active monitors.")
    child_rects = [monitor_child_rect(parent, monitor) for monitor in monitors]
    sizes = [(width, height) for _, _, width, height in child_rects]
    fps = FIELDS[("independent_max_fps",)].parse(config.get("independent_max_fps", 30))
    rows = FIELDS[("tile_rows",)].parse(config.get("tile_rows", 0)) or 4
    cap = FIELDS[("max_slots_per_monitor",)].parse(config.get("max_slots_per_monitor", MAX_TILES))
    grid_settings = {"max_rows": min(rows, 4), "per_monitor": cap}
    if scanned:
        games = games[:cap * len(monitors)]
    elif len(games) > cap * len(monitors):
        raise ValueError("The requested ROM count exceeds max_slots_per_monitor across these displays.")
    job = saver._create_worker_job_object()
    if not job:
        raise RuntimeError("Could not create the wallpaper worker Job.")
    workspace = None
    workers = []
    pending_worker = None
    stop_requested = False
    approved = threading.Event()
    dialog = None
    geometry = None

    def request_stop(_signum, _frame):
        nonlocal stop_requested
        stop_requested = True

    previous_handler = signal.signal(signal.SIGINT, request_stop)
    try:
        workspace = WorkerWorkspace()
        geometry = Geometry()
        cfg = dict(config, cycle_enabled=False, fade_enabled=False, independent_max_fps=fps,
                   save_dir=str(profile / "save"), overlay={"enabled": False, **config.get("overlay", {})})
        for key in ("system_dir", "assets_dir"):
            if cfg.get(key):
                cfg[key] = str((profile / cfg[key]).resolve())
        aspect_paths = []
        tile_indices = [[] for _ in monitors]

        def launch(system, rom, monitor_index):
            nonlocal pending_worker
            index = len(workers)
            spec_path = workspace.path / f"tile-{index + 1}.json"
            gate = spec_path.with_suffix(".start")
            x, y, _, _ = child_rects[monitor_index]
            spec = dict(system=system, rom=str(rom), index=index, cfg=cfg, parent=parent,
                        insert_after=icons, rect=(x, y, 1, 1),
                        wallpaper_geometry=geometry.tag, title=rom.stem, log=log_path,
                        duration=0, gate=str(gate), hide_cursor=False, content_dir=str(workspace.path))
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            command = [sys.executable]
            if not getattr(sys, "frozen", False):
                command.extend(("-u", str(Path(__file__).resolve())))
            command.extend(("--worker", str(spec_path)))
            pending_worker = subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
            if not saver._assign_worker_to_job(job, pending_worker):
                raise RuntimeError(f"Could not assign wallpaper tile {index + 1} to its Job.")
            workers.append(pending_worker)
            pending_worker = None
            aspect_paths.append(spec_path.with_suffix(".aspect"))
            gate.touch()  # The core starts only after its worker belongs to the Job.
            tile_indices[monitor_index].append(index)

        seeds_per_monitor, extra_seeds = divmod(len(games), len(monitors))
        start = 0
        for monitor_index in range(len(monitors)):
            end = start + seeds_per_monitor + (monitor_index < extra_seeds)
            for system, rom in games[start:end]:
                launch(system, rom, monitor_index)
            start = end
        print(f"[wallpaper] monitors={monitors} parent={parent} icon_layer={icons}; "
              "Ctrl+C opens the stop confirmation", flush=True)
        deadline = time.monotonic() + seconds if seconds is not None else math.inf
        next_monitor_check = time.monotonic() + 0.5
        layout_published = False
        grids = None
        while time.monotonic() < deadline and not approved.is_set():
            if stop_requested:
                stop_requested = False
                if dialog is None or not dialog.is_alive():
                    dialog = threading.Thread(target=confirm_stop, args=(approved,), daemon=True)
                    dialog.start()
            if not USER.IsWindow(parent) or (icons and not USER.IsWindow(icons)):
                print("[wallpaper] Explorer desktop changed; stopping", flush=True)
                break
            now = time.monotonic()
            if now >= next_monitor_check:
                if desktop_monitors(multi_monitor) != monitors:
                    print("[wallpaper] monitor configuration changed; stopping", flush=True)
                    break
                next_monitor_check = now + 0.5
            for index, proc in enumerate(workers, 1):
                status = proc.poll()
                if status is not None:
                    raise RuntimeError(f"Wallpaper tile {index} exited (code {status}).")
            if not layout_published and all(path.is_file() for path in aspect_paths):
                aspects = [float(path.read_text(encoding="ascii")) for path in aspect_paths]
                if grids is None:
                    seed_aspects = [[aspects[index] for index in indices] for indices in tile_indices]
                    grids = wallpaper_grids(sizes, seed_aspects, MAX_TILES, **grid_settings)
                    wanted = sum(columns * rows for columns, rows in grids)
                    if wanted > len(games):
                        extras = wallpaper_fill_candidates(games, wanted - len(games), scanned)
                        available = len(games) + len(extras)
                        if available < len(monitors):
                            # With fewer titles than displays, reuse titles only
                            # for the otherwise empty monitors.
                            extras.extend([games[0]] * (len(monitors) - available))
                            available = len(monitors)
                        if available < wanted:
                            grids = wallpaper_grids(sizes, seed_aspects, available, **grid_settings)
                        candidates = iter(extras)
                        for monitor_index, (columns, rows) in enumerate(grids):
                            missing = columns * rows - len(tile_indices[monitor_index])
                            for _ in range(missing):
                                system, rom = next(candidates)
                                launch(system, rom, monitor_index)
                    if len(workers) > len(aspects):
                        continue  # Wait for the extra games before sizing the cells.
                rects = [None] * len(workers)
                for monitor_index, (columns, rows) in enumerate(grids):
                    x, y, width, height = child_rects[monitor_index]
                    indices = tile_indices[monitor_index]
                    monitor_aspects = [aspects[index] for index in indices]
                    for index, (left, top, w, h) in zip(indices, build_wallpaper_slots(
                            width, height, monitor_aspects, rows=rows), strict=True):
                        rects[index] = (x + left, y + top, w, h)
                    print(f"[wallpaper] monitor={monitor_index + 1} size={width}x{height} "
                          f"grid={columns}x{rows} tiles={[index + 1 for index in indices]} "
                          f"aspects={[round(a, 3) for a in monitor_aspects]}", flush=True)
                geometry.publish(rects)
                layout_published = True
            time.sleep(0.1)
    finally:
        try:
            if workspace is not None:
                workspace.cleanup(KERNEL, job, pending_worker, assigned=False)
        finally:
            try:
                close_job(KERNEL, job)
            finally:
                signal.signal(signal.SIGINT, previous_handler)
                if geometry is not None:
                    geometry.close()
    print("[wallpaper] stopped", flush=True)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        worker(Path(sys.argv[2]))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, default=default_profile(),
                        help="Wallpaper settings folder")
    parser.add_argument("--system-config", default=[], type=Path, action="append",
                        help="One shared system JSON or one per ROM in the same order")
    parser.add_argument("--rom", default=[], type=Path, action="append",
                        help="Specify games to keep in the layout; empty cells use the same systems")
    parser.add_argument("--seconds", type=float, help="Stop automatically after this many seconds")
    args = parser.parse_args()
    if args.seconds is not None and (not math.isfinite(args.seconds) or args.seconds <= 0):
        parser.error("--seconds must be a finite positive number")
    profile = args.profile.resolve()
    config = load_config(initialize_profile(profile))
    from ui_text import configure
    configure(config)
    log_path = None
    if config.get("log_output_enabled") is True:
        logs = profile_path(profile, "logs")
        logs.mkdir(exist_ok=True)
        log_path = str(logs / f"wallpaper-{os.getpid()}-{time.time_ns()}.log")
    with wallpaper_logging(log_path):
        games, scanned = configured_games(profile, config, args.system_config, args.rom, MAX_TILES)
        run_wallpaper(games, args.seconds, profile, config, scanned, log_path)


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
                None, f"{exc}\n\n設定は RetroNativeWallpaperSettings.exe で確認できます。",
                "RetroNativeWallpaper", MB_ICONERROR | MB_SETFOREGROUND,
            )
        sys.exit(f"[wallpaper] {exc}")
