"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import raylib_nb as rl
from openpilot.selfdrive.ui.ui_state import UIStatus, ui_state
from openpilot.selfdrive.ui.sunnypilot.onroad.blendful import BlendfulRenderer
from openpilot.selfdrive.ui.sunnypilot.onroad.path_themes import (
  PATH_THEME_STOCK,
  PathThemeState,
  ReactivePathSample,
  resolve_effective_theme,
)
from openpilot.selfdrive.ui.sunnypilot.onroad.rainbow_path import RainbowPath
from openpilot.system.ui.lib.application import gui_app

LANE_LINE_COLORS_SP = {
  UIStatus.LAT_ONLY: rl.Color(0, 255, 64, 255),
  UIStatus.LONG_ONLY: rl.Color(0, 255, 64, 255),
}


class ModelRendererSP:
  cockpit = None  # set by the cockpit display

  def __init__(self):
    self.rainbow_path = RainbowPath()
    self.blendful = BlendfulRenderer(rect_relative=True)
    self._path_theme_state = PathThemeState(1 / gui_app.target_fps)

  def _update_path_theme_reactive(self, sm) -> None:
    if not ui_state.received_since_started("carState"):
      return
    cs = sm["carState"]
    a_plan = None
    # The plan keeps running while the driver has the pedals; only count it when it is in charge.
    if ui_state.has_longitudinal_control and sm["selfdriveState"].enabled and sm.valid["longitudinalPlan"]:
      a_plan = float(sm["longitudinalPlan"].aTarget)
    self._path_theme_state.update_sample(ReactivePathSample(
      a_ego=float(cs.aEgo),
      a_plan=a_plan,
      brake_pressed=bool(cs.brakePressed),
    ))

  def laco_path_gradient(self):
    theme = resolve_effective_theme(ui_state.laco_path_theme, ui_state.rainbow_path)
    if theme == PATH_THEME_STOCK:
      return None
    return self._path_theme_state.themed_gradient(
      theme,
      ui_state.laco_path_reactive,
    )
