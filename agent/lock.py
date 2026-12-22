"""
One program at a time.

The worker, the web page and the CLI inbox can run at the same time. Without a lock,
two of them could pick up the same human decision, or edit the same case file at
once, and the customer could get two messages. Every function that changes cases
runs inside `with one_at_a_time():`, so they take turns.

Works on Linux and macOS (fcntl) and on Windows (msvcrt). Both are part of Python;
nothing extra to install.
"""

import time
from contextlib import contextmanager

from agent import settings

try:
    import fcntl  # Linux and macOS
    msvcrt = None
except ImportError:
    fcntl = None
    import msvcrt  # Windows

_depth = 0  # lets a locked function call another locked function without waiting for itself


def _lock(lock_file):
    """Wait until we hold the lock."""
    if fcntl:
        fcntl.flock(lock_file, fcntl.LOCK_EX)
        return
    # Windows: lock the first byte of the file. LK_LOCK already retries for about
    # 10 seconds before giving up, so we keep trying until the other program lets go.
    lock_file.seek(0)
    while True:
        try:
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_LOCK, 1)
            return
        except OSError:
            time.sleep(0.1)


def _unlock(lock_file):
    if fcntl:
        fcntl.flock(lock_file, fcntl.LOCK_UN)
    else:
        lock_file.seek(0)
        msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)


@contextmanager
def one_at_a_time():
    global _depth
    if _depth > 0:  # this program already holds the lock
        _depth += 1
        try:
            yield
        finally:
            _depth -= 1
        return

    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    # "a+" opens without emptying the file, and creates it if it doesn't exist.
    with open(settings.DATA_DIR / ".lock", "a+") as lock_file:
        _lock(lock_file)  # waits here if another program holds the lock
        _depth = 1
        try:
            yield
        finally:
            _depth = 0
            _unlock(lock_file)
