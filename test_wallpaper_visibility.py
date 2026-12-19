import unittest

from wallpaper_visibility import covered_area, covered_monitors


class WallpaperVisibilityTests(unittest.TestCase):
    def test_maximized_window_covers_only_its_monitor_work_area(self):
        work_areas = [(-1920, 0, 0, 1080), (0, 0, 1920, 1040)]
        self.assertEqual(covered_monitors(work_areas, [(0, 0, 1920, 1040)]), {1})
        self.assertEqual(covered_monitors(work_areas, [(-1920, 0, 1920, 1080)]), {0, 1})
        self.assertEqual(covered_monitors(work_areas, [(96, 0, 1920, 1040)]), {1})
        self.assertFalse(covered_monitors(work_areas, [(97, 0, 1920, 1040)]))

    def test_combines_snapped_windows_without_counting_overlap_twice(self):
        monitor = (0, 0, 100, 100)
        self.assertEqual(covered_area(monitor, [(0, 0, 65, 100), (30, 0, 80, 100)]), 8000)
        self.assertFalse(covered_monitors([monitor], [(0, 0, 65, 100), (30, 0, 80, 100)]))
        self.assertEqual(covered_monitors([monitor], [(-9, 0, 48, 100), (51, 0, 110, 100)]), {0})
        self.assertFalse(covered_monitors([monitor], [(100, 0, 110, 110), (50, 50, 40, 40)]))
