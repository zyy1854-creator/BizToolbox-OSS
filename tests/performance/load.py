"""Bounded W04 pilot. Use only on a disposable loopback installation."""

import argparse
import asyncio
import csv
import io
import os
import random
import re
import secrets
import time
import uuid
from contextlib import AsyncExitStack
from pathlib import Path

import httpx2
from PIL import Image
from pypdf import PdfReader


async def users(stack, initialize):
    origin = os.environ["BIZ_ORIGIN"]
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", origin):
        raise ValueError("Use a loopback lab or dedicated tunnel")
    password = os.environ["LAB_PASSWORD"]
    clients = []
    for i in range(5):
        client = await stack.enter_async_context(
            httpx2.AsyncClient(
                base_url=origin + "/api/",
                headers={"Origin": origin},
                trust_env=False,
                timeout=30,
            )
        )
        credentials = {"username": f"w04_{i}", "password": password}
        if initialize and not i:
            (
                await client.post(
                    "setup",
                    json=dict(
                        **credentials, name="W04", key=os.environ["BIZ_SETUP_KEY"]
                    ),
                )
            ).raise_for_status()
        if initialize and i:
            temporary = secrets.token_urlsafe(24)
            new = dict(credentials, password=temporary, display_name=f"W04 {i}")
            (await clients[0].post("admin/users", json=new)).raise_for_status()
            login = await client.post(
                "auth/login", json=dict(credentials, password=temporary)
            )
            client.headers["X-CSRF-Token"] = login.raise_for_status().json()["csrf"]
            (
                await client.post(
                    "auth/password", json={"current": temporary, "password": password}
                )
            ).raise_for_status()
        login = await client.post("auth/login", json=credentials)
        client.headers["X-CSRF-Token"] = login.raise_for_status().json()["csrf"]
        clients.append(client)
    return clients


def pictures():
    rng = random.Random(20261218)
    results = {}
    for width, height in [(360, 240), (720, 480), (2400, 1440)]:
        image = Image.frombytes(
            "RGB", (width, height), rng.randbytes(width * height * 3)
        )
        data = io.BytesIO()
        image.save(data, format="PNG", compress_level=0)
        results[width] = data.getvalue()
    return results


def check_pdf(data, widths):
    pages = PdfReader(io.BytesIO(data)).pages
    if [float(p.mediabox.width) * 2 for p in pages] != list(widths):
        raise ValueError("PAGE_ORDER")


class Pilot:
    def __init__(self, clients, writer, images):
        self.clients = clients
        self.log = writer.writerow
        self.images = images
        self.start = time.perf_counter()
        self.failures = 0

    async def request(
        self, client, label, method, path, sample="", expect=200, **kwargs
    ):
        start = time.perf_counter()
        status, size = "transport", 0
        try:
            reply = await client.request(method, path, **kwargs)
            status, size = reply.status_code, len(reply.content)
            if status != expect:
                raise ValueError(f"HTTP_{status}")
            return reply
        except httpx2.HTTPError as error:
            raise ValueError(type(error).__name__) from None
        finally:
            self.log(
                [
                    round(start - self.start, 4),
                    label,
                    sample,
                    status,
                    round((time.perf_counter() - start) * 1000, 2),
                    len(kwargs.get("content", b"")),
                    size,
                ]
            )

    async def api(self, n):
        path = ["tools", "tools/image-to-pdf", "auth/me", "jobs"][n % 4]
        try:
            await self.request(self.clients[n % 5], path, "GET", path)
        except ValueError:
            self.failures += 1

    async def stream(self, rate, done):
        n = 0
        async with asyncio.TaskGroup() as tasks:
            while not done.is_set():
                tasks.create_task(self.api(n))
                n += 1
                try:
                    await asyncio.wait_for(
                        done.wait(), max(0, self.start + n / rate - time.perf_counter())
                    )
                except TimeoutError:
                    pass

    async def convert(self, index, widths):
        client = self.clients[index % 5]
        key = str(uuid.uuid4())
        try:
            files = []
            for width in widths:
                response = await self.request(
                    client,
                    "upload",
                    "POST",
                    "files",
                    key,
                    201,
                    headers={"Content-Type": "image/png", "X-File-Ext": "png"},
                    content=self.images[width],
                )
                files.append(response.json()["id"])
            response = await self.request(
                client,
                "submit",
                "POST",
                "jobs",
                key,
                202,
                json={"processor": "image-to-pdf", "files": files, "request_id": key},
            )
            path = "jobs/" + response.json()["id"]
            async with asyncio.timeout(150):
                while True:
                    await asyncio.sleep(0.25)
                    job = (await self.request(client, "poll", "GET", path, key)).json()
                    if job["state"] == "succeeded":
                        break
                    if job["state"] not in ("queued", "running"):
                        raise ValueError(job["error_code"] or job["state"])
            pdf = (
                await self.request(client, "download", "GET", path + "/result", key)
            ).content
            await asyncio.to_thread(check_pdf, pdf, widths)
            await self.request(
                client, "delete", "DELETE", path + "/files", key, json={}
            )
        except (ValueError, TimeoutError) as error:
            self.failures += 1
            self.log(["", "failure", key, str(error)[:40] or "TIMEOUT", "", "", ""])


async def main(args):
    images = pictures() if args.waves else {}
    async with AsyncExitStack() as stack:
        clients = await users(stack, args.init)
        with args.output.open("x", newline="", encoding="utf8") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "start_s",
                    "action",
                    "sample",
                    "status",
                    "ms",
                    "sent_file_bytes",
                    "bytes",
                ]
            )
            pilot = Pilot(clients, writer, images)
            done = asyncio.Event()
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(pilot.stream(args.rate, done))
                if args.waves:
                    for _ in range(args.waves):
                        await asyncio.gather(
                            *(
                                pilot.convert(i, widths)
                                for i, widths in enumerate(
                                    [(360,), (720,), (720, 360), (360, 720), (2400,)]
                                )
                            )
                        )
                        f.flush()
                        if pilot.failures:
                            break
                else:
                    await asyncio.sleep(args.seconds)
                done.set()
            print(
                args.output,
                round(time.perf_counter() - pilot.start, 2),
                "s",
                pilot.failures,
                "failures",
            )
            if pilot.failures:
                raise SystemExit(1)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument(
        "--init",
        action="store_true",
        help="Create five synthetic accounts on a fresh instance",
    )
    cli.add_argument("--rate", type=float, choices=[0.5, 1, 2], default=2)
    cli.add_argument("--waves", type=int, choices=range(21), default=0)
    cli.add_argument(
        "--seconds", type=int, choices=range(1, 301), metavar="1..300", default=20
    )
    asyncio.run(main(cli.parse_args()))
