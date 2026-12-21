"""Verify the nine locked historical RPMs in separate disposable key databases."""

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

LOCK = Path(__file__).resolve().parents[2] / "docs/w08/provenance/sources.csv"
KEYS = {
    "vault.centos.org": ("centos7", "6341AB2753D78A78A7C27BB124C6A8A7F4A80EB5", None),
    "archives.fedoraproject.org": (
        "epel7",
        "91E97D7C4A5E96F17F3E888F6A2FAEA2352C64E5",
        None,
    ),
    "repo.almalinux.org": (
        "alma8",
        "5E9B8F5617B5066CE92057C3488FCF7C3ABB34F8",
        "E53CF5EF91CEB0AD1812ECB851D6647EC21AD6EA",
    ),
}


def run(*cmd):
    return (
        subprocess.check_output(
            cmd,
            stdin=subprocess.DEVNULL,
            timeout=45,
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC"},
        )
        .decode()
        .strip()
    )


def prepare(folder, keys, source):
    alias, primary, subkey = KEYS[source]
    home = folder / alias
    home.mkdir(mode=0o700)
    gpg = ["gpg", "--homedir", home, "--batch", "--no-options", "--no-autostart"]
    key = keys / (alias + ".asc")
    run(*gpg, "--import", key)
    # The AlmaLinux key file also includes a newer primary key. Export only
    # the pinned historical key and reject any unexpected signing subkeys.
    selected = home / "issuer.asc"
    run(*gpg, "--armor", "--output", selected, "--export", primary)
    fields = run(*gpg, "--with-colons", "--show-keys", selected).splitlines()
    fingerprints = [line.split(":")[9] for line in fields if line.startswith("fpr:")]
    if fingerprints != [k for k in (primary, subkey) if k]:
        raise ValueError("Unexpected issuer " + source)
    run("rpmkeys", "--dbpath", home / "db", "--import", selected)
    return {
        "primary": primary,
        "signer": subkey or primary,
        "key_file_sha256": hashlib.sha256(key.read_bytes()).hexdigest(),
        "expires_unix": [
            int(line.split(":")[6] or 0) or None
            for line in fields
            if line.startswith(("pub:", "sub:"))
        ],
    }


def signatures(output, signer):
    lines = [s.strip() for s in output.splitlines() if "Signature" in s]
    pattern = r"V[34] RSA/SHA256 Signature, key ID " + signer[-8:].lower() + r": OK"
    if (
        len(lines) != 2
        or not re.fullmatch("Header " + pattern, lines[0])
        or not re.fullmatch(pattern, lines[1])
    ):
        raise ValueError("Missing or unexpected RPM signature")
    return lines


def verify(packages, keys):
    result = {"tool": run("rpmkeys", "--version"), "keys": {}, "files": {}}
    with tempfile.TemporaryDirectory() as temp, LOCK.open(encoding="utf8") as stream:
        root = Path(temp)
        for row in csv.DictReader(stream):
            if not row["file"].endswith(".rpm"):
                continue
            rpm = packages / row["file"]
            with rpm.open("rb") as data:
                if hashlib.file_digest(data, "sha256").hexdigest() != row["sha256"]:
                    raise ValueError("RPM digest mismatch " + rpm.name)
            host = row["source"].split("/")[2]
            if host not in result["keys"]:
                result["keys"][host] = prepare(root, keys, host)
            signer = result["keys"][host]["signer"]
            db = root / KEYS[host][0] / "db"
            checks = signatures(run("rpmkeys", "--dbpath", db, "-Kv", rpm), signer)
            stamp = run(
                "rpm", "--dbpath", db, "-qp", "--qf", "%{RSAHEADER:pgpsig}", rpm
            )
            if not stamp.upper().endswith(signer[-16:]):
                raise ValueError("Unexpected signing ID")
            result["files"][rpm.name] = {
                "source": host,
                "sha256": row["sha256"],
                "header_utc": stamp,
                "checks": checks,
            }
    if len(result["files"]) != 9:
        raise ValueError("Unexpected historical RPM set")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", type=Path)
    parser.add_argument("keys", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.packages, args.keys), indent=2))
