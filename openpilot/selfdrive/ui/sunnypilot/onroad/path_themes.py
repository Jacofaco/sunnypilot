"""
Copyright (c) 2021-, sunnypilot contributors.

Road path theme colors for the onroad planned-path ribbon (pure math + draw helpers).
"""
from __future__ import annotations

import colorsys
import time
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
  import raylib_nb as rl
  from openpilot.system.ui.lib.polygon import Gradient

PATH_THEME_STOCK = "stock"
PATH_THEME_RAINBOW = "rainbow"
PATH_THEME_EMBER = "ember"
PATH_THEME_AURORA = "aurora"
PATH_THEME_CYBER = "cyber"
PATH_THEME_SYNTHWAVE = "synthwave"
PATH_THEME_FESTIVE = "festive"

CORE_PATH_THEMES = (
  PATH_THEME_STOCK,
  PATH_THEME_RAINBOW,
  PATH_THEME_EMBER,
  PATH_THEME_AURORA,
  PATH_THEME_CYBER,
  PATH_THEME_SYNTHWAVE,
)

BRAKE_RED = (255, 40, 40)
NUM_SEGMENTS = 8
BASE_ALPHA = 0.8
ALPHA_FADE = 0.3
RAINBOW_SPEED = 50.0
RAINBOW_SAT = 0.9
RAINBOW_LIGHT = 0.6

# RGBA with alpha 0–255 for stops returned from theme builders / reactive passes.
ColorStop = tuple[float, int, int, int, int]


def available_path_themes(*, include_festive: bool | None = None) -> tuple[str, ...]:
  if include_festive is None:
    include_festive = datetime.now().month == 12
  if include_festive:
    return CORE_PATH_THEMES + (PATH_THEME_FESTIVE,)
  return CORE_PATH_THEMES


def resolve_effective_theme(laco_path_theme: str, rainbow_mode: bool) -> str:
  theme = laco_path_theme or PATH_THEME_STOCK
  if theme not in available_path_themes():
    theme = PATH_THEME_STOCK
  if theme == PATH_THEME_STOCK and rainbow_mode:
    return PATH_THEME_RAINBOW
  return theme


def clamp(value: float, lo: float, hi: float) -> float:
  return max(lo, min(hi, value))


def compute_raw_brake_accel_intensity(
  a_ego: float,
  a_plan: float | None,
  brake_pressed: bool,
) -> tuple[float, float]:
  a = a_ego
  if a_plan is not None:
    a = min(a_ego, a_plan)
  b = clamp((-a - 0.3) / 2.5, 0.0, 1.0)
  if brake_pressed:
    b = max(b, 0.7)
  g = clamp((a - 0.3) / 1.5, 0.0, 1.0)
  return b, g


def _hex_rgb(hex_color: str) -> tuple[int, int, int]:
  hex_color = hex_color.lstrip("#")
  return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))


def _lerp(a: float, b: float, t: float) -> float:
  return a + (b - a) * t


def _lerp_rgb(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
  return (
    round(_lerp(c1[0], c2[0], t)),
    round(_lerp(c1[1], c2[1], t)),
    round(_lerp(c1[2], c2[2], t)),
  )


def _hsla_bytes(h: float, s: float, l: float, alpha: float) -> tuple[int, int, int, int]:
  rgb = colorsys.hls_to_rgb(h % 1.0, l, s)
  return (
    int(rgb[0] * 255),
    int(rgb[1] * 255),
    int(rgb[2] * 255),
    int(clamp(alpha, 0.0, 1.0) * 255),
  )


def rainbow_hue_deg(position: float, time_offset: float, brake_b: float) -> float:
  speed = RAINBOW_SPEED * (1.0 - 0.7 * brake_b)
  hue_offset = (time_offset * speed) % 360.0
  hue_full = (hue_offset + position * 360.0) % 360.0
  hue_brake = position * 35.0
  return (1.0 - brake_b) * hue_full + brake_b * hue_brake


def _segment_positions(num_segments: int = NUM_SEGMENTS) -> list[tuple[float, float]]:
  return [(i / (num_segments - 1), i / (num_segments - 1)) for i in range(num_segments)]


def build_theme_stops(theme: str, mono_time: float | None = None) -> list[ColorStop] | None:
  if theme == PATH_THEME_STOCK:
    return None

  t = time.monotonic() if mono_time is None else mono_time
  stops: list[ColorStop] = []

  if theme == PATH_THEME_RAINBOW:
    for position, _ in _segment_positions():
      hue = rainbow_hue_deg(position, t, 0.0) / 360.0
      alpha = BASE_ALPHA * (1.0 - position * ALPHA_FADE)
      r, g, b, a = _hsla_bytes(hue, RAINBOW_SAT, RAINBOW_LIGHT, alpha)
      stops.append((position, r, g, b, a))
    return stops

  if theme == PATH_THEME_EMBER:
    c0, c1 = _hex_rgb("#FFB347"), _hex_rgb("#FF7A1A")
    for position, _ in _segment_positions():
      rgb = _lerp_rgb(c0, c1, position)
      alpha = BASE_ALPHA * (1.0 - position * ALPHA_FADE)
      stops.append((position, rgb[0], rgb[1], rgb[2], int(alpha * 255)))
    return stops

  if theme == PATH_THEME_CYBER:
    c0, c1 = _hex_rgb("#00E5FF"), _hex_rgb("#2979FF")
    for position, _ in _segment_positions():
      rgb = _lerp_rgb(c0, c1, position)
      alpha = BASE_ALPHA * (1.0 - position * ALPHA_FADE)
      stops.append((position, rgb[0], rgb[1], rgb[2], int(alpha * 255)))
    return stops

  if theme == PATH_THEME_SYNTHWAVE:
    colors = (_hex_rgb("#FF2EC4"), _hex_rgb("#7B2FF7"), _hex_rgb("#FF8A00"))
    for position, _ in _segment_positions():
      if position < 0.5:
        rgb = _lerp_rgb(colors[0], colors[1], position / 0.5)
      else:
        rgb = _lerp_rgb(colors[1], colors[2], (position - 0.5) / 0.5)
      alpha = BASE_ALPHA * (1.0 - position * ALPHA_FADE)
      stops.append((position, rgb[0], rgb[1], rgb[2], int(alpha * 255)))
    return stops

  if theme == PATH_THEME_AURORA:
    drift = (t * 12.0) % 1.0
    for position, _ in _segment_positions():
      hue = (0.33 + position * 0.25 + drift) % 1.0  # green → teal → violet
      alpha = BASE_ALPHA * (1.0 - position * ALPHA_FADE)
      r, g, b, a = _hsla_bytes(hue, 0.75, 0.55, alpha)
      stops.append((position, r, g, b, a))
    return stops

  if theme == PATH_THEME_FESTIVE:
    palette = ((200, 32, 32), (32, 160, 72), (245, 245, 245))
    stripe_w = 1.0 / len(palette)
    for position, _ in _segment_positions():
      idx = int(position / stripe_w) % len(palette)
      local = (position % stripe_w) / stripe_w
      next_idx = (idx + 1) % len(palette)
      rgb = _lerp_rgb(palette[idx], palette[next_idx], local)
      alpha = BASE_ALPHA * (1.0 - position * ALPHA_FADE)
      stops.append((position, rgb[0], rgb[1], rgb[2], int(alpha * 255)))
    return stops

  return None


def _brighten_saturate(r: int, g: int, b: int, accel_g: float) -> tuple[int, int, int]:
  if accel_g <= 0:
    return r, g, b
  h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
  boost = 0.15 * accel_g
  s = clamp(s * (1.0 + boost), 0.0, 1.0)
  l = clamp(l * (1.0 + 0.5 * boost), 0.0, 1.0)
  rgb = colorsys.hls_to_rgb(h, l, s)
  return int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255)


def apply_reactive_to_stops(
  stops: list[ColorStop],
  brake_b: float,
  accel_g: float,
  *,
  theme: str,
  reactive: bool,
) -> list[ColorStop]:
  if not reactive or theme == PATH_THEME_STOCK:
    return stops

  out: list[ColorStop] = []
  for position, r, g, b, a in stops:
    if brake_b > 0:
      blend = 0.85 * brake_b
      r = round(r + (BRAKE_RED[0] - r) * blend)
      g = round(g + (BRAKE_RED[1] - g) * blend)
      b = round(b + (BRAKE_RED[2] - b) * blend)
      a = min(255, round(a + 25 * brake_b))
    if accel_g > 0:
      r, g, b = _brighten_saturate(r, g, b, accel_g)
    out.append((position, r, g, b, a))
  return out


def apply_rainbow_brake_hue(stops: list[ColorStop], brake_b: float, mono_time: float) -> list[ColorStop]:
  if brake_b <= 0:
    return stops
  out: list[ColorStop] = []
  for position, r, g, b, a in stops:
    hue = rainbow_hue_deg(position, mono_time, brake_b) / 360.0
    nr, ng, nb, _ = _hsla_bytes(hue, RAINBOW_SAT, RAINBOW_LIGHT, a / 255.0)
    out.append((position, nr, ng, nb, a))
  return out


def stops_to_gradient(stops: list[ColorStop]) -> Gradient:
  import raylib_nb as rl
  from openpilot.system.ui.lib.polygon import Gradient

  colors = [rl.Color(r, g, b, a) for _, r, g, b, a in stops]
  positions = [pos for pos, *_ in stops]
  return Gradient(start=(0.0, 1.0), end=(0.0, 0.0), colors=colors, stops=positions)


@dataclass
class ReactivePathSample:
  a_ego: float = 0.0
  a_plan: float | None = None
  brake_pressed: bool = False


class PathThemeState:
  """Per-renderer reactive filter state (not param reads)."""

  def __init__(self, dt: float):
    from openpilot.common.filter_simple import FirstOrderFilter

    self._b_filter = FirstOrderFilter(0.0, 0.15, dt)
    self._g_filter = FirstOrderFilter(0.0, 0.15, dt)
    self.brake_b = 0.0
    self.accel_g = 0.0

  def update_sample(self, sample: ReactivePathSample) -> tuple[float, float]:
    raw_b, raw_g = compute_raw_brake_accel_intensity(
      sample.a_ego, sample.a_plan, sample.brake_pressed,
    )
    self.brake_b = self._b_filter.update(raw_b)
    self.accel_g = self._g_filter.update(raw_g)
    return self.brake_b, self.accel_g

  def themed_gradient(
    self,
    theme: str,
    reactive: bool,
    *,
    mono_time: float | None = None,
  ):
    if theme == PATH_THEME_STOCK:
      return None
    t = time.monotonic() if mono_time is None else mono_time
    stops = build_theme_stops(theme, t)
    if stops is None:
      return None
    if reactive and theme == PATH_THEME_RAINBOW and self.brake_b > 0:
      stops = apply_rainbow_brake_hue(stops, self.brake_b, t)
    if reactive:
      stops = apply_reactive_to_stops(stops, self.brake_b, self.accel_g, theme=theme, reactive=True)
    return stops_to_gradient(stops)