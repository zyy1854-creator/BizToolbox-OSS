"""Bounded synthetic stability probe for a disposable loopback W08 lab."""

import argparse
import asyncio
import hashlib
import json
import os
import time
from collections import Counter
from contextlib import AsyncExitStack
from pathlib import Path

from load import Pilot, pictures, users
from report import API, distribution
from scenarios import KINDS, MIXES, Lab


class Metrics:
    def __init__(self):
        self.api = []
        self.errors = 0
        self.jobs = 0
        self.purged = 0
        self.renewals = []
        self.checked_tools = Counter()

    def writerow(self, row):
        _, label, _, status, ms, *_ = row
        if label in API:
            self.api.append(ms if status == 200 else None)
            self.errors += int(status != 200)
        elif label == "submit":
            self.jobs += 1
        elif label == "expired" and status == 410:
            self.purged += 1
        elif label == "renew" and status == 200:
            self.renewals.append(ms)


class Probe(Pilot):
    def __init__(self, clients, metrics, images, locks):
        super().__init__(clients, metrics, images)
        self.locks = locks
        self.writer = metrics

    async def request(self, client, label, method, path, *args, **kwargs):
        async with self.locks[client]:
            result = await super().request(client, label, method, path, *args, **kwargs)
            if label == "renew":
                client.headers["X-CSRF-Token"] = result.json()["csrf"]
        if label == "delete":
            await super().request(
                client,
                "expired",
                "GET",
                path.removesuffix("/files") + "/result",
                expect=410,
            )
        return result

    async def renew(self):
        for i, client in enumerate(self.clients):
            await self.request(
                client,
                "renew",
                "POST",
                "auth/login",
                json={"username": f"w04_{i}", "password": os.environ["LAB_PASSWORD"]},
            )


class MixedLab(Lab):
    """Reuse the scenario content and isolation checks with bounded window metrics."""

    def __init__(self, probe, inputs):
        self.probe = probe
        self.clients = probe.clients
        self.inputs = inputs
        self.metrics = probe.writer
        self.stage = "mixed"
        self.times = {f"mixed/{tool}": [] for tool, _, _ in KINDS.values()}
        self.states = Counter()

    async def call(self, client, label, path, method="GET", status=200, **kwargs):
        # Probe already locks each session during credential renewal. Lab.job
        # performs its own expired-link check, so skip Probe's delete shortcut.
        return await self.probe.request(
            client,
            "remove" if label == "delete" else label,
            method,
            path,
            expect=status,
            **kwargs,
        )

    async def convert(self, index):
        sequence = MIXES["normal"]
        kind = sequence[index % len(sequence)]
        try:
            await self.job(kind, index)
        except (ValueError, TimeoutError):
            self.probe.failures += 1
            return
        self.metrics.checked_tools[KINDS[kind][0]] += 1


def summary(metrics, failures, skipped):
    n = len(metrics.api)
    latency = distribution(t for t in metrics.api if t is not None)
    job_errors = failures - metrics.errors
    return {
        "checked_tools": dict(metrics.checked_tools),
        "requests": n,
        "errors": metrics.errors,
        "api_ms": latency,
        "submitted": metrics.jobs,
        "checked_deleted": metrics.purged,
        "job_errors": job_errors,
        "renew_ms": distribution(metrics.renewals),
        "skipped": skipped,
        "anomaly": bool(
            skipped
            or job_errors
            or metrics.jobs != metrics.purged
            or not n
            or metrics.errors / n >= 0.005
            or latency.get("p95", 501) > 500
        ),
    }


async def phase(args, clients, images, log, duration, warmup, mixed=None):
    start = time.monotonic()
    end = start + duration
    locks = {c: asyncio.Lock() for c in clients}
    pending = set()
    anomalies = i = j = 0
    previous = None

    async def commit(earlier, work, probe, metrics, skipped, before, until):
        nonlocal anomalies
        if earlier:
            await earlier
        await asyncio.gather(*work)
        record = summary(metrics, probe.failures, skipped)
        record.update(
            warmup=warmup,
            utc=time.time(),
            elapsed_s=round(until - start, 3),
            window_s=round(until - before, 3),
        )
        log.write(json.dumps(record) + "\n")
        log.flush()
        anomalies += int(record["anomaly"])
        if record["job_errors"] or skipped:
            raise RuntimeError(
                "Conversion or load generator failure, see windows.jsonl"
            )

    # Attribute requests to their scheduled window. Completing PDFs and re-login
    # must never pause arrival of the next window's traffic.
    async with asyncio.TaskGroup() as tasks:
        before = start
        while before < end:
            until = min(before + args.window, end)
            metrics = Metrics()
            probe = Probe(clients, metrics, images, locks)
            heavy = MixedLab(probe, mixed) if mixed else None
            work = []
            skipped = 0
            while (now := time.monotonic()) < until:
                if (args.output / "STOP").exists():
                    raise RuntimeError("Stop requested")
                actions = []
                if now >= args.next_login:
                    actions.append(probe.renew())
                    args.next_login = now + args.renew
                if now >= start + i / args.rate:
                    actions.append(probe.api(i))
                    i += 1
                if now >= start + j * args.job_interval:
                    actions.append(
                        heavy.convert(j)
                        if heavy
                        else probe.convert(j, (360, 720) if j % 2 == 0 else (720, 360))
                    )
                    j += 1
                for action in actions:
                    if len(pending) >= 16:
                        action.close()
                        skipped += 1
                    else:
                        task = tasks.create_task(action)
                        pending.add(task)
                        work.append(task)
                        task.add_done_callback(pending.discard)
                wake = min(
                    until,
                    start + i / args.rate,
                    start + j * args.job_interval,
                    args.next_login,
                    now + 1,
                )
                await asyncio.sleep(max(0, wake - time.monotonic()))
            previous = tasks.create_task(
                commit(previous, work, probe, metrics, skipped, before, until)
            )
            before = until
    return anomalies, i, j


async def main(args):
    if os.getenv("BIZ_E2E_TEST") != "disposable":
        raise SystemExit("Set BIZ_E2E_TEST=disposable in a dedicated lab")
    if not (
        1 <= args.seconds <= 259200
        and 0 <= args.warmup <= 3600
        and 5 <= args.window <= 300
        and 0.1 <= args.rate <= 10
        and 5 <= args.job_interval <= 3600
        and 10 <= args.renew <= 28800
    ):
        raise SystemExit("Parameters outside bounded lab range")
    args.output.mkdir(mode=0o700)
    config = {k: v for k, v in vars(args).items() if k != "output"}
    config.pop("mixed_samples")
    config["profile"] = "mixed" if args.mixed_samples else "images"
    images = pictures()
    inputs = None
    if args.mixed_samples:
        inputs = Lab([], args.mixed_samples).inputs
        config["samples_sha256"] = {
            k: hashlib.sha256(v).hexdigest() for k, v in inputs.items()
        }
    (args.output / "plan.json").write_text(json.dumps(config, indent=2) + "\n")
    async with AsyncExitStack() as stack:
        clients = await users(stack, args.init)
        args.next_login = time.monotonic() + args.renew
        with (args.output / "windows.jsonl").open("x", encoding="utf8") as log:
            warm, _, _ = await phase(
                args, clients, images, log, args.warmup, True, inputs
            )
            errors, requests, jobs = await phase(
                args, clients, images, log, args.seconds, False, inputs
            )
    result = {
        "completed": True,
        "duration_24h": args.seconds >= 86400,
        "warmup_anomalies": warm,
        "steady_anomalies": errors,
        "scheduled_requests": requests,
        "scheduled_jobs": jobs,
    }
    (args.output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
    if errors or warm:
        raise SystemExit(1)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--init", action="store_true")
    cli.add_argument(
        "--mixed-samples",
        type=Path,
        help="W00 samples for the 70/20/10 image, Office and OCR profile",
    )
    cli.add_argument("--seconds", type=int, default=86400)
    cli.add_argument("--warmup", type=int, default=300)
    cli.add_argument("--window", type=int, default=60)
    cli.add_argument("--rate", type=float, default=0.5)
    cli.add_argument("--job-interval", type=int, default=720)
    cli.add_argument("--renew", type=int, default=28800)
    asyncio.run(main(cli.parse_args()))
