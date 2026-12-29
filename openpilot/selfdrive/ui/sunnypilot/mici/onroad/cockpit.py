"""
The cockpit display, the onroad screen's optional new look. It only reads messages and draws.

The road view and its renderers call these few hooks; each is a no-op when the "cockpit display" setting is off
or after any failure, leaving the stock screen.
"""
import raylib_nb as rl
from openpilot.selfdrive.ui.ui_state import ui_state, UIStatus
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_guard import guard
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_hud import EdgeLight, SpeedCluster
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_math import Engagement
from openpilot.selfdrive.ui.sunnypilot.mici.onroad.cockpit_road import CockpitRoad


class Cockpit:
  def __init__(self, model_renderer, hud_renderer):
    self._renderer = model_renderer
    self._hud = hud_renderer
    self._engagement = Engagement()
    self._content = rl.Rectangle()
    self._drawn = False
    guard.run("setup", self._setup)

  def _setup(self):
    self._road = CockpitRoad(self._engagement)
    self._cluster = SpeedCluster(self._hud)
    self._edge = EdgeLight(self._engagement)
    self._renderer.cockpit = self

  def _track_engagement(self):
    self._engagement.update(ui_state.status != UIStatus.DISENGAGED, rl.get_time())

  # model renderer hooks, True when the stock drawing should be skipped

  def draw_path(self, path_points) -> bool:
    if not guard.active(ui_state):
      return False
    self._track_engagement()
    return guard.run("path", self._road.draw_path, self._renderer, path_points)

  def draw_leads(self) -> bool:
    return guard.active(ui_state) and guard.run("lead", self._road.draw_leads, self._renderer)

  # road view hooks

  def draw_under(self, content: rl.Rectangle, alert_on: bool, navigation: bool):
    """Before the alerts, so they cover it"""
    self._drawn = guard.active(ui_state) and guard.run("display", self._draw_under, content, alert_on, navigation)

  def _draw_under(self, content, alert_on, navigation) -> bool:
    self._content = content
    self._road.alert_on = alert_on
    self._track_engagement()
    self._edge.update(self._renderer)
    self._edge.draw(content, under_alerts=True)
    self._cluster.draw(content, alert_on, navigation)
    return True

  def draw_over(self):
    """The edge light where alerts don't reach: the side panel, navigation and the rounded corners"""
    if self._drawn:
      guard.run("edge", self._edge.draw, self._content, False)
