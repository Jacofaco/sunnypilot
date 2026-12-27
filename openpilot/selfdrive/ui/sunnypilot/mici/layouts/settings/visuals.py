"""
Copyright (c) 2021-, sunnypilot contributors.

Comma four (mici) display / road-path theme settings.
"""
from openpilot.common.params import Params
from openpilot.selfdrive.ui.mici.widgets.button import BigMultiToggle, BigParamControl
from openpilot.system.ui.lib.application import MousePos
from openpilot.selfdrive.ui.sunnypilot.onroad.path_themes import available_path_themes
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.widgets.scroller import NavScroller

_THEME_VALUES = list(available_path_themes())
_THEME_LABELS = {
  "stock": "stock",
  "rainbow": "rainbow",
  "ember": "ember",
  "aurora": "aurora",
  "cyber": "cyber",
  "synthwave": "synth",
  "festive": "festive",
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
    self._scroller.add_widgets([self._road_theme, self._path_reactive])

  def show_event(self):
    super().show_event()
    self._road_theme.refresh()
    self._path_reactive.refresh()