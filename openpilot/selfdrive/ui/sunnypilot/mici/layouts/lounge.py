"""
The lounge: a full screen ambience for a parked car. Swipe to change it, tap to close it. It closes by itself the
moment the car starts, and after half an hour, and it draws at no more than 20 frames a second.
"""
import time

import raylib_nb as rl
from openpilot.common.hardware import HARDWARE
from openpilot.selfdrive.ui.ui_state import device, ui_state
from openpilot.selfdrive.ui.sunnypilot.mici.layouts.lounge_scenes import SCENES
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_draw import IVORY, color, soft_light
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_guard import guard
from openpilot.system.ui.lib.application import FontWeight, MousePos, OFFSCREEN, gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets import Widget

SCENE_NAMES = tuple(name for name, _ in SCENES)
FPS = 20
TIME_LIMIT = 30 * 60  # s
SWIPE = 50  # px, less is a tap
NAME_SECONDS = 2.5


class Lounge(Widget):
  def __init__(self, index: int = 0):
    super().__init__()
    self.set_rect(rl.Rectangle(0, 0, gui_app.width, gui_app.height))
    self._index = index % len(SCENES)
    self._scenes: dict = {}  # built when first shown
    self._press_x: float | None = None
    self._font = gui_app.font(FontWeight.MEDIUM)
    self._opened = self._changed = time.monotonic()

  @property
  def covers_screen(self) -> bool:
    return True

  def show_event(self):
    super().show_event()
    self._opened = self._changed = time.monotonic()
    device.set_override_interactive_timeout(TIME_LIMIT + 5)
    rl.set_target_fps(FPS)

  def hide_event(self):
    super().hide_event()
    device.set_override_interactive_timeout(None)
    # what the app itself asked for: the comma four is paced by its display
    rl.set_target_fps(0 if OFFSCREEN or HARDWARE.get_device_type() == "mici" else gui_app.target_fps)
    self._scenes.clear()

  def _close(self):
    if gui_app.get_active_widget() is self:
      gui_app.pop_widget()

  def _update_state(self):
    if ui_state.started or ui_state.ignition or time.monotonic() - self._opened > TIME_LIMIT:
      self._close()

  def _render(self, rect: rl.Rectangle):
    rl.draw_rectangle_rec(rect, rl.BLACK)
    if not guard.run("lounge", self._draw, rect, default=False):
      self._close()

  def _draw(self, rect: rl.Rectangle) -> bool:
    if self._index not in self._scenes:
      self._scenes[self._index] = SCENES[self._index][1]()
    now = time.monotonic()
    self._scenes[self._index].draw(now - self._opened)
    self._draw_name(rect, now - self._changed)
    return True

  def _draw_name(self, rect: rl.Rectangle, age: float):
    """The scene's name and which of them it is, fading out so nothing stays on the screen"""
    alpha = min(max((NAME_SECONDS - age) / 0.6, 0.0), 1.0)
    if alpha <= 0:
      return
    name = tr(SCENE_NAMES[self._index])
    size = measure_text_cached(self._font, name, 22)
    center = rect.x + rect.width / 2
    soft_light(center, rect.y + 28, size.x * 2.4, 66, (0, 0, 0), 0.8 * alpha)
    rl.draw_text_ex(self._font, name, rl.Vector2(center - size.x / 2, rect.y + 10), 22, 0, color(IVORY, 0.85 * alpha))
    for i in range(len(SCENES)):
      dot = rl.Vector2(center + (i - (len(SCENES) - 1) / 2) * 14, rect.y + 47)
      rl.draw_circle_v(dot, 3, color(IVORY, alpha * (0.9 if i == self._index else 0.25)))

  def _handle_mouse_press(self, mouse_pos: MousePos):
    self._press_x = mouse_pos.x

  def _handle_mouse_release(self, mouse_pos: MousePos):
    if self._press_x is None:
      return
    moved, self._press_x = mouse_pos.x - self._press_x, None
    if abs(moved) < SWIPE:
      self._close()
      return
    self._scenes.pop(self._index, None)
    self._index = (self._index + (1 if moved < 0 else -1)) % len(SCENES)
    self._changed = time.monotonic()
