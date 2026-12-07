"""Image storage behind a tiny put/get interface (local folder now; swap for MinIO/S3 later)."""
from pathlib import Path
from . import config


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def put(self, key: str, data: bytes) -> str:
        (self.root / key).write_bytes(data)
        return key

    def path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("invalid key")
        return p

    def get(self, key: str) -> bytes:
        return self.path(key).read_bytes()


storage = LocalStorage(config.IMAGE_DIR)
