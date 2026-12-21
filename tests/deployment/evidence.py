"""Validate R7 installation records and explicitly identify WSL rehearsals."""

import argparse
import json
from pathlib import Path

from acceptance import MANIFEST, NOTICES, require, sha

CANDIDATE = Path(__file__).resolve().parents[2] / "docs/w08/candidate"


def compare(records):
    checks = CANDIDATE / "checksums.json"
    images = CANDIDATE / "images.json"
    require(
        sha(checks) == MANIFEST
        and sha(images) == json.loads(checks.read_bytes())["images.json"],
        "Candidate identity mismatch",
    )
    expected = json.loads(images.read_bytes())
    first = records[0]
    require(
        len(records) >= 2 and first.get("empty_engine") is True,
        "Need empty preflight and postflight",
    )
    require(
        bool(first.get("kernel")) and first["cgroup"] == "2", "Missing Linux host data"
    )
    previous = 0
    for i, record in enumerate(records):
        require(
            record["ok"] is True and record["manifest"] == MANIFEST,
            "Invalid acceptance record",
        )
        require(
            record["phase"] == ("after" if i else "before")
            and record["utc"] > previous,
            "Invalid capture order",
        )
        previous = record["utc"]
        for k in ("kernel", "engine", "compose", "cpus", "cgroup"):
            require(record[k] == first[k], "Environment changed: " + k)
        if i:
            require(
                record["images"] == expected and record["web_notices"] == NOTICES,
                "Release content changed",
            )
            require(
                record["offline"] is True and record["anonymous_admin_denied"] is True,
                "Runtime checks failed",
            )
    return {
        "scope": "installation_only",
        "wsl": any(tag in first["kernel"].lower() for tag in ("microsoft", "wsl")),
        "manifest": MANIFEST,
        "postflight_checks": len(records) - 1,
        "preflight_to_first_check_s": round(records[1]["utc"] - first["utc"], 2),
        "independent_host_verified": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "records",
        type=Path,
        nargs="+",
        help="Preflight then one or more postflight JSON files",
    )
    parser.add_argument(
        "--reject-wsl",
        action="store_true",
        help="Exclude WSL. Host independence still requires operator verification.",
    )
    args = parser.parse_args()
    report = compare([json.loads(path.read_bytes()) for path in args.records])
    print(json.dumps(report, indent=2))
    raise SystemExit(args.reject_wsl and report["wsl"])
