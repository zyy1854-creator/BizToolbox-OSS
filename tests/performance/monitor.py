"""Read-only Linux cgroup v2 and queue samples for the disposable stability lab."""

import argparse
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

SQL = """SELECT
 count(*) FILTER (WHERE state='queued'),
 count(*) FILTER (WHERE state='running'),
 count(*) FILTER (WHERE state='failed'),
 count(*) FILTER (WHERE generation>1),
 count(*) FILTER (WHERE state='succeeded' AND
 (SELECT count(*) FROM job_files f WHERE f.job_id=j.id AND position=0)<>1),
 (SELECT count(*) FROM files WHERE purged_at IS NULL AND revoked_at<now()-interval '1 minute'),
 (SELECT count(*) FROM pg_stat_activity WHERE usename='biz_oss'),
 coalesce(ceil(max(extract(epoch FROM (now()-created_at))) FILTER (WHERE state='queued')),0)
 FROM jobs j"""
FIELDS = (
    "queued",
    "running",
    "failed",
    "retried",
    "bad_outputs",
    "overdue_purge",
    "connections",
    "oldest_wait_s",
)
SERVICES = {"web", "api", "postgres", "worker", "maintenance"}


def docker(*cmd):
    return subprocess.check_output(
        ["docker", *cmd], timeout=12, text=True, stdin=subprocess.DEVNULL
    ).strip()


def targets(project):
    rows = docker(
        "ps",
        "--no-trunc",
        "--filter",
        "label=com.docker.compose.project=" + project,
        "--format",
        '{{.ID}} {{.Label "com.docker.compose.service"}}',
    ).splitlines()
    ids = {k: v for k, v in (line.split() for line in rows)}
    if set(ids.values()) != SERVICES or list(ids.values()).count("postgres") != 1:
        raise RuntimeError("Expected a running lab deployment")
    return ids


def host():
    ticks = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    memory = {
        r.split(":")[0]: int(r.split()[1])
        for r in Path("/proc/meminfo").read_text().splitlines()
    }
    return {
        "cpu_ticks": sum(ticks),
        "idle_ticks": ticks[3] + ticks[4],
        "memory_pct": round(100 * (1 - memory["MemAvailable"] / memory["MemTotal"]), 2),
    }


def sample(ids, root):
    row = host()
    row.update(
        utc=time.time(),
        free_bytes=shutil.disk_usage(root).free,
        oom=0,
        restarts=0,
        bytes=0,
        cpu_us=0,
    )
    info = docker("inspect", "-f", "{{.Id}} {{.State.Pid}} {{.RestartCount}}", *ids)
    for item in info.splitlines():
        key, pid, restarts = item.split()
        group = Path("/proc", pid, "cgroup").read_text().strip().removeprefix("0::/")
        folder = Path("/sys/fs/cgroup") / group
        if key not in group or not folder.is_dir():
            raise RuntimeError("Expected isolated container cgroup v2")
        row["restarts"] += int(restarts)
        row["bytes"] += int((folder / "memory.current").read_text())
        row["oom"] += int(
            dict(
                line.split()
                for line in (folder / "memory.events").read_text().splitlines()
            )["oom_kill"]
        )
        row["cpu_us"] += int(
            dict(
                line.split() for line in (folder / "cpu.stat").read_text().splitlines()
            )["usage_usec"]
        )
    pg = next(k for k, v in ids.items() if v == "postgres")
    values = docker(
        "exec",
        pg,
        "psql",
        "-XAtq",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "biz_oss",
        "-d",
        "biz_oss",
        "-c",
        "BEGIN READ ONLY; SET LOCAL statement_timeout='5s';" + SQL + "; COMMIT;",
    )
    row.update(zip(FIELDS, map(int, values.split("|")), strict=True))
    return row


def inspect_samples(rows):
    if len(rows) < 2:
        raise ValueError("Insufficient samples")
    a, b = rows[0], rows[-1]
    ticks = b["cpu_ticks"] - a["cpu_ticks"]
    if ticks <= 0:
        raise ValueError("Invalid CPU counter")
    peaks = {
        k: max(row[k] for row in rows)
        for k in (*FIELDS, "bytes", "restarts", "oom", "memory_pct")
    }
    return {
        "samples": len(rows),
        "span_s": round(b["utc"] - a["utc"], 1),
        "host_cpu_pct": round(
            100 * (1 - (b["idle_ticks"] - a["idle_ticks"]) / ticks), 2
        ),
        "peak": peaks,
        "memory_delta_bytes": b["bytes"] - a["bytes"],
        "min_free_bytes": min(r["free_bytes"] for r in rows),
        "queue_delta": b["queued"] - a["queued"],
        "alerts": [
            k
            for k in (
                "oom",
                "restarts",
                "bad_outputs",
                "failed",
                "retried",
                "overdue_purge",
            )
            if peaks[k]
        ],
    }


def run(args):
    if (
        not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.project)
        or os.getenv("BIZ_E2E_TEST") != "disposable"
    ):
        raise SystemExit("Dedicated disposable lab required")
    if not (2 <= args.interval <= 60 and args.interval <= args.seconds <= 270000):
        raise SystemExit("Invalid observation window")
    ids = targets(args.project)
    root = Path(docker("info", "--format", "{{.DockerRootDir}}"))
    if not root.is_dir():
        raise SystemExit("Run on the local Linux host")
    rows = []
    start = time.monotonic()
    with args.output.open("x", encoding="utf8") as stream:
        while True:
            if targets(args.project) != ids:
                raise RuntimeError("Service set changed")
            row = sample(ids, root)
            stream.write(json.dumps(row) + "\n")
            stream.flush()
            rows.append(row)
            elapsed = time.monotonic() - start
            if elapsed >= args.seconds or args.output.with_suffix(".stop").exists():
                break
            time.sleep(min(args.interval, args.seconds - elapsed))
    result = inspect_samples(rows)
    print(json.dumps(result))
    if result["alerts"]:
        raise SystemExit(1)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project")
    cli.add_argument("output", type=Path)
    cli.add_argument("--seconds", type=int, default=87300)
    cli.add_argument("--interval", type=int, default=15)
    run(cli.parse_args())
