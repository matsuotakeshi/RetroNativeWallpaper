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
        config = wallpaper.wallpaper_cycle_settings({
            "cycle_enabled": True, "cycle_seconds": 90, "independent_jitter_seconds": 0})
        self.assertEqual(wallpaper.duration_seconds(config), 90)
        self.assertEqual(wallpaper.duration_seconds(config, system={"cycle_seconds": 30}), 30)

    def test_excludes_playing_titles_and_failed_roms_and_preserves_candidate_settings(self):
        machine = {"id": "nes"}
        playing = [(machine, Path("Duck Hunt (World).zip")), (machine, Path("Clu Clu Land.zip"))]
        failed = Path("F-1 Race.zip")
        alternative = (dict(machine, _favorite_startup_input={"enabled": True}), Path("Ice Climber.zip"))
        unavailable = [*playing, (machine, Path("Duck Hunt (Japan).zip")), (machine, failed)]
        self.assertIsNone(wallpaper.wallpaper_rotation_pick(unavailable, playing, {failed}))
        self.assertEqual(wallpaper.wallpaper_rotation_pick([*unavailable, alternative], playing, {failed}),
                         alternative)


@unittest.skipUnless(sys.platform == "win32", "Windows wallpaper worker")
class WallpaperPausedFrameTests(unittest.TestCase):
    def test_shows_cached_frame_when_layout_arrives_while_monitor_is_paused(self):
        session, monitor = 1, 2
        timeout = wallpaper.WAIT_TIMEOUT
        geometry = Mock()
        geometry.rectangle.side_effect = [None, (0, 0, 320, 240)]
        win = SimpleNamespace(aspect_reported=True, should_close=False, pump=Mock(),
                              wallpaper_visible=False, tile_index=0, embedded_rect=(0, 0, 1, 1))
        render = Mock()

        def wait_for_next_frame(api, spec_path, *, window_factory, wait_until_active):
            self.assertTrue(wait_until_active(win, render))

        with tempfile.TemporaryDirectory() as folder:
            spec = Path(folder) / "tile.json"
            spec.write_text('{"wallpaper_geometry":"geometry","playback_event":"session",'
                            '"visibility_event":"monitor","parent":123}', encoding="utf-8")
            with (patch.object(wallpaper, "Geometry", return_value=geometry),
                  patch.object(wallpaper, "run_slot", side_effect=wait_for_next_frame),
                  patch.object(wallpaper.USER, "SetProcessDpiAwarenessContext"),
                  patch.object(wallpaper.USER, "IsWindow", return_value=True),
                  patch.object(wallpaper.KERNEL, "OpenEventW", side_effect=[session, monitor]),
                  patch.object(wallpaper.KERNEL, "CloseHandle"),
                  patch.object(wallpaper.KERNEL, "WaitForSingleObject",
                               side_effect=[timeout, timeout, 0, timeout, timeout,
                                            0, timeout, timeout, 0, 0])):
                wallpaper.worker(spec)
        self.assertEqual(geometry.rectangle.call_count, 2)
        render.assert_called_once_with()


@unittest.skipUnless(sys.platform == "win32", "Windows wallpaper supervisor")
class WallpaperRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.power = SimpleNamespace(layout_revision=2, pause_reason=Mock(return_value=None))
        self.stop = SimpleNamespace(poll=Mock(return_value=False))
        self.original = wallpaper.DesktopLayout(
            10, 100, 10, 30, ((0, 0, 1920, 1080),), ((0, 0, 1920, 1080),))
        self.resized = wallpaper.DesktopLayout(
            10, 100, 10, 30, ((0, 0, 1600, 900),), ((0, 0, 1600, 900),))

    def test_detects_shell_replacement_and_geometry_or_notification_changes(self):
        with patch.object(wallpaper, "read_desktop_layout") as read:
            read.return_value = self.original
            self.assertFalse(wallpaper.layout_changed(self.original, 2, self.power, True))
            read.return_value = self.resized
            self.assertTrue(wallpaper.layout_changed(self.original, 2, self.power, True))
            read.return_value = wallpaper.DesktopLayout(
                10, 200, 10, 30, self.original.monitors, self.original.child_rects)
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
        layouts = [wallpaper.DesktopUnavailable("Explorer restarting"), self.original,
                   self.resized, self.resized, self.resized]
        with patch.object(wallpaper, "time", clock), patch.object(
                wallpaper, "read_desktop_layout", side_effect=layouts) as read:
            self.assertEqual(wallpaper.wait_for_desktop(self.power, self.stop, True, 5),
                             (self.resized, 2))
            self.assertEqual(read.call_count, len(layouts))
        self.assertEqual(now, 1.0)

    def test_can_stop_while_the_desktop_is_unavailable(self):
        self.stop.poll.side_effect = [False, True]
        self.power.pause_reason.return_value = "display power"
        with patch.object(wallpaper.time, "sleep"), patch.object(wallpaper, "read_desktop_layout") as read:
            deadline = wallpaper.time.monotonic() + 5
            self.assertIsNone(wallpaper.wait_for_desktop(self.power, self.stop, True, deadline))
            read.assert_not_called()
