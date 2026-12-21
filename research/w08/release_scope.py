"""Prepare a local source review copy from an explicit path list, independent of the Git index."""

import argparse
import csv
import io
import json
import posixpath
import re
import stat
import subprocess
import tarfile
from collections import Counter
from pathlib import Path

from research.w08 import release_scan as scan
from research.w08.source_preflight import REQUIRED, ROOT, paths, restricted

LIST = "docs/release/public-files.txt"
INTRO = "docs/release/SOURCE.md"
REPORT = "docs/w08/round12/"
EDIT_LINKS = {
    "CONTRIBUTING.md",
    "tests/performance/README.md",
    "docs/14-w00-acceptance.md",
    "docs/21-w05-identity.md",
    "docs/22-w06-tools.md",
    "docs/34-w09-operations.md",
}
REVIEWED = {
    "backend/tests/test_file_jobs.py": (
        "ba08fe06f81f86cc854975452bbc7388f589237ea24576e37c52cb22506ccba4",
        "synthetic_url",
    ),
    "backend/tests/test_library.py": (
        "edf39d411cf84a8e931ee4dfd0a04b924eb79b7b3aa536f3b95ef1f729448c50",
        "synthetic_url",
    ),
    "backend/notices/xlwt-1.3.0/licenses.rst": (
        "7f7b66f23fdac4f68fe3b342dd16b329d511017a901784a5ceb83f505f2de7c6",
        "upstream_notice",
    ),
    "docs/release/ACKNOWLEDGMENTS.txt": (
        "3790df700f178d5c383012d05b078e44a44ba00e3880704f01a82dad821a3297",
        "upstream_notice",
    ),
}


def validate(name):
    if (
        not name
        or any(x in name for x in (":", "\\", "\n", "\r", "\0"))
        or any(p in ("", ".", "..") for p in name.split("/"))
    ):
        raise ValueError("Unsafe source path")


def capture():
    files = {}
    for name in sorted(
        paths("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    ):
        validate(name)
        path = ROOT / name
        if (
            path.resolve() != path
            or not stat.S_ISREG(path.lstat().st_mode)
            or path.stat().st_size > 16_000_000
        ):
            raise ValueError("Review non-regular or oversized input " + name)
        files[name] = path.read_bytes()
    return files


def select(files):
    names = files[LIST].decode().splitlines()
    chosen = set(names)
    if names != sorted(chosen) or len({s.casefold() for s in names}) != len(names):
        raise ValueError("Unsorted, duplicate or colliding paths")
    for name in names:
        validate(name)
        if (
            name not in files
            or restricted(name)
            or name.endswith(".png")
            or name.startswith(REPORT)
        ):
            raise ValueError("Unavailable or restricted selection " + name)
    if (
        not ((REQUIRED - {"README.md", "LICENSE"}) | {INTRO}) <= chosen
        or "README.md" in chosen
    ):
        raise ValueError("Missing required sources or ambiguous README")
    return chosen


def prepare(files, chosen):
    result = {
        ("README.md" if name == INTRO else name): files[name] for name in sorted(chosen)
    }
    # Preserve the text of references to internal planning documents, without broken links.
    guide = "docs/21-w05-identity.md"
    login = result[guide].decode()
    first = login.index("## 管理员首次接入")
    last = login.index("## 开发验证与限制")
    result[guide] = (
        "# 企业登录接入\n\n真实租户与客户端待验。\n\n"
        + login[first:last].rstrip()
        + "\n"
    ).encode()
    tools = "docs/22-w06-tools.md"
    content = result[tools].decode()
    result[tools] = (
        "# 转换工具使用说明\n\n"
        + content[
            content.index("## 上传与任务契约") : content.index("## 实测与复验")
        ].rstrip()
        + "\n"
    ).encode()
    perf = "tests/performance/README.md"
    manual = result[perf].decode()
    result[perf] = (
        manual[: manual.index("## 实验环境")]
        + manual[manual.index("## 重跑真实请求") :]
    ).encode()
    for name in EDIT_LINKS:

        def replace(match, name=name):
            link = match[2].partition("#")[0]
            if not link or "://" in link:
                return match[0]
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), link))
            if target in result or any(p.startswith(target + "/") for p in result):
                return match[0]
            if not re.fullmatch(r"docs/\d\d-[a-z0-9-]+\.md", target):
                raise ValueError("Unexpected internal link in " + name)
            return match[1]

        result[name] = re.sub(
            r"\[([^\]\n]+)\]\(([^)\n]+)\)", replace, result[name].decode()
        ).encode()
    verify_links(result)
    return result


def verify_links(files):
    for name, data in files.items():
        if not name.endswith(".md"):
            continue
        for link in re.findall(r"\]\(([^)]+)\)", data.decode()):
            rel = link.partition("#")[0]
            if not rel or "://" in rel:
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), rel))
            if target not in files and not any(
                p.startswith(target + "/") for p in files
            ):
                raise ValueError("Unresolved source link in " + name)


def inspect(files, chosen, tool):
    checks = scan.scan(tool, files)
    signals = []
    for name, data in files.items():
        flags = scan.inspect_text(name, data)
        if flags:
            expected, reason = REVIEWED.get(name, ("", ""))
            reviewed = (
                reason if expected == scan.sha(data.replace(b"\r\n", b"\n")) else None
            )
            signals.append({"path": name, "checks": sorted(flags), "review": reviewed})
    checks["local_checks"] = signals
    checks["commits"] = int(
        subprocess.check_output(["git", "rev-list", "--all", "--count"], cwd=ROOT)
    )
    identities = subprocess.check_output(
        ["git", "log", "--all", "--format=%ae%n%ce"], cwd=ROOT
    )
    checks["git_contact_review"] = any(
        b"@" in s and not s.endswith((b".invalid", b"@users.noreply.github.com"))
        for s in identities.splitlines()
    )
    checks["unresolved"] = sum(
        not r["reviewed_digest"] for r in checks["worktree"] + checks["history"]
    ) + sum(not s["review"] for s in signals)
    checks["selected_count"] = len(chosen)
    return checks


def decision(name, chosen):
    if name == INTRO:
        return "candidate", "replacement_readme"
    if name in chosen:
        if name in EDIT_LINKS:
            return "candidate", "public_links"
        if name.startswith(("docs/w", "research/w00/samples/")):
            return "candidate", "regression_input"
        return "candidate", "listed"
    if restricted(name):
        return "blocked", "restricted"
    if name.endswith(".png"):
        return "internal", "screenshot"
    if name.startswith(("docs/", "research/w00/")) or name == "README.md":
        return "internal", "planning_or_evidence"
    return "review", "unlisted"


def write_tree(root, items):
    root.mkdir(mode=0o700)
    with tarfile.open(
        root.parent / "source-review.tar", "x", format=tarfile.GNU_FORMAT
    ) as tar:
        for name, data in sorted(items.items()):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            info = tarfile.TarInfo("biztoolbox-oss/" + name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    with tarfile.open(root.parent / "source-review.tar", "r:") as tar:
        pending = dict(items)
        for item in tar:
            name = item.name.removeprefix("biztoolbox-oss/")
            if not item.isfile() or tar.extractfile(item).read() != pending.pop(name):
                raise ValueError("Changed source member")
        if pending:
            raise ValueError("Missing source member")


def run(tool, out):
    files = capture()
    chosen = select(files)
    selected = prepare(files, chosen)
    counts = Counter()
    report = inspect(files, chosen, tool)
    out.mkdir(mode=0o700)
    with (out / "scope.csv").open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["source", "decision", "reason", "target", "sha256"])
        for name in files:
            if name.startswith(REPORT):
                continue
            mode, reason = decision(name, chosen)
            counts[mode] += 1
            target = ("README.md" if name == INTRO else name) if name in chosen else ""
            writer.writerow(
                [
                    name,
                    mode,
                    reason,
                    target,
                    scan.sha(selected[target]) if target else "",
                ]
            )
    report.update(
        scope=dict(counts), distribution_approved=False, scope_excludes=REPORT
    )
    blocked = report["unresolved"] or counts["blocked"] or counts["review"]
    if not blocked:
        write_tree(out / "source", selected)
        report["source_review_sha256"] = scan.sha(
            (out / "source-review.tar").read_bytes()
        )
    (out / "scan.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf8"
    )
    print(
        dict(counts),
        "unresolved:",
        report["unresolved"],
        "history contact review:",
        report["git_contact_review"],
    )
    if blocked:
        raise SystemExit("Review required. No source archive generated.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("scanner", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    run(args.scanner, args.out)
