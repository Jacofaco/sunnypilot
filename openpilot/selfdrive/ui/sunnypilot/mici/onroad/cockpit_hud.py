"""
The cockpit display's speed cluster (top left) and the light around the screen's edge.
"""
import math

import numpy as np
import raylib_nb as rl
from openpilot.common.constants import CV
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.selfdrive.ui.ui_state import ui_state, UIStatus
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_draw import AMBER, IVORY, color, light_font, mesh, pack, soft_light
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_math import CLUSTER_BOTTOM, Engagement, cluster_layout
from openpilot.selfdrive.ui.sunnypilot.onroad.path_themes import PATH_THEME_STOCK, build_theme_stops, resolve_effective_theme
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.lib.text_measure import measure_text_cached

SPEED_SIZE = 84
UNIT_SIZE = 17
SET_SIZE = 32
LIMIT_SIZE = 24
COLUMN_GAP = 12
SIGN_WIDTH, SIGN_HEIGHT = 36, 40
KPH_TO_MPH = 0.621371

EDGE_COLOR_STOCK = (0, 255, 64)  # the engaged green of the lane lines
EDGE_DIM = 0.5  # the steady line after the sweep
CORNER = 25  # the camera view's rounded corners


class SpeedCluster:
  """Current speed, with the set speed and the speed limit beside it"""
  def __init__(self, hud):
    self._hud = hud
    self._font = light_font()
    self._bold = gui_app.font(FontWeight.SEMI_BOLD)
    self._medium = gui_app.font(FontWeight.MEDIUM)
    self._alpha = FirstOrderFilter(0.0, 0.12, 1 / gui_app.target_fps)
    self._cluster_seen = False

  def draw(self, content: rl.Rectangle, alert_on: bool, navigation: bool):
    sm = ui_state.sm
    if not ui_state.received_since_started("carState"):
      return
    if alert_on:  # gone at once, never behind alert text
      self._alpha.x = 0.0
      return
    # step aside for the MAX and driving personality flash
    alpha = self._alpha.update(1.0) * max(0.0, 1.0 - 4.0 * self._hud._set_speed_alpha)
    if alpha < 0.02:
      return

    cs = sm["carState"]
    self._cluster_seen = self._cluster_seen or cs.vEgoCluster != 0.0
    v_ego = cs.vEgoCluster if self._cluster_seen and not ui_state.true_v_ego_ui else cs.vEgo
    speed = None if ui_state.hide_v_ego_ui else str(round(max(0.0, v_ego * (CV.MS_TO_KPH if ui_state.is_metric else CV.MS_TO_MPH))))

    set_speed = None
    if sm["selfdriveState"].enabled and self._hud.is_cruise_set:
      set_speed = str(round(cs.vCruiseCluster * (1.0 if ui_state.is_metric else KPH_TO_MPH)))

    limit = None
    if ui_state.speed_limit_mode and ui_state.received_since_started("longitudinalPlanSP"):
      resolver = sm["longitudinalPlanSP"].speedLimit.resolver
      if resolver.speedLimitValid and resolver.speedLimit > 0:
        limit = str(round(resolver.speedLimit * (CV.MS_TO_KPH if ui_state.is_metric else CV.MS_TO_MPH)))

    number = measure_text_cached(self._font, speed, SPEED_SIZE) if speed else rl.Vector2(0, 0)
    column = max(measure_text_cached(self._bold, set_speed, SET_SIZE).x if set_speed else 0,
                 SIGN_WIDTH if limit else 0)
    gap = COLUMN_GAP if speed and column else 0
    width = number.x + gap + column
    if not width:
      return
    x, y, s = cluster_layout(content.x, content.width, navigation, width)

    soft_light(x + width * s / 2, y + 40 * s, width * s * 2.2, 190 * s, (0, 0, 0), 0.62 * alpha)
    if speed:
      rl.draw_text_ex(self._font, speed, rl.Vector2(x, y - 13 * s), SPEED_SIZE * s, 0, color(IVORY, alpha))
      unit = tr("km/h") if ui_state.is_metric else tr("mph")
      rl.draw_text_ex(self._medium, unit, rl.Vector2(x + 4 * s, y + (CLUSTER_BOTTOM - 27) * s), UNIT_SIZE * s, 1,
                      color(IVORY, 0.62 * alpha))

    column_x = x + (number.x + gap) * s
    if set_speed:
      text = measure_text_cached(self._bold, set_speed, SET_SIZE)
      rl.draw_text_ex(self._bold, set_speed, rl.Vector2(column_x + (column - text.x) * s / 2, y + 2 * s), SET_SIZE * s, 0,
                      color(AMBER, alpha))
    if limit:
      self._draw_sign(rl.Rectangle(column_x + (column - SIGN_WIDTH) * s / 2, y + (44 if set_speed else 8) * s,
                                   SIGN_WIDTH * s, SIGN_HEIGHT * s), limit, s, alpha)

  def _draw_sign(self, rect: rl.Rectangle, limit: str, scale: float, alpha: float):
    ink = (12, 12, 14)
    if ui_state.is_metric:  # a red ring
      center = rl.Vector2(rect.x + rect.width / 2, rect.y + rect.height / 2)
      rl.draw_circle_v(center, rect.width / 2 + 1, color((214, 40, 40), alpha))
      rl.draw_circle_v(center, rect.width / 2 - 4 * scale, color(IVORY, alpha))
    else:  # the white rectangle with a black keyline
      rl.draw_rectangle_rounded(rect, 0.26, 8, color(IVORY, 0.94 * alpha))
      inner = rl.Rectangle(rect.x + 2, rect.y + 2, rect.width - 4, rect.height - 4)
      rl.draw_rectangle_rounded_lines_ex(inner, 0.22, 8, max(1.0, 1.6 * scale), color(ink, alpha))
    text = measure_text_cached(self._bold, limit, LIMIT_SIZE)
    size = LIMIT_SIZE * scale * min(1.0, 30 / max(text.x, 1))
    text = measure_text_cached(self._bold, limit, int(size))
    rl.draw_text_ex(self._bold, limit, rl.Vector2(rect.x + (rect.width - text.x) / 2, rect.y + (rect.height - text.y) / 2),
                    int(size), 0, color(ink, alpha))


def _edge_path(width: int, height: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
  """The left half of the screen's rounded edge from bottom center to top center: points, inward normals and
  each point's share of the way along"""
  r = CORNER - 1
  points, inward = [], []

  def straight(a, b, normal, step=14):
    for t in np.linspace(0, 1, max(2, int(math.dist(a, b) / step) + 1))[:-1]:
      points.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
      inward.append(normal)

  def corner(cx, cy, start):
    for angle in np.linspace(start, start + math.pi / 2, 8)[:-1]:
      points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
      inward.append((-math.cos(angle), -math.sin(angle)))

  straight((width / 2, height), (r, height), (0, -1))
  corner(r, height - r, math.pi / 2)
  straight((0, height - r), (0, r), (1, 0))
  corner(r, r, math.pi)
  straight((r, 0), (width / 2, 0), (0, 1))
  points.append((width / 2, 0))
  inward.append((0, 1))

  points = np.array(points, dtype=np.float32)
  length = np.concatenate(([0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))))
  return points, np.array(inward, dtype=np.float32), (length / length[-1]).astype(np.float32)


class EdgeLight:
  """A thin glow around the screen: one sweep in the theme's color on engaging, then a steady dim line.
  The side of a blinking turn signal sweeps in amber."""
  def __init__(self, engagement: Engagement):
    self._engagement = engagement
    self._on = FirstOrderFilter(0.0, 0.15, 1 / gui_app.target_fps)
    self._blink = [FirstOrderFilter(0.0, 0.12, 1 / gui_app.target_fps), FirstOrderFilter(0.0, 0.12, 1 / gui_app.target_fps)]
    self._blink_since = [0.0, 0.0]
    self._path: tuple | None = None
    self._halves: list[tuple[np.ndarray, np.ndarray] | None] = [None, None]

  def _theme_color(self, renderer) -> tuple:
    theme = resolve_effective_theme(ui_state.laco_path_theme, ui_state.rainbow_path)
    if theme == PATH_THEME_STOCK:
      return EDGE_COLOR_STOCK
    stops = build_theme_stops(theme, renderer._path_theme_state._theme_time)
    return stops[1][1:4]

  def update(self, renderer):
    """Once a frame, before drawing either layer"""
    now = rl.get_time()
    engaged = ui_state.status != UIStatus.DISENGAGED
    on = self._on.update(float(engaged))
    cs = ui_state.sm["carState"]
    live = ui_state.received_since_started("carState")
    blinking = (live and cs.leftBlinker, live and cs.rightBlinker)

    if self._path is None:
      self._path = _edge_path(gui_app.width, gui_app.height)
    points, inward, u = self._path
    theme = np.array(self._theme_color(renderer), dtype=np.float32)
    sweep = self._engagement.sweep(now)
    settle = min(max((now - self._engagement.since - 0.8) / 0.6, 0.0), 1.0)

    for side in (0, 1):
      if blinking[side] and self._blink[side].x < 0.05:
        self._blink_since[side] = now
      blink = self._blink[side].update(float(blinking[side]))

      lit = np.clip((sweep * 1.15 - u) / 0.15, 0, 1)
      front = np.exp(-((u - sweep * 1.15 + 0.12) / 0.12) ** 2) * (1 - settle)
      alpha = on * lit * np.clip(EDGE_DIM + (0.95 - EDGE_DIM) * (1 - settle) + front * 0.5, 0, 1)
      reach = 4.0 + 5.0 * (1 - settle) * on
      rgb = np.repeat(theme[None, :], len(u), axis=0)
      depth = np.full(len(u), reach, dtype=np.float32)

      if blink > 0.01:
        # the light runs up the side of the screen, once a blink
        head = ((now - self._blink_since[side]) / 0.75 % 1.0) * 1.5 - 0.2
        along = np.clip((gui_app.height - points[:, 1]) / gui_app.height, 0, 1)
        flank = np.clip((0.2 - np.abs(points[:, 0]) / gui_app.width) / 0.1, 0, 1)
        pulse = np.exp(-((along - head) / 0.26) ** 2)
        amber = flank * blink * (0.4 + 0.6 * pulse)
        mix = np.clip(flank * blink * 1.5, 0, 1)[:, None]
        rgb = rgb * (1 - mix) + np.array(AMBER, dtype=np.float32) * mix
        alpha = np.maximum(alpha * (1 - mix[:, 0]), amber)
        depth = depth + flank * blink * (4.0 + 5.0 * pulse)

      if not alpha.max() > 0.01:
        self._halves[side] = None
        continue
      mirrored, normal = points.copy(), inward.copy()
      if side:
        mirrored[:, 0] = gui_app.width - mirrored[:, 0]
        normal[:, 0] = -normal[:, 0]
      grid = mirrored[:, None, :] + normal[:, None, :] * (depth[:, None] * np.array((0.0, 0.3, 1.0), dtype=np.float32)[None, :])[:, :, None]
      a = alpha[:, None] * np.array((255.0, 190.0, 0.0), dtype=np.float32)[None, :]
      self._halves[side] = (grid, pack(np.broadcast_to(rgb[:, None, :], (len(u), 3, 3)), a))

  def draw(self, content: rl.Rectangle, under_alerts: bool):
    """The part inside the camera view is drawn under alerts; the rest, where alerts never reach, afterwards"""
    for half in self._halves:
      if half is None:
        continue
      grid, colors = half
      middle = (grid[:-1, 0] + grid[1:, 0]) / 2
      x, y = middle[:, 0], middle[:, 1]
      inside = (x >= content.x) & (x <= content.x + content.width)
      corner = ((x < content.x + CORNER) | (x > content.x + content.width - CORNER)) & ((y < CORNER) | (y > gui_app.height - CORNER))
      under = inside & ~corner
      mesh(grid, colors, rows_kept=under if under_alerts else ~under)
