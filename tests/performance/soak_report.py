"""Combine public, aggregate W08 client windows and host counters."""

import argparse
import itertools
import json
import math
from collections import Counter
from pathlib import Path

from monitor import inspect_samples


def read_rows(file):
    return [json.loads(line) for line in file.read_text(encoding="utf8").splitlines()]


def mixed_counts(count):
    cycles, tail = divmod(count, 10)
    remainder = "iioiisiioi"[:tail]
    return Counter(
        {
            "image-to-pdf": cycles * 7 + remainder.count("i"),
            "word-to-pdf": cycles * 2 + remainder.count("o"),
            "pdf-to-word": cycles + remainder.count("s"),
        }
    )


def assess_mixed(plan, windows, all_windows, rows, stats, interval, alerts):
    totals = Counter()
    for warmup, duration in [(True, plan["warmup"]), (False, plan["seconds"])]:
        counts = Counter()
        for window in all_windows:
            if window["warmup"] != warmup:
                continue
            tools = window["checked_tools"]
            if sum(tools.values()) != window["checked_deleted"]:
                alerts.append("checked_tool_count")
            counts.update(tools)
        if counts != mixed_counts(math.ceil(duration / plan["job_interval"])):
            alerts.append("warmup_mix" if warmup else "steady_mix")
        if not warmup:
            totals = counts
    # A plan alone does not prove elapsed wall time. Require host and client
    # coverage and the expected number of synthetic session renewals.
    duration = plan["seconds"] + plan["warmup"]
    if (
        stats["span_s"] < duration
        or rows[0]["utc"] > all_windows[0]["utc"] - all_windows[0]["window_s"]
    ):
        alerts.append("warmup_coverage")
    if any(b["utc"] < a["utc"] for a, b in itertools.pairwise(all_windows)):
        alerts.append("client_clock")
    if windows[-1]["utc"] - windows[0]["utc"] + windows[0]["window_s"] < plan[
        "seconds"
    ] - max(5, interval):
        alerts.append("steady_duration")
    renewals = sum(w["renew_ms"]["n"] for w in all_windows)
    if renewals < ((duration - 1) // plan["renew"]) * 5 or renewals % 5:
        alerts.append("session_renewal")
    if rows[-1]["queued"] or rows[-1]["running"]:
        alerts.append("incomplete_drain")
    if any(w["job_errors"] or w["skipped"] for w in all_windows):
        alerts.append("conversion_or_dispatch")
    return {
        "profile": "mixed",
        "checked_tools": dict(totals),
        "tools_under_100": [name for name in mixed_counts(0) if totals[name] < 100],
        "sample_hashes": plan["samples_sha256"],
    }


def combine(directory, host, interval):
    plan = json.loads((directory / "plan.json").read_bytes())
    result = json.loads((directory / "result.json").read_bytes())
    all_windows = read_rows(directory / "windows.jsonl")
    rows = read_rows(host)
    windows = [row for row in all_windows if not row["warmup"]]
    if not result["completed"] or not windows or len(rows) < 2:
        raise ValueError("Incomplete capture")
    for warmup, duration in ((True, plan["warmup"]), (False, plan["seconds"])):
        expected = [
            min(n + plan["window"], duration)
            for n in range(0, duration, plan["window"])
        ]
        if [r["elapsed_s"] for r in all_windows if r["warmup"] == warmup] != expected:
            raise ValueError("Missing or reordered client windows")
    stats = inspect_samples(rows)
    alerts = list(stats["alerts"])
    requests = sum(w["requests"] for w in windows)
    errors = sum(w["errors"] for w in windows)
    jobs = sum(w["submitted"] for w in windows)
    checked = sum(w["checked_deleted"] for w in windows)
    if any(w["anomaly"] for w in all_windows):
        alerts.append("client_window")
    if (
        requests != math.ceil(plan["seconds"] * plan["rate"])
        or requests != result["scheduled_requests"]
        or jobs != math.ceil(plan["seconds"] / plan["job_interval"])
        or jobs != result["scheduled_jobs"]
        or jobs != checked
    ):
        alerts.append("arrival_or_result_count")
    gaps = [b["utc"] - a["utc"] for a, b in itertools.pairwise(rows)]
    if (
        interval <= 0
        or min(gaps) <= 0
        or max(gaps) > 2 * interval + 1
        or rows[0]["utc"] > windows[0]["utc"] - windows[0]["window_s"]
        or rows[-1]["utc"] < windows[-1]["utc"]
    ):
        alerts.append("host_coverage")
    if stats["host_cpu_pct"] > 75 or stats["peak"]["memory_pct"] > 85:
        alerts.append("host_resources")
    if stats["queue_delta"] > 0 or stats["peak"]["oldest_wait_s"] > 30:
        alerts.append("backlog_review")
    extra = {}
    if plan.get("profile") == "mixed":
        extra = assess_mixed(plan, windows, all_windows, rows, stats, interval, alerts)
    return {
        **extra,
        "host": stats,
        "alerts": alerts,
        "steady_seconds": plan["seconds"],
        "steady_requests": requests,
        "request_errors": errors,
        "steady_jobs": jobs,
        "checked_deleted": checked,
        "renewals": sum(w["renew_ms"]["n"] for w in all_windows),
        "worst_window_api_p95_ms": max(w["api_ms"].get("p95", 0) for w in windows),
        "jobs_under_100": jobs < 100,
        "under_24h": plan["seconds"] < 86400,
        "windows_under_100_requests": sum(w["requests"] < 100 for w in windows),
    }


def long_run_blockers(report):
    reasons = list(report["alerts"])
    if report["under_24h"]:
        reasons.append("under_24h")
    if report.get("profile") != "mixed":
        reasons.append("mixed_load_required")
    if report.get("tools_under_100"):
        reasons.append("insufficient_conversion_samples")
    if report["windows_under_100_requests"]:
        reasons.append("insufficient_api_samples")
    return reasons


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("host", type=Path)
    parser.add_argument("--interval", type=int, default=15)
    parser.add_argument(
        "--require-24h",
        action="store_true",
        help="Require a complete mixed 24h run with sufficient samples",
    )
    args = parser.parse_args()
    data = combine(args.directory, args.host, args.interval)
    if args.require_24h:
        data["long_run_blockers"] = long_run_blockers(data)
    print(json.dumps(data, indent=2))
    if data["alerts"] or data.get("long_run_blockers"):
        raise SystemExit(1)
