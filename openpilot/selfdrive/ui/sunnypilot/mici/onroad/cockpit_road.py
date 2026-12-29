"""
The road in the cockpit display: the planned path drawn as light, the lead car's tail lamps and the stop line.
"""
import numpy as np
import raylib_nb as rl
from openpilot.cereal import log
from openpilot.common.filter_simple import FirstOrderFilter
from openpilot.selfdrive.ui.onroad.model_renderer import STOCK_PATH_GRADIENT
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_draw import AMBER, IVORY, RED, color, glow_line, mesh, pack, soft_light
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_math import FLOW_SPACING, Engagement, LeadBrake, clip_edge, flow_phase, \
                                                                      gap_seconds
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.polygon import Gradient, draw_polygon
from openpilot.system.ui.lib.text_measure import measure_text_cached

FILL_ALPHA = 0.55  # of the theme's own, so the rails lead
FLOW_START = 5.0  # m ahead where the light starts
FLOW_BANDS = 4
FLOW_LATERAL = np.array((-0.85, -0.45, 0.0, 0.45, 0.85), dtype=np.float32)  # of the path's half width
FLOW_LATERAL_ALPHA = np.array((0.0, 0.8, 1.0, 0.8, 0.0), dtype=np.float32)
FLOW_ROWS = np.array((0.0, 2.6, 3.4), dtype=np.float32)  # m, a long tail and a short bright head
FLOW_ROW_ALPHA = np.array((0.0, 1.0, 0.0), dtype=np.float32)
FLOW_POINT = 2.2  # m the middle of a band leads its sides by
GAP_FONT_SIZE = 20
ALERT_QUIET = 0.75  # how much of the light goes while an alert is up


def gradient_colors(gradient: Gradient, rect: rl.Rectangle, ys: np.ndarray) -> np.ndarray:
  """the rgb a bottom to top path gradient has at each screen y"""
  t = np.clip((rect.y + rect.height - ys) / rect.height, 0.0, 1.0)
  stops = np.asarray(gradient.stops[:len(gradient.colors)], dtype=np.float32)
  channels = np.array([(c.r, c.g, c.b) for c in gradient.colors[:len(stops)]], dtype=np.float32)
  order = np.argsort(stops)
  return np.stack([np.interp(t, stops[order], channels[order, i]) for i in range(3)], axis=-1)


class CockpitRoad:
  def __init__(self, engagement: Engagement):
    self._engagement = engagement
    self._phase = 0.0
    self._dt = 1 / gui_app.target_fps
    self._brakes = [LeadBrake(self._dt), LeadBrake(self._dt)]
    self._red = [FirstOrderFilter(0.0, 0.15, self._dt), FirstOrderFilter(0.0, 0.15, self._dt)]
    self._font = gui_app.font(FontWeight.SEMI_BOLD)
    self.alert_on = False  # as of the last frame, the alerts are drawn after the road
    self._quiet = FirstOrderFilter(0.0, 0.08, self._dt)

  def draw_path(self, renderer, path_pts: np.ndarray) -> bool:
    n = len(path_pts) // 2
    if n < 2:
      return False
    left, right = path_pts[:n], path_pts[n:][::-1]
    gradient = renderer.laco_path_gradient()
    if gradient is None:
      if not ui_state.has_longitudinal_control:
        gradient = STOCK_PATH_GRADIENT
      elif len(renderer._path_gradient.colors) > 1:
        gradient = renderer._path_gradient
      else:
        gradient = Gradient((0.0, 1.0), (0.0, 0.0), [rl.Color(255, 255, 255, 90), rl.Color(255, 255, 255, 30)], [0.0, 1.0])

    unroll = self._engagement.unroll(rl.get_time())
    top = float(min(left[-1, 1], right[-1, 1]))
    # the nearest points are far below the screen, so it unrolls from the screen's bottom
    bottom = min(float(max(left[0, 1], right[0, 1])), renderer._rect.y + renderer._rect.height)
    y_cut = bottom - unroll * (bottom - top)
    left, right = clip_edge(left, y_cut), clip_edge(right, y_cut)
    if len(left) < 2 or len(right) < 2:
      return True  # still unrolling

    visible = renderer._visible
    loud = 1 - ALERT_QUIET * self._quiet.update(float(self.alert_on))
    brake = renderer._path_theme_state.brake_b if ui_state.laco_path_reactive else 0.0
    fill = Gradient(gradient.start, gradient.end, [rl.Color(c.r, c.g, c.b, round(c.a * FILL_ALPHA * visible)) for c in gradient.colors],
                    gradient.stops)
    draw_polygon(renderer._rect, np.vstack((left, right[::-1])), gradient=fill)

    v_ego = ui_state.sm["carState"].vEgo
    self._phase = flow_phase(self._phase, v_ego, self._dt)
    self._draw_flow(renderer, gradient, y_cut, v_ego, visible * loud)

    self._draw_rail(renderer, gradient, left, right, brake, visible * loud)
    self._draw_rail(renderer, gradient, right, left, brake, visible * loud)
    return True

  def _draw_rail(self, renderer, gradient, edge, other, brake: float, visible: float):
    ys = edge[:, 1]
    # the path narrows with distance, and so do the rails
    width = np.abs(np.interp(ys, other[::-1, 1], other[::-1, 0]) - edge[:, 0])
    near = np.clip(width / 220, 0.0, 1.0)
    rgb = gradient_colors(gradient, renderer._rect, ys)
    rgb += (255 - rgb) * 0.28 * (1 - brake)
    # braking pulls the rails in, narrows their halo and brightens them
    inward = np.sign(np.interp(ys, other[::-1, 1], other[::-1, 0]) - edge[:, 0]) * width * 0.035 * brake
    line = edge + np.column_stack((inward, np.zeros_like(inward)))
    alpha = (0.35 + (0.6 + 0.05 * brake) * np.sqrt(near)) * visible
    glow_line(line, core=0.45 + (0.8 + 0.5 * brake) * near, glow=(2.0 + 7.0 * near) * (1 - 0.4 * brake), rgb=rgb, alpha=alpha,
              glow_alpha=0.28 + 0.22 * brake)

  def _draw_flow(self, renderer, gradient, y_cut: float, v_ego: float, visible: float):
    """Bands of light travelling up the path, on the road so they keep their perspective"""
    raw = renderer._path.raw_points
    if len(raw) < 2:
      return
    span = FLOW_BANDS * FLOW_SPACING
    starts = FLOW_START + self._phase + np.arange(FLOW_BANDS) * FLOW_SPACING
    # fainter at the far end, faded in at the near end so a band never pops, and dim while standing still
    strength = np.clip(1 - (starts - FLOW_START) / span, 0, 1) * np.clip((starts - FLOW_START) / 4, 0, 1)
    strength *= 0.55 * visible * (0.45 + 0.55 * min(max(v_ego, 0.0) / 10, 1.0))

    lead = (1 - np.abs(FLOW_LATERAL) / FLOW_LATERAL.max()) * FLOW_POINT
    d = starts[:, None, None] + FLOW_ROWS[None, :, None] + lead[None, None, :]  # bands x rows x columns
    y = np.interp(d, raw[:, 0], raw[:, 1]) + FLOW_LATERAL[None, None, :] * renderer._path_half_width
    z = np.interp(d, raw[:, 0], raw[:, 2]) + renderer._path_offset_z
    projected = np.stack((d, y, z), axis=-1) @ renderer._car_space_transform.T
    screen = (projected[..., :2] / projected[..., 2:3]).astype(np.float32) + renderer._draw_offset()

    rgb = gradient_colors(gradient, renderer._rect, screen[..., 1])
    rgb += (255 - rgb) * 0.55
    alpha = 255 * strength[:, None, None] * FLOW_ROW_ALPHA[None, :, None] * FLOW_LATERAL_ALPHA[None, None, :]
    colors = pack(rgb, alpha)
    for i in range(FLOW_BANDS):
      # only bands wholly on the drawn part of the path
      if d[i].max() < raw[-1, 0] and screen[i, ..., 1].min() >= y_cut and strength[i] > 0.01:
        mesh(screen[i], colors[i])

  # *** lead car and stop line ***

  def draw_leads(self, renderer) -> bool:
    offset = renderer._draw_offset()
    loud = 1 - ALERT_QUIET * self._quiet.x
    stop = renderer._stop_point
    if stop.fade_filter.x > 0.01 and len(stop.bar) == 4:
      self._draw_stop_line(stop.bar + offset, min(stop.fade_filter.x, 1.0) * loud)

    v_ego = ui_state.sm["carState"].vEgo
    a_ego = ui_state.sm["carState"].aEgo
    relative = self._relative_speeds(v_ego)
    for i, lead in enumerate(renderer._lead_bars):
      alpha = min(lead.fade_filter.x / 0.8, 1.0)
      if relative[i] is None:
        self._brakes[i].reset()
      else:
        self._brakes[i].update(relative[i], a_ego)
      red = self._red[i].update(float(self._brakes[i].braking))
      if alpha < 0.02 or len(lead.bar) != 4:
        continue
      # no second line of text beside an alert's
      gap = gap_seconds(lead.d_filter.x, v_ego) if i == 0 and relative[i] is not None and not self.alert_on else None
      self._draw_tail(renderer._rect, lead.bar + offset, alpha * loud, red, gap)
    return True

  @staticmethod
  def _relative_speeds(v_ego: float) -> list[float | None]:
    """the leads' speeds relative to ours, from whichever source the lead bars follow"""
    sm = ui_state.sm
    model = sm["modelV2"]
    if sm["longitudinalPlan"].longitudinalPlanSource == log.LongitudinalPlan.LongitudinalPlanSource.e2e and len(model.leadsV3) > 1:
      return [lead.v[0] - v_ego if lead.prob > 0.5 and len(lead.v) else None for lead in list(model.leadsV3)[:2]]
    radar = sm["radarState"]
    return [lead.vRel if lead.present else None for lead in (radar.leadOne, radar.leadTwo)]

  def _draw_tail(self, rect: rl.Rectangle, bar: np.ndarray, alpha: float, red: float, gap: float | None):
    """A small car tail on the road under the lead: a body arc and two lamps, red while it brakes"""
    far_left, far_right = bar[0], bar[3]
    width = float(np.clip(np.linalg.norm(far_right - far_left) * 0.72, 30.0, 80.0))
    x = float((far_left[0] + far_right[0]) / 2)
    y = float((far_left[1] + far_right[1]) / 2) + width * 0.16
    y = min(y, rect.y + rect.height - width * 0.2 - 4)

    lamp = np.array(AMBER, dtype=np.float32) + (np.array(RED) - np.array(AMBER)) * red
    soft_light(x, y + width * 0.14, width * 1.5, width * 0.55, (0, 0, 0), 0.55 * alpha)

    arc = np.array(((-0.50, 0.20), (-0.46, 0.02), (-0.34, -0.05), (-0.25, -0.22), (-0.15, -0.26), (0.0, -0.27),
                    (0.15, -0.26), (0.25, -0.22), (0.34, -0.05), (0.46, 0.02), (0.50, 0.20)), dtype=np.float32)
    body = np.array(IVORY) + (np.array(RED) - np.array(IVORY)) * (0.45 * red)
    glow_line(arc * width + (x, y), core=0.55 + width / 120, glow=3.5, rgb=body, alpha=0.95 * alpha, glow_alpha=0.22)
    for side in (-1, 1):
      lamp_x = x + side * width * 0.27
      soft_light(lamp_x, y + width * 0.09, width * (0.55 + 0.2 * red), width * (0.36 + 0.14 * red), lamp, (0.6 + 0.4 * red) * alpha)
      bar_line = np.array(((lamp_x - width * 0.11, y + width * 0.09), (lamp_x + width * 0.11, y + width * 0.09)), dtype=np.float32)
      glow_line(bar_line, core=max(1.4, width * 0.045), glow=2.5, rgb=lamp, alpha=alpha, glow_alpha=0.5)

    if gap is None:
      return
    text = f"{gap:.1f} s"
    size = measure_text_cached(self._font, text, GAP_FONT_SIZE)
    text_x = x + width / 2 + 9
    if text_x + size.x > rect.x + rect.width - 44:  # the confidence ball's side
      text_x = x - width / 2 - 9 - size.x
    pos = rl.Vector2(text_x, y - size.y / 2 + width * 0.04)
    soft_light(text_x + size.x / 2, pos.y + size.y / 2, size.x * 2.0, size.y * 1.8, (0, 0, 0), 0.75 * alpha)
    rl.draw_text_ex(self._font, text, pos, GAP_FONT_SIZE, 0, color(IVORY, alpha))

  def _draw_stop_line(self, bar: np.ndarray, alpha: float):
    """Where the car plans to stop: a painted line across the lane with an amber glow and two end marks"""
    far_left, near_left, near_right, far_right = bar
    zero, warm = pack(np.array(AMBER), np.array(0)), pack(np.array(AMBER), np.array(70 * alpha))
    mesh(np.array(((far_left, far_right), (near_left, near_right)), dtype=np.float32), np.array(((warm, warm), (zero, zero))))
    line = far_left + (far_right - far_left) * np.linspace(0, 1, 9, dtype=np.float32)[:, None]
    glow_line(line, core=2.2, glow=11.0, rgb=np.array(AMBER), alpha=alpha, glow_alpha=0.55)
    glow_line(line, core=1.3, glow=0.8, rgb=IVORY, alpha=alpha)
    height = float(np.clip(np.linalg.norm(far_right - far_left) * 0.07, 5, 14))
    for end in (far_left, far_right):
      post = np.array((end, end - (0, height)), dtype=np.float32)
      glow_line(post, core=1.2, glow=4.0, rgb=np.array(AMBER), alpha=alpha, glow_alpha=0.5)
