"""Synthetic checkpoint queues. Real time schedules updates, the selected clock drives demand."""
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


def odds(key, hour, day, load):
    """Synthetic target weights, Sunday=0. These are scenario parameters."""
    if hour < 5 or hour >= 22:
        closed, slow = .35, .10
    elif 6 <= hour < 9 or 12 <= hour < 18:
        closed, slow = .10, .57
    else:
        closed, slow = .10, .22
    if day in (5, 6):
        slow *= .48 if hour < 10 else .85
    bias = .8 + .4 * _roll(key, 0, "bias")
    return closed * bias, max(.04, min(.70, slow + .35 * (load - .45)))


def status(key, now, previous=None, clock=None, load=.45):
    window = window_index(now)
    local = now.astimezone(LOCAL)
    day = clock["day"] if clock else (local.weekday()+1)%7
    hour = clock["slot"] / 2 if clock else local.hour
    closed, slow = odds(key, hour, day, load)
    seed = f"{key}|{day}|{hour:g}"
    roll = _roll(seed, window, "state")
    state = "closed" if roll < closed else "slow" if roll < closed + slow else "open"
    # A persistent Markov chain: retain the state or draw from current demand.
    if previous:
        old = previous["state"]
        persistence = {"open": .65, "slow": .72, "closed": .78}[old]
        if _roll(seed, window, "retain") < persistence:
            state = old
        if old == "closed" and state == "open" and _roll(seed,window,"queue") < .65:
            state = "slow"
    draining = previous and previous["state"]=="slow" and state=="open" and previous["delay_s"]>360
    if draining:
        state = "slow"
    delay = 0
    if state == "slow":
        target = round(240 + 960 * min(1, .55 * load + .45 * slow + .18 * _roll(key,window,"queue")))
        if previous is None:
            delay = target
        elif draining:
            delay = previous["delay_s"] - 120
        elif previous["state"] != "slow":
            delay = 240
        else:
            last = previous["delay_s"]
            jitter = round(120 * (_roll(seed, window, "delay") - .5))
            change = max(-120, min(120, round(.35 * (target-last)) + jitter))
            delay = min(1200, max(240, last + change))
    return dict(state=state, delay_s=delay, window=window)


def refresh(reports, now, clock=None, load=.45):
    touched, changed, events = False, [], []
    window = window_index(now)
    context = [clock["day"],clock["slot"]] if clock else None
    for key, report in reports.items():
        if report.get("scope") != "checkpoint":
            continue
        first = "window" not in report
        same_context = report.get("context") == context
        if report.get("window") == window and (same_context or report.get("manual")):
            continue
        # A jump to a different scenario starts a new sample, independent of viewing order.
        previous = report if not first and same_context else None
        if previous:
            # Replay missed windows after an idle browser. Limit long gaps to one day.
            for tick in range(max(report["window"]+1, window-288), window):
                previous = status(key, window_bounds(tick)[0], previous, clock, load)
        new = status(key, now, previous, clock, load)
        differs = (report["state"],report.get("delay_s")) != (new["state"],new["delay_s"])
        report["previous_delay_s"] = previous["delay_s"] if previous and previous["state"]=="slow" else None
        report.update(new, context=context, manual=False, load_pct=round(load*100),
                      traffic="busy" if new["state"] == "slow" else "clear",
                      valid_until=window_bounds(window)[1].isoformat(),
                      status_source=f"محاكاة دورية كل {REFRESH_MINUTES} دقائق")
        touched = True
        if differs or first:
            report.update(updated=now.replace(microsecond=0).isoformat(),
                          approval_ref="T2-CP-"+hashlib.sha256(f"{key}|{window}|{context}".encode()).hexdigest()[:10])
            changed.append(report)
            if not first:
                events.append(report)
    return touched, changed, events


def manual(now, delay_s=0):
    """Fields for a checkpoint report entered by hand; it holds until the next refresh."""
    window = window_index(now)
    return dict(window=window, manual=True, previous_delay_s=None, updated=now.isoformat(), delay_s=delay_s, valid_until=window_bounds(window)[1].isoformat(),
                status_source="بلاغ يدوي حتى التحديث التالي")


def public(report):
    return dict(id=report["id"], name=report["name"], state=report["state"], delay_s=report.get("delay_s", 0),
                point=report.get("point"), updated=report.get("updated"),
                next_refresh=report.get("valid_until"), refresh_minutes=REFRESH_MINUTES,
                status_source=report.get("status_source"), context=report.get("context"), load_pct=report.get("load_pct"),
                location_source=report.get("source"), location_confidence=report.get("confidence"))
