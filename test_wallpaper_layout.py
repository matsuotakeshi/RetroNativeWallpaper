import contextlib
import io
import unittest
from unittest.mock import Mock, patch

from wallpaper_layout import (
    build_wallpaper_slots,
    cover_wallpaper_cell,
    fill_initial_grids,
    limit_initial_games,
    redistribute_empty_monitors,
    tile_rectangles,
    wallpaper_grids,
)


class WallpaperLayoutTests(unittest.TestCase):
    def test_initial_game_limit_preserves_fixed_rom_startup_policy(self):
        games = ["a", "b", "c"]
        with patch("builtins.print") as output:
            self.assertIs(limit_initial_games(games, 3, {}, first_layout=True), games)
            with self.assertRaisesRegex(ValueError, "requested ROM count exceeds"):
                limit_initial_games(games, 2, {}, first_layout=True)
            self.assertEqual(
                limit_initial_games(games, 2, {"catalog": []}, first_layout=True), ["a", "b"]
            )
            output.assert_not_called()
            self.assertEqual(limit_initial_games(games, 2, {}, first_layout=False), ["a", "b"])
        output.assert_called_once_with(
            "[wallpaper] showing 2 of 3 requested ROMs on the current displays", flush=True
        )
        self.assertEqual(games, ["a", "b", "c"])

    def test_initial_grid_recalculates_for_limited_titles_and_launches_in_order(self):
        sizes = [(1920, 1080), (1920, 1080)]
        tile_indices = [[0], []]
        picker = Mock(side_effect=[((2, 1), (2, 1)), ((1, 1), (1, 1))])
        fill = Mock(return_value=[])
        launch = Mock()
        game = ("system", "seed")
        self.assertEqual(
            fill_initial_grids(
                sizes,
                tile_indices,
                {0: 1.3},
                [0],
                [game],
                64,
                {},
                monitor_count=2,
                grid_picker=picker,
                fill_candidates=fill,
                launch=launch,
            ),
            ((1, 1), (1, 1)),
        )
        fill.assert_called_once_with(3)
        self.assertEqual([call.args[2] for call in picker.call_args_list], [64, 2])
        launch.assert_called_once_with(*game, 1)

    def test_initial_grid_does_not_fetch_extras_when_all_cells_are_filled(self):
        fill, launch = Mock(), Mock()
        self.assertEqual(
            fill_initial_grids(
                [(800, 600)],
                [[0]],
                {0: 1.3},
                [0],
                [("s", "rom")],
                64,
                {},
                monitor_count=1,
                grid_picker=Mock(return_value=((1, 1),)),
                fill_candidates=fill,
                launch=launch,
            ),
            ((1, 1),),
        )
        fill.assert_not_called()
        launch.assert_not_called()

    def test_redistribution_moves_before_launch_and_respects_live_worker_limit(self):
        indices = [[0, 1], [], [], []]
        visibility = Mock()
        events = [10, 11]
        game = ("system", "seed")

        def launch(system, rom, monitor):
            self.assertEqual((system, rom), game)
            indices[monitor].append(len(events))
            events.append(12)

        redistribute_empty_monitors(
            indices,
            events,
            {1: "covered"},
            fallback_game=lambda: game,
            worker_count=lambda: len(events),
            maximum=3,
            set_visibility=visibility,
            launch=launch,
        )
        self.assertEqual(indices, [[0], [1], [2], []])
        visibility.assert_called_once_with(11, True)

    def test_four_games_adapt_to_the_monitor_shape(self):
        aspects = [4 / 3] * 4
        self.assertEqual(
            build_wallpaper_slots(1920, 1080, aspects),
            [
                (0, 0, 960, 540),
                (960, 0, 960, 540),
                (0, 540, 960, 540),
                (960, 540, 960, 540),
            ],
        )
        self.assertEqual(
            build_wallpaper_slots(3440, 1080, aspects),
            [(x, 0, 860, 1080) for x in range(0, 3440, 860)],
        )

    def test_mixed_aspects_share_row_width_proportionally(self):
        self.assertEqual(
            build_wallpaper_slots(1200, 400, [2, 1]),
            [
                (0, 0, 800, 400),
                (800, 0, 400, 400),
            ],
        )

    def test_odd_monitor_size_is_covered_with_at_most_four_rows(self):
        width, height = 1081, 1921
        rects = build_wallpaper_slots(width, height, [4 / 3] * 17)
        self.assertEqual(len(rects), 17)
        self.assertEqual(len({y for _, y, _, _ in rects}), 4)
        self.assertEqual(sum(w * h for _, _, w, h in rects), width * height)
        self.assertTrue(all(w > 0 and h > 0 for _, _, w, h in rects))

    def test_grid_adds_games_to_limit_edge_cropping(self):
        self.assertEqual(wallpaper_grids([(1920, 1080)], [[1.306] * 4], 64), ((4, 3),))
        self.assertEqual(wallpaper_grids([(1920, 1080)], [[1.306] * 4], 4), ((2, 2),))
        self.assertEqual(wallpaper_grids([(3440, 1080)], [[4 / 3] * 4], 64), ((7, 3),))
        self.assertEqual(wallpaper_grids([(1080, 1920)], [[4 / 3] * 4], 64)[0][1], 4)

    def test_monitors_use_their_own_sizes_and_aspects(self):
        sizes = [(1920, 1080), (2560, 1080)]
        self.assertEqual(wallpaper_grids(sizes, [[1.306] * 2, [1.306] * 2], 64), ((4, 3), (7, 4)))
        self.assertEqual(wallpaper_grids(sizes, [[1.306] * 2, [16 / 9] * 2], 64), ((4, 3), (4, 3)))

    def test_each_monitor_gets_a_grid_with_a_limited_rom_pool(self):
        sizes = [(1920, 1080), (2560, 1080)]
        self.assertEqual(wallpaper_grids(sizes, [[1.306], []], 2), ((1, 1), (1, 1)))
        grids = wallpaper_grids(sizes, [[1.306] * 2, [1.306] * 3], 9)
        self.assertGreaterEqual(grids[0][0] * grids[0][1], 2)
        self.assertGreaterEqual(grids[1][0] * grids[1][1], 3)
        self.assertLessEqual(sum(columns * rows for columns, rows in grids), 9)

    def test_cover_extends_only_the_dimension_that_needs_cropping(self):
        self.assertEqual(cover_wallpaper_cell(4 / 3, 0, 0, 480, 360), (0, 0, 480, 360))
        self.assertEqual(cover_wallpaper_cell(1.306, 0, 0, 480, 360), (0, -4, 480, 368))
        self.assertEqual(cover_wallpaper_cell(2, 0, 0, 480, 360), (-120, 0, 720, 360))

    def test_published_rectangles_keep_failed_slots_and_monitor_origins(self):
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            rects = tile_rectangles(
                ((2, 1), (1, 3), (1, 1)),
                [(-800, 0, 800, 400), (0, -100, 300, 500), (300, 0, 640, 480)],
                [[0, 2], [3], []],
                {0: 1.0, 2: 1.0, 3: 0.6},
                4,
            )
        self.assertEqual(
            rects,
            [(-800, 0, 400, 400), (0, 0, 1, 1), (-400, 0, 400, 400), (0, -100, 300, 500)],
        )
        self.assertEqual(
            log.getvalue().splitlines(),
            [
                "[wallpaper] monitor=1 size=800x400 grid=2x1 tiles=[1, 3] aspects=[1.0, 1.0]",
                "[wallpaper] monitor=2 size=300x500 grid=1x1 tiles=[4] aspects=[0.6]",
            ],
        )
