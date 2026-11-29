import unittest

from window_layout import fit_window_bounds


class WindowLayoutTests(unittest.TestCase):
    def test_large_window_fits_smaller_laptop_work_area(self):
        x, y, width, height = fit_window_bounds(100, 50, 1900, 1000,
                                                (0, 0, 1366, 728))
        self.assertGreaterEqual(x, 0)
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(x + width, 1366)
        self.assertLessEqual(y + height + 32, 728)

    def test_monitor_left_of_laptop_preserves_negative_coordinates(self):
        area = (-1920, -200, 0, 880)
        x, y, width, height = fit_window_bounds(-1800, -100, 1500, 900, area)
        self.assertLess(x, 0)
        self.assertGreaterEqual(x, area[0])
        self.assertGreaterEqual(y, area[1])
        self.assertLessEqual(x + width, area[2])
        self.assertLessEqual(y + height + 32, area[3])

    def test_fitting_window_stays_in_place(self):
        bounds = (2050, 100, 1220, 770)
        self.assertEqual(bounds, fit_window_bounds(*bounds, (1920, 0, 4480, 1400)))
