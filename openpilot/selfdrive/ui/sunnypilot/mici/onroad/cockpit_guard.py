"""
The safety catch for the cockpit display: the first exception in its drawing code is logged and switches the new
look off for the rest of the session, so the stock screen and its alerts keep working.
"""
from openpilot.common.swaglog import cloudlog


class CockpitGuard:
  def __init__(self):
    self.tripped = False

  def active(self, ui_state) -> bool:
    return not self.tripped and bool(getattr(ui_state, "laco_cockpit_hud", False))

  def run(self, what: str, draw, *args, default=False):
    if self.tripped:
      return default
    try:
      return draw(*args)
    except Exception:
      self.tripped = True
      cloudlog.exception(f"cockpit display off until restart, {what} failed")
      return default


guard = CockpitGuard()
