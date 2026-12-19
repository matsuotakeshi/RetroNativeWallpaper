import unittest
from unittest.mock import Mock

from settings_store import updated_config
from wallpaper_pause import PlaybackRules, WindowsPlaybackState


class WallpaperPauseTests(unittest.TestCase):
    def setUp(self):
        self.state = Mock()
        self.state.on_battery.return_value = True
        self.state.in_remote_session.return_value = True
        self.state.is_desktop.return_value = False
        self.state.process_name.return_value = "NotePad.EXE"
        self.layout = object()

    def test_legacy_profile_has_no_additional_pause_rules(self):
        config = {"wallpaper_pause_when_covered": True}
        self.assertIsNone(PlaybackRules.from_config(config).reason(self.state, self.layout))
        self.assertEqual(self.state.mock_calls, [])

    def test_each_session_rule_is_independently_enabled(self):
        for field, expected, probe in (
            ("wallpaper_pause_on_battery", "battery power", "on_battery"),
            ("wallpaper_pause_on_remote_desktop", "remote desktop", "in_remote_session"),
            ("wallpaper_desktop_only", "desktop not in foreground", "is_desktop"),
        ):
            with self.subTest(field=field):
                rules = PlaybackRules.from_config({field: True})
                self.assertEqual(rules.reason(self.state, self.layout), expected)
                getattr(self.state, probe).return_value = False if probe != "is_desktop" else True
                self.assertIsNone(rules.reason(self.state, self.layout))

    def test_app_matching_is_exact_case_insensitive_and_requires_enablement(self):
        config = {"wallpaper_foreground_apps": ["notepad.exe"]}
        self.assertIsNone(PlaybackRules.from_config(config).reason(self.state, self.layout))
        config["wallpaper_pause_on_foreground_apps"] = True
        rules = PlaybackRules.from_config(config)
        self.assertEqual(rules.reason(self.state, self.layout), "foreground application: NotePad.EXE")
        self.state.process_name.return_value = "my-notepad.exe"
        self.assertIsNone(rules.reason(self.state, self.layout))
        self.state.process_name.return_value = None
        self.assertIsNone(rules.reason(self.state, self.layout))

    def test_setting_saves_line_separated_exe_names_as_json_list(self):
        field = ("wallpaper_foreground_apps",)
        saved = updated_config({}, {field: "notepad.exe\n\nAPP With Spaces.EXE\nNOTEPAD.exe\n"})
        self.assertEqual([name.casefold() for name in saved[field[0]]],
                         ["notepad.exe", "app with spaces.exe"])
        with self.assertRaises(ValueError):
            updated_config({}, {field: r"C:\Apps\Notepad.exe"})

    def test_ignores_a_minimized_window_left_as_foreground_by_the_shell(self):
        state = WindowsPlaybackState.__new__(WindowsPlaybackState)
        state.user = Mock()
        state.user.GetForegroundWindow.return_value = 123
        state.user.IsWindowVisible.return_value = True
        state.user.IsIconic.return_value = True
        self.assertIsNone(state.foreground())
        state.user.IsIconic.return_value = False
        self.assertEqual(state.foreground(), 123)
