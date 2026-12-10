"""Fixed UTC scheduling windows and durable retry eligibility."""

from datetime import datetime, timedelta, timezone

RETRY_INTERVAL = 1800
MAX_RETRIES = 2
REGULAR_GRACE = 900
RETRY_JOBS = {"vaultwarden", "immich", "paperless"}
DAILY = {
    "vaultwarden": tuple((hour, 15) for hour in (2, 5, 8, 11, 14, 17, 20, 23)),
    "immich": ((6, 0), (18, 0)),
    "paperless": ((10, 0), (22, 0)),
    "restic": ((12, 0),),
}


def slots(job, date):
    if job in DAILY:
        return DAILY[job]
    if job == "restic-structural" and date.weekday() == 6:
        return ((15, 0),)
    if job == "restic-retention" and date.weekday() == 1:
        return ((15, 0),)
    if job == "restic-full-data" and date.day == 1 and date.month in (1, 4, 7, 10):
        return ((16, 0),)
    return ()


def window(job, now):
    if job not in DAILY and job not in ("restic-structural", "restic-retention", "restic-full-data"):
        raise ValueError("unsupported operation")
    day = datetime.fromtimestamp(now, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    # Walk calendar dates only as far as needed to find both boundaries.
    bounds = []
    for step in (-1, 1):
        offset = 0
        while True:
            candidates = [int((day + timedelta(days=offset, hours=h, minutes=m)).timestamp())
                          for h, m in slots(job, day + timedelta(days=offset))]
            matches = [t for t in candidates if (t <= now if step == -1 else t > now)]
            if matches:
                bounds.append(max(matches) if step == -1 else min(matches))
                break
            offset += step
    return tuple(bounds)


def new_state():
    return {"version": 1, "window": 0, "selected_at": 0, "retries": 0,
            "due": None, "generation": "", "pending": None}


def select(job, state, now, generation, enabled):
    """Mutate only the minimal state necessary to reserve one dispatch."""
    if not enabled or state["generation"] != generation:
        state["due"] = None
    if not enabled or now < state["selected_at"]:
        return None
    start, end = window(job, now)
    if start < state["window"]:
        return None
    if start > state["window"]:
        state["due"] = None
        if now - start <= REGULAR_GRACE:
            state.update(window=start, selected_at=now, retries=0, generation=generation)
            return "regular"
    if (job in RETRY_JOBS and state["window"] == start and state["due"] is not None
            and state["due"] <= now < end and state["retries"] < MAX_RETRIES):
        state.update(due=None, retries=state["retries"] + 1, selected_at=now)
        return "retry"
    return None


def retry_after(job, state, finish):
    start, end = window(job, finish)
    due = finish + RETRY_INTERVAL
    if (job in RETRY_JOBS and state["window"] == start
            and state["selected_at"] <= finish and due < end and state["retries"] < MAX_RETRIES):
        state["due"] = due
