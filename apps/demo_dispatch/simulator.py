"""The dispatch demo's signal simulator: pushes a synthetic price forecast into the community API.

Every minute it pushes the next few quarter-hours of a price that swings around zero, so the demo's
threshold strategy (curtail below -50 EUR/MWh) trips and releases on its own - watch the fleet in
the console. Stdlib only, so it runs in any Python image without installs.

    python simulator.py http://localhost:8001/demo/ingest/forecast/ demo-ingest-key
"""

import json
import math
import sys
import time
import urllib.request
from datetime import UTC, datetime, timedelta

QUARTER = timedelta(minutes=15)
HORIZON_QUARTERS = 8


def forecast(now: datetime) -> list[dict]:
    """The next quarters' price: a slow wave plus a daily swing, so it dips negative now and then."""
    records = []
    start = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    for index in range(HORIZON_QUARTERS):
        at = start + index * QUARTER
        hour = at.hour + at.minute / 60
        # A wave with a three-hour period that goes negative for a stretch each cycle - below
        # -50 EUR/MWh means curtail - so the demo shows both directions within minutes.
        value = 60.0 * math.sin(hour / 3 * 2 * math.pi + math.pi / 2) - 20.0
        records.append(
            {
                "source": "price",
                "issued_at": now.isoformat(),
                "start": at.isoformat(),
                "duration": "PT15M",
                "unit": "EUR/MWh",
                "value": round(value, 2),
                "p10": round(value - 15, 2),
                "p50": round(value, 2),
                "p90": round(value + 15, 2),
            }
        )
    return records


def main() -> int:
    url, key = sys.argv[1], sys.argv[2]
    # The ingest route lives at /ingest/<name>/; a POST to the slash-less path gets a 307 that
    # urllib does not follow, so every push would fail - normalise instead of failing silently.
    if not url.endswith("/"):
        url += "/"
    while True:
        body = json.dumps(forecast(datetime.now(UTC))).encode()
        request = urllib.request.Request(
            url, data=body, headers={"content-type": "application/json", "authorization": f"Bearer {key}"}
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                print(f"pushed {len(body)} bytes: {response.status}", flush=True)
        except Exception as error:  # the demo keeps trying; the next push may succeed
            print(f"push failed: {error}", flush=True)
        time.sleep(60)


if __name__ == "__main__":
    sys.exit(main())
