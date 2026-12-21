"""Project-scoped offline image transfer and cold backups for Linux Compose."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICES = {"api", "migrate", "maintenance", "worker", "postgres", "web"}
SCRIPTS = (
    "scripts/configure.py",
    "scripts/init-role.sql",
    "scripts/ops.py",
    "scripts/assets.py",
)
BUNDLE = ("compose.yaml", "images.tar", "images.json", *SCRIPTS)
BACKUP = ("database.dump", "library.bin")
REVISION = "006_library"
PRE_LIBRARY = "005_links"


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def docker(*args, **io):
    io.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(["docker", *args], cwd=ROOT, check=True, **io)


def output(*args):
    return docker(*args, stdout=subprocess.PIPE).stdout.decode().strip()


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checksums(folder, files):
    values = {}
    for name in files:
        file = folder / name
        require(file.is_file() and not file.is_symlink(), f"Invalid file: {name}")
        values[name] = digest(file)
    return values


def write_json(path, obj):
    path.write_text(json.dumps(obj, sort_keys=True, indent=2) + "\n", encoding="utf8")


def seal(folder, files):
    path = folder / "checksums.json"
    write_json(path, checksums(folder, files))
    print("Verified transfer requires this independent SHA-256:", digest(path))


def verify(folder, files, expected):
    path = folder / "checksums.json"
    require(expected and digest(path) == expected, "Manifest SHA-256 mismatch")
    require(
        json.loads(path.read_bytes()) == checksums(folder, files),
        "Payload SHA-256 mismatch",
    )


def local_tag(key):
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", key), "Invalid local image ID")
    return "biztoolbox-oss-local/runtime:" + key.split(":")[1]


def check_tar(path):
    # Saving by image ID avoids reassigning tags belonging to other projects.
    with tarfile.open(path) as tar:
        records = json.load(tar.extractfile("manifest.json"))
        require(
            records and all(not row.get("RepoTags") for row in records),
            "Expected untagged images",
        )


def export_images(project, folder):
    model = json.loads(
        output(
            "compose",
            "-f",
            "compose.yaml",
            "config",
            "--no-interpolate",
            "--no-path-resolution",
            "--format",
            "json",
        )
    )
    model = {key: model[key] for key in ("services", "volumes", "networks")}
    for kind in ("networks", "volumes"):
        for spec in model[kind].values():
            spec.pop("name", None)
    services = model["services"]
    require(set(services) == SERVICES, "Unexpected Compose service set")
    require("build" in services["api"], "Export from a source build")
    ids = {}
    for name, spec in services.items():
        image = spec.get("image", f"{project}-{name}")
        info = json.loads(output("image", "inspect", image))[0]
        require(
            (info["Os"], info["Architecture"]) == ("linux", "amd64"),
            "Expected linux/amd64",
        )
        ids[name] = info["Id"]
        spec.pop("build", None)
        spec.update(image=local_tag(info["Id"]), pull_policy="never")
    api = services["api"]
    model["networks"]["frontend"] = {"internal": True}
    api["networks"] = {"private": None, "frontend": None}
    api["environment"] = {
        k: v
        for k, v in api["environment"].items()
        if not k.startswith(("BIZ_FEISHU_", "BIZ_DINGTALK_", "BIZ_WECOM_"))
    }
    api["environment"]["BIZ_OFFLINE"] = "1"
    services["web"]["networks"] = {"frontend": None, "default": None}
    (folder / "scripts").mkdir()
    for name in SCRIPTS:
        shutil.copyfile(ROOT / name, folder / name)
    # PostgreSQL reads this bind mount as a non-root user during initdb.
    (folder / "scripts/init-role.sql").chmod(0o644)
    write_json(folder / "compose.yaml", model)
    write_json(folder / "images.json", ids)
    docker("image", "save", "-o", folder / "images.tar", *sorted(set(ids.values())))
    check_tar(folder / "images.tar")
    seal(folder, BUNDLE)


def import_images(folder):
    (folder / "scripts/init-role.sql").chmod(0o644)
    ids = json.loads((folder / "images.json").read_bytes())
    require(set(ids) == SERVICES, "Missing image")
    check_tar(folder / "images.tar")
    docker("image", "load", "-i", folder / "images.tar")
    for image in sorted(set(ids.values())):
        tag = local_tag(image)
        require(
            output("image", "inspect", "-f", "{{.Id}}", image) == image,
            "Missing image ID",
        )
        existing = output("image", "ls", "-q", "--no-trunc", tag)
        require(not existing or existing == image, "Conflicting local tag")
        docker("image", "tag", image, tag)


def snapshot(project, folder, restore):
    compose = ["compose", "-f", "compose.yaml", "-p", project]
    pg = [*compose, "exec", "-T", "postgres"]
    db = ["-U", "biz_oss", "-d", "biz_oss"]
    sql = [*pg, "psql", *db, "-XAtq", "-v", "ON_ERROR_STOP=1", "-c"]
    cfg = json.loads(output(*compose, "config", "--format", "json"))
    volumes = cfg["volumes"]
    require(
        set(volumes) == {"pgdata", "jobdata", "librarydata"}
        and all(
            v["name"] == f"{project}_{key}" and not v.get("external")
            for key, v in volumes.items()
        ),
        "Only default project-scoped volumes supported",
    )
    helper = [
        *compose,
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "--pull",
        "never",
        "api",
        "python",
        "-c",
        (ROOT / "scripts/assets.py").read_text(encoding="utf8"),
    ]
    label = "label=com.docker.compose.project=" + project
    if restore:
        existing = set(output("volume", "ls", "-q").splitlines())
        require(
            not output("ps", "-aq", "--filter", label)
            and not output("volume", "ls", "-q", "--filter", label)
            and all(v["name"] not in existing for v in volumes.values()),
            "Restore requires an unused project and fresh volumes",
        )
        docker(
            *compose, "up", "-d", "--no-build", "--pull", "never", "--wait", "postgres"
        )
        with (folder / "database.dump").open("rb") as stream:
            docker(
                *pg,
                "pg_restore",
                *db,
                "--single-transaction",
                "--no-owner",
                "--no-acl",
                stdin=stream,
            )
    else:
        running = output(
            "ps",
            "--filter",
            label,
            "--format",
            '{{.Label "com.docker.compose.service"}}',
        )
        require(
            running == "postgres",
            "Stop all project services except postgres before backup",
        )
    revision = output(*sql, "SELECT version_num FROM alembic_version")
    require(revision in (REVISION, PRE_LIBRARY), "Schema mismatch")
    has_library = revision == REVISION
    require(
        output(*sql, "SELECT to_regclass('public.library_assets') IS NOT NULL")
        == ("t" if has_library else "f"),
        "Library schema mismatch",
    )
    library = folder / "library.bin"
    if restore and not has_library:
        require(library.stat().st_size == 0, "Unexpected assets for pre-library backup")
    require(
        output(
            *sql,
            "SELECT count(*) FROM users WHERE admin AND active AND password_hash IS NOT NULL AND NOT must_change",
        )
        != "0",
        "Missing active local recovery administrator",
    )
    if restore:
        cleanup = (
            "DELETE FROM library_assets WHERE expires_at IS NOT NULL;"
            if has_library
            else ""
        )
        docker(
            *sql,
            f"""BEGIN;
        {cleanup}
        TRUNCATE sessions, auth_flows, heartbeats, job_files, files;
        UPDATE jobs SET state='cancelled' WHERE state IN ('queued','running','cancelling');
        UPDATE jobs SET expires_at=least(expires_at,now()), lease_until=NULL;
        COMMIT;""",
        )
        if has_library:
            with library.open("rb") as stream:
                docker(*helper, "restore", stdin=stream)
        print("Restored schema:", revision)
        print(
            "Restored. Only PostgreSQL started. Check configuration before enabling services."
        )
    else:
        with (folder / "database.dump").open("xb") as stream:
            skip = ("sessions", "auth_flows", "heartbeats", "files", "job_files")
            docker(
                *pg,
                "pg_dump",
                *db,
                "-Fc",
                "--no-acl",
                "--no-owner",
                *("--exclude-table-data=public." + table for table in skip),
                stdout=stream,
            )
        with library.open("xb") as stream:
            if has_library:
                docker(*helper, "backup", stdout=stream)
        print("Backup schema:", revision)
        seal(folder, BACKUP)


def fresh_project(project, root, offline):
    env = root / ".env"
    require(
        not env.exists() and not env.is_symlink(),
        "Existing .env, refusing fresh install",
    )
    require(
        output("info", "--format", "{{.OSType}}/{{.Architecture}}")
        in ("linux/x86_64", "linux/amd64"),
        "Use a Linux amd64 Docker engine",
    )
    output("compose", "version", "--short")
    label = "label=com.docker.compose.project=" + project
    for kind in ("container", "network", "volume"):
        opts = ["-a"] if kind == "container" else []
        require(
            not output(kind, "ls", *opts, "-q", "--filter", label),
            "Compose project already exists",
        )
    for kind, names in (
        ("volume", ("pgdata", "jobdata", "librarydata")),
        ("network", ("private", "frontend", "default")),
    ):
        existing = set(output(kind, "ls", "--format", "{{.Name}}").splitlines())
        require(
            not existing.intersection(f"{project}_{n}" for n in names),
            "Conflicting " + kind + " name",
        )
    if not offline:
        for service in SERVICES - {"postgres"}:
            require(
                not output("image", "ls", "-q", f"{project}-{service}:latest"),
                "Existing build tag for " + service,
            )


def readiness(origin, offline, timeout=75):
    import time
    from http.client import HTTPConnection, HTTPException

    require(
        re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", origin),
        "Expected local installation",
    )
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        conn = HTTPConnection("127.0.0.1", int(origin.rsplit(":", 1)[1]), timeout=6)
        try:
            results = []
            for path in ("/api/health", "/api/bootstrap"):
                conn.request("GET", path)
                response = conn.getresponse()
                payload = response.read()
                if response.status != 200:
                    break
                results.append(json.loads(payload))
            if len(results) == 2 and all(
                results[0].get(k) == "ok"
                for k in ("api", "database", "worker", "maintenance")
            ):
                require(
                    results[1].get("initialized") is False
                    and results[1].get("offline") is offline,
                    "Unexpected initialization or installation mode",
                )
                return
        except (OSError, HTTPException, ValueError):
            pass
        finally:
            conn.close()
        time.sleep(2)
    raise SystemExit("Readiness timed out, inspect the project before retrying")


def install(project, kit, expected):
    import sys

    root = kit or ROOT
    offline = kit is not None
    # Do not silently inherit a different Compose file, port or external auth provider.
    for name in list(os.environ):
        if name.startswith(("COMPOSE_", "BIZ_")):
            del os.environ[name]
    if offline:
        verify(root, BUNDLE, expected)
        model = json.loads((root / "compose.yaml").read_bytes())
        ids = json.loads((root / "images.json").read_bytes())
        services = model["services"]
        require(
            set(services) == SERVICES
            and set(ids) == SERVICES
            and all(
                spec["image"] == local_tag(ids[name])
                and "build" not in spec
                and spec.get("pull_policy") == "never"
                for name, spec in services.items()
            )
            and services["api"]["environment"].get("BIZ_OFFLINE") == "1",
            "Inconsistent offline bundle",
        )
    else:
        require(
            not expected and (root / "backend/Dockerfile").is_file(),
            "Use a source checkout or specify the offline kit and its digest",
        )
    fresh_project(project, root, offline)
    if offline:
        import_images(root)
    subprocess.run(
        [sys.executable, root / "scripts/configure.py"],
        cwd=root,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    compose = [
        "compose",
        "--env-file",
        str(root / ".env"),
        "-p",
        project,
        "-f",
        str(root / "compose.yaml"),
    ]
    docker(*compose, "config", "--quiet")
    mode = ["--no-build", "--pull", "never"] if offline else ["--build"]
    docker(*compose, "up", "-d", *mode, "--wait", "--wait-timeout", "150")
    origin = next(
        line.partition("=")[2]
        for line in (root / ".env").read_text().splitlines()
        if line.startswith("BIZ_ORIGIN=")
    )
    readiness(origin, offline)
    print("Ready for first setup:", origin)
    print("Project:", project, ". Read BIZ_SETUP_KEY locally from", root / ".env")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["export", "import", "backup", "restore", "install"]
    )
    parser.add_argument(
        "directory",
        type=Path,
        nargs="?",
        help="For install: omit for source, or pass a verified offline kit directory",
    )
    parser.add_argument("-p", "--project")
    parser.add_argument(
        "--sha256", help="Expected digest of checksums.json from the trusted source"
    )
    args = parser.parse_intermixed_args()
    if args.action != "import":
        require(
            re.fullmatch("[a-z0-9][a-z0-9_-]*", args.project or ""),
            "Specify Compose project with -p",
        )
    os.umask(0o077)
    if args.action == "install":
        install(
            args.project,
            args.directory.resolve() if args.directory else None,
            args.sha256,
        )
        return
    require(args.directory is not None, "Directory required")
    folder = args.directory.resolve()
    if args.action in ("export", "backup"):
        folder.mkdir(mode=0o700)
    else:
        verify(folder, BUNDLE if args.action == "import" else BACKUP, args.sha256)
    if args.action == "export":
        export_images(args.project, folder)
    elif args.action == "import":
        import_images(folder)
    else:
        snapshot(args.project, folder, args.action == "restore")


if __name__ == "__main__":
    main()
