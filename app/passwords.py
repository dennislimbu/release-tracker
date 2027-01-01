"""Stores passwords as scrypt hashes, so the real ones are never saved."""

import hashlib
import secrets
from concurrent.futures import ThreadPoolExecutor

# One hash takes 16 MB of memory on purpose, to slow down guessing. One worker
# does them in turn, so a rush of sign-ins stays inside the app's memory limit.
worker = ThreadPoolExecutor(max_workers=1)


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    job = worker.submit(hashlib.scrypt, password.encode(), salt=salt.encode(), n=2**14, r=8, p=1)
    return f"{salt}${job.result().hex()}"


def password_matches(password: str, stored: str) -> bool:
    salt = stored.split("$")[0]
    return secrets.compare_digest(hash_password(password, salt), stored)


# Checked when a username does not exist, so the reply takes the same time.
NO_SUCH_USER = hash_password(secrets.token_hex())
