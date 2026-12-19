import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from launch_options import load_config
from settings_store import SettingsDocument
from wallpaper_config import configured_games, initialize_profile, systems_directory
from wallpaper_lists import WallpaperLists


class WallpaperConfigurationTests(unittest.TestCase):
    def test_copied_profile_reads_and_edits_only_its_own_json(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "saver"
            systems = source / "machines"
            roms = source / "roms"
            systems.mkdir(parents=True)
            roms.mkdir()
            (roms / "Example.nes").touch()
            main = source / "config.json"
            main.write_text(json.dumps({"systems_dir": "machines", "save_dir": "other",
                                       "independent_max_fps": 25, "unknown": [123]}), encoding="utf-8")
            machine = systems / "nes.json"
            machine.write_text(json.dumps({"id": "nes", "name": "NES", "enabled": True,
                                          "core": "cores/nes.dll", "rom_dir": "roms"}), encoding="utf-8")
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
            system = {"id": "nes", "name": "NES", "core": "nes.dll",
                      "rom_dir": "roms", "extensions": [".nes"]}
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
