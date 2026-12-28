import ctypes as ct
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

if sys.platform == "win32":
    import native_wallpaper as wallpaper


@unittest.skipUnless(sys.platform == "win32", "Windows wallpaper supervisor")
class WallpaperRotationTests(unittest.TestCase):
    def test_uses_saver_timing_and_machine_overrides(self):
        self.assertEqual(wallpaper.wallpaper_cycle_settings({}), {"cycle_enabled": False})
        config = wallpaper.wallpaper_cycle_settings({"cycle_enabled": True})
        self.assertEqual((config["cycle_seconds"], config["independent_jitter_seconds"]), (240, 60))
        config = wallpaper.wallpaper_cycle_settings(
            {"cycle_enabled": True, "cycle_seconds": 90, "independent_jitter_seconds": 0}
        )
        self.assertEqual(wallpaper.duration_seconds(config), 90)
        self.assertEqual(wallpaper.duration_seconds(config, system={"cycle_seconds": 30}), 30)

    def test_excludes_playing_titles_and_failed_roms_and_preserves_candidate_settings(self):
        machine = {"id": "nes"}
        playing = [(machine, Path("Duck Hunt (World).zip")), (machine, Path("Clu Clu Land.zip"))]
        failed = Path("F-1 Race.zip")
        alternative = (
            dict(machine, _favorite_startup_input={"enabled": True}),
            Path("Ice Climber.zip"),
        )
        unavailable = [*playing, (machine, Path("Duck Hunt (Japan).zip")), (machine, failed)]
        self.assertIsNone(wallpaper.wallpaper_rotation_pick(unavailable, playing, {failed}))
        self.assertEqual(
            wallpaper.wallpaper_rotation_pick([*unavailable, alternative], playing, {failed}),
            alternative,
        )

    def test_shuffle_excludes_current_titles_failed_roms_and_region_duplicates(self):
        system = {"id": "nes"}
        current = (system, Path("Duck Hunt (World).nes"))
        failed = Path("Mario.nes")
        alternative = (system, Path("Ice Climber (World).nes"))
        catalog = [
            current,
            (system, Path("Duck Hunt (Japan).nes")),
            (system, failed),
            alternative,
            (system, Path("Ice Climber (Japan).nes")),
            alternative,
        ]
        picks = list(wallpaper.wallpaper_shuffle_candidates(catalog, [current], {failed}))
        self.assertEqual(len(picks), 1)
        self.assertEqual(wallpaper.wallpaper_title_key(*picks[0]), ("nes", "ice climber"))

    def test_manual_shuffle_replaces_one_tile_on_each_monitor_with_auto_rotation_off(self):
        monitors = ((0, 0, 1920, 1080), (1920, 0, 1080, 1920))
        layout = SimpleNamespace(
            parent=1, icons=2, monitors=monitors, child_rects=monitors, shell_pid=3
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            machine = {"id": "nes", "name": "NES", "_config_path": "nes.json", "rom_dir": folder}
            catalog = [(machine, root / f"{name}.nes") for name in ("A", "B", "C", "D")]
            geometry = Mock(tag="test-geometry")
            power = Mock(layout_revision=0, hwnd=4)
            power.pause_reason.return_value = None
            reload_settings = Mock()
            launched = []

            def start(command, **_):
                spec_path = Path(command[-1])
                spec = json.loads(spec_path.read_text(encoding="utf-8"))
                launched.append(
                    (
                        spec["index"],
                        Path(spec["rom"]).stem,
                        spec["rect"][0],
                        spec["cfg"]["cycle_enabled"],
                    )
                )
                spec_path.with_suffix(".aspect").write_text("1.33", encoding="ascii")
                return Mock(**{"poll.return_value": None})

            stop = wallpaper.WallpaperControls(root)
            stop.commands.put("shuffle")
            poll = stop.poll
            with (
                patch.object(
                    stop, "poll", side_effect=lambda: poll() or geometry.publish.call_count >= 3
                ),
                patch.object(wallpaper, "Geometry", return_value=geometry),
                patch.object(wallpaper, "WorkerWorkspace", return_value=Mock(path=root)),
                patch.object(wallpaper, "close_job"),
                patch.object(wallpaper, "layout_changed", return_value=False),
                patch.object(wallpaper.KERNEL, "CreateEventW", return_value=1),
                patch.object(wallpaper.KERNEL, "SetEvent", return_value=True),
                patch.object(wallpaper.KERNEL, "CloseHandle"),
                patch.object(wallpaper.USER, "IsWindow", return_value=True),
                patch.object(wallpaper.saver, "_create_worker_job_object", return_value=1),
                patch.object(wallpaper.saver, "_assign_worker_to_job", return_value=True),
                patch.object(wallpaper.subprocess, "Popen", side_effect=start),
            ):
                wallpaper.run_wallpaper(
                    catalog[:2],
                    wallpaper.time.monotonic() + 3,
                    root,
                    {"max_slots_per_monitor": 1, "wallpaper_pause_when_covered": False},
                    {"nes.json": catalog},
                    None,
                    reload_settings,
                    power,
                    stop,
                    layout,
                    0,
                    first_layout=True,
                )
            self.assertEqual(len(launched), 4)
            self.assertEqual({entry[1] for entry in launched[2:]}, {"C", "D"})
            self.assertEqual({(entry[0], entry[2]) for entry in launched[2:]}, {(0, 0), (1, 1920)})
            self.assertFalse(any(entry[3] for entry in launched))
            reload_settings.assert_not_called()


@unittest.skipUnless(sys.platform == "win32", "Windows wallpaper worker")
class WallpaperPausedFrameTests(unittest.TestCase):
    def wallpaper_window(self, insert_after):
        window = wallpaper.WallpaperWindow.__new__(wallpaper.WallpaperWindow)
        window.hwnd = 123
        window.insert_after = insert_after
        window.tile_index = 0
        window.layout_ready = True
        window.wallpaper_visible = False
        window.first_frame_submitted = False
        window.mem_dc, window.mem_w, window.mem_h = 456, 320, 240
        window.brightness_alpha = 0
        return window

    def test_layered_tile_enables_redirection_and_shows_before_invalidating(self):
        window = self.wallpaper_window(insert_after=42)
        actions = []
        with (
            patch.object(
                wallpaper.USER,
                "SetLayeredWindowAttributes",
                side_effect=lambda *args: actions.append("redirect") or True,
            ) as redirect,
            patch.object(
                wallpaper.USER,
                "SetWindowPos",
                side_effect=lambda *args: actions.append("show") or True,
            ),
            patch.object(
                wallpaper.USER,
                "InvalidateRect",
                side_effect=lambda *args: actions.append("invalidate") or True,
            ),
        ):
            window._show_created_window()
            window.present()
            window.present()
        redirect.assert_called_once_with(window.hwnd, 0, 255, wallpaper.LWA_ALPHA)
        self.assertEqual(actions, ["redirect", "show", "invalidate", "invalidate"])
        self.assertTrue(window.wallpaper_visible)

    def test_tiles_repaint_exposed_area_from_cached_bitmap(self):
        def begin_paint(hwnd, data):
            paint = ct.cast(data, ct.POINTER(wallpaper.PaintStruct)).contents
            paint.bounds = wallpaper.wt.RECT(5, 10, 105, 90)
            return 789

        for insert_after in (None, 42):
            with self.subTest(insert_after=insert_after):
                window = self.wallpaper_window(insert_after=insert_after)
                with (
                    patch.object(wallpaper.USER, "SetWindowPos", return_value=True),
                    patch.object(wallpaper.USER, "InvalidateRect") as invalidate,
                    patch.object(wallpaper.USER, "BeginPaint", side_effect=begin_paint),
                    patch.object(wallpaper.USER, "EndPaint") as end,
                    patch.object(wallpaper.saver.gdi32, "BitBlt", return_value=True) as blit,
                    patch.object(window, "_frame_submitted") as submitted,
                ):
                    window.present()
                    submitted.assert_not_called()
                    # The system can request a repaint after uncovering a paused tile.
                    window._proc(window.hwnd, wallpaper.saver.WM_PAINT, 0, 0)
                invalidate.assert_called_once_with(window.hwnd, None, False)
                blit.assert_called_once_with(
                    789, 5, 10, 100, 80, 456, 5, 10, wallpaper.saver.SRCCOPY
                )
                submitted.assert_called_once_with()
                end.assert_called_once()

    def test_shows_cached_frame_when_layout_arrives_while_monitor_is_paused(self):
        session, monitor = 1, 2
        timeout = wallpaper.WAIT_TIMEOUT
        geometry = Mock()
        geometry.rectangle.side_effect = [None, (0, 0, 320, 240)]
        win = SimpleNamespace(
            aspect_reported=True,
            should_close=False,
            pump=Mock(),
            wallpaper_visible=False,
            tile_index=0,
            embedded_rect=(0, 0, 1, 1),
        )
        render = Mock()

        def wait_for_next_frame(api, spec_path, *, window_factory, wait_until_active):
            self.assertTrue(wait_until_active(win, render))

        with tempfile.TemporaryDirectory() as folder:
            spec = Path(folder) / "tile.json"
            spec.write_text(
                '{"wallpaper_geometry":"geometry","playback_event":"session",'
                '"visibility_event":"monitor","parent":123}',
                encoding="utf-8",
            )
            with (
                patch.object(wallpaper, "Geometry", return_value=geometry),
                patch.object(wallpaper, "run_slot", side_effect=wait_for_next_frame),
                patch.object(wallpaper.USER, "SetProcessDpiAwarenessContext"),
                patch.object(wallpaper.USER, "IsWindow", return_value=True),
                patch.object(wallpaper.KERNEL, "OpenEventW", side_effect=[session, monitor]),
                patch.object(wallpaper.KERNEL, "CloseHandle"),
                patch.object(
                    wallpaper.KERNEL,
                    "WaitForSingleObject",
                    side_effect=[timeout, timeout, 0, timeout, timeout, 0, timeout, timeout, 0, 0],
                ),
            ):
                wallpaper.worker(spec)
        self.assertEqual(geometry.rectangle.call_count, 2)
        render.assert_called_once_with()


@unittest.skipUnless(sys.platform == "win32", "Windows wallpaper supervisor")
class WallpaperRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.power = SimpleNamespace(layout_revision=2, pause_reason=Mock(return_value=None))
        self.stop = SimpleNamespace(poll=Mock(return_value=False))
        self.original = wallpaper.DesktopLayout(
            10, 100, 10, 30, ((0, 0, 1920, 1080),), ((0, 0, 1920, 1080),)
        )
        self.resized = wallpaper.DesktopLayout(
            10, 100, 10, 30, ((0, 0, 1600, 900),), ((0, 0, 1600, 900),)
        )

    def test_detects_shell_replacement_and_geometry_or_notification_changes(self):
        with patch.object(wallpaper, "read_desktop_layout") as read:
            read.return_value = self.original
            self.assertFalse(wallpaper.layout_changed(self.original, 2, self.power, True))
            read.return_value = self.resized
            self.assertTrue(wallpaper.layout_changed(self.original, 2, self.power, True))
            read.return_value = wallpaper.DesktopLayout(
                10, 200, 10, 30, self.original.monitors, self.original.child_rects
            )
            self.assertTrue(wallpaper.layout_changed(self.original, 2, self.power, True))
            read.side_effect = wallpaper.DesktopUnavailable("Explorer unavailable")
            self.assertTrue(wallpaper.layout_changed(self.original, 2, self.power, True))
            read.reset_mock()
            self.assertTrue(wallpaper.layout_changed(self.original, 1, self.power, True))
            read.assert_not_called()

    def test_waits_through_missing_desktop_and_intermediate_resolution(self):
        clock = Mock()
        now = 0.0

        def sleep(seconds):
            nonlocal now
            now += seconds

        clock.monotonic.side_effect = lambda: now
        clock.sleep.side_effect = sleep
        layouts = [
            wallpaper.DesktopUnavailable("Explorer restarting"),
            self.original,
            self.resized,
            self.resized,
            self.resized,
        ]
        with (
            patch.object(wallpaper, "time", clock),
            patch.object(wallpaper, "read_desktop_layout", side_effect=layouts) as read,
        ):
            self.assertEqual(
                wallpaper.wait_for_desktop(self.power, self.stop, True, 5), (self.resized, 2)
            )
            self.assertEqual(read.call_count, len(layouts))
        self.assertEqual(now, 1.0)

    def test_can_stop_while_the_desktop_is_unavailable(self):
        self.stop.poll.side_effect = [False, True]
        self.power.pause_reason.return_value = "display power"
        with (
            patch.object(wallpaper.time, "sleep"),
            patch.object(wallpaper, "read_desktop_layout") as read,
        ):
            deadline = wallpaper.time.monotonic() + 5
            self.assertIsNone(wallpaper.wait_for_desktop(self.power, self.stop, True, deadline))
            read.assert_not_called()
