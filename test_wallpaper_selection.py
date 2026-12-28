import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from wallpaper_selection import (
    wallpaper_fill_candidates,
    wallpaper_rotation_pick,
    wallpaper_shuffle_candidates,
)


class WallpaperSelectionTests(unittest.TestCase):
    def test_rotation_preserves_machine_override_and_avoids_playing_and_failed_titles(self):
        system = {"id": "nes"}
        preferred = dict(system, _favorite_startup_input={"enabled": True})
        playing = [(system, Path("Game (World).nes"))]
        failed = Path("Failed.nes")
        candidate = (preferred, Path("Other.nes"))
        catalog = [*playing, (system, Path("Game (Japan).nes")), (system, failed), candidate]
        self.assertEqual(wallpaper_rotation_pick(catalog, playing, {failed}), candidate)
        self.assertIsNone(wallpaper_rotation_pick(catalog[:-1], playing, {failed}))

    def test_shuffle_excludes_duplicate_titles_without_changing_input(self):
        system = {"id": "nes"}
        catalog = [
            (system, Path("Other (Japan).nes")),
            (system, Path("Other (World).nes")),
            (system, Path("Game (World).nes")),
        ]
        original = catalog.copy()
        playing = [(system, Path("Game (Japan).nes"))]
        with patch("wallpaper_selection.random.shuffle") as shuffle:
            self.assertEqual(
                list(wallpaper_shuffle_candidates(catalog, playing, set())), catalog[:1]
            )
        shuffle.assert_called_once()
        self.assertEqual(catalog, original)

    def test_fill_interleaves_catalogs_deduplicates_titles_and_reuses_scan(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            first = {"id": "nes", "_config_path": "nes", "rom_dir": folder}
            second = {"id": "sfc", "_config_path": "sfc", "rom_dir": folder}
            games = [(first, root / "Seed.nes"), (second, root / "Seed.sfc")]
            existing = [
                (first, root / "Seed (Japan).nes"),
                (first, root / "Alpha.nes"),
                (first, root / "Beta.nes"),
            ]
            paths = [root / "Zeta.sfc", root / "Delta.sfc"]
            scan = Mock(return_value=paths)
            lists = Mock()
            lists.catalog_games.side_effect = lambda system, rows: [(system, row) for row in rows]
            extras = wallpaper_fill_candidates(games, 3, {"nes": existing}, lists, scan=scan)
            self.assertEqual(
                extras,
                [
                    (second, root / "Delta.sfc"),
                    (first, root / "Alpha.nes"),
                    (second, root / "Zeta.sfc"),
                ],
            )
            scan.assert_called_once_with(second)
            lists.catalog_games.assert_called_once_with(second, sorted(paths))
