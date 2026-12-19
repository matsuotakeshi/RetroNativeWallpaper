import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

if sys.platform == "win32":
    import native_wallpaper as wallpaper
    from wallpaper_tray import ICON_ID, NIN_KEYSELECT, WM_CONTEXTMENU, NotificationIcon


@unittest.skipUnless(sys.platform == "win32", "Windows notification area")
class WallpaperTrayTests(unittest.TestCase):
    def test_handles_shell_menu_notifications_for_its_own_icon(self):
        icon = NotificationIcon.__new__(NotificationIcon)
        icon.open_menu = Mock()
        icon.version4, icon.menu_open = True, False
        icon.on_message(0, ICON_ID << 16 | WM_CONTEXTMENU)
        icon.on_message(0, ICON_ID << 16 | NIN_KEYSELECT)
        icon.on_message(0, (ICON_ID + 1) << 16 | WM_CONTEXTMENU)
        self.assertEqual(icon.open_menu.call_count, 2)
        icon.menu_open = True
        icon.on_message(0, ICON_ID << 16 | WM_CONTEXTMENU)
        self.assertEqual(icon.open_menu.call_count, 2)

    def test_queues_tray_reload_until_stop_confirmation_is_dismissed(self):
        controls = wallpaper.WallpaperControls(Path.cwd())
        controls.commands.put("reload")
        controls.commands.put("settings")
        with patch.object(controls, "open_settings") as open_settings:
            self.assertFalse(controls.poll())
            open_settings.assert_called_once()
        with patch.object(controls, "dialog_open", side_effect=[True, False, False]):
            self.assertFalse(controls.take_reload())
            self.assertTrue(controls.take_reload())
            self.assertFalse(controls.take_reload())

    def test_launches_bundled_settings_with_the_running_wallpaper_profile(self):
        with TemporaryDirectory() as folder:
            profile = Path(folder)
            application = profile / "bin" / "RetroNativeWallpaper.exe"
            controls = wallpaper.WallpaperControls(profile)
            with patch.object(wallpaper.sys, "frozen", True, create=True), patch.object(
                    wallpaper.sys, "executable", str(application)), patch.object(
                    wallpaper.subprocess, "Popen") as launch:
                controls.open_settings()
            args, options = launch.call_args
            self.assertEqual(args[0], [str(application.with_name("RetroNativeWallpaperSettings.exe")),
                                       "--profile", str(profile)])
            self.assertEqual(options["cwd"], profile)
