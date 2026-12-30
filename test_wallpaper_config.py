import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from favorites import save_favorites
from launch_options import load_config
from settings_store import SettingsDocument
from wallpaper_config import (
    configured_games,
    display_settings,
    initialize_profile,
    load_wallpaper_settings,
    systems_directory,
    wallpaper_cycle_settings,
    wallpaper_worker_config,
    wallpaper_worker_spec,
)
from wallpaper_lists import WallpaperLists


class WallpaperConfigurationTests(unittest.TestCase):
    def test_display_and_cycle_settings_are_independent_of_native_window(self):
        self.assertEqual(display_settings({}), [30, 0, 64, 100, True])
        self.assertEqual(wallpaper_cycle_settings({}), {"cycle_enabled": False})
        self.assertEqual(
            wallpaper_cycle_settings({"cycle_enabled": True}),
            {"cycle_enabled": True, "cycle_seconds": 240, "independent_jitter_seconds": 60},
        )

    def test_reload_validates_before_rescanning_games(self):
        cfg = {"overlay": []}
        profile = Path("profile")
        config_path = profile / "config.json"
        with (
            patch("wallpaper_config.load_config", return_value=cfg),
            patch("wallpaper_config.configured_games") as choose,
        ):
            with self.assertRaisesRegex(ValueError, "overlay must be a JSON object"):
                load_wallpaper_settings(profile, config_path, [], [], 64)
            choose.assert_not_called()
            cfg["overlay"] = {}
            games, scanned = [("system", "rom")], {"catalog": []}
            choose.return_value = games, scanned
            result = load_wallpaper_settings(profile, config_path, [], [], 64)
        self.assertIs(result[0], cfg)
        self.assertIs(result[1], games)
        self.assertIs(result[2], scanned)
        choose.assert_called_once_with(profile, cfg, [], [], 64)

    def test_worker_config_keeps_profile_unchanged_and_resolves_shared_paths(self):
        profile = Path.cwd()
        config = {"overlay": {"enabled": True}, "system_dir": "bios", "assets_dir": "assets"}
        cycle = {"cycle_enabled": True, "cycle_seconds": 60}
        result = wallpaper_worker_config(config, profile, 20, cycle)
        self.assertEqual(
            result,
            {
                **config,
                **cycle,
                "system_dir": str(profile / "bios"),
                "assets_dir": str(profile / "assets"),
                "fade_enabled": False,
                "independent_max_fps": 20,
                "save_dir": str(profile / "save"),
            },
        )
        self.assertEqual(config["system_dir"], "bios")
        self.assertIsNot(result["overlay"], config["overlay"])

    def test_worker_spec_only_samples_duration_for_rotating_titles(self):
        system = {"id": "nes", "rom_dir": "roms"}
        rom = Path("Game.nes")
        cfg = {"cycle_enabled": True}
        duration = Mock(return_value=42)
        kwargs = dict(
            parent=1,
            icons=2,
            x=3,
            y=4,
            geometry_tag="geometry",
            log_path="log",
            brightness=0.5,
            playback_event="session",
            visibility_event="tile",
            rotation_path=Path("rotation"),
            gate=Path("gate"),
            workspace_path=Path("workspace"),
            duration_seconds=duration,
        )
        result = wallpaper_worker_spec(system, rom, 0, cfg, cfg, set(), **kwargs)
        self.assertEqual(
            result,
            dict(
                system=system,
                rom=str(rom),
                index=0,
                cfg={"cycle_enabled": True},
                parent=1,
                insert_after=2,
                rect=(3, 4, 1, 1),
                wallpaper_geometry="geometry",
                title="Game",
                log="log",
                brightness=0.5,
                playback_event="session",
                visibility_event="tile",
                duration=42,
                rotation_due="rotation",
                gate="gate",
                hide_cursor=False,
                content_dir="workspace",
            ),
        )
        duration.assert_called_once_with(cfg, system=system)
        duration.reset_mock()
        fixed = wallpaper_worker_spec(system, rom, 0, cfg, cfg, {rom}, **kwargs)
        self.assertFalse(fixed["cfg"]["cycle_enabled"])
        self.assertIsNone(fixed["rotation_due"])
        self.assertEqual(fixed["duration"], 0)
        duration.assert_not_called()
        self.assertTrue(cfg["cycle_enabled"])

    def test_copied_profile_reads_and_edits_only_its_own_json(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "saver"
            systems = source / "machines"
            roms = source / "roms"
            systems.mkdir(parents=True)
            roms.mkdir()
            (roms / "Example.nes").touch()
            main = source / "config.json"
            main.write_text(
                json.dumps(
                    {
                        "systems_dir": "machines",
                        "save_dir": "other",
                        "independent_max_fps": 25,
                        "unknown": [123],
                    }
                ),
                encoding="utf-8",
            )
            machine = systems / "nes.json"
            machine.write_text(
                json.dumps(
                    {
                        "id": "nes",
                        "name": "NES",
                        "enabled": True,
                        "core": "cores/nes.dll",
                        "rom_dir": "roms",
                    }
                ),
                encoding="utf-8",
            )
            original = main.read_bytes(), machine.read_bytes()
            root = Path(folder) / "wallpaper"
            path = initialize_profile(root, main)
            config = load_config(path)
            self.assertEqual(config["systems_dir"], "systems")
            self.assertEqual(config["save_dir"], "save")
            games, catalogs = configured_games(root, config, [], [], 64)
            self.assertEqual(len(games), 1)
            system, rom = games[0]
            self.assertEqual(rom, (roms / "Example.nes").resolve())
            self.assertEqual(Path(system["core"]), (source / "cores/nes.dll").resolve())
            self.assertTrue(system["isolated_save_dir"])
            self.assertIn(str(root.resolve() / "systems/nes.json"), catalogs)
            SettingsDocument(path).save({("independent_max_fps",): 12})
            self.assertEqual(load_config(initialize_profile(root))["independent_max_fps"], 12)
            self.assertEqual(load_config(path)["unknown"], [123])
            self.assertEqual((main.read_bytes(), machine.read_bytes()), original)

    def test_external_machine_settings_are_rejected_for_wallpaper_profiles(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / "wallpaper"
            with self.assertRaisesRegex(ValueError, "inside"):
                systems_directory(root, {"systems_dir": "../saver/systems"})

    def test_saver_installation_cannot_be_used_as_the_wallpaper_profile(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "RetroNativeSaver.scr").touch()
            with self.assertRaisesRegex(ValueError, "outside"):
                initialize_profile(root)

    def test_registered_lists_affect_wallpaper_selection(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            roms = root / "roms"
            systems = root / "systems"
            roms.mkdir()
            systems.mkdir()
            first, second = roms / "First.nes", roms / "Second.nes"
            first.touch()
            second.touch()
            system = {
                "id": "nes",
                "name": "NES",
                "core": "nes.dll",
                "rom_dir": "roms",
                "extensions": [".nes"],
            }
            (systems / "nes.json").write_text(json.dumps(system), encoding="utf-8")
            lists = WallpaperLists(root)
            lists.toggle_favorite(system, second)
            games, _ = configured_games(root, {}, [], [], 64)
            self.assertEqual(games[0][1], second.resolve())
            lists.toggle_blacklist(system, second)
            games, _ = configured_games(root, {}, [], [], 64)
            self.assertEqual(games[0][1], first.resolve())
            lists.toggle_blacklist(system, second)
            games, _ = configured_games(root, {}, [], [], 64)
            self.assertEqual(games[0][1], second.resolve())

    def test_startup_input_stays_with_the_matching_rom_in_seeds_and_catalogs(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "systems").mkdir()
            machine = root / "systems/nes.json"
            machine.write_text(
                json.dumps(
                    {
                        "id": "nes",
                        "name": "NES",
                        "core": "nes.dll",
                        "rom_dir": ".",
                        "extensions": [".nes"],
                    }
                ),
                encoding="utf-8",
            )
            first, second, normal = (root / f"{name}.nes" for name in ("A", "B", "C"))
            for rom in (first, second, normal):
                rom.touch()
            sequence = [
                {"delay_seconds": 2, "device": "keyboard", "key": "Enter"},
                {"delay_seconds": 3, "device": "joypad", "key": "Start"},
            ]
            save_favorites(
                root / "favorites.json",
                {
                    "items": [
                        {"system": "nes", "rom": str(first)},
                        {"system": "nes", "rom": str(second), "startup_input": sequence},
                    ]
                },
            )
            with patch("wallpaper_lists.random.shuffle"):
                games, catalogs = configured_games(root, {}, [], [], 1)
            self.assertEqual(games[0][1], first)
            self.assertNotIn("_favorite_startup_input", games[0][0])
            entries = {rom: system for system, rom in next(iter(catalogs.values()))}
            self.assertEqual(entries[second]["_favorite_startup_input"], sequence)
            self.assertNotIn("_favorite_startup_input", entries[normal])
            with patch("wallpaper_lists.random.shuffle", side_effect=lambda rows: rows.reverse()):
                games, _ = configured_games(root, {}, [], [], 1)
            self.assertEqual(games[0][1], second)
            self.assertEqual(games[0][0]["_favorite_startup_input"], sequence)
            games, _ = configured_games(root, {}, [machine], [second, normal], 2)
            self.assertEqual(games[0][0]["_favorite_startup_input"], sequence)
            self.assertNotIn("_favorite_startup_input", games[1][0])

    def test_automatic_initial_selection_shuffles_ordinary_roms_and_catalog(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "systems").mkdir()
            system = {
                "id": "nes",
                "name": "NES",
                "core": "nes.dll",
                "rom_dir": ".",
                "extensions": [".nes"],
            }
            machine = root / "systems/nes.json"
            machine.write_text(json.dumps(system), encoding="utf-8")
            roms = [root / f"{name}.nes" for name in ("A", "B", "C", "D")]
            for rom in roms:
                rom.touch()
            WallpaperLists(root).toggle_blacklist(system, roms[3])
            with patch("wallpaper_lists.random.shuffle"):
                first, catalogs = configured_games(root, {}, [], [], 64)
            with patch("wallpaper_lists.random.shuffle", side_effect=lambda rows: rows.reverse()):
                second, shuffled = configured_games(root, {}, [], [], 64)
            self.assertEqual(first[0][1], roms[0].resolve())
            self.assertEqual(second[0][1], roms[2].resolve())
            self.assertEqual(
                [rom for _, rom in next(iter(catalogs.values()))],
                [rom.resolve() for rom in roms[:3]],
            )
            self.assertEqual(
                [rom for _, rom in next(iter(shuffled.values()))],
                [rom.resolve() for rom in reversed(roms[:3])],
            )
            with patch("wallpaper_lists.random.shuffle") as shuffle:
                fixed, _ = configured_games(root, {}, [machine], [roms[1]], 64)
            self.assertEqual(fixed[0][1], roms[1].resolve())
            shuffle.assert_not_called()
