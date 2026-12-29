"""
The cockpit display's parked screen: a large clock, the last drive, one quiet line about the device, and the way
into the lounge. The stock home widget still draws its icons and alerts and handles its own taps; this only takes
the place of its text.
"""
import datetime
import time
from collections.abc import Callable

import raylib_nb as rl
from openpilot.common.version import RELEASE_BRANCHES
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.selfdrive.ui.sunnypilot.mici.layouts.last_trip import TRIP_PATH, Trip, read_trip, trip_parts
from openpilot.selfdrive.ui.sunnypilot.mici.layouts.lounge import Lounge
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_draw import AMBER, IVORY, color, light_font
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_guard import guard
from openpilot.system.ui.lib.application import FontWeight, MousePos, gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.lib.text_measure import measure_text_cached

LABELS = ("_openpilot_label", "_version_label", "_date_label", "_branch_label", "_version_commit_label")
TRIP_INTERVAL = 10.0  # s between looks at the trip file
LEFT = 10
CLOCK_SIZE = 108
CHIP = (412, 10, 112, 46)  # x, y, width, height of the lounge button
CHIP_TAP = (400, 0, 136, 72)  # a finger's worth around it


class CockpitHome:
  def __init__(self, home):
    self._home = home
    self.trip_path = TRIP_PATH
    self.now: Callable[[], float] = time.time  # noqa: TID251, this is the wall clock
    self._trip: Trip | None = None
    self._trip_checked = float("-inf")
    self._stock_text = True
    guard.run("home setup", self._setup)

  def _setup(self):
    self._light = light_font()
    self._brand = gui_app.font(FontWeight.AUDIOWIDE)
    self._medium = gui_app.font(FontWeight.MEDIUM)
    self._roman = gui_app.font(FontWeight.ROMAN)
    self._semi = gui_app.font(FontWeight.SEMI_BOLD)

  def render(self, stock_render: Callable[[rl.Rectangle], None], rect: rl.Rectangle):
    active = guard.active(ui_state)
    self._show_stock_text(not active)
    stock_render(rect)
    if active:
      guard.run("home", self._draw, rect)

  def handle_release(self, mouse_pos: MousePos) -> bool:
    """True when the tap was the lounge button's"""
    return guard.active(ui_state) and guard.run("home tap", self._open_lounge, mouse_pos)

  def _parked(self) -> bool:
    return not ui_state.started and not ui_state.ignition

  def _open_lounge(self, mouse_pos: MousePos) -> bool:
    x, y, width, height = CHIP_TAP
    tap = rl.Rectangle(self._home.rect.x + x, self._home.rect.y + y, width, height)
    if not self._parked() or not rl.check_collision_point_rec(rl.Vector2(mouse_pos.x, mouse_pos.y), tap):
      return False
    gui_app.push_widget(Lounge())
    return True

  def _show_stock_text(self, show: bool):
    if show != self._stock_text:
      self._stock_text = show
      for name in LABELS:
        getattr(self._home, name).set_visible(show)

  def _text(self, font: rl.Font, text: str, x: float, y: float, size: int, rgb, alpha: float) -> float:
    rl.draw_text_ex(font, text, rl.Vector2(x, y), size, 0, color(rgb, alpha))
    return measure_text_cached(font, text, size).x

  def _draw(self, rect: rl.Rectangle):
    if self._parked() and rl.get_time() - self._trip_checked >= TRIP_INTERVAL:
      self._trip_checked = rl.get_time()
      self._trip = read_trip(self.trip_path, self.now())

    # the same greeting as the stock screen: rise into place while fading in
    greet = self._home._wake_progress(0.0, 0.8)
    later = self._home._wake_progress(0.2, 0.8)
    x, y = rect.x + LEFT, rect.y + 30 * (1.0 - greet) ** 3

    self._draw_clock(x, y, greet)
    self._draw_date(x + 3, y + 112, later)
    if self._trip is not None:
      self._draw_trip(x + 3, y + 141, later)
    self._draw_device(x + 3, rect.y + 169, rect.width - LEFT - 10, later)
    if self._parked():
      self._draw_chip(rect.x, rect.y, later)

  def _draw_clock(self, x: float, y: float, alpha: float):
    now = datetime.datetime.fromtimestamp(self.now())
    suffix = ""
    if now.year < 2025:  # the clock isn't set yet
      text = "--:--"
    elif ui_state.is_metric:
      text = now.strftime("%H:%M")
    else:
      text, suffix = f"{now.hour % 12 or 12}:{now.minute:02d}", "PM" if now.hour >= 12 else "AM"
    width = self._text(self._light, text, x, y - 9, CLOCK_SIZE, IVORY, alpha)
    if suffix:
      self._text(self._medium, suffix, x + width + 10, y + 79, 24, IVORY, 0.45 * alpha)

  def _draw_date(self, x: float, y: float, alpha: float):
    date = datetime.datetime.fromtimestamp(self.now())
    if date.year >= 2025:
      x += self._text(self._medium, f"{date:%a, %b} {date.day}", x, y, 23, IVORY, 0.85 * alpha) + 16
    self._text(self._brand, "sunnypilot", x, y + 2, 19, IVORY, 0.45 * alpha)

  def _draw_trip(self, x: float, y: float, alpha: float):
    label = tr("LAST DRIVE")
    x += self._text(self._semi, label, x, y + 4, 15, AMBER, alpha) + 12
    text = "  •  ".join(trip_parts(self._trip, ui_state.is_metric))
    size = 20
    while size > 14 and measure_text_cached(self._medium, text, size).x > self._home.rect.x + self._home.rect.width - x - 8:
      size -= 1
    self._text(self._medium, text, x, y, size, IVORY, 0.9 * alpha)

  def _device_line(self, width: float) -> tuple[str, str]:
    """(warning, everything else), fitted to width by shortening the branch"""
    device_state = ui_state.sm["deviceState"]
    warning = tr("running hot") if device_state.thermalStatus != "ok" else ""
    version = self._home._version_text
    free = f"{round(device_state.freeSpacePercent)}% free" if device_state.freeSpacePercent > 0 else ""
    number, branch, commit, date = version if version else ("", "", "", "")
    release = branch in RELEASE_BRANCHES
    branch = "release" if release else branch

    def line(name: str) -> str:
      return "  •  ".join(part for part in (number, date, name, "" if release else commit, free) if part)

    room = width - (measure_text_cached(self._semi, warning + "   ", 17).x if warning else 0)
    text, keep = line(branch), len(branch)
    while keep > 4 and measure_text_cached(self._roman, text, 17).x > room:
      keep -= 1
      text = line(branch[:keep] + "..")
    return warning, text

  def _draw_device(self, x: float, y: float, width: float, alpha: float):
    warning, text = self._device_line(width)
    if warning:
      x += self._text(self._semi, warning, x, y, 17, AMBER, alpha) + 14
    self._text(self._roman, text, x, y, 17, IVORY, 0.42 * alpha)

  def _draw_chip(self, left: float, top: float, alpha: float):
    x, y, width, height = CHIP
    pill = rl.Rectangle(left + x, top + y, width, height)
    rl.draw_rectangle_rounded(pill, 1.0, 12, color(IVORY, 0.09 * alpha))
    # a crescent: an amber moon with a bite out of it
    moon = rl.Vector2(pill.x + 25, pill.y + height / 2)
    rl.draw_circle_v(moon, 10, color(AMBER, alpha))
    rl.draw_circle_v(rl.Vector2(moon.x + 5, moon.y - 4), 9, color((21, 21, 21), alpha))
    text = tr("lounge")
    size = measure_text_cached(self._medium, text, 21)
    self._text(self._medium, text, pill.x + 43, pill.y + (height - size.y) / 2, 21, IVORY, 0.85 * alpha)
