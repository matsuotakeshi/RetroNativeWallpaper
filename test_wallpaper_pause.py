import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from settings_store import updated_config
from wallpaper_pause import (
    PlaybackRules,
    WindowsPlaybackState,
    apply_session_pause,
    reconcile_monitor_pauses,
)


class WallpaperPauseTests(unittest.TestCase):
    def setUp(self):
        self.state = Mock()
        self.state.on_battery.return_value = True
        self.state.in_remote_session.return_value = True
        self.state.is_desktop.return_value = False
        self.state.process_name.return_value = "NotePad.EXE"
        self.layout = SimpleNamespace(monitors=((0, 0, 1920, 1080), (1920, 0, 4480, 1080)))

    def test_session_pause_reason_change_and_resume_preserve_deadline_identity(self):
        kernel = Mock()
        clock = Mock(side_effect=[10.0, 18.0])
        deadlines = [15.0, 20.0]
        original = deadlines
        paused_at = apply_session_pause("battery power", None, deadlines, 42, kernel, clock)
        self.assertEqual(paused_at, 10.0)
        self.assertEqual(deadlines, [15.0, 20.0])
        paused_at = apply_session_pause("display power", paused_at, deadlines, 42, kernel, clock)
        self.assertEqual(paused_at, 10.0)
        self.assertEqual(clock.call_count, 1)
        paused_at = apply_session_pause(None, paused_at, deadlines, 42, kernel, clock)
        self.assertIsNone(paused_at)
        self.assertIs(deadlines, original)
        self.assertEqual(deadlines, [23.0, 28.0])
        self.assertEqual(kernel.ResetEvent.call_count, 2)
        kernel.SetEvent.assert_called_once_with(42)

    def test_session_pause_failure_does_not_change_startup_deadlines_or_clock(self):
        for reason in (None, "display power"):
            with self.subTest(reason=reason):
                kernel = Mock()
                kernel.SetEvent.return_value = kernel.ResetEvent.return_value = False
                clock = Mock()
                deadlines = [15.0, 20.0]
                with self.assertRaisesRegex(RuntimeError, "playback state"):
                    apply_session_pause(reason, 10.0, deadlines, 42, kernel, clock)
                self.assertEqual(deadlines, [15.0, 20.0])
                clock.assert_not_called()

    def test_monitor_pause_changes_apply_in_order_and_keep_unchanged_tiles(self):
        previous = {0: "covered", 1: "covered"}
        current = {1: "foreground window", 2: "covered"}
        set_visibility = Mock()
        reconcile_monitor_pauses(
            current, previous, [[0, 1], [2], [3]], [10, 11, 12, 13], set_visibility
        )
        self.assertEqual(
            [call.args for call in set_visibility.call_args_list],
            [(10, False), (11, False), (13, True)],
        )
        self.assertEqual(previous, {0: "covered", 1: "covered"})
        self.assertEqual(current, {1: "foreground window", 2: "covered"})

    def test_monitor_pause_failure_preserves_caller_state(self):
        previous = {0: "covered"}
        current = {1: "covered"}
        set_visibility = Mock(side_effect=OSError("event failure"))
        with self.assertRaisesRegex(OSError, "event failure"):
            reconcile_monitor_pauses(current, previous, [[0], [1]], [10, 11], set_visibility)
        set_visibility.assert_called_once_with(10, False)
        self.assertEqual(previous, {0: "covered"})

    def test_legacy_profile_has_no_additional_pause_rules(self):
        config = {"wallpaper_pause_when_covered": True}
        self.assertEqual(
            PlaybackRules.from_config(config).sample(self.state, self.layout), (None, None)
        )
        self.assertEqual(self.state.mock_calls, [])

    def test_each_session_rule_is_independently_enabled(self):
        for field, expected, probe in (
            ("wallpaper_pause_on_battery", "battery power", "on_battery"),
            ("wallpaper_pause_on_remote_desktop", "remote desktop", "in_remote_session"),
        ):
            with self.subTest(field=field):
                rules = PlaybackRules.from_config({field: True})
                self.assertEqual(rules.sample(self.state, self.layout), (expected, None))
                getattr(self.state, probe).return_value = False
                self.assertEqual(rules.sample(self.state, self.layout), (None, None))

    def test_desktop_only_follows_the_foreground_window_between_monitors(self):
        rules = PlaybackRules.from_config({"wallpaper_desktop_only": True})
        for index, monitor in enumerate(self.layout.monitors):
            self.state.monitor_rect.return_value = monitor
            self.assertEqual(rules.sample(self.state, self.layout), (None, index))
        self.state.monitor_rect.return_value = (-1920, 0, 0, 1080)
        self.assertEqual(rules.sample(self.state, self.layout), (None, None))
        self.state.is_desktop.return_value = True
        self.state.monitor_rect.reset_mock()
        self.assertEqual(rules.sample(self.state, self.layout), (None, None))
        self.state.monitor_rect.assert_not_called()

    def test_listed_app_still_pauses_all_monitors_with_desktop_only_enabled(self):
        rules = PlaybackRules.from_config(
            {
                "wallpaper_desktop_only": True,
                "wallpaper_foreground_apps": ["notepad.exe"],
                "wallpaper_pause_on_foreground_apps": True,
            }
        )
        self.assertEqual(
            rules.sample(self.state, self.layout), ("foreground application: NotePad.EXE", None)
        )
        self.state.monitor_rect.assert_not_called()

    def test_app_matching_is_exact_case_insensitive_and_requires_enablement(self):
        config = {"wallpaper_foreground_apps": ["notepad.exe"]}
        self.assertEqual(
            PlaybackRules.from_config(config).sample(self.state, self.layout), (None, None)
        )
        config["wallpaper_pause_on_foreground_apps"] = True
        rules = PlaybackRules.from_config(config)
        self.assertEqual(
            rules.sample(self.state, self.layout), ("foreground application: NotePad.EXE", None)
        )
        self.state.process_name.return_value = "my-notepad.exe"
        self.assertEqual(rules.sample(self.state, self.layout), (None, None))
        self.state.process_name.return_value = None
        self.assertEqual(rules.sample(self.state, self.layout), (None, None))

    def test_setting_saves_line_separated_exe_names_as_json_list(self):
        field = ("wallpaper_foreground_apps",)
        saved = updated_config({}, {field: "notepad.exe\n\nAPP With Spaces.EXE\nNOTEPAD.exe\n"})
        self.assertEqual(
            [name.casefold() for name in saved[field[0]]], ["notepad.exe", "app with spaces.exe"]
        )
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
