"""
The lounge's ambient scenes, all made of maths: fire, stars, northern lights and rain on glass.

Each draws the whole screen for a time t in seconds. Soft things are painted into a quarter size picture and
stretched, which is cheap and looks like glow. Everything keeps drifting, so nothing bright stays put.
"""
import numpy as np
import raylib_nb as rl
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_draw import AMBER, IVORY, color, pack, soft_light

WIDTH, HEIGHT = 536, 240
COLS, ROWS = 134, 60  # the quarter size picture
MARGIN = 12  # px painted beyond the screen's edges, so drifting never shows one


def drift(t: float) -> tuple[float, float]:
  """a slow wander of the whole scene"""
  return 9.0 * float(np.sin(t / 41.0)), 5.0 * float(np.sin(t / 29.0 + 1.0))


def noise(cells_x: int, cells_y: int, seed: int, size: int = 256) -> np.ndarray:
  """smooth noise from 0 to 1 that repeats every `size` points both ways"""
  grid = np.random.default_rng(seed).random((cells_y, cells_x), dtype=np.float32)

  def axis(cells):
    pos = np.arange(size, dtype=np.float32) * cells / size
    i = pos.astype(int)
    f = pos - i
    return i % cells, (i + 1) % cells, f * f * (3 - 2 * f)

  x0, x1, fx = axis(cells_x)
  y0, y1, fy = axis(cells_y)
  top = grid[y0][:, x0] * (1 - fx) + grid[y0][:, x1] * fx
  bottom = grid[y1][:, x0] * (1 - fx) + grid[y1][:, x1] * fx
  return top * (1 - fy[:, None]) + bottom * fy[:, None]


def ramp(stops: list[tuple[float, tuple[int, int, int]]]) -> np.ndarray:
  """256 opaque colors running through the stops"""
  at = np.linspace(0, 1, 256)
  table = np.full((256, 4), 255, dtype=np.uint8)
  for channel in range(3):
    table[:, channel] = np.interp(at, [s[0] for s in stops], [s[1][channel] for s in stops])
  return table


def stretch(picture: np.ndarray, x: float, y: float) -> None:
  """an RGBA picture over the screen and a little beyond, offset by x, y"""
  height, width = picture.shape[:2]
  rl.cpu.target_raylib()
  rl.cpu.blit(picture, width, height, width * 4, False, rl.Rectangle(0, 0, width, height),
              rl.Rectangle(x - MARGIN, y - MARGIN, WIDTH + 2 * MARGIN, HEIGHT + 2 * MARGIN), rl.Vector2(0, 0), 0.0, rl.WHITE, True)


def quads(tails: np.ndarray, heads: np.ndarray, widths: np.ndarray, tail_colors: np.ndarray, head_colors: np.ndarray) -> None:
  """many short lines, each fading from its head to its tail, in one call"""
  along = heads - tails
  length = np.maximum(np.hypot(along[:, 0], along[:, 1]), 1e-3)
  side = np.column_stack((-along[:, 1], along[:, 0])) / length[:, None] * (widths[:, None] / 2)
  points = np.stack((tails - side, tails + side, heads + side, tails - side, heads + side, heads - side), axis=1)
  colors = np.stack((tail_colors, tail_colors, head_colors, tail_colors, head_colors, head_colors), axis=1)
  rl.cpu.target_raylib()
  rl.cpu.triangles(np.ascontiguousarray(points.reshape(-1, 2), dtype=np.float32), np.ascontiguousarray(colors.ravel()),
                   rl.cpu.TRIANGLE_LIST)


class Fireplace:
  def __init__(self):
    self._broad = noise(24, 16, 1)
    self._fine = noise(72, 48, 2)
    self._palette = ramp([(0.0, (0, 0, 0)), (0.16, (34, 3, 0)), (0.38, (140, 26, 2)), (0.6, (226, 82, 8)),
                          (0.78, AMBER), (0.92, (255, 196, 108)), (1.0, (250, 222, 170))])
    yy, xx = np.mgrid[0:ROWS, 0:COLS]
    self._height = ((ROWS - 1 - yy) / (ROWS - 1)).astype(np.float32)  # 0 at the floor
    self._xx, self._yy = xx, yy
    offset = (xx - (COLS - 1) / 2) / (COLS * 0.36)
    self._hearth = np.clip(1.25 - offset ** 2, 0, 1).astype(np.float32)  # tallest in the middle
    rng = np.random.default_rng(3)
    self._embers = rng.random((26, 4), dtype=np.float32)  # x, phase, speed, size

  def draw(self, t: float):
    dx, dy = drift(t)
    rise, sway = int(t * 30), int(8 * np.sin(t * 0.7))
    broad = self._broad[(self._yy * 3 + rise) % 256, (self._xx * 2 + sway) % 256]
    fine = self._fine[(self._yy * 4 + int(t * 58)) % 256, (self._xx * 3 - sway) % 256]
    flame = broad * 0.68 + fine * 0.32
    # the flames' reach breathes from side to side
    reach = self._hearth * (0.70 + 0.22 * self._broad[int(t * 22) % 256, (self._xx[0] * 4) % 256])
    heat = np.clip((reach - self._height) * 1.55 + (flame - 0.56) * 1.9, 0, 1) * np.clip(self._hearth * 2.2, 0, 1)
    stretch(self._palette[(heat * 255).astype(np.uint8)], dx, dy)

    soft_light(WIDTH / 2 + dx, HEIGHT - 6 + dy, 420, 90 + 8 * np.sin(t * 5.3) + 5 * np.sin(t * 12.7), (255, 110, 20), 0.34)
    # two crossed logs, dark against the fire
    for x0, y0, x1, y1 in ((148, 232, 372, 212), (178, 211, 396, 233), (205, 237, 340, 236)):
      start, end = rl.Vector2(x0 + dx, y0 + dy), rl.Vector2(x1 + dx, y1 + dy)
      for width, shade in ((20, (38, 15, 8)), (13, (24, 10, 6))):
        rl.draw_line_ex(start, end, width, color(shade, 1.0))
        rl.draw_circle_v(start, width / 2, color(shade, 1.0))
        rl.draw_circle_v(end, width / 2, color(shade, 1.0))
      rl.draw_circle_v(end, 6, color((92, 34, 8), 1.0))
    seam = 0.5 + 0.3 * np.sin(t * 2.1)
    for x, y, r in ((214, 225, 3), (262, 223, 2), (301, 219, 3), (333, 228, 2)):
      soft_light(x + dx, y + dy, r * 10, r * 5, (255, 120, 24), seam)

    for x, phase, speed, size in self._embers:
      life = (t * (0.12 + 0.2 * speed) + phase) % 1.0
      ex = WIDTH / 2 + (x - 0.5) * 250 + 22 * np.sin(t * (0.8 + speed) + phase * 9) * life + dx
      ey = HEIGHT - 45 - life * 190 + dy
      glow = (1 - life) * (0.6 + 0.4 * np.sin(t * 9 + phase * 30))
      soft_light(ex, ey, 7 + 6 * size, 7 + 6 * size, (255, 168, 70), glow)


class Starfield:
  COUNT = 620

  def __init__(self):
    rng = np.random.default_rng(4)
    self._xy = (rng.random((self.COUNT, 2), dtype=np.float32) - 0.5) * (2.6, 1.3)
    self._z = rng.random(self.COUNT, dtype=np.float32)
    tint = rng.random(self.COUNT)
    self._rgb = np.full((self.COUNT, 3), IVORY, dtype=np.float32)
    self._rgb[tint < 0.14] = AMBER
    self._rgb[tint > 0.82] = (150, 188, 255)

  def draw(self, t: float):
    dx, dy = drift(t)
    center = np.array((WIDTH / 2 + 46 * np.sin(t / 23.0), HEIGHT / 2 + 20 * np.sin(t / 17.0)), dtype=np.float32)
    soft_light(WIDTH * 0.24 + dx * 3, HEIGHT * 0.66 + dy * 3, 430, 250, (84, 44, 12), 0.42)
    soft_light(WIDTH * 0.76 - dx * 3, HEIGHT * 0.3 - dy * 3, 400, 230, (26, 52, 104), 0.5)

    z = (self._z - t * 0.045) % 1.0 * 0.95 + 0.05
    heads = center + self._xy / z[:, None] * 190
    tails = center + self._xy / (z + 0.022)[:, None] * 190
    near = np.clip((1.0 - z) * 1.5, 0, 1)
    # fade in from the far end
    alpha = 255 * np.sqrt(near) * np.clip((1.0 - z) * 6, 0, 1)
    seen = (np.abs(heads[:, 0] - WIDTH / 2) < WIDTH / 2 + 30) & (np.abs(heads[:, 1] - HEIGHT / 2) < HEIGHT / 2 + 30)
    heads, tails, alpha, near, rgb = heads[seen], tails[seen], alpha[seen], near[seen], self._rgb[seen]
    quads(tails, heads, 1.1 + 2.2 * near ** 2, pack(rgb, alpha * 0), pack(rgb, alpha))
    # a round head on each, so the far ones read as points
    size = 0.9 + 1.7 * near ** 2
    quads(heads - (size[:, None] * (0.5, 0)), heads + (size[:, None] * (0.5, 0)), size, pack(rgb, alpha), pack(rgb, alpha))


class Aurora:
  def __init__(self):
    self._rays = noise(64, 4, 5)
    self._folds = noise(12, 3, 6)
    yy, xx = np.mgrid[0:ROWS, 0:COLS]
    self._yy, self._x = yy.astype(np.float32), xx[0]
    rng = np.random.default_rng(7)
    self._stars = rng.random((90, 4), dtype=np.float32) * (WIDTH, HEIGHT * 0.8, 1, 1)
    xs = np.linspace(-MARGIN, WIDTH + MARGIN, 29)
    ys = 204 - 18 * np.abs(np.sin(xs * 0.0137 + 0.6)) - 9 * np.abs(np.sin(xs * 0.041 + 2.0))
    self._ridge = np.column_stack((xs, ys)).astype(np.float32)

  def draw(self, t: float):
    dx, dy = drift(t)
    glow = np.zeros((ROWS, COLS, 3), dtype=np.float32)
    glow += np.clip(self._yy / ROWS, 0, 1)[..., None] * (3, 9, 20)
    x = self._x
    # base height, brightness, speed, low and high color of each curtain
    for base, strength, speed, low, high in ((40, 1.0, 1.0, (30, 255, 140), (40, 130, 190)),
                                             (31, 0.62, -0.7, (64, 224, 208), (126, 70, 220)),
                                             (47, 0.5, 0.45, (90, 255, 120), (30, 120, 90))):
      fold = self._folds[int(t * 3 * speed + base) % 256, (x + int(t * 4 * speed) + base * 3) % 256]
      bottom = base + 9 * np.sin(x * 0.047 + t * 0.19 * speed + base) + 16 * (fold - 0.5)
      ray = self._rays[int(t * 9 * abs(speed)) % 256, (x * 3 + int(t * 7 * speed) + base * 11) % 256]
      above = bottom[None, :] - self._yy  # rows above the curtain's lower hem
      body = np.where(above >= 0, np.exp(-above / (8 + 15 * ray)[None, :]), np.exp(above / 1.6))
      body *= strength * (0.3 + 0.95 * ray)[None, :] * (0.35 + 0.65 * fold)[None, :]
      mix = np.clip(above / 24, 0, 1)[..., None]
      glow += body[..., None] * (np.array(low, dtype=np.float32) * (1 - mix) + np.array(high, dtype=np.float32) * mix)
    picture = np.full((ROWS, COLS, 4), 255, dtype=np.uint8)
    picture[..., :3] = np.clip(glow, 0, 235)

    stretch(picture, dx, dy)
    for x_star, y_star, phase, size in self._stars:
      twinkle = 0.35 + 0.35 * np.sin(t * (0.6 + size) + phase * 40)
      rl.draw_circle_v(rl.Vector2((x_star + t * 0.7) % WIDTH, y_star + dy), 0.6 + 0.7 * size, color(IVORY, twinkle))

    ridge = self._ridge + (dx * 0.5, dy * 0.5)
    floor = ridge.copy()
    floor[:, 1] = HEIGHT + MARGIN
    points = np.stack((ridge, floor), axis=1).reshape(-1, 2)
    rl.cpu.target_raylib()
    rl.cpu.triangles(np.ascontiguousarray(points, dtype=np.float32), np.full(len(points), pack(np.array((2, 6, 8)), np.array(255))),
                     rl.cpu.TRIANGLE_STRIP)
    hem = ridge - (0, 1.5)
    quads(hem[:-1], hem[1:], np.full(len(hem) - 1, 1.4), np.full(len(hem) - 1, pack(np.array((40, 130, 110)), np.array(120))),
          np.full(len(hem) - 1, pack(np.array((40, 130, 110)), np.array(120))))


def _drop_sprite(size: int = 48) -> np.ndarray:
  """a water drop on glass: a dark rim at the top, the light it gathers at the bottom and a small glint"""
  axis = (np.arange(size, dtype=np.float32) + 0.5) / size * 2 - 1
  x, y = np.meshgrid(axis, axis)
  r = np.hypot(x, y)
  inside = np.clip((1 - r) * size / 4, 0, 1)
  pool = np.clip(1 - np.hypot(x * 0.9, y - 0.38) / 0.72, 0, 1)  # gathered light
  glint = np.clip(1 - np.hypot(x + 0.3, y + 0.38) / 0.24, 0, 1)
  light = np.clip(0.22 + 0.95 * pool + 1.5 * glint, 0, 1)
  picture = np.zeros((size, size, 4), dtype=np.uint8)
  picture[..., :3] = np.clip(light[..., None] * np.array((232, 214, 196)) + glint[..., None] * 60, 0, 240)
  rim = np.clip((r - 0.55) / 0.45, 0, 1)
  picture[..., 3] = inside * np.clip(0.34 + 0.6 * pool + glint + 0.3 * rim * (y < 0), 0, 1) * 255
  # the blit expects colors already multiplied by their alpha
  picture[..., :3] = picture[..., :3] * (picture[..., 3:] / np.float32(255))
  return picture


class Rain:
  def __init__(self):
    rng = np.random.default_rng(8)
    # the city behind the glass, out of focus: wider than the screen so it can drift past
    self._city_width = 320
    city = np.zeros((ROWS, self._city_width, 3), dtype=np.float32)
    yy, xx = np.mgrid[0:ROWS, 0:self._city_width]
    city += np.clip(yy / ROWS, 0, 1)[..., None] * (10, 14, 24)
    palette = ((255, 162, 58), (255, 162, 58), (255, 70, 50), (236, 226, 200), (70, 140, 255), (60, 220, 170))
    for _ in range(64):
      cx, cy = rng.uniform(0, self._city_width), rng.normal(ROWS * 0.62, ROWS * 0.17)
      radius = rng.uniform(2.5, 8.0)
      away = np.minimum(np.abs(xx - cx), self._city_width - np.abs(xx - cx))  # wraps around
      disc = np.clip((radius - np.hypot(away, yy - cy)) / 2.2, 0, 1)
      city += disc[..., None] * np.array(palette[rng.integers(len(palette))], dtype=np.float32) * rng.uniform(0.16, 0.6)
    self._city = np.clip(city, 0, 210).astype(np.uint8)
    self._drop = _drop_sprite()
    self._drops = rng.random((80, 4), dtype=np.float32)  # x, y, size, phase
    self._runners = rng.random((7, 4), dtype=np.float32)  # x, speed, size, phase

  def _draw_drop(self, x: float, y: float, width: float, height: float, alpha: float):
    size = self._drop.shape[0]
    rl.cpu.target_raylib()
    rl.cpu.blit(self._drop, size, size, size * 4, False, rl.Rectangle(0, 0, size, size),
                rl.Rectangle(x - width / 2, y - height / 2, width, height), rl.Vector2(0, 0), 0.0,
                rl.Color(255, 255, 255, int(255 * min(max(alpha, 0.0), 1.0))), True)

  def draw(self, t: float):
    dx, dy = drift(t)
    start = int(t * 2.2) % self._city_width
    columns = (np.arange(COLS) + start) % self._city_width
    picture = np.full((ROWS, COLS, 4), 255, dtype=np.uint8)
    picture[..., :3] = self._city[:, columns]
    stretch(picture, dx, dy)

    # drops that gather, sit and dry
    for x, y, size, phase in self._drops:
      life = (t * (0.025 + 0.03 * phase) + phase * 7) % 1.0
      grow = min(life * 8, 1.0) * min((1 - life) * 4, 1.0)
      width = (7 + 17 * size ** 2) * (0.6 + 0.4 * min(life * 3, 1.0))
      self._draw_drop(x * WIDTH + dx, y * HEIGHT + dy, width, width * 1.1, grow)

    # a few run down the glass, leaving beads behind
    for x, speed, size, phase in self._runners:
      fall = (t * (0.07 + 0.11 * speed) + phase) % 1.3
      # they stick and slip
      y = (fall + 0.035 * np.sin(fall * 23 + phase * 6)) * (HEIGHT + 60) - 40
      lane = x * WIDTH + dx
      width = 12 + 9 * size
      for k in range(1, 13):
        bead_y = y - k * 11
        wobble = 2.5 * np.sin(bead_y * 0.07 + phase * 9)
        self._draw_drop(lane + wobble, bead_y + dy, width * (0.55 - 0.03 * k), width * (0.75 - 0.04 * k), 0.85 - 0.07 * k)
      self._draw_drop(lane + 2.5 * np.sin(y * 0.07 + phase * 9), y + dy, width, width * 1.35, 1.0)


SCENES = (("fireplace", Fireplace), ("starfield", Starfield), ("aurora", Aurora), ("rain on glass", Rain))
