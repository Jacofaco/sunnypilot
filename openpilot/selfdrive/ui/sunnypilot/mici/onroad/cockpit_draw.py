"""
Soft-edged drawing for the cockpit display. rl.cpu doesn't antialias, so lines and glows are meshes whose
alpha falls to zero at the edges.
"""
from functools import cache

import numpy as np
import raylib_nb as rl

from openpilot.system.ui.lib import application

IVORY = (232, 232, 236)
AMBER = (255, 162, 58)
RED = (255, 52, 44)


def pack(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
  """rl.cpu's vertex colors from (..., 3) colors and (...) alphas, 0 to 255"""
  c = np.clip(rgb, 0, 255).astype(np.uint32)
  a = np.clip(alpha, 0, 255).astype(np.uint32)
  return c[..., 0] | c[..., 1] << 8 | c[..., 2] << 16 | a << 24


@cache
def _grid_triangles(rows: int, columns: int) -> np.ndarray:
  cell = np.arange(rows * columns).reshape(rows, columns)
  a, b, c, d = cell[:-1, :-1], cell[:-1, 1:], cell[1:, :-1], cell[1:, 1:]
  return np.stack((a, b, c, b, d, c), axis=-1).ravel()


def mesh(points: np.ndarray, colors: np.ndarray, rows_kept: np.ndarray | None = None) -> None:
  """Fill a grid of (rows, columns, 2) points with (rows, columns) packed colors"""
  rows, columns = colors.shape
  if rows < 2 or columns < 2:
    return
  index = _grid_triangles(rows, columns)
  if rows_kept is not None:  # which of the rows - 1 bands to draw
    index = index.reshape(rows - 1, -1)[rows_kept].ravel()
    if not index.size:
      return
  rl.cpu.target_raylib()
  rl.cpu.triangles(np.ascontiguousarray(points.reshape(-1, 2)[index], dtype=np.float32),
                   np.ascontiguousarray(colors.ravel()[index]), rl.cpu.TRIANGLE_LIST)


def normals(line: np.ndarray) -> np.ndarray:
  tangent = np.gradient(line, axis=0)
  length = np.maximum(np.hypot(tangent[:, 0], tangent[:, 1]), 1e-6)
  return np.column_stack((-tangent[:, 1], tangent[:, 0])) / length[:, None]


def glow_line(line: np.ndarray, core, glow, rgb, alpha, glow_alpha: float = 0.35) -> None:
  """A bright line of half width `core` inside a halo reaching `glow` pixels out. Widths, color and alpha can
  change along the line."""
  n = len(line)
  if n < 2:
    return
  core = np.broadcast_to(np.asarray(core, dtype=np.float32), n)
  glow = np.broadcast_to(np.asarray(glow, dtype=np.float32), n)
  alpha = np.broadcast_to(np.asarray(alpha, dtype=np.float32), n) * 255
  offsets = np.stack((-core - glow, -core - 0.7, -core + 0.3, core - 0.3, core + 0.7, core + glow), axis=1)
  profile = np.array((0.0, glow_alpha, 1.0, 1.0, glow_alpha, 0.0), dtype=np.float32)
  points = line[:, None, :] + normals(line)[:, None, :] * offsets[:, :, None]
  rgb = np.broadcast_to(np.asarray(rgb, dtype=np.float32), (n, 3))
  mesh(points, pack(np.broadcast_to(rgb[:, None, :], (n, 6, 3)), alpha[:, None] * profile[None, :]))


@cache
def _soft_disc(size: int = 64) -> np.ndarray:
  """alpha mask of a soft round light"""
  axis = (np.arange(size) + 0.5) / size * 2 - 1
  r = np.hypot(*np.meshgrid(axis, axis))
  return np.ascontiguousarray(np.clip(1 - r, 0, 1) ** 1.8 * 255, dtype=np.uint8)


def soft_light(x: float, y: float, width: float, height: float, rgb, alpha: float) -> None:
  """A soft elliptical light (or, in black, a soft shade) centered on x, y"""
  if alpha <= 0 or width < 1 or height < 1:
    return
  disc = _soft_disc()
  size = disc.shape[0]
  rl.cpu.target_raylib()
  rl.cpu.blit(disc, size, size, size, True, rl.Rectangle(0, 0, size, size), rl.Rectangle(x - width / 2, y - height / 2, width, height),
              rl.Vector2(0, 0), 0.0, rl.Color(int(rgb[0]), int(rgb[1]), int(rgb[2]), int(min(alpha, 1.0) * 255)), True)


@cache
def light_font(chars: str = "0123456789:-") -> rl.Font:
  """Inter Light, for the large figures. Loaded once, with only the characters they use"""
  with application.as_file(application.FONT_DIR) as folder:
    path = folder / "Inter-Light.ttf"
    if path.is_file():
      codepoints = sorted(map(ord, chars))
      font = rl.load_font_ex(path.as_posix(), 200, codepoints, len(codepoints))
      if font.baseSize == 200 and font.glyphCount == len(codepoints):
        rl.set_texture_filter(font.texture, rl.TextureFilter.TEXTURE_FILTER_BILINEAR)
        return font
  return application.gui_app.font(application.FontWeight.DISPLAY_REGULAR)


def color(rgb, alpha: float) -> rl.Color:
  return rl.Color(int(rgb[0]), int(rgb[1]), int(rgb[2]), int(min(max(alpha, 0.0), 1.0) * 255))
