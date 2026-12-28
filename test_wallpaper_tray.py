import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

if sys.platform == "win32":
    import native_wallpaper as wallpaper
    from wallpaper_tray import ICON_ID, NIN_KEYSELECT, WM_CONTEXTMENU, NotificationIcon


@unittest.skipUnless(sys.platform == "win32", "Windows windowed executable")
class WallpaperStreamTests(unittest.TestCase):
    def test_explorer_and_worker_have_writable_streams_without_a_console(self):
        for args in (["wallpaper.exe"], ["wallpaper.exe", "--worker", "tile.json"]):
            with self.subTest(args=args):
                runtime = Mock(frozen=True, argv=args, stdout=None, stderr=None)
                with (
                    patch.object(wallpaper, "sys", runtime),
                    patch.object(wallpaper.KERNEL, "AttachConsole", return_value=False) as attach,
                    patch.object(wallpaper.KERNEL, "GetConsoleWindow", return_value=0),
                ):
                    wallpaper.setup_wallpaper_streams()
                if len(args) == 1:
                    attach.assert_called_once_with(-1)
                else:
                    attach.assert_not_called()
                with runtime.stdout, runtime.stderr:
                    runtime.stdout.write("first frame\n")
                    runtime.stderr.flush()

    def test_console_launch_preserves_redirection_and_uses_parent_for_missing_stream(self):
        redirected = Mock()
        runtime = Mock(
            frozen=True, argv=["wallpaper.exe", "--version"], stdout=redirected, stderr=None
        )
        with (
            patch.object(wallpaper, "sys", runtime),
            patch.object(wallpaper.KERNEL, "AttachConsole", return_value=True) as attach,
            patch.object(wallpaper.KERNEL, "GetConsoleWindow", return_value=123),
            patch("builtins.open") as stream,
        ):
            wallpaper.setup_wallpaper_streams()
        attach.assert_called_once_with(-1)
        self.assertIs(runtime.stdout, redirected)
        stream.assert_called_once_with("CONOUT$", "w", encoding="utf-8", buffering=1)
        self.assertIs(runtime.stderr, stream.return_value)


@unittest.skipUnless(sys.platform == "win32", "Windows notification area")
class WallpaperTrayTests(unittest.TestCase):
    def test_registers_and_releases_hotkeys_and_dispatches_available_commands(self):
        controls = wallpaper.WallpaperControls(Path.cwd())
        power = wallpaper.WallpaperPowerWindow(controls.commands)
        power.hwnd = 123
        with (
            patch.object(wallpaper.USER, "RegisterPowerSettingNotification", return_value=1),
            patch.object(wallpaper.USER, "RegisterHotKey", side_effect=[True, False]) as register,
            patch.object(wallpaper.USER, "UnregisterHotKey") as unregister,
            patch.object(power, "_unregister_power_notification"),
        ):
            power._show_created_window()
            self.assertEqual(
                register.call_args_list,
                [call(123, 1, 0x4007, ord("R")), call(123, 2, 0x4007, ord("L"))],
            )
            self.assertEqual(power.registered_hotkeys, {1})
            power._proc(123, wallpaper.WM_HOTKEY, 1, 0)
            controls.poll()
            self.assertTrue(controls.take_reload())
            self.assertFalse(controls.take_lists())
            power._proc(123, wallpaper.saver.WM_DESTROY, 0, 0)
            unregister.assert_called_once_with(123, 1)
            self.assertFalse(power.registered_hotkeys)

    def test_rom_hotkey_waits_for_stop_dialog_and_is_taken_once(self):
        controls = wallpaper.WallpaperControls(Path.cwd())
        power = wallpaper.WallpaperPowerWindow(controls.commands)
        power.registered_hotkeys.add(2)
        power._proc(123, wallpaper.WM_HOTKEY, 2, 0)
        controls.poll()
        with patch.object(controls, "dialog_open", side_effect=[True, False, False]):
            self.assertFalse(controls.take_lists())
            self.assertTrue(controls.take_lists())
            self.assertFalse(controls.take_lists())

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

    def test_shuffle_menu_dispatches_a_one_time_request(self):
        controls = wallpaper.WallpaperControls(Path.cwd())
        icon = NotificationIcon.__new__(NotificationIcon)
        icon.commands = controls.commands
        icon.window = 123
        icon.data = wallpaper.ct.create_string_buffer(1)
        icon.notify = Mock()
        icon.icon_rect = Mock(return_value=1)
        icon.user = Mock()
        icon.user.TrackPopupMenu.return_value = 3
        with patch("wallpaper_tray._tr", side_effect=lambda label: label):
            icon.open_menu()
        self.assertEqual(
            icon.user.AppendMenuW.call_args_list[2].args[2:], (3, "全タイルをシャッフル")
        )
        controls.poll()
        with patch.object(controls, "dialog_open", side_effect=[True, False, False]):
            self.assertFalse(controls.take_shuffle())
            self.assertTrue(controls.take_shuffle())
            self.assertFalse(controls.take_shuffle())
        self.assertFalse(controls.take_reload())

    def test_launches_bundled_settings_with_the_running_wallpaper_profile(self):
        with TemporaryDirectory() as folder:
            profile = Path(folder)
            application = profile / "bin" / "RetroNativeWallpaper.exe"
            controls = wallpaper.WallpaperControls(profile)
            with (
                patch.object(wallpaper.sys, "frozen", True, create=True),
                patch.object(wallpaper.sys, "executable", str(application)),
                patch.object(wallpaper.subprocess, "Popen") as launch,
            ):
                controls.open_settings()
            args, options = launch.call_args
            self.assertEqual(
                args[0],
                [
                    str(application.with_name("RetroNativeWallpaperSettings.exe")),
                    "--profile",
                    str(profile),
                ],
            )
            self.assertEqual(options["cwd"], profile)
