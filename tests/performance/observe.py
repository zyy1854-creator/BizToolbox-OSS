"""Read only aggregate cgroup counters and lab PostgreSQL statistics."""

import csv
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path("/sys/fs/cgroup/bizoss-w04")
STATS = """SELECT count(*), count(*) FILTER (WHERE state='active'),
 (SELECT count(*) FROM jobs WHERE state='queued'),
 (SELECT count(*) FROM jobs WHERE state='running')
 FROM pg_stat_activity WHERE usename='biz_oss'"""
TIMINGS = """SELECT request_id AS sample, j.state, generation, j.error_code,
 round(extract(epoch FROM (started-j.created_at))*1000,2) AS queue_ms,
 round(extract(epoch FROM (finished_at-started))*1000,2) AS service_ms,
 (SELECT count(*) FROM job_files WHERE job_id=j.id AND position=0) AS outputs
 FROM jobs j LEFT JOIN LATERAL
 (SELECT min(created_at) AS started FROM job_events WHERE job_id=j.id AND state='running') e
 ON true ORDER BY j.created_at"""


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=8).strip()


def database(sql, *options):
    return docker(
        "exec",
        "bizoss-w04-postgres-1",
        "psql",
        "-X",
        "-U",
        "postgres",
        "-d",
        "biz_oss",
        *options,
        "-c",
        sql,
    )


def counter(name):
    return dict(line.split() for line in (ROOT / name).read_text().splitlines())


def observe(output):
    workers = docker(
        "ps", "--filter", "name=bizoss-w04-worker-", "--no-trunc", "-q"
    ).splitlines()
    if (
        (ROOT / "cpu.max").read_text().strip() != "200000 100000"
        or int((ROOT / "memory.max").read_text()) != 2**32
        or int((ROOT / "memory.swap.max").read_text()) != 0
        or not workers
    ):
        raise RuntimeError("Expected limited W04 group and live worker")
    containers = docker(
        "ps",
        "--filter",
        "label=com.docker.compose.project=bizoss-w04",
        "--no-trunc",
        "-q",
    ).splitlines()
    if len(containers) != 4 + len(workers) or any(
        not (ROOT / key).is_dir() for key in containers
    ):
        raise RuntimeError("Expected all W04 services under one lab limit")
    stop = output.with_suffix(".stop")
    if stop.exists():
        raise FileExistsError(stop)
    start = time.monotonic()
    with output.open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "s",
                "cpu_us",
                "throttled_periods",
                "group_bytes",
                "workers_bytes",
                "oom_kills",
                "connections",
                "active",
                "queued",
                "running",
            ]
        )
        while True:
            now = time.monotonic()
            cpu = counter("cpu.stat")
            used = int((ROOT / "memory.current").read_text())
            worker = sum(
                int((ROOT / w / "memory.current").read_text()) for w in workers
            )
            kills = counter("memory.events")["oom_kill"]
            writer.writerow(
                [
                    round(now - start, 3),
                    cpu["usage_usec"],
                    cpu["nr_throttled"],
                    used,
                    worker,
                    kills,
                    *database(STATS, "-At").split("|"),
                ]
            )
            stream.flush()
            if stop.exists() or now - start > 600:
                break
            time.sleep(max(0, 0.5 - (time.monotonic() - now)))


if __name__ == "__main__":
    if sys.argv[1] == "jobs":
        print(database(TIMINGS, "--csv"))
    else:
        observe(Path(sys.argv[1]))
