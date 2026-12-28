import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import wallpaper_startup as startup

if sys.platform == "win32":
    import winreg


@unittest.skipUnless(sys.platform == "win32", "Windows sign-in registration")
class WallpaperStartupTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix="wallpaper startup ")
        self.addCleanup(folder.cleanup)
        self.bin = Path(folder.name)
        self.profile = self.bin / "profile with spaces"
        self.exe = self.bin / "RetroNativeWallpaperSettings.exe"
        self.exe.touch()
        self.exe.with_name("RetroNativeWallpaper.exe").touch()
        self.key = rf"Software\RetroNativeWallpaperTest-{uuid4()}"
        self.addCleanup(self.delete_test_key)
        for patcher in (
            patch.object(startup, "RUN_KEY", self.key),
            patch.object(startup.sys, "executable", str(self.exe)),
            patch.object(startup.sys, "frozen", True, create=True),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def delete_test_key(self):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, self.key)
        except FileNotFoundError:
            pass

    def test_register_replace_and_remove_only_the_wallpaper_entry(self):
        startup.unregister_startup(self.profile)
        self.assertEqual(startup.registration_status(self.profile), "missing")
        startup.register_startup(self.profile)
        self.assertEqual(startup.registration_status(self.profile), "current")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key, 0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, "UnrelatedApp", 0, winreg.REG_SZ, "other.exe")
        other = self.bin / "other profile"
        self.assertEqual(startup.registration_status(other), "other")
        startup.register_startup(other)
        self.assertEqual(startup.registration_status(other), "current")
        startup.unregister_startup(other)
        startup.unregister_startup(other)
        self.assertEqual(startup.registration_status(other), "missing")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key) as key:
            self.assertEqual(winreg.QueryValueEx(key, "UnrelatedApp")[0], "other.exe")

    def test_preserves_a_same_name_registration_created_by_another_application(self):
        value = r"C:\Apps\unrelated.exe"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.key) as key:
            winreg.SetValueEx(key, startup.ENTRY_NAME, 0, winreg.REG_SZ, value)
        self.assertEqual(startup.registration_status(self.profile), "foreign")
        for action in (startup.register_startup, startup.unregister_startup):
            with self.assertRaises(ValueError):
                action(self.profile)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key) as key:
            self.assertEqual(winreg.QueryValueEx(key, startup.ENTRY_NAME)[0], value)

    def test_registered_command_passes_exact_profile_and_launcher_starts_without_console(self):
        startup.register_startup(self.profile)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key) as key:
            command, kind = winreg.QueryValueEx(key, startup.ENTRY_NAME)
        self.assertEqual(kind, winreg.REG_SZ)
        self.assertEqual(
            startup.windows_arguments(command),
            [str(self.exe), "--launch-wallpaper", "--profile", str(self.profile)],
        )
        with patch.object(startup.subprocess, "Popen") as launch:
            startup.launch_wallpaper(self.profile)
        self.assertEqual(
            launch.call_args.args[0],
            [str(self.exe.with_name("RetroNativeWallpaper.exe")), "--profile", str(self.profile)],
        )
        self.assertEqual(
            launch.call_args.kwargs["creationflags"], startup.subprocess.CREATE_NO_WINDOW
        )
