import os
import threading
from typing import List, Optional


class KeyPool:
    """Round-robin API key pool with automatic rotation on rate limits."""

    def __init__(self, keys: Optional[List[str]] = None):
        if keys:
            self._keys = [k.strip() for k in keys if k.strip()]
        else:
            pool = os.getenv("GOOGLE_API_KEYS", "")
            single = os.getenv("GOOGLE_API_KEY", "")
            if pool:
                self._keys = [k.strip() for k in pool.split(",") if k.strip()]
            elif single:
                self._keys = [single.strip()]
            else:
                self._keys = []
        self._index = 0
        self._lock = threading.Lock()

    @property
    def keys(self) -> List[str]:
        return list(self._keys)

    def has_keys(self) -> bool:
        return len(self._keys) > 0

    def next_key(self) -> str:
        if not self._keys:
            raise ValueError("No API keys configured")
        with self._lock:
            key = self._keys[self._index % len(self._keys)]
            self._index += 1
            return key

    def candidates(self, supplied=None):
        first = supplied.strip() if supplied else ""
        if not first and self.has_keys():
            first = self.next_key()
        if not first:
            return []
        return list(dict.fromkeys([first, *self.keys]))[:2]


KEY_POOL = KeyPool()
