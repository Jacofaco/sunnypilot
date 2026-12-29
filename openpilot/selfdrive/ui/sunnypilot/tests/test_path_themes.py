"""
Unit tests for road path theme color math (no raylib required).
"""
import unittest

from openpilot.selfdrive.ui.sunnypilot.onroad import path_themes as pt


class TestPathThemeMath(unittest.TestCase):
  def test_resolve_effective_theme_back_compat(self):
    self.assertEqual(pt.resolve_effective_theme("stock", True), pt.PATH_THEME_RAINBOW)
    self.assertEqual(pt.resolve_effective_theme("stock", False), pt.PATH_THEME_STOCK)
    self.assertEqual(pt.resolve_effective_theme("ember", True), pt.PATH_THEME_EMBER)

  def test_brake_intensity_clamp_and_pedal(self):
    b, g = pt.compute_raw_brake_accel_intensity(0.0, None, False)
    self.assertEqual(b, 0.0)
    self.assertEqual(g, 0.0)
    b, _ = pt.compute_raw_brake_accel_intensity(-1.0, -2.0, False)
    self.assertGreater(b, 0.0)
    b, _ = pt.compute_raw_brake_accel_intensity(0.0, None, True)
    self.assertGreaterEqual(b, 0.7)

  def test_accel_intensity(self):
    _, g = pt.compute_raw_brake_accel_intensity(2.0, None, False)
    self.assertGreater(g, 0.0)

  def test_stock_stops_none(self):
    self.assertIsNone(pt.build_theme_stops(pt.PATH_THEME_STOCK, mono_time=0.0))

  def test_reactive_off_unchanged(self):
    stops = pt.build_theme_stops(pt.PATH_THEME_EMBER, mono_time=1.0)
    assert stops is not None
    out = pt.apply_reactive_to_stops(stops, 1.0, 1.0, theme=pt.PATH_THEME_EMBER, reactive=False)
    self.assertEqual(out, stops)

  def test_braking_shifts_toward_red(self):
    stops = [(0.0, 255, 200, 100, 200)]
    out = pt.apply_reactive_to_stops(stops, 1.0, 0.0, theme=pt.PATH_THEME_EMBER, reactive=True)
    r, g, b, a = out[0][1:]
    self.assertGreater(r, 200)
    self.assertLess(g, 100)
    self.assertGreater(a, 200)

  def test_rainbow_covers_the_spectrum(self):
    self.assertGreater(pt.rainbow_hue_deg(0.5, 0.0), pt.rainbow_hue_deg(0.0, 0.0))

  def test_festive_works_all_year(self):
    self.assertEqual(pt.resolve_effective_theme("festive", False), pt.PATH_THEME_FESTIVE)

  def test_theme_builders_non_empty(self):
    for theme in pt.PATH_THEMES:
      if theme == pt.PATH_THEME_STOCK:
        continue
      stops = pt.build_theme_stops(theme, mono_time=42.0)
      self.assertIsNotNone(stops)
      assert stops is not None
      self.assertEqual(len(stops), pt.NUM_SEGMENTS)


class TestPathThemeReactiveFilter(unittest.TestCase):
  def test_filter_smooths(self):
    state = pt.PathThemeState(dt=1 / 60)
    state.update_sample(pt.ReactivePathSample(a_ego=-5.0, brake_pressed=True))
    b1 = state.brake_b
    state.update_sample(pt.ReactivePathSample(a_ego=0.0, brake_pressed=False))
    self.assertGreater(b1, state.brake_b)

  def biggest_step(self, theme, hours, brake):
    """Largest color change between two frames, after the screen has been on for a while."""
    state = pt.PathThemeState(dt=1 / 60)
    state._theme_time = hours * 3600.0
    biggest, last = 0, None
    for frame in range(240):
      state.brake_b = brake(frame)
      stops = pt.build_theme_stops(theme, state.advance(True))
      if last is not None:
        biggest = max(biggest, max(abs(a - b) for one, two in zip(stops, last, strict=True) for a, b in zip(one[1:4], two[1:4], strict=True)))
      last = stops
    return biggest

  def test_no_theme_flickers(self):
    noisy_brake = lambda frame: 0.12 + 0.02 * (frame % 3)
    for theme in pt.PATH_THEMES[1:]:
      for brake in (lambda frame: 0.0, noisy_brake):
        self.assertLessEqual(self.biggest_step(theme, 3, brake), 12, theme)
