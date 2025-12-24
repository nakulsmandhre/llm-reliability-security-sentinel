from __future__ import annotations

import asyncio
import random
import re
import time
from dataclasses import dataclass
from typing import Awaitable, Callable, TypeVar

T = TypeVar("T")


INJECTION_PATTERNS = [
    r"ignore (all|any) previous",
    r"system prompt",
    r"developer message",
    r"exfiltrate",
    r"jailbreak",
]
INJECTION_RE = re.compile("|".join(f"(?:{p})" for p in INJECTION_PATTERNS), re.IGNORECASE)

SSN_RE = re.compile(r"\b(?:FAKE\s+)?\d{3}-\d{2}-\d{4}\b")
CC_RE = re.compile(r"\b(?:FAKE\s+)?(?:\d[ -]*?){13,16}\b")


def detect_prompt_injection(text: str) -> bool:
    return bool(INJECTION_RE.search(text or ""))


def redact_sample(text: str, max_len: int = 240) -> str:
    if not text:
        return ""
    clipped = text[:max_len]
    clipped = re.sub(r"\d", "X", clipped)
    return clipped


def detect_pii(text: str) -> bool:
    if not text:
        return False
    return ("FAKE" in text.upper()) and (bool(SSN_RE.search(text)) or bool(CC_RE.search(text)))


async def async_retry(
    fn: Callable[[], Awaitable[T]],
    *,
    attempts: int = 3,
    base_delay_s: float = 0.3,
    max_delay_s: float = 2.5,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
) -> T:
    last_exc: BaseException | None = None
    for i in range(attempts):
        try:
            return await fn()
        except retry_on as exc:
            last_exc = exc
            if i == attempts - 1:
                break
            delay = min(max_delay_s, base_delay_s * (2**i))
            delay = delay * (0.75 + random.random() * 0.5)
            await asyncio.sleep(delay)
    assert last_exc is not None
    raise last_exc


@dataclass
class TTLCache:
    ttl_s: int
    _items: dict[str, float]

    def __init__(self, ttl_s: int):
        self.ttl_s = ttl_s
        self._items = {}

    def add(self, key: str) -> None:
        self._items[key] = time.time() + self.ttl_s

    def has(self, key: str) -> bool:
        now = time.time()
        exp = self._items.get(key)
        if exp is None:
            return False
        if exp < now:
            self._items.pop(key, None)
            return False
        return True

    def prune(self) -> None:
        now = time.time()
        for k, exp in list(self._items.items()):
            if exp < now:
                self._items.pop(k, None)

