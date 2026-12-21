"""Inventory a local W08 test kit without publishing any images or environment values."""

import argparse
import csv
import hashlib
import json
import re
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRIOR = ROOT / "research/w00/audit"


def command(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def write(path, data):
    path.write_text(
        json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf8",
    )


def read_csv(name):
    with (PRIOR / name).open(encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))


def capture_bases(path):
    result = {}
    for row in read_csv("images.csv"):
        key = row["repository"].split("/")[-1]
        digest = row["linux_amd64"]
        info = json.loads(command("image", "inspect", key + "@" + digest))[0]
        result[key] = {
            "id": info["Id"],
            "layers": info["RootFS"]["Layers"],
            "digest": digest,
        }
    write(path, result)


def inspect_archive(archive, ids, bases, secret_file):
    secrets = [
        line.split(b"=", 1)[1]
        for line in secret_file.read_bytes().splitlines()
        if re.match(rb"BIZ_\w*(?:PASSWORD|SECRET|KEY)=", line)
        and len(line.split(b"=", 1)[1]) >= 12
    ]
    if not secrets:
        raise ValueError("Supply the disposable build environment as the canary source")

    def scan(file):
        tail = b""
        while block := file.read(1 << 20):
            data = tail + block
            if any(value in data for value in secrets):
                raise ValueError("Environment value detected")
            tail = data[-max(map(len, secrets)) :]

    layers = set()
    onnx = []
    checked = {}
    count = 0
    with tarfile.open(archive) as tar:
        for item in json.load(tar.extractfile("manifest.json")):
            config = tar.extractfile(item["Config"]).read()
            config_id = "sha256:" + hashlib.sha256(config).hexdigest()
            if any(value in config for value in secrets):
                raise ValueError("Environment value in image metadata")
            actual = json.loads(config)["rootfs"]["diff_ids"]
            for service, image in ids.items():
                if image != config_id:
                    continue
                base = {"web": "nginx", "postgres": "postgres"}.get(service, "python")
                expected = bases[base]["layers"]
                if actual[: len(expected)] != expected:
                    raise ValueError("Base layer mismatch: " + service)
                checked[service] = {
                    "image": image,
                    "base": base,
                    "additional_layers": len(actual) - len(expected),
                }
            layers.update(item["Layers"])
        if set(checked) != set(ids):
            raise ValueError("Image manifest mismatch")
        for layer in sorted(layers):
            with tarfile.open(fileobj=tar.extractfile(layer), mode="r|*") as files:
                for member in files:
                    if not member.isfile():
                        continue
                    if member.name.endswith(".onnx"):
                        onnx.append(member.name)
                    if member.name.lstrip("./").startswith(
                        ("packages/debs/", "packages/wheels/")
                    ):
                        raise ValueError("Build cache present in layer")
                    if Path(member.name).name in {
                        ".env",
                        "id_rsa",
                        "id_ed25519",
                        "database.dump",
                        "library.bin",
                    }:
                        raise ValueError("Unexpected private file in layer")
                    scan(files.extractfile(member))
                    count += 1
    return {
        "services": checked,
        "onnx_in_layers": sorted(onnx),
        "layer_blobs": len(layers),
        "file_entries": count,
        "test_secret_count": len(secrets),
    }


def inventory(ids, dest):
    prior = {
        (row["image"], row["name"], row["version"]): row["declared"]
        for row in read_csv("image-packages.csv")
    }
    py_probe = """import importlib.metadata as m,json,pathlib
rows=[]
for d in m.distributions():
    files=[str(f) for f in d.files or [] if any(x in str(f).lower() for x in ('licen','copying','notice'))]
    extra=pathlib.Path('/usr/share/doc/biztoolbox-oss')/(d.name+'-'+d.version)/'licenses.rst'
    if extra.is_file():
        files.append(str(extra))
    rows.append((d.name,d.version,files))
print(json.dumps(sorted(rows)))"""

    def run(name, program, *args):
        return command(
            "run",
            "--pull",
            "never",
            "--network",
            "none",
            "--read-only",
            "--rm",
            "--entrypoint",
            program,
            ids[name],
            *args,
        )

    summary = {}
    with (dest / "system.csv").open("w", newline="", encoding="utf8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["service", "name", "version", "W00_declared"])
        for key, base in (
            ("api", "python"),
            ("worker", "python"),
            ("web", "nginx"),
            ("postgres", "postgres"),
        ):
            packages = run(
                key,
                "dpkg-query",
                "-W",
                "-f=${Package}\\t${Version}\\t${db:Status-Status}\\n",
            )
            total = unknown = 0
            for row in sorted(packages.splitlines()):
                name, version, state = row.split("\t")
                if state != "installed":
                    continue
                label = prior.get((base, name, version), "UNMATCHED")
                unknown += label in ("UNMATCHED", "NOASSERTION", "NONE", "")
                total += 1
                writer.writerow([key, name, version, label])
            summary[key] = {"installed": total, "unmatched_or_unspecified": unknown}

    def normalize(name):
        return re.sub("[-_.]+", "-", name).lower()

    pins = {
        normalize(name): version
        for name, version in re.findall(
            r"^([A-Za-z0-9._-]+)==(\S+)",
            (ROOT / "backend/requirements.txt").read_text(),
            re.MULTILINE,
        )
    }
    for key in ("api", "worker"):
        packages = json.loads(run(key, "python", "-c", py_probe))
        write(dest / (key + ".json"), packages)
        installed = {normalize(name): version for name, version, _ in packages}
        expected = dict(pins)
        if key == "worker" and "rapidocr" in installed:
            expected.update(
                {
                    normalize(name): version
                    for name, version in re.findall(
                        r"^([A-Za-z0-9._-]+)==(\S+)",
                        (ROOT / "backend/requirements-ocr.txt").read_text(),
                        re.MULTILINE,
                    )
                }
            )
        summary[key]["expected_pin_count"] = len(expected)
        summary[key]["python_pin_mismatches"] = sorted(
            name for name, version in expected.items() if installed.get(name) != version
        )
        summary[key]["outside_selected_lock"] = sorted(
            installed.keys() - expected.keys()
        )
        summary[key]["no_license_filename"] = [
            name for name, version, files in packages if not files
        ]
    notices = run("web", "cat", "/usr/share/nginx/html/third-party-licenses.txt")
    headings = re.findall(r"^## (.+?) - (\S+)(.*)$", notices, re.MULTILINE)
    write(dest / "notices.json", headings)
    lock = json.loads((ROOT / "frontend/package-lock.json").read_text())["packages"]
    summary["web"]["notice_count"] = len(headings)
    summary["web"]["empty_notices"] = [
        chunk.partition(" - ")[0]
        for chunk in re.split(r"^## ", notices, flags=re.MULTILINE)[1:]
        if not chunk.partition("\n")[2].strip()
    ]
    summary["web"]["missing_direct_notices"] = sorted(
        set(lock[""]["dependencies"]) - {r[0] for r in headings}
    )
    summary["web"]["notice_lock_mismatch"] = [
        name
        for name, version, _ in headings
        if not any(
            path.endswith("node_modules/" + name) and pkg.get("version") == version
            for path, pkg in lock.items()
        )
    ]
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bases", type=Path)
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--canaries", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not args.kit:
        capture_bases(args.bases)
        return
    if not args.canaries or not args.out:
        parser.error("Inventory requires --canaries and --out")
    args.out.mkdir(exist_ok=True, parents=True)
    bases = json.loads(args.bases.read_bytes())
    for row in read_csv("images.csv"):
        name = row["repository"].split("/")[-1]
        if row["linux_amd64"] != bases[name]["digest"]:
            raise ValueError("Unexpected base digest")
    ids = json.loads((args.kit / "images.json").read_bytes())
    report = inspect_archive(args.kit / "images.tar", ids, bases, args.canaries)
    report["inventory"] = inventory(ids, args.out)
    report["manifest_sha256"] = hashlib.sha256(
        (args.kit / "checksums.json").read_bytes()
    ).hexdigest()
    write(args.out / "report.json", report)
    write(args.out / "base-layers.json", bases)
    print(report["inventory"])


if __name__ == "__main__":
    main()
