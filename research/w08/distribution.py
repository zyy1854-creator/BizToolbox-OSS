"""Collect actual Debian copyright texts and wheel build evidence without networking."""

import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import tarfile
from pathlib import Path

AUDIT = Path(__file__).resolve().parents[2] / "docs/w08/engines"
NATIVE = """
import ctypes,glob,json,cv2,numpy,shapely
lib=ctypes.CDLL(glob.glob('/usr/local/lib/python*/site-packages/opencv_python_headless.libs/libavcodec-*.so.*')[0])
def value(name):
    f=getattr(lib,name)
    f.restype=ctypes.c_char_p
    return f().decode()
print(json.dumps(dict(ffmpeg=value('av_version_info'),license=value('avcodec_license'),configuration=value('avcodec_configuration'),opencv=cv2.__version__,geos=shapely.geos_version_string,numpy=numpy.__version__)))
"""


def capture(image, command, *args):
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        raise ValueError(image)
    return subprocess.check_output(
        [
            "docker",
            "run",
            "--rm",
            "--pull",
            "never",
            "--network",
            "none",
            "--read-only",
            "--user",
            "65534",
            "--cap-drop=ALL",
            "--security-opt",
            "no-new-privileges",
            "--entrypoint",
            command,
            image,
            *args,
        ],
        timeout=120,
    )


def store(directory, data):
    sha = hashlib.sha256(data).hexdigest()
    target = directory / (sha + ".txt")
    if not target.exists():
        with target.open("xb") as stream:
            stream.write(data)
    if target.read_bytes() != data or not data.strip():
        raise ValueError(target)
    return sha


def collect(kit, directory):
    expected = json.loads((AUDIT.parent / "distribution/report.json").read_bytes())
    if (
        hashlib.sha256((kit / "checksums.json").read_bytes()).hexdigest()
        != expected["manifest_sha256"]
    ):
        raise ValueError("Not the audited offline kit")
    if (
        hashlib.sha256((kit / "images.json").read_bytes()).hexdigest()
        != json.loads((kit / "checksums.json").read_bytes())["images.json"]
    ):
        raise ValueError("Changed image IDs")
    images = json.loads((kit / "images.json").read_bytes())
    with (AUDIT / "system.csv").open(encoding="utf8") as stream:
        baseline = {
            (row["service"], row["name"], row["version"]): row["W00_declared"]
            for row in csv.DictReader(stream)
        }
    directory.mkdir(mode=0o700)
    rows = []
    common = {}
    for service in ("api", "worker", "postgres", "web"):
        image = images[service]
        packages = (
            capture(
                image,
                "dpkg-query",
                "-W",
                r"-f=${Package}\t${Version}\t${source:Package}\t${source:Version}\n",
            )
            .decode()
            .splitlines()
        )
        archive = capture(
            image,
            "sh",
            "-ec",
            "cd /usr/share; tar -chf - doc/*/copyright common-licenses/*",
        )
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            for item in tar:
                if item.isfile() and item.name.startswith("common-licenses/"):
                    common[service + "/" + item.name] = store(
                        directory, tar.extractfile(item).read()
                    )
            for line in packages:
                name, version, source, src_version = line.split("\t")
                data = tar.extractfile("doc/" + name + "/copyright").read()
                result = baseline.pop((service, name, version))
                rows.append(
                    [
                        service,
                        name,
                        version,
                        source,
                        src_version,
                        store(directory, data),
                        result,
                    ]
                )
    if baseline:
        raise ValueError("Unmatched baseline")
    with (directory / "index.csv").open("x", encoding="utf8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "service",
                "package",
                "version",
                "source",
                "source_version",
                "copyright_sha256",
                "initial",
            ]
        )
        writer.writerows(sorted(rows))
    native = json.loads(capture(images["worker"], "python", "-c", NATIVE))
    web = capture(
        images["web"], "cat", "/usr/share/nginx/html/third-party-licenses.txt"
    )
    blocks = re.split(r"(?m)^## ", web.decode())[1:]
    missing = [b.splitlines()[0] for b in blocks if not b.partition("\n")[2].strip()]
    summary = {
        "common": common,
        "native": native,
        "web_inventory": store(directory, web),
        "web_empty": missing,
        "records": len(rows),
        "unique_packages": len({tuple(row[1:3]) for row in rows}),
        "unique_texts": len({row[5] for row in rows}),
        "unclassified": sum(r[-1] == "NOASSERTION" for r in rows),
    }
    (directory / "evidence.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf8"
    )
    print(
        len(rows),
        summary["unique_packages"],
        summary["unique_texts"],
        summary["unclassified"],
        missing,
    )
    print(native)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kit", type=Path)
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    collect(args.kit, args.directory)
