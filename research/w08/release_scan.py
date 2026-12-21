"""Offline secret and path checks for the source review. Never emit match text."""

import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

from research.w08.source_preflight import ROOT

# Gitleaks 8.30.1 Linux x64. Allow only the exact two reviewed digest records.
BINARY = "88f91962aa2f93ac6ab281d553b9e125f5197bbbce38f9f2437f7299c32e5509"
REVIEWED = {
    (
        "docs/w08/round8/build.json",
        39,
        "generic-api-key",
    ): "a6d5c2dab9bee4e47f5a9f19f01dd3dc713b1e29df18437261e7ee34ead0e38c",
    (
        "research/w00/audit/os-reference.csv",
        104,
        "generic-api-key",
    ): "ec7a98f6cc5246c5c798937832f90c0cba6910f4ee79339cc5ef031c6275e6c1",
}
CHECKS = {
    "home_path": re.compile(
        rb"(?i)(?:[a-z]:[\\/](?:users|aiproject)[\\/]|/mnt/[a-z]/|/home/[\w.-]+/|/users/[\w.-]+/)"
    ),
    "local_endpoint": re.compile(
        rb"(?i)(?:https?|postgresql[\w+]*|ssh)://(?:[^/\s]*@)?(?:10\.|172\.(?:1[6-9]|2[0-9]|3[01])\.|192\.168\.|[\w.-]+\.corp\b)"
    ),
    "credential_url": re.compile(rb"(?i)://[a-z0-9_.-]+:[a-z0-9_.+%~-]{8,}@"),
    "literal_config": re.compile(
        rb"(?im)^\s*(?:export\s+)?BIZ_(?:\w+_SECRET|SETUP_KEY|DB_PASSWORD|POSTGRES_PASSWORD)\s*[:=]\s*['\x22]?[a-z0-9_+./=-]{12,}"
    ),
    "private_key": re.compile(rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----"),
    "email": re.compile(rb"(?i)[\w.+-]+@[\w.-]+\.[a-z]{2,20}\b"),
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def office_xml(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > 100 or sum(m.file_size for m in members) > 5_000_000:
            raise ValueError("Unexpected spreadsheet size")
        names = set()
        for member in members:
            name = member.filename
            if (
                name in names
                or not name.endswith((".xml", ".rels"))
                or not name.startswith(("xl/", "_rels/", "[Content_Types].xml"))
                or any(p in ("", ".", "..") for p in name.split("/"))
            ):
                raise ValueError("Review spreadsheet metadata or non-XML component")
            names.add(name)
            body = archive.read(member)
            if re.search(
                rb"""(?i)TargetMode\s*=\s*['"]External|<!DOCTYPE|<!ENTITY|<f(?:\s|>)""",
                body,
            ):
                raise ValueError("Review external reference or formula")
            yield body


def inspect_text(name, body):
    if name.endswith(".xlsx"):
        body = b"\n".join(office_xml(body))
    return {rule for rule, pattern in CHECKS.items() if pattern.search(body)}


def gitleaks(tool, mode, folder, files):
    command = [
        str(tool),
        mode,
        "--no-color",
        "--no-banner",
        "--redact=100",
        "--exit-code",
        "22",
        "--ignore-gitleaks-allow",
        "--max-archive-depth",
        "2",
        "--report-format",
        "json",
        "--report-path",
        "-",
    ]
    if mode == "git":
        command.append("--log-opts=--all --full-history -m")
    # Ignore repository-specific suppression settings and user overrides.
    with tempfile.TemporaryDirectory() as temp:
        config = Path(temp) / "config.toml"
        config.write_text("[extend]\nuseDefault = true\n", encoding="ascii")
        proc = subprocess.run(
            [*command, "--config", config, "--gitleaks-ignore-path", temp, folder],
            cwd=ROOT,
            check=False,
            capture_output=True,
            timeout=120,
            env={
                "PATH": os.environ["PATH"],
                "HOME": temp,
                "GIT_OPTIONAL_LOCKS": "0",
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
    if proc.returncode not in (0, 22):
        raise ValueError("Secret scanner failed, no review completed")
    rows = json.loads(proc.stdout)
    if bool(rows) != (proc.returncode == 22):
        raise ValueError("Inconsistent scanner exit code")
    results = []
    for hit in rows:
        path = Path(hit["File"])
        name = (
            path.relative_to(folder).as_posix()
            if path.is_absolute()
            else path.as_posix()
        )
        key = (name, hit["StartLine"], hit["RuleID"])
        reviewed = (
            mode == "dir"
            and name in files
            and REVIEWED.get(key) == sha(files[name].replace(b"\r\n", b"\n"))
        )
        results.append(
            {"path": name, "line": key[1], "rule": key[2], "reviewed_digest": reviewed}
        )
    return results


def scan(tool, files):
    if sha(tool.read_bytes()) != BINARY:
        raise ValueError("Unexpected scanner")
    tool = tool.resolve()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        for name, data in files.items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        working = gitleaks(tool, "dir", folder, files)
    history = gitleaks(tool, "git", ROOT, {})
    return {
        "tool": "gitleaks-8.30.1",
        "executable_sha256": BINARY,
        "worktree": working,
        "history": history,
    }
