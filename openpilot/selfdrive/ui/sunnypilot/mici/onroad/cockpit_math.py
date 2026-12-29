"""
The cockpit display's numbers: lead gap, lead braking, the flow of light, engage animations and layout.

No drawing and no UI imports, so it can be tested anywhere.
"""
import numpy as np

RADAR_TO_CAMERA = 1.52  # m, lead distances on screen are measured from the camera
MS_TO_MPH = 2.236936

GAP_MIN_SPEED = 15 / MS_TO_MPH  # m/s, below this a gap in seconds means little
GAP_MAX_SECONDS = 9.9
LEAD_BRAKE_ON = -1.0  # m/s^2
LEAD_BRAKE_OFF = -0.4

FLOW_SPACING = 12.0  # m between bands of light
FLOW_RATE = 0.55  # of the car's speed, so it reads as a calm flow
UNROLL_SECONDS = 0.5
SWEEP_SECONDS = 0.8

# speed cluster: it stays clear of the side icons, the confidence ball and the blind spot icons (y >= 100)
LEFT_COLUMN_WIDTH = 92  # the icons drawn over the camera while navigating
CONFIDENCE_ZONE = 42
CLUSTER_BOTTOM = 100


def gap_seconds(d_camera: float, v_ego: float) -> float | None:
  """Seconds to the lead's bumper, or None when too slow or too far to mean anything"""
  if not v_ego > GAP_MIN_SPEED:
    return None
  gap = max(d_camera - RADAR_TO_CAMERA, 0.0) / v_ego
  return gap if gap <= GAP_MAX_SECONDS else None


class LeadBrake:
  """Is the lead braking: its acceleration is the change in smoothed relative speed plus our own"""
  def __init__(self, dt: float):
    self._dt = dt
    self._speed_k = dt / (0.25 + dt)
    self._accel_k = dt / (0.35 + dt)
    self.reset()

  def reset(self):
    self._v_rel: float | None = None
    self._d_v_rel = 0.0
    self.braking = False

  def update(self, v_rel: float, a_ego: float) -> bool:
    if self._v_rel is None or abs(v_rel - self._v_rel) > 8.0:  # a different car
      self._v_rel, self._d_v_rel = v_rel, 0.0
    previous = self._v_rel
    self._v_rel += self._speed_k * (v_rel - self._v_rel)
    self._d_v_rel += self._accel_k * ((self._v_rel - previous) / self._dt - self._d_v_rel)
    accel = self._d_v_rel + a_ego
    self.braking = accel < (LEAD_BRAKE_OFF if self.braking else LEAD_BRAKE_ON)
    return self.braking


def flow_phase(phase: float, v_ego: float, dt: float, spacing: float = FLOW_SPACING) -> float:
  """Where the bands of light are, in meters past the last whole band. Still when the car is"""
  return (phase + max(v_ego, 0.0) * FLOW_RATE * dt) % spacing


def ease_out(p: float) -> float:
  p = min(max(p, 0.0), 1.0)
  return 1.0 - (1.0 - p) ** 3


class Engagement:
  """Remembers when sunnypilot engaged, for the one-off animations"""
  def __init__(self):
    self.engaged = False
    self.since = float("-inf")
    self._seen: float | None = None

  def update(self, engaged: bool, now: float) -> None:
    fresh = self._seen is None or now - self._seen > 1.0  # the screen was elsewhere, don't replay
    self._seen = now
    if engaged and not self.engaged:
      self.since = float("-inf") if fresh else now
    self.engaged = engaged

  def unroll(self, now: float) -> float:
    """How much of the path is drawn, from the car (0) to the horizon (1)"""
    return ease_out((now - self.since) / UNROLL_SECONDS)

  def sweep(self, now: float) -> float:
    """Progress of the edge light's sweep, 1 once it has settled"""
    return min(max((now - self.since) / SWEEP_SECONDS, 0.0), 1.0)


def clip_edge(edge: np.ndarray, y_cut: float) -> np.ndarray:
  """One side of the path, near to far, cut off above y_cut with a point added right on it"""
  if len(edge) == 0 or edge[0, 1] < y_cut:
    return edge[:0]
  beyond = np.flatnonzero(edge[:, 1] < y_cut)
  if beyond.size == 0:
    return edge
  i = beyond[0]
  a, b = edge[i - 1], edge[i]
  t = (a[1] - y_cut) / (a[1] - b[1])
  return np.vstack((edge[:i], a + (b - a) * t)).astype(np.float32)


def cluster_layout(content_x: float, content_width: float, navigation: bool, width: float) -> tuple[float, float, float]:
  """(x, y, scale) of the speed cluster so `width` fits between whatever shares the top of the camera"""
  left = content_x + (LEFT_COLUMN_WIDTH + 4 if navigation else 12)
  # the confidence ball is hidden while navigating
  right = content_x + content_width - (8 if navigation else CONFIDENCE_ZONE)
  scale = min(1.0, max(right - left, 0.0) / max(width, 1.0))
  return left, 4.0, scale
