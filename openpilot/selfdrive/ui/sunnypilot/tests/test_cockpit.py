"""
The cockpit display's maths, its safety catch and its settings. No screen needed.
"""
import ast
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import yaml

from openpilot.selfdrive.ui.sunnypilot.mici.layouts import last_trip
from openpilot.selfdrive.ui.sunnypilot.mici.onroad import cockpit_guard, cockpit_math as cm
from openpilot.selfdrive.ui.sunnypilot.onroad.path_themes import PATH_THEMES

REPO = Path(__file__).resolve().parents[5]
DT = 1 / 60
NOW = 1_800_000_000.0
TRIP = {"ended_at": NOW - 3600, "minutes": 42, "miles": 18.3, "engaged_pct": 76, "hard_brakes": 1}


class TestLead(unittest.TestCase):
  def test_gap_is_to_the_bumper_in_seconds(self):
    self.assertAlmostEqual(cm.gap_seconds(30.0 + cm.RADAR_TO_CAMERA, 20.0), 1.5)
    self.assertEqual(cm.gap_seconds(0.0, 20.0), 0.0)

  def test_no_gap_when_slow_far_or_unknown(self):
    self.assertIsNone(cm.gap_seconds(30.0, 14 / cm.MS_TO_MPH))
    self.assertIsNotNone(cm.gap_seconds(30.0, 16 / cm.MS_TO_MPH))
    self.assertIsNone(cm.gap_seconds(200.0, 10.0))
    self.assertIsNone(cm.gap_seconds(30.0, float("nan")))

  def _follow(self, brake: cm.LeadBrake, v_rel: float, accel: float, seconds: float, a_ego: float = 0.0):
    for _ in range(round(seconds / DT)):
      v_rel += (accel - a_ego) * DT
      brake.update(v_rel, a_ego)
    return v_rel

  def test_lamps_follow_the_leads_braking(self):
    brake = cm.LeadBrake(DT)
    v_rel = self._follow(brake, 0.0, 0.0, 1.0)
    self.assertFalse(brake.braking)
    v_rel = self._follow(brake, v_rel, -2.5, 1.5)
    self.assertTrue(brake.braking)
    self._follow(brake, v_rel, 0.0, 2.0)
    self.assertFalse(brake.braking)

  def test_our_own_braking_is_not_the_leads(self):
    brake = cm.LeadBrake(DT)
    self._follow(brake, 0.0, 0.0, 2.0, a_ego=-2.5)  # we brake, the lead holds its speed
    self.assertFalse(brake.braking)

  def test_a_different_car_is_not_braking(self):
    brake = cm.LeadBrake(DT)
    brake.update(5.0, 0.0)
    self.assertFalse(brake.update(-10.0, 0.0))


class TestMotion(unittest.TestCase):
  def test_the_light_is_still_when_the_car_is(self):
    self.assertEqual(cm.flow_phase(3.0, 0.0, DT), 3.0)
    self.assertEqual(cm.flow_phase(3.0, -1.0, DT), 3.0)

  def test_the_light_follows_speed_and_wraps(self):
    self.assertAlmostEqual(cm.flow_phase(0.0, 20.0, 0.1), 20 * cm.FLOW_RATE * 0.1)
    self.assertAlmostEqual(cm.flow_phase(cm.FLOW_SPACING - 0.1, 10.0, 0.1), 10 * cm.FLOW_RATE * 0.1 - 0.1)

  def test_engaging_unrolls_in_half_a_second(self):
    engagement = cm.Engagement()
    engagement.update(False, 10.0)
    engagement.update(True, 10.1)
    self.assertEqual(engagement.unroll(10.1), 0.0)
    self.assertTrue(0.0 < engagement.unroll(10.3) < 1.0)
    self.assertEqual(engagement.unroll(10.1 + cm.UNROLL_SECONDS), 1.0)
    self.assertAlmostEqual(engagement.sweep(10.1 + cm.SWEEP_SECONDS / 2), 0.5)

  def test_coming_back_to_the_screen_does_not_replay(self):
    engagement = cm.Engagement()
    engagement.update(True, 10.0)
    self.assertEqual(engagement.unroll(10.0), 1.0)
    engagement.update(False, 10.5)
    engagement.update(True, 60.0)
    self.assertEqual(engagement.unroll(60.0), 1.0)


class TestLayout(unittest.TestCase):
  def test_path_is_cut_right_at_the_line(self):
    edge = np.array(((0, 300), (10, 200), (20, 100), (30, 50)), dtype=np.float32)
    cut = cm.clip_edge(edge, 150.0)
    np.testing.assert_allclose(cut, ((0, 300), (10, 200), (15, 150)))
    np.testing.assert_array_equal(cm.clip_edge(edge, 0.0), edge)
    self.assertEqual(len(cm.clip_edge(edge, 400.0)), 0)

  def test_cluster_stays_clear_of_the_ball_and_navigation(self):
    for width in (60, 150, 400):
      x, _, scale = cm.cluster_layout(72, 464, False, width)
      self.assertGreaterEqual(x, 72)
      self.assertLessEqual(x + width * scale, 72 + 464 - cm.CONFIDENCE_ZONE)
      # navigating, the camera is narrower and the side icons are over it
      x, _, scale = cm.cluster_layout(0, 275, True, width)
      self.assertGreaterEqual(x, cm.LEFT_COLUMN_WIDTH)
      self.assertLessEqual(x + width * scale, 275)

  def test_cluster_ends_above_the_blind_spot_icons(self):
    self.assertLessEqual(cm.CLUSTER_BOTTOM, 100)


class TestLastTrip(unittest.TestCase):
  def _parse(self, **changes):
    return last_trip.parse_trip(json.dumps({**TRIP, **changes}).encode(), NOW)

  def test_a_good_file(self):
    trip = self._parse()
    self.assertEqual(last_trip.trip_parts(trip, False), ["42 min", "18.3 mi", "76% engaged", "1 hard brake"])
    self.assertEqual(last_trip.trip_parts(self._parse(hard_brakes=0), True)[1:], ["29.5 km", "76% engaged", "no hard brakes"])

  def test_odd_values_are_ignored(self):
    for bad in (None, "42", True, -1, float("nan"), float("inf"), 10 ** 400, [1]):
      self.assertIsNone(self._parse(minutes=bad), bad)
    self.assertIsNone(self._parse(engaged_pct=101))

  def test_old_or_future_trips_are_ignored(self):
    self.assertIsNone(self._parse(ended_at=NOW - last_trip.MAX_AGE - 1))
    self.assertIsNone(self._parse(ended_at=NOW + 3600))
    self.assertIsNotNone(self._parse(ended_at=NOW + 60))

  def test_malformed_or_large_files_are_ignored(self):
    for data in (b"", b"{", b"[1]", b"null", b"\xff\xfe\x00", b"[" * 3000, json.dumps(TRIP).encode() + b" " * 5000):
      self.assertIsNone(last_trip.parse_trip(data, NOW), data[:20])
    self.assertIsNone(last_trip.parse_trip(json.dumps({"minutes": 1}).encode(), NOW))

  def test_reading(self):
    with tempfile.TemporaryDirectory() as folder:
      path = os.path.join(folder, "last_trip.json")
      self.assertIsNone(last_trip.read_trip(path, NOW))
      Path(path).write_text(json.dumps(TRIP))
      self.assertEqual(last_trip.read_trip(path, NOW).minutes, 42)
      self.assertIsNone(last_trip.read_trip(folder, NOW))
      pipe = os.path.join(folder, "pipe")
      os.mkfifo(pipe)  # opening it would hang the screen
      self.assertIsNone(last_trip.read_trip(pipe, NOW))


class TestGuard(unittest.TestCase):
  def test_the_first_failure_switches_the_new_look_off(self):
    guard = cockpit_guard.CockpitGuard()
    ui_state = mock.Mock(laco_cockpit_hud=True)
    draw = mock.Mock(side_effect=ValueError("boom"))
    with mock.patch.object(cockpit_guard, "cloudlog") as cloudlog:
      self.assertTrue(guard.active(ui_state))
      self.assertFalse(guard.run("path", draw, default=False))
      self.assertFalse(guard.run("path", draw, default=False))
    self.assertFalse(guard.active(ui_state))
    draw.assert_called_once_with()
    cloudlog.exception.assert_called_once()

  def test_off_by_setting(self):
    guard = cockpit_guard.CockpitGuard()
    self.assertFalse(guard.active(mock.Mock(laco_cockpit_hud=False)))
    self.assertEqual(guard.run("x", lambda a: a + 1, 1), 2)


def _dict_keys(path: str, name: str) -> list[str]:
  """the keys of the dict assigned to `name` in a source file, read without importing the UI"""
  for node in ast.walk(ast.parse((REPO / path).read_text())):
    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
      return [key.value for key in node.value.keys]
  raise AssertionError(f"{name} not found in {path}")


def _find(node, key: str) -> list:
  if isinstance(node, dict):
    found = [node] if node.get("key") == key else []
    return found + [item for value in node.values() for item in _find(value, key)]
  if isinstance(node, list):
    return [item for value in node for item in _find(value, key)]
  return []


class TestSettings(unittest.TestCase):
  def test_both_screens_name_every_theme(self):
    self.assertEqual(_dict_keys("openpilot/selfdrive/ui/sunnypilot/mici/layouts/visuals.py", "_THEME_LABELS"), list(PATH_THEMES))
    self.assertEqual(_dict_keys("openpilot/selfdrive/ui/sunnypilot/layouts/settings/visuals.py", "theme_labels"), list(PATH_THEMES))

  def test_sunnylink_lists_every_theme_and_the_switch(self):
    sunnylink = REPO / "openpilot/sunnypilot/sunnylink"
    for schema in (json.loads((sunnylink / "settings_ui.json").read_text()),
                   yaml.safe_load((sunnylink / "settings_ui_src/pages/visuals.yaml").read_text())):
      theme, = _find(schema, "LacoPathTheme")
      self.assertEqual([option["value"] for option in theme["options"]], list(PATH_THEMES))
      self.assertEqual(len(_find(schema, "LacoCockpitHud")), 1)

  def test_the_switch_is_on_by_default(self):
    keys = (REPO / "openpilot/common/params_keys.h").read_text()
    self.assertIn('{"LacoCockpitHud", {PERSISTENT | BACKUP, BOOL, "1"}}', keys)


if __name__ == "__main__":
  unittest.main()
