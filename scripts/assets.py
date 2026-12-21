"""Run inside the API image. The database supplies order, size, path and digest."""

import asyncio
import hashlib
import sys

from sqlalchemy import text

from app.core import library
from app.core.database import engine


def transfer(restore, row):
    path = library.path(row.id)
    remaining = row.size_bytes
    digest = hashlib.sha256()
    if path.is_symlink():
        raise ValueError("Unexpected link")
    with path.open("xb" if restore else "rb") as file:
        src, dst = (sys.stdin.buffer, file) if restore else (file, sys.stdout.buffer)
        while remaining:
            block = src.read(min(remaining, 1024 * 1024))
            if not block:
                raise ValueError("Truncated asset")
            digest.update(block)
            dst.write(block)
            remaining -= len(block)
        if (not restore and src.read(1)) or digest.hexdigest() != row.sha256:
            raise ValueError("Asset mismatch: " + str(row.id))


async def main(restore):
    async with engine.connect() as db:
        rows = (
            await db.execute(
                text("""SELECT id,size_bytes,sha256 FROM library_assets
            WHERE expires_at IS NULL ORDER BY id""")
            )
        ).all()
    await engine.dispose()
    for row in rows:
        transfer(restore, row)
    if restore and sys.stdin.buffer.read(1):
        raise ValueError("Trailing bytes in library")
    print("Checked bound assets:", len(rows), file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] == "restore"))
