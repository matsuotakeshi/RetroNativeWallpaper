import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

if sys.platform == "win32":
    import native_wallpaper as wallpaper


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
