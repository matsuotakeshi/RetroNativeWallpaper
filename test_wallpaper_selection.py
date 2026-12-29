import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from wallpaper_selection import (
    due_rotation_candidate,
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

    def test_due_rotation_skips_paused_and_unavailable_tiles_in_wait_order(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            paths = [root / str(index) for index in range(5)]
            systems = [{"id": str(index)} for index in range(5)]
            games = {index: (system, root / f"game{index}") for index, system in enumerate(systems)}
            for index, seconds in ((0, 30), (1, 10), (2, 10), (3, 1)):
                paths[index].touch()
                os.utime(paths[index], ns=(seconds * 10**9, seconds * 10**9))
            replacement = (systems[2], root / "replacement")
            catalog = Mock(side_effect=[[], [replacement]])
            self.assertEqual(
                due_rotation_candidate(
                    paths, [[0, 2, 1, 4], [3]], {1}, games, list(games.values()), set(), catalog
                ),
                (2, 0, replacement),
            )
            self.assertEqual([call.args[0] for call in catalog.call_args_list], systems[1:3])
            catalog.reset_mock()
            self.assertIsNone(
                due_rotation_candidate(
                    paths, [[4], [0, 1, 2, 3]], {1}, games, list(games.values()), set(), catalog
                )
            )
            catalog.assert_not_called()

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
            lists.catalog_games.side_effect = lambda system, rows, **kwargs: [
                (system, row) for row in rows
            ]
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
            lists.catalog_games.assert_called_once_with(second, sorted(paths), randomize=True)
