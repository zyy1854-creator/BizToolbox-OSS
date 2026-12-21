"""Create a project-local Compose environment. Never overwrite an existing one."""

import os
import secrets
import socket
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = root / ".env"
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]

with os.fdopen(os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
    f.write(f"BIZ_PORT={port}\nBIZ_ORIGIN=http://127.0.0.1:{port}\n")
    f.write(f"BIZ_POSTGRES_PASSWORD={secrets.token_hex(24)}\n")
    f.write(f"BIZ_DB_PASSWORD={secrets.token_hex(24)}\n")
    f.write(f"BIZ_SETUP_KEY={secrets.token_urlsafe(32)}\n")
print(f"Local URL: http://127.0.0.1:{port}")
print("Read BIZ_SETUP_KEY from the project .env for first setup.")
