"""
Copyright (c) 2021-, sunnypilot contributors.

Comma four (mici) display / road-path theme settings.
"""
import raylib_nb as rl
from openpilot.common.params import Params
from openpilot.selfdrive.ui.mici.widgets.button import BigButton, BigMultiToggle, BigParamControl
from openpilot.system.ui.lib.application import MousePos, gui_app
from openpilot.selfdrive.ui.sunnypilot.mici.layouts.lounge import Lounge
from openpilot.selfdrive.ui.sunnypilot.onroad.path_themes import PATH_THEMES, build_theme_stops
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.widgets.scroller import NavScroller

_THEME_VALUES = list(PATH_THEMES)
_THEME_LABELS = {
  "stock": "stock",
  "rainbow": "rainbow",
  "ember": "ember",
  "aurora": "aurora",
  "cyber": "cyber",
  "synthwave": "synth",
  "festive": "festive",
  "glacier": "glacier",
  "gold": "gold",
}


class BigStringCycleParam(BigMultiToggle):
  def __init__(self, text: str, param: str, values: list[str], labels: list[str], *, description: str = ""):
    assert len(values) == len(labels)
    super().__init__(text, labels, description=description)
    self._param = param
    self._values = values
    self._params = Params()
    self._load_value()

  def _load_value(self):
    cur = self._params.get(self._param, return_default=True)
    if cur not in self._values:
      cur = self._values[0]
    idx = self._values.index(cur)
    self.set_value(self._options[idx])

  def _handle_mouse_release(self, mouse_pos: MousePos):
    super()._handle_mouse_release(mouse_pos)
    label = self.value
    idx = self._options.index(label)
    self._params.put(self._param, self._values[idx])

  def refresh(self):
    self._load_value()

  def _draw_content(self, btn_y: float):
    # Seven indicator pills do not fit on the button; show the colors themselves instead.
    BigButton._draw_content(self, btn_y)
    stops = build_theme_stops(self._values[self._options.index(self.value)], mono_time=0.0)
    if stops is None:
      return
    width, height = 26, 120
    x, top = self._rect.x + self._rect.width - 30 - width, btn_y + (self._rect.height - height) / 2
    colors = [rl.Color(r, g, b, 255) for _, r, g, b, _ in reversed(stops)]
    step = height / (len(colors) - 1)
    for i, (upper, lower) in enumerate(zip(colors, colors[1:], strict=False)):
      rl.draw_rectangle_gradient_v(int(x), int(top + i * step), width, int(step) + 1, upper, lower)


class VisualsLayoutMici(NavScroller):
  def __init__(self):
    super().__init__()
    labels = [_THEME_LABELS.get(v, v) for v in _THEME_VALUES]
    self._road_theme = BigStringCycleParam(
      "road theme",
      "LacoPathTheme",
      _THEME_VALUES,
      labels,
      description="Color style for the planned driving path on the onroad screen.\n" +
                  "Tap to cycle themes. Does not affect driving behavior.",
    )
    self._path_reactive = BigParamControl(
      "react to braking",
      "LacoPathReactive",
      description="Path colors shift toward red when braking and brighten slightly when accelerating.",
    )
    self._cockpit_hud = BigParamControl(
      "cockpit display",
      "LacoCockpitHud",
      description="A cockpit look for the driving and parked screens.\nVisual only. Off is the stock look.",
    )
    self._lounge = BigButton(
      "lounge",
      "parked only",
      description="Fireplace, starfield, aurora or rain on the screen while parked.\nSwipe to change, tap to close.",
    )
    self._lounge.set_click_callback(lambda: gui_app.push_widget(Lounge()))
    self._lounge.set_enabled(lambda: not ui_state.started and not ui_state.ignition)
    self._scroller.add_widgets([self._cockpit_hud, self._road_theme, self._path_reactive, self._lounge])

  def show_event(self):
    super().show_event()
    self._road_theme.refresh()
    self._path_reactive.refresh()
    self._cockpit_hud.refresh()
