"""
The home screen's "last drive" line, read from a small optional file that something else on the device may write.
Anything missing, odd, oversized or old is ignored. No UI imports, so it can be tested anywhere.
"""
import json
import os
import stat
from dataclasses import dataclass

TRIP_PATH = "/data/heycomma/last_trip.json"
MAX_BYTES = 4096
MAX_AGE = 24 * 60 * 60  # s
CLOCK_SLACK = 5 * 60  # s a trip may seem to end in the future
LARGEST = 1e11  # also rules out infinity, NaN and integers too big for a float
FIELDS = ("ended_at", "minutes", "miles", "engaged_pct", "hard_brakes")
MILES_TO_KM = 1.609344


@dataclass(frozen=True)
class Trip:
  ended_at: float
  minutes: float
  miles: float
  engaged_pct: float
  hard_brakes: float


def parse_trip(data: bytes, now: float) -> Trip | None:
  if len(data) > MAX_BYTES:
    return None
  try:
    raw = json.loads(data)
  except (ValueError, RecursionError):
    return None
  if not isinstance(raw, dict):
    return None
  values = [raw.get(field) for field in FIELDS]
  if not all(type(v) in (int, float) and 0 <= v <= LARGEST for v in values):
    return None
  trip = Trip(*values)
  if trip.engaged_pct > 100 or now - trip.ended_at > MAX_AGE or trip.ended_at - now > CLOCK_SLACK:
    return None
  return trip


def read_trip(path: str, now: float) -> Trip | None:
  try:
    info = os.stat(path)
    # a pipe or device would block the screen
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
      return None
    with open(path, "rb") as f:
      return parse_trip(f.read(MAX_BYTES + 1), now)
  except OSError:
    return None


def trip_parts(trip: Trip, metric: bool) -> list[str]:
  distance = f"{trip.miles * MILES_TO_KM:.1f} km" if metric else f"{trip.miles:.1f} mi"
  brakes = round(trip.hard_brakes)
  braking = "no hard brakes" if brakes == 0 else f"{brakes} hard brake{'' if brakes == 1 else 's'}"
  return [f"{round(trip.minutes)} min", distance, f"{round(trip.engaged_pct)}% engaged", braking]
