"""Recompute the W04 pilot report from paired, synthetic CSV files."""

import csv
import json
import math
import statistics
import sys
from pathlib import Path

API = {"tools", "tools/image-to-pdf", "auth/me", "jobs"}


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def distribution(values):
    ordered = sorted(map(float, values))
    n = len(ordered)
    if not n:
        return {"n": 0}
    return dict(
        n=n,
        mean=round(statistics.fmean(ordered), 2),
        **{f"p{p}": ordered[math.ceil(p * n / 100) - 1] for p in (50, 95, 99)},
    )


def summarize(client, host, jobs):
    if len(host) < 2:
        raise ValueError("Missing host observations")

    def series(key):
        return [float(row[key]) for row in host]

    def delta(key):
        values = series(key)
        return values[-1] - values[0]

    times = {}
    for label in ["api", "tools", "upload", "submit", "poll", "download", "delete"]:
        actions = API if label == "api" else {label}
        times[label] = distribution(
            row["ms"]
            for row in client
            if row["action"] in actions and row["status"].startswith("2")
        )
    submitted = [
        row["sample"]
        for row in client
        if row["action"] == "submit" and row["status"] == "202"
    ]
    completed = [
        row["sample"]
        for row in client
        if row["action"] == "delete" and row["status"] == "200"
    ]
    downloaded = [
        row["sample"]
        for row in client
        if row["action"] == "download" and row["status"] == "200"
    ]
    if any(len(set(keys)) != len(keys) for keys in (submitted, downloaded, completed)):
        raise ValueError("Duplicate submission, download or cleanup")
    if delta("s") <= 0 or delta("cpu_us") < 0 or delta("oom_kills") < 0:
        raise ValueError("Invalid cgroup sample window")
    selected = [jobs[key] for key in submitted]
    for name in ("queue", "service"):
        times[name] = distribution(
            row[name + "_ms"] for row in selected if row[name + "_ms"]
        )
    return {
        "requests": sum(row["action"] != "failure" for row in client),
        "request_errors": sum(
            row["action"] != "failure" and not row["status"].startswith("2")
            for row in client
        ),
        "incomplete": len(
            (set(submitted) ^ set(completed)) | (set(submitted) ^ set(downloaded))
        ),
        "failures": sum(row["action"] == "failure" for row in client),
        "anomalous_jobs": sum(
            row["state"] != "succeeded"
            or row["outputs"] != "1"
            or row["generation"] != "1"
            or not row["queue_ms"]
            or not row["service_ms"]
            or float(row["queue_ms"]) < 0
            or float(row["service_ms"]) < 0
            for row in selected
        ),
        "window_s": round(
            max(
                float(row["start_s"]) + float(row["ms"]) / 1000
                for row in client
                if row["ms"]
            ),
            3,
        ),
        "times_ms": times,
        "resource": dict(
            observed_s=round(delta("s"), 3),
            cpu_pct=round(delta("cpu_us") / delta("s") / 2e4, 2),
            throttled_periods=int(delta("throttled_periods")),
            peak_mib=round(max(series("group_bytes")) / 2**20, 1),
            worker_peak_mib=round(max(series("workers_bytes")) / 2**20, 1),
            oom_kills=int(delta("oom_kills")),
            **{
                key: int(max(series(key)))
                for key in ["connections", "active", "queued", "running"]
            },
        ),
    }


def reports(root):
    records = read(root / "jobs.csv")
    jobs = {r["sample"]: r for r in records}
    if len(jobs) != len(records):
        raise ValueError("Duplicate job keys")
    results = {}
    for path in sorted(root.glob("*-host.csv")):
        name = path.name.removesuffix("-host.csv")
        results[name] = summarize(read(root / (name + ".csv")), read(path), jobs)
    if not results:
        raise ValueError("No paired samples")
    return results


if __name__ == "__main__":
    results = reports(Path(sys.argv[1]))
    print(json.dumps(results, indent=2))
    if any(
        result[key]
        for result in results.values()
        for key in ["request_errors", "incomplete", "failures", "anomalous_jobs"]
    ) or any(result["resource"]["oom_kills"] for result in results.values()):
        raise SystemExit(1)
