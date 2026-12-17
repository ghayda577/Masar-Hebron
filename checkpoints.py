"""Periodic checkpoint status simulation.

Checkpoint *locations* come from the map data; their *status* (open / slow / closed)
is simulated and refreshed every REFRESH_MINUTES. The status for a given checkpoint and
time window is deterministic (hash based), so tests and demos are reproducible, while
the odds depend on the local hour (more closures at night, more delays at rush hour).
"""
import hashlib
import os
from datetime import datetime, timedelta, timezone

LOCAL = timezone(timedelta(hours=2))  # Hebron winter time, same offset used by agents.py


def _refresh_minutes():
    try:
        value = int(os.environ.get("CHECKPOINT_REFRESH_MIN", "5"))
    except ValueError:
        return 5
    return value if value >= 1 else 5


REFRESH_MINUTES = _refresh_minutes()


def window_index(now):
    return int(now.timestamp() // (REFRESH_MINUTES * 60))


def window_bounds(window):
    start = datetime.fromtimestamp(window * REFRESH_MINUTES * 60, timezone.utc)
    return start, start + timedelta(minutes=REFRESH_MINUTES)


def _roll(key, window, salt):
    digest = hashlib.sha256(f"{key}|{window}|{salt}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def odds(key, hour):
    """Return (closed, slow) probabilities for a checkpoint at a local hour."""
    if hour < 5 or hour >= 22:
        closed, slow = .30, .10      # night: often closed
    elif 6 <= hour < 9 or 12 <= hour < 15:
        closed, slow = .15, .40      # rush hours: long queues
    else:
        closed, slow = .10, .27
    bias = .6 + .8 * _roll(key, 0, "bias")  # each checkpoint has its own character
    return min(.5, closed * bias), slow


def status(key, now):
    window = window_index(now)
    closed, slow = odds(key, now.astimezone(LOCAL).hour)
    roll = _roll(key, window, "state")
    state = "closed" if roll < closed else "slow" if roll < closed + slow else "open"
    delay = 240 + int(_roll(key, window, "delay") * 961) if state == "slow" else 0  # 4-20 min
    return dict(state=state, delay_s=delay, window=window)


def refresh(reports, now):
    """Refresh checkpoint reports in place for the window containing `now`.

    Returns (touched, changed, events):
      touched - at least one report moved to the new window (needs saving)
      changed - reports whose state or delay differs (route inputs changed)
      events  - changed reports that already had a previous status (published to sectors;
                the first status of a checkpoint is initialisation, not an event)
    """
    touched, changed, events = False, [], []
    for key, report in reports.items():
        if report.get("scope") != "checkpoint":
            continue
        window = window_index(now)
        if report.get("window") == window:
            continue
        new = status(key, now)
        first = "window" not in report
        differs = (report.get("state") != new["state"]
                   or (new["state"] == "slow" and report.get("delay_s") != new["delay_s"]))
        _, end = window_bounds(window)
        report.update(state=new["state"], delay_s=new["delay_s"], window=window,
                      traffic="busy" if new["state"] == "slow" else "clear",
                      valid_until=end.isoformat(),
                      status_source=f"محاكاة دورية كل {REFRESH_MINUTES} دقائق")
        touched = True
        if differs:
            report.update(updated=now.replace(microsecond=0).isoformat(),
                          approval_ref=f"T2-CP-{hashlib.sha256(f'{key}|{window}'.encode()).hexdigest()[:8]}")
            changed.append(report)
            if not first:
                events.append(report)
    return touched, changed, events


def manual(now, delay_s=180):
    """Fields for a checkpoint report entered by hand; it holds until the next refresh."""
    window = window_index(now)
    return dict(window=window, delay_s=delay_s, valid_until=window_bounds(window)[1].isoformat(),
                status_source="بلاغ يدوي حتى التحديث التالي")


def public(report):
    return dict(id=report["id"], name=report["name"], state=report["state"], delay_s=report.get("delay_s", 0),
                point=report.get("point"), updated=report.get("updated"),
                next_refresh=report.get("valid_until"), refresh_minutes=REFRESH_MINUTES,
                status_source=report.get("status_source"),
                location_source=report.get("source"), location_confidence=report.get("confidence"))
