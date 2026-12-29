#!/usr/bin/env python3
"""Draw the comma four's screens on a computer: the real onroad, home and lounge views with sample messages.

    python openpilot/selfdrive/ui/sunnypilot/tests/cockpit_shots.py <output folder> [--assets DIR] [--schema DIR] [--stock] [--bench]

Needs Python 3.12 with comma-deps-raylib (the version in uv.lock), numpy, pillow and pycapnp. No window is shown
and no camera, comma, service or network is involved: a drawn road stands in for the camera.

  --assets  a copy of the checkout's asset folders, for a checkout whose images and fonts are Git LFS pointers
  --schema  a folder holding opendbc/car/car.capnp, for a checkout without the opendbc submodule
  --stock   draw with the cockpit display setting off, for comparison
  --bench   also measure the milliseconds one onroad frame costs
"""
import argparse
import enum
import json
import math
import os
import statistics
import sys
import tempfile
import time
import types
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
FPS = 60


def parse_args():
  parser = argparse.ArgumentParser(description="Draw comma four screens with sample data")
  parser.add_argument("out", type=Path)
  parser.add_argument("--assets", type=Path, default=REPO)
  parser.add_argument("--schema", type=Path)
  parser.add_argument("--bench", action="store_true")
  parser.add_argument("--only", default="", help="scene names to draw, comma separated")
  parser.add_argument("--stock", action="store_true", help="draw with the cockpit display setting off")
  return parser.parse_args()


def stub(name, **values):
  module = sys.modules[name] = types.ModuleType(name)
  module.__dict__.update(values)
  return module


class Quiet:
  def __init__(self, *a, **k):
    pass

  def __getattr__(self, _):
    return lambda *a, **k: None


class Log(Quiet):
  errors: list[str] = []

  def exception(self, message, *a, **k):
    import traceback
    self.errors.append(str(message))
    traceback.print_exc()

  def error(self, message, *a, **k):
    self.errors.append(str(message))
    print("error:", message)


class UIStatus(enum.Enum):
  DISENGAGED = "disengaged"
  ENGAGED = "engaged"
  OVERRIDE = "override"
  LAT_ONLY = "lat_only"
  LONG_ONLY = "long_only"


class ChestnutState(enum.Enum):
  DISCONNECTED = "disconnected"
  UNCOMPILED = "uncompiled"
  READY = "ready"
  LOADING = "loading"
  ACTIVE = "active"
  FAILED = "failed"


PARAMS = {
  "Version": "2026.002.000", "GitBranch": "master", "GitCommit": "f90ad15c0ffee", "GitCommitDate": "'1798500000 2026-12-28'",
  "CameraOffset": 0.0, "LacoPathTheme": "stock", "LacoPathReactive": True, "LacoCockpitHud": True, "RainbowMode": False,
}


class Params:
  def __init__(self, *a):
    pass

  def get(self, key, block=False, return_default=False):
    return PARAMS.get(key)

  def get_bool(self, key, block=False):
    return bool(PARAMS.get(key, False))

  def put(self, key, value, block=False):
    PARAMS[key] = value

  put_bool = put

  def remove(self, key):
    PARAMS.pop(key, None)


class SubMaster:
  """The messages the views read, built from the real schemas"""
  def __init__(self, log):
    self.log = log
    self.data = {}
    self.updated, self.valid, self.alive, self.seen = (defaultdict(lambda: True) for _ in range(4))
    self.recv_frame = defaultdict(lambda: 100)
    self.recv_time = defaultdict(float)
    self.frame = 0

  def make(self, service, size=None):
    event = self.log.Event.new_message()
    self.data[service] = event.init(service) if size is None else event.init(service, size)
    return self.data[service]

  def __getitem__(self, service):
    if service not in self.data:
      try:
        self.make(service)
      except Exception:
        self.make(service, 0)
    return self.data[service]

  def reset(self):
    self.data.clear()


class UIState:
  def __init__(self, sm):
    self.sm = sm
    self.params = Params()
    self.reset()

  def reset(self):
    self.status = UIStatus.ENGAGED
    self.started = self.ignition = True
    self.is_metric = False
    self.has_longitudinal_control = True
    self.navigation_enabled = self.nav_destination_set = False
    self.always_on_dm = False
    self.started_time = 0.0
    self.panda_type = 7
    self.CP = None
    self.torque_bar = True
    self.blindspot = True
    self.laco_path_theme = "stock"
    self.laco_path_reactive = True
    self.laco_cockpit_hud = PARAMS["LacoCockpitHud"]
    self.rainbow_path = False
    self.active_bundle = None
    self.chestnut_state = ChestnutState.DISCONNECTED
    self.usb_connected = self.usb_unknown = False
    self.is_body = False
    self.recording_audio = False
    self.personality_param = 1
    self.hide_v_ego_ui = self.true_v_ego_ui = False
    self.speed_limit_mode = 1
    self.custom_interactive_timeout = 0

  @property
  def engaged(self):
    return self.started and self.sm["selfdriveState"].enabled

  def is_offroad(self):
    return not self.started

  def is_onroad(self):
    return self.started

  def received_since_started(self, service):
    return self.sm.recv_frame[service] > 0

  def add_offroad_transition_callback(self, callback):
    pass

  def add_engaged_transition_callback(self, callback):
    pass

  def onroad_brightness_handle_alerts(self, *a):
    pass

  def reset_onroad_sleep_timer(self, *a):
    pass


def install_stubs(args):
  os.environ.update(OFFSCREEN="1", SCALE="1.0")
  sys.path.insert(0, str(REPO))
  if args.schema:
    sys.path.insert(0, str(args.schema.resolve()))

  cloudlog = Log()
  hardware = types.SimpleNamespace(get_device_type=lambda: "mici")
  stub("openpilot.common.swaglog", cloudlog=cloudlog)
  stub("openpilot.common.hardware", HARDWARE=hardware, PC=True, COMMA_HARDWARE=False)
  stub("openpilot.common.realtime", Ratekeeper=Quiet, DT_MDL=0.05, DT_DMON=0.05, DT_CTRL=0.01, drop_realtime=lambda: None)
  stub("openpilot.common.params", Params=Params)

  import capnp
  from openpilot.cereal import log, custom
  capnp.remove_import_hook()
  opendbc = next(Path(p) / "opendbc" for p in sys.path if (Path(p) / "opendbc" / "car" / "car.capnp").is_file())
  car = capnp.load(str(opendbc / "car" / "car.capnp"), imports=[str(opendbc / "car")])
  stub("opendbc")
  stub("opendbc.car", ACCELERATION_DUE_TO_GRAVITY=9.81)
  stub("opendbc.car.structs", car=car)

  stub("openpilot.cereal.messaging", PubMaster=Quiet, SubMaster=Quiet, new_message=lambda s, **k: log.Event.new_message(**k))
  client = type("VisionIpcClient", (Quiet,), {"is_connected": lambda self: False, "connect": lambda self, *a: False})
  stub("msgq")
  stub("msgq.visionipc", VisionIpcClient=client, VisionBuf=Quiet)
  stub("openpilot.selfdrive.controls.radard", RADAR_TO_CAMERA=1.52)
  stub("openpilot.selfdrive.locationd.calibrationd", HEIGHT_INIT=[1.22])
  stub("openpilot.selfdrive.navigation.helpers", latest_gps_source=lambda sm: None)
  stub("openpilot.selfdrive.navigation.renderer", EGO=(128, 200), ROUTE_INTENSITY=128, SIZE=256)
  stub("openpilot.selfdrive.ui.onroad.cameraview", CONNECTION_RETRY_INTERVAL=0.2)
  import raylib_nb as rl
  # only the confidence ball's colors use it
  stub("openpilot.selfdrive.ui.onroad.augmented_road_view",
       BORDER_COLORS={UIStatus.LAT_ONLY: rl.Color(0, 200, 200, 255), UIStatus.LONG_ONLY: rl.Color(150, 120, 255, 255)})

  sm = SubMaster(log)
  ui_state = UIState(sm)
  device = types.SimpleNamespace(awake=True, _reset_interactive_timeout=lambda: None, set_override_interactive_timeout=lambda t: None,
                                 add_interactive_timeout_callback=lambda c: None)
  stub("openpilot.selfdrive.ui.ui_state", ui_state=ui_state, device=device, UIStatus=UIStatus, ChestnutState=ChestnutState)

  class UIStateSP:
    @staticmethod
    def lateral_active(state):
      return state.status in (UIStatus.ENGAGED, UIStatus.LAT_ONLY)

  stub("openpilot.selfdrive.ui.sunnypilot.ui_state", UIStateSP=UIStateSP,
       OnroadTimerStatus=enum.Enum("OnroadTimerStatus", "NONE PAUSE RESUME"))
  return types.SimpleNamespace(log=log, custom=custom, car=car, sm=sm, ui_state=ui_state, cloudlog=cloudlog)


ARGS = parse_args() if __name__ == "__main__" else None


def main(args):
  PARAMS["LacoCockpitHud"] = not args.stock
  env = install_stubs(args)
  sm, ui_state = env.sm, env.ui_state

  import numpy as np
  import raylib_nb as rl
  from PIL import Image, ImageDraw, ImageFont

  import openpilot.system.ui.lib.application as application
  assets = args.assets.resolve() / "openpilot" / "selfdrive" / "assets"
  application.ASSETS_DIR, application.FONT_DIR = assets, assets / "fonts"
  gui_app = application.gui_app
  rl.set_config_flags(rl.ConfigFlags.FLAG_WINDOW_HIDDEN)
  gui_app.init_window("cockpit")

  # one clock for every animation, so the same scene always draws the same picture
  real_clock = time.perf_counter
  now = [1000.0]
  time.monotonic = lambda: now[0]
  rl.get_time = lambda: now[0]

  from openpilot.common.transformations.camera import DEVICE_CAMERAS  # noqa: F401
  from openpilot.system.ui.lib.polygon import draw_polygon
  from openpilot.system.ui.widgets import Widget

  class CameraView(Widget):
    """A drawn evening road in place of the camera, lined up with the same transform the overlays use"""
    def __init__(self, name, stream_type):
      super().__init__()
      self.stream_type = stream_type
      self.available_streams = set()
      self.frame = None

    def switch_stream(self, stream_type):
      self.stream_type = stream_type

    def _set_placeholder_color(self, color):
      pass

    def close(self):
      pass

    def _render(self, rect):
      self._calc_frame_matrix(rect)
      draw_road(rect, self._model_renderer._car_space_transform)

  stub("openpilot.selfdrive.ui.mici.onroad.cameraview", CameraView=CameraView)

  def project(transform, x, y, z):
    point = transform @ np.array([x, y, z], dtype=np.float32)
    return point[:2] / point[2]

  lead_car = {}

  def draw_road(rect, transform):
    horizon = float(project(transform, 1e5, 0, 0)[1]) + rect.y
    x0, y0, w, h = int(rect.x), int(rect.y), int(rect.width), int(rect.height)
    horizon_i = int(min(max(horizon, y0), y0 + h))
    rl.draw_rectangle_gradient_v(x0, y0, w, horizon_i - y0, rl.Color(20, 32, 54, 255), rl.Color(112, 104, 124, 255))
    rl.draw_rectangle_gradient_v(x0, horizon_i, w, y0 + h - horizon_i, rl.Color(46, 46, 50, 255), rl.Color(20, 21, 23, 255))
    # hills
    xs = np.linspace(x0, x0 + w, 40)
    hills = horizon - 4 - 10 * np.abs(np.sin(xs * 0.021)) - 5 * np.abs(np.sin(xs * 0.057 + 1.3))
    pts = np.vstack((np.column_stack((xs, hills)), [[x0 + w, horizon + 1], [x0, horizon + 1]])).astype(np.float32)
    draw_polygon(rect, pts, rl.Color(24, 26, 38, 255))
    offset = np.array([rect.x, rect.y])

    def strip(y_left, y_right, x_near, x_far, color):
      corners = [(x_near, y_left), (x_far, y_left), (x_far, y_right), (x_near, y_right)]
      poly = np.array([project(transform, x, y, 1.22) + offset for x, y in corners], dtype=np.float32)
      draw_polygon(rect, poly, color)

    strip(-6.4, 6.4, 3.5, 300, rl.Color(54, 55, 60, 255))
    for y in (-5.55, 5.55):
      strip(y - 0.08, y + 0.08, 3.5, 150, rl.Color(190, 188, 180, 150))
    for y in (-1.85, 1.85):
      for start in range(4, 90, 9):
        strip(y - 0.07, y + 0.07, start, start + 3.5, rl.Color(205, 205, 200, 170))
    if lead_car.get("d"):
      draw_car(rect, transform, lead_car["d"], lead_car.get("y", 0.0), lead_car.get("braking", False))

  def draw_car(rect, transform, d, y, braking):
    offset = np.array([rect.x, rect.y])

    def at(side, up):
      return project(transform, d + 1.52, y + side, 1.22 - up) + offset

    def shape(points, color):
      draw_polygon(rect, np.array([at(*p) for p in points], dtype=np.float32), color)

    shape([(-0.92, 0.25), (-0.95, 0.85), (-0.7, 1.0), (-0.55, 1.45), (0.55, 1.45), (0.7, 1.0), (0.95, 0.85), (0.92, 0.25)],
          rl.Color(14, 15, 19, 255))
    shape([(-0.5, 1.38), (0.5, 1.38), (0.62, 1.04), (-0.62, 1.04)], rl.Color(38, 46, 62, 255))
    for side in (-0.9, 0.62):
      shape([(side, 0.02), (side + 0.28, 0.02), (side + 0.28, 0.3), (side, 0.3)], rl.Color(6, 6, 8, 255))
    lamp = rl.Color(255, 40, 30, 255) if braking else rl.Color(120, 24, 24, 255)
    for side in (-0.85, 0.55):
      shape([(side, 0.68), (side + 0.3, 0.68), (side + 0.3, 0.86), (side, 0.86)], lamp)

  from openpilot.selfdrive.ui.mici.onroad.augmented_road_view import AugmentedRoadView
  from openpilot.selfdrive.ui.sunnypilot.mici.layouts.home import MiciHomeLayoutSP

  # *** sample messages ***

  X = [192.0 * (i / 32) ** 2 for i in range(33)]

  def xyz(line, ys, z):
    line.x, line.y, line.z = X, [float(v) for v in ys], [z] * 33

  def world(speed_mph=67.0, set_mph=70.0, limit_mph=65.0, lead=None, engaged=True, curve=0.00012, a_ego=0.0, stop_at=None,
            blinker=None, blind=None, alert=None, personality="standard"):
    sm.reset()
    v = speed_mph * 0.44704
    ui_state.status = UIStatus.ENGAGED if engaged else UIStatus.DISENGAGED
    ds = sm["deviceState"]
    ds.deviceType, ds.started = "mici", True
    ds.networkType, ds.networkStrength = "wifi", "great"
    sm["narrowRoadCameraState"].sensor = "os04c10"
    calib = sm["extrinsicsCalibration"]
    calib.rpyCalib, calib.calStatus, calib.height = [0.0, 0.0, 0.0], "calibrated", [1.22]

    cs = sm["carState"]
    cs.vEgo = cs.vEgoCluster = v
    cs.aEgo = a_ego
    cs.vCruiseCluster = set_mph * 1.609344 if set_mph else 255.0
    cs.leftBlinker, cs.rightBlinker = blinker == "left", blinker == "right"
    cs.leftBlindspot, cs.rightBlindspot = blind == "left", blind == "right"
    cs.steeringAngleDeg = -4.0

    ss = sm["selfdriveState"]
    ss.enabled = ss.engageable = engaged
    ss.personality = personality
    if alert:
      ss.alertSize, ss.alertStatus, ss.alertText1, ss.alertText2, ss.alertType = alert

    model = sm["modelV2"]
    bend = [curve * x * x for x in X]
    xyz(model.position, bend, 0.0)
    vx = [v] * 33 if stop_at is None else [max(0.0, v * (1 - x / stop_at)) for x in X]
    model.velocity.x = [float(a) for a in vx]
    model.acceleration.x = [float(a_ego)] * 33
    for line, y in zip(model.init("laneLines", 4), (-5.55, -1.85, 1.85, 5.55), strict=True):
      xyz(line, [b + y for b in bend], 1.22)
    for line, y in zip(model.init("roadEdges", 2), (-6.3, 6.3), strict=True):
      xyz(line, [b + y for b in bend], 1.22)
    model.laneLineProbs, model.roadEdgeStds, model.laneLineStds = [0.5, 0.95, 0.95, 0.5], [0.6, 0.6], [0.2] * 4
    predictions = model.meta.disengagePredictions
    predictions.brakeDisengageProbs, predictions.steerOverrideProbs = [0.04] * 5, [0.03] * 5

    radar = sm["radarState"]
    lead_car.clear()
    if lead:
      d, v_rel = lead[0], lead[1]
      y = float(np.interp(d + 1.52, X, bend))
      radar.leadOne.present, radar.leadOne.dRel, radar.leadOne.vRel, radar.leadOne.yRel = True, d, v_rel, -y
      lead_car.update(d=d, y=y, braking=len(lead) > 2 and lead[2])
    resolver = sm["longitudinalPlanSP"].speedLimit.resolver
    if limit_mph:
      resolver.speedLimit = resolver.speedLimitFinalLast = limit_mph * 0.44704
      resolver.speedLimitValid = True
    sm["longitudinalPlan"].aTarget = a_ego
    sm["driverStateV2"]
    dm = sm["driverMonitoringState"]
    dm.activePolicy = "vision"
    sm["controlsState"].lateralControlState.init("torqueState")
    sm["carOutput"].actuatorsOutput.torque = -0.18
    return radar

  def frame(widget, grab=False):
    now[0] += 1 / FPS
    sm.frame += 1
    rl.begin_drawing()
    rl.clear_background(rl.BLACK)
    started = real_clock()
    widget.render(rl.Rectangle(0, 0, gui_app.width, gui_app.height))
    spent = (real_clock() - started) * 1000
    shot = Image.fromarray(rl.cpu.screen()[::-1, :, :3].copy()) if grab else None
    rl.end_drawing()
    return shot, spent

  def draw(widget, seconds, step=None):
    frames = max(1, round(seconds * FPS))
    for i in range(frames):
      if step:
        step(i / FPS)
      shot, _ = frame(widget, grab=i == frames - 1)
    return shot

  # *** scenes ***

  HIGHWAY = {"lead": (30.0, -0.6)}

  def road(theme="stock", settle=4.0, before=None, nav=False, **kw):
    def run():
      ui_state.reset()
      ui_state.laco_path_theme = theme
      view = AugmentedRoadView(lambda: None)
      world(**kw)
      if before:
        world(**before[0])
        draw(view, before[1])
        world(**kw)
      if nav:
        ui_state.navigation_enabled = ui_state.nav_destination_set = True
        instruction = sm["navInstruction"]
        instruction.maneuverModifier, instruction.maneuverDistance = "right", 420.0
        instruction.timeRemaining, instruction.distanceRemaining = 940.0, 12500.0
      return draw(view, settle)
    return run

  calm = {"set_mph": 70.0, **HIGHWAY}
  scenes = {
    "engaged": road(**calm),
    "engaged_close": road(speed_mph=42, limit_mph=45, set_mph=45, lead=(16.0, 0.0), curve=-0.0006),
    "theme_ember": road(theme="ember", **calm),
    "theme_aurora": road(theme="aurora", curve=0.0005, **calm),
    "theme_cyber": road(theme="cyber", curve=-0.0004, **calm),
    "theme_glacier": road(theme="glacier", **calm),
    "theme_gold": road(theme="gold", curve=0.0003, **calm),
    "braking": road(theme="ember", speed_mph=38, lead=(17.0, -6.0, True), a_ego=-2.8),
    "disengaged": road(engaged=False, **calm),
    "set_speed_flash": road(settle=0.6, before=(dict(set_mph=65.0, **HIGHWAY), 3.0), **calm),
    "engaging": road(theme="glacier", settle=0.22, before=(dict(engaged=False, **HIGHWAY), 2.0), **calm),
    "engaged_sweep": road(theme="glacier", settle=0.5, before=(dict(engaged=False, **HIGHWAY), 2.0), **calm),
    "blinker_left_blindspot": road(theme="cyber", blinker="left", blind="left", settle=4.0, **calm),
    "blinker_right": road(theme="gold", blinker="right", settle=4.3, **calm),
    "stop_line": road(theme="stock", speed_mph=24, set_mph=35, limit_mph=35, stop_at=30.0, lead=None),
    "navigation": road(theme="gold", nav=True, **calm),
    "alert_steer": road(theme="aurora", alert=("mid", "userPrompt", "Take Control", "Turn Exceeds Steering Limit",
                                               "steerSaturated/warning"), blinker="left", **calm),
    "alert_critical": road(theme="ember", alert=("full", "critical", "TAKE CONTROL IMMEDIATELY", "Communication Issue",
                                                 "commIssue/immediateDisable"), **calm),
    "alert_distracted": road(theme="cyber", alert=("mid", "userPrompt", "Pay Attention", "Driver Distracted",
                                                   "driverDistracted2/warning"), **calm),
    "alert_lane_change": road(theme="glacier", blinker="right", alert=("small", "normal", "Steer Right to Start Lane Change",
                                                                       "Once Safe", "preLaneChangeRight/warning"), **calm),
  }

  wall = 1798558860.0  # Tue Dec 29 2026, 9:41 in Chicago
  scratch = tempfile.TemporaryDirectory()

  def home(alerts=0, trip=None, **state):
    def run():
      ui_state.reset()
      ui_state.started = ui_state.ignition = False
      for key, value in state.items():
        setattr(ui_state, key, value)
      sm.reset()
      ds = sm["deviceState"]
      ds.networkType, ds.networkStrength, ds.freeSpacePercent, ds.thermalStatus = "wifi", "great", 71.0, "ok"
      widget = MiciHomeLayoutSP()
      widget.set_callbacks(alert_count_callback=lambda: alerts, alert_icon_callback=lambda: None)
      widget._wake_pending = False
      cockpit = getattr(widget, "_cockpit", None)
      if cockpit:
        # the real reader and parser, on a sample file and a fixed time of day
        path = Path(scratch.name) / "last_trip.json"
        path.write_text(json.dumps(trip) if trip else "")
        cockpit.trip_path, cockpit.now = str(path), lambda: wall
      return draw(widget, 0.5)
    return run

  trip = {"ended_at": wall - 5400, "minutes": 42, "miles": 18.3, "engaged_pct": 76, "hard_brakes": 1}
  scenes["home"] = home(trip=trip)
  scenes["home_alerts"] = home(alerts=2, recording_audio=True)
  scenes["home_metric"] = home(trip={**trip, "hard_brakes": 0}, is_metric=True)
  scenes["home_onroad"] = home(trip=trip, started=True, ignition=True)

  def settings(theme):
    def run():
      from openpilot.selfdrive.ui.sunnypilot.mici.layouts.visuals import VisualsLayoutMici
      ui_state.reset()
      ui_state.started = ui_state.ignition = False
      PARAMS["LacoPathTheme"] = theme
      widget = VisualsLayoutMici()
      widget.set_rect(rl.Rectangle(0, 0, gui_app.width, gui_app.height))
      widget.show_event()
      return draw(widget, 2.0)
    return run

  scenes["settings_visuals"] = settings("glacier")

  from openpilot.selfdrive.ui.sunnypilot.mici.layouts.lounge import Lounge, SCENE_NAMES

  def lounge(index):
    def run():
      ui_state.reset()
      ui_state.started = ui_state.ignition = False
      widget = Lounge(index)
      return draw(widget, 6.0 if index else 3.0)
    return run
  for index, name in enumerate(SCENE_NAMES):
    scenes[f"lounge_{name.split()[0].lower()}"] = lounge(index)

  os.environ["TZ"] = "America/Chicago"
  time.tzset()
  args.out.mkdir(parents=True, exist_ok=True)
  wanted = [n for n in args.only.split(",") if n] or list(scenes)
  shots = []
  for name in wanted:
    shot = scenes[name]()
    shot.save(args.out / f"{name}.png")
    shots.append((name, shot))
    print("drew", name)

  font = ImageFont.truetype(str(assets / "fonts" / "Inter-Medium.ttf"), 16)
  columns, pad, label = 3, 10, 24
  rows = math.ceil(len(shots) / columns)
  sheet = Image.new("RGB", (columns * (536 + pad) + pad, rows * (240 + label + pad) + pad), (40, 40, 44))
  pen = ImageDraw.Draw(sheet)
  for i, (name, shot) in enumerate(shots):
    x, y = pad + (i % columns) * (536 + pad), pad + (i // columns) * (240 + label + pad)
    pen.text((x, y + 2), name.replace("_", " "), fill=(232, 232, 236), font=font)
    sheet.paste(shot, (x, y + label))
  sheet.save(args.out / "contact_sheet.png")

  if args.bench:
    def measure(name, **ui):
      ui_state.reset()
      for key, value in ui.items():
        setattr(ui_state, key, value)
      view = AugmentedRoadView(lambda: None)
      world(**{**calm, "blinker": ui.get("_blinker")})
      draw(view, 2.0)
      runs = []
      for _ in range(5):
        runs.append(statistics.median(frame(view)[1] for _ in range(300)))
      print(f"bench {name:28} {min(runs):6.3f} ms a frame (best of 5 medians of 300)")

    measure("stock theme", laco_path_theme="stock")
    measure("ember theme", laco_path_theme="ember")
    measure("ember theme, cockpit off", laco_path_theme="ember", laco_cockpit_hud=False)
    measure("ember theme, blinker", laco_path_theme="ember", _blinker="left")

    def measure_parked(name, widget):
      ui_state.reset()
      ui_state.started = ui_state.ignition = False
      sm.reset()
      draw(widget, 0.5)
      cost = min(statistics.median(frame(widget)[1] for _ in range(100)) for _ in range(3))
      print(f"bench {name:28} {cost:6.3f} ms a frame (best of 3 medians of 100)")

    measure_parked("home", MiciHomeLayoutSP())
    for index, lounge_name in enumerate(SCENE_NAMES):
      measure_parked(f"lounge, {lounge_name}", Lounge(index))

  if env.cloudlog.errors:
    print("ERRORS LOGGED:", env.cloudlog.errors)
    sys.exit(1)


if __name__ == "__main__":
  main(ARGS)
