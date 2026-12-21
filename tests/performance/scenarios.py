"""A-F bounded probes for a dedicated loopback lab with W00 synthetic samples."""

import argparse
import asyncio
import io
import json
import os
import time
import uuid
from collections import defaultdict
from contextlib import AsyncExitStack
from pathlib import Path

import pypdfium2 as pdfium
from docx import Document
from load import check_pdf, pictures, users
from report import distribution

MIXES = {"normal": "iioiisiioi", "no-ocr": "iioiiiioii", "ocr-peak": "isosisosis"}
KINDS = {
    "i": ("image-to-pdf", "png", "image/png"),
    "o": (
        "word-to-pdf",
        "docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    "s": ("pdf-to-word", "pdf", "application/pdf"),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(kind, data):
    if kind == "i":
        check_pdf(data, [360])
    elif kind == "o":
        with pdfium.PdfDocument(data) as pdf:
            require(len(pdf) == 1, "Office pagination")
            text = pdf[0].get_textpage().get_text_bounded().replace(" ", "")
            require("设备采购合同" in text and "123.45" in text, "Office output")
    else:
        doc = Document(io.BytesIO(data))
        text = "".join(p.text for p in doc.paragraphs).replace(" ", "")
        require("附件一" in text and "合同编号20261217" in text, "OCR output")


class Lab:
    def __init__(self, clients, root):
        self.clients = clients
        self.inputs = {
            "i": pictures()[360],
            "o": (root / "contract.docx").read_bytes(),
            "s": (root / "mixed.pdf").read_bytes(),
        }
        self.times = defaultdict(list)
        self.stage = "setup"
        self.states = defaultdict(int)

    async def call(self, client, label, path, method="GET", status=200, **kw):
        start = time.perf_counter()
        response = await client.request(method, path, **kw)
        require(response.status_code == status, f"{label} HTTP {response.status_code}")
        self.times[self.stage + "/" + label].append(
            (time.perf_counter() - start) * 1000
        )
        return response

    async def authenticate(self, i):
        c = self.clients[i]
        r = await self.call(
            c,
            "login",
            "auth/login",
            "POST",
            json={"username": f"w04_{i}", "password": os.environ["LAB_PASSWORD"]},
        )
        c.headers["X-CSRF-Token"] = r.json()["csrf"]

    async def api(self, rate, seconds=None, done=None):
        start = time.perf_counter()
        i = 0
        while (seconds is None or i < seconds * rate) and (
            done is None or not done.is_set()
        ):
            path = ("tools", "tools/image-to-pdf", "auth/me", "jobs")[i % 4]
            await self.call(self.clients[i % 5], "api", path)
            i += 1
            delay = start + i / rate - time.perf_counter()
            require(delay >= -1 / rate, "Load generator behind")
            if done is None:
                await asyncio.sleep(max(0, delay))
            else:
                try:
                    await asyncio.wait_for(done.wait(), max(0, delay))
                except TimeoutError:
                    pass

    async def first_event(self, client, path):
        async with client.stream("GET", path + "/events") as response:
            require(response.status_code == 200, "SSE rejected")
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    item = json.loads(line[6:])
                    require(path == "jobs/" + item["id"], "Wrong event")
                    return item["seq"]
        raise ValueError("Missing event")

    async def job(self, kind, index, mode=""):
        client = self.clients[index % 5]
        processor, ext, mime = KINDS[kind]
        headers = {"Content-Type": mime, "X-File-Ext": ext, "X-Processor": processor}
        fid = (
            await self.call(
                client,
                "upload",
                "files",
                "POST",
                201,
                headers=headers,
                content=self.inputs[kind],
            )
        ).json()["id"]
        body = {
            "files": [fid],
            "processor": processor,
            "request_id": str(uuid.uuid4()),
            "params": {"ocr": True} if kind == "s" else {},
        }
        started = time.perf_counter()
        jid = (
            await self.call(client, "submit", "jobs", "POST", 202, json=body)
        ).json()["id"]
        path = "jobs/" + jid
        if mode == "burst":
            duplicate = await self.call(
                client, "repeat", "jobs", "POST", 202, json=body
            )
            require(jid == duplicate.json()["id"], "Duplicate submitted job")
            first = await self.first_event(client, path)
            require(
                await self.first_event(client, path) >= first,
                "Event sequence regressed",
            )
            self.states["sse_reconnects"] += 1
        if mode == "cancel":
            await self.call(client, "cancel", path + "/cancel", "POST", json={})
        async with asyncio.timeout(180):
            while True:
                row = (await self.call(client, "poll", path)).json()
                if row["finished_at"]:
                    break
                await asyncio.sleep(0.25)
        self.times[self.stage + "/" + processor].append(
            (time.perf_counter() - started) * 1000
        )
        await self.call(
            self.clients[(index + 1) % 5], "denied", path + "/result", status=404
        )
        if mode == "cancel" and row["state"] == "cancelled":
            await self.call(client, "cancelled-result", path + "/result", status=409)
        else:
            require(
                row["state"] == "succeeded" and row["generation"] == 1,
                "Unexpected conversion state",
            )
            data = (await self.call(client, "download", path + "/result")).content
            validate(kind, data)
        self.states[self.stage + "/" + row["state"]] += 1
        await self.call(client, "delete", path + "/files", "DELETE", json={})
        await self.call(client, "expired", path + "/result", status=410)

    async def mix(self, name, repeat, interval, rate):
        self.stage = "D-" + name
        done = asyncio.Event()

        async def submit():
            start = time.perf_counter()
            async with asyncio.TaskGroup() as tasks:
                for i, kind in enumerate(MIXES[name] * repeat):
                    await asyncio.sleep(
                        max(0, start + i * interval - time.perf_counter())
                    )
                    tasks.create_task(self.job(kind, i))
            done.set()

        async with asyncio.TaskGroup() as group:
            group.create_task(self.api(rate, done=done))
            group.create_task(submit())

    async def burst(self, seconds):
        admin, reader = self.clients[:2]
        data = b"W08" * 262144
        settings = (await self.call(admin, "settings", "settings")).json()
        if not settings["software"]:
            await self.call(
                admin,
                "enable",
                "admin/settings",
                "PUT",
                json=settings | {"software": True},
            )
        try:
            key = "synthetic-" + uuid.uuid4().hex[:10]
            cat = (
                await self.call(
                    admin,
                    "category",
                    "software/categories",
                    "POST",
                    201,
                    json={"name": key},
                )
            ).json()["id"]
            upload = await self.call(
                admin,
                "asset",
                "software/uploads",
                "POST",
                201,
                content=data,
                headers={
                    "Content-Type": "application/octet-stream",
                    "X-File-Ext": "bin",
                },
            )
            item = (
                await self.call(
                    admin,
                    "release",
                    "software",
                    "POST",
                    201,
                    json={
                        "name": key,
                        "category_id": cat,
                        "version": "1",
                        "license_note": "Synthetic",
                        "enabled": True,
                        "asset_id": upload.json()["id"],
                    },
                )
            ).json()
            link = f"software/{item['id']}/download?revision={item['revision']}"

            async def downloads():
                end = time.perf_counter() + seconds
                while time.perf_counter() < end:
                    reply = await self.call(reader, "software-download", link)
                    require(reply.content == data, "Software payload mismatch")
                    self.states["software_bytes"] += len(data)
                    await asyncio.sleep(0.25)

            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(downloads())
                tasks.create_task(self.job("i", 2, "burst"))
        finally:
            if not settings["software"]:
                await self.call(
                    admin, "restore", "admin/settings", "PUT", json=settings
                )


async def run(args):
    require(os.getenv("BIZ_E2E_TEST") == "disposable", "Disposable lab required")
    require(
        1 <= args.seconds <= 1800
        and 1 <= args.interval <= 720
        and 1 <= args.repeat <= 10,
        "Out of range",
    )
    require(not args.output.exists(), "Existing output")
    async with AsyncExitStack() as stack:
        clients = await users(stack, args.init)
        lab = Lab(clients, args.samples)
        if "A" in args.cases:
            for scale in (1, 2, 4):
                lab.stage = "A-" + str(scale)
                await lab.api(args.rate * scale, args.seconds)
        if "B" in args.cases:
            lab.stage = "B"
            async with asyncio.TaskGroup() as tasks:
                for i in range(5):
                    tasks.create_task(lab.authenticate(i))
        if "C" in args.cases:
            lab.stage = "C"
            for kind in KINDS:
                await lab.job(kind, 0)
        if "D" in args.cases:
            for name in MIXES:
                await lab.mix(name, args.repeat, args.interval, args.rate)
        if "E" in args.cases:
            lab.stage = "E"
            await lab.burst(min(60, args.seconds))
        if "F" in args.cases:
            lab.stage = "F"
            await lab.job("i", 1, "cancel")
        result = {
            "seconds": args.seconds,
            "interval": args.interval,
            "base_rate": args.rate,
            "cases": list(args.cases),
            "repeat": args.repeat,
            "states": lab.states,
            "timings_ms": {
                name: distribution(values) for name, values in sorted(lab.times.items())
            },
        }
        with args.output.open("x", encoding="utf8") as out:
            json.dump(result, out, indent=2, sort_keys=True)
            out.write("\n")
        print(dict(lab.states))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("samples", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--init", action="store_true")
    cli.add_argument(
        "--cases", nargs="+", choices=list("ABCDEF"), default=list("ABCDEF")
    )
    cli.add_argument("--seconds", type=int, default=60)
    cli.add_argument("--repeat", type=int, default=1)
    cli.add_argument("--interval", type=int, default=5)
    cli.add_argument("--rate", choices=[0.5, 1, 2], type=float, default=0.5)
    asyncio.run(run(cli.parse_args()))
