import unittest

from screen_layout import build_wallpaper_slots, cover_wallpaper_cell, wallpaper_grid


class WallpaperLayoutTests(unittest.TestCase):
    def test_four_games_adapt_to_the_monitor_shape(self):
        aspects = [4 / 3] * 4
        self.assertEqual(build_wallpaper_slots(1920, 1080, aspects), [
            (0, 0, 960, 540), (960, 0, 960, 540),
            (0, 540, 960, 540), (960, 540, 960, 540),
        ])
        self.assertEqual(build_wallpaper_slots(3440, 1080, aspects), [
            (x, 0, 860, 1080) for x in range(0, 3440, 860)
        ])

    def test_mixed_aspects_share_row_width_proportionally(self):
        self.assertEqual(build_wallpaper_slots(1200, 400, [2, 1]), [
            (0, 0, 800, 400), (800, 0, 400, 400),
        ])

    def test_odd_monitor_size_is_covered_with_at_most_four_rows(self):
        width, height = 1081, 1921
        rects = build_wallpaper_slots(width, height, [4 / 3] * 17)
        self.assertEqual(len(rects), 17)
        self.assertEqual(len({y for _, y, _, _ in rects}), 4)
        self.assertEqual(sum(w * h for _, _, w, h in rects), width * height)
        self.assertTrue(all(w > 0 and h > 0 for _, _, w, h in rects))

    def test_grid_adds_games_to_limit_edge_cropping(self):
        self.assertEqual(wallpaper_grid(1920, 1080, 1.306, 4, 64), (4, 3))
        self.assertEqual(wallpaper_grid(1920, 1080, 1.306, 4, 4), (2, 2))
        self.assertEqual(wallpaper_grid(3440, 1080, 4 / 3, 4, 64), (7, 3))
        self.assertEqual(wallpaper_grid(1080, 1920, 4 / 3, 4, 64)[1], 4)

    def test_cover_extends_only_the_dimension_that_needs_cropping(self):
        self.assertEqual(cover_wallpaper_cell(4 / 3, 0, 0, 480, 360), (0, 0, 480, 360))
        self.assertEqual(cover_wallpaper_cell(1.306, 0, 0, 480, 360), (0, -4, 480, 368))
        self.assertEqual(cover_wallpaper_cell(2, 0, 0, 480, 360), (-120, 0, 720, 360))
