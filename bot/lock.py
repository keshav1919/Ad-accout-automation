"""Cross-platform single-instance process lock."""
import sys
from pathlib import Path


class SingleInstanceLock:
    """Acquires an exclusive OS-level file lock to prevent duplicate bot instances."""

    def __init__(self, lockfile_path: Path):
        self.lockfile_path = Path(lockfile_path)
        self.fp = None

    def acquire(self) -> bool:
        self.lockfile_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.fp = open(self.lockfile_path, "a+")
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(self.fp.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except (IOError, OSError):
            return False

    def release(self):
        if self.fp:
            try:
                if sys.platform == "win32":
                    import msvcrt
                    self.fp.seek(0)
                    msvcrt.locking(self.fp.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.fp.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
            try:
                self.fp.close()
            except Exception:
                pass
            self.fp = None
