"""Read complete JSONL records during an active soak. Never certify a partial run."""

import argparse
import itertools
import json
import time
from collections import Counter
from pathlib import Path

from monitor import inspect_samples


def committed(path):
    # Ignore only a pending last write. Invalid complete rows must be reported.
    with path.open("rb") as handle:
        return [json.loads(line) for line in handle if line.endswith(b"\n")]


def progress(directory, host, interval, now):
    plan = json.loads((directory / "plan.json").read_bytes())
    rows = committed(host)
    windows = committed(directory / "windows.jsonl")
    steady = [w for w in windows if not w["warmup"]]
    stats = inspect_samples(rows)
    alerts = list(stats["alerts"])
    gaps = [b["utc"] - a["utc"] for a, b in itertools.pairwise(rows)]
    if interval <= 0 or min(gaps) <= 0 or max(gaps) > 2 * interval + 1:
        alerts.append("host_coverage")
    if now is not None:
        if not 0 <= now - rows[-1]["utc"] <= 2 * interval + 1:
            alerts.append("stale_host")
        last = windows[-1]["utc"] if windows else rows[0]["utc"]
        if (
            now - last > plan["window"] + max(60, interval * 2)
            and not (directory / "result.json").exists()
        ):
            alerts.append("stale_client")
    if any(w["anomaly"] for w in windows):
        alerts.append("client_window")
    if stats["host_cpu_pct"] > 75 or stats["peak"]["memory_pct"] > 85:
        alerts.append("host_resources")
    if stats["peak"]["oldest_wait_s"] > 30:
        alerts.append("backlog_review")
    tools = Counter()
    for w in steady:
        tools.update(w.get("checked_tools", {}))
    return {
        "scope": "snapshot_only",
        "last_host_utc": rows[-1]["utc"],
        "max_host_gap_s": round(max(gaps), 2),
        "host": stats,
        "warmup_windows": len(windows) - len(steady),
        "steady_windows": len(steady),
        "steady_seconds": sum(w["window_s"] for w in steady),
        "target_seconds": plan["seconds"],
        "steady_requests": sum(w["requests"] for w in steady),
        "request_errors": sum(w["errors"] for w in steady),
        "worst_window_api_p95_ms": max(
            (w["api_ms"].get("p95", 0) for w in steady), default=None
        ),
        "checked_deleted": sum(w["checked_deleted"] for w in steady),
        "checked_tools": dict(tools),
        "alerts": alerts,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("host", type=Path)
    cli.add_argument("--interval", type=int, default=15)
    cli.add_argument(
        "--archived",
        action="store_true",
        help="Replay recorded samples without freshness checks",
    )
    args = cli.parse_args()
    data = progress(
        args.directory, args.host, args.interval, None if args.archived else time.time()
    )
    print(json.dumps(data, indent=2))
    raise SystemExit(bool(data["alerts"]))
