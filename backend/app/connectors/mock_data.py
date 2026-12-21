"""Deterministic synthetic messages shared by the Mock Connector and the mock REST API."""

import random
from datetime import UTC, datetime, timedelta

BASE_TIME = datetime(2024, 1, 1, tzinfo=UTC)

_TOPICS = ["logistics", "weather", "market", "infrastructure", "transport", "energy", "health"]
_TEMPLATES = [
    "Test report #{n}: {topic} update from synthetic channel.",
    "Synthetic message {n} about {topic}; status nominal.",
    "Mock bulletin {n}: {topic} indicators changed.",
]


def synthetic_message(n: int, *, seed: int = 42, revision: int = 0) -> dict:
    rnd = random.Random(seed * 1_000_003 + n)
    topic = rnd.choice(_TOPICS)
    text = rnd.choice(_TEMPLATES).format(n=n, topic=topic)
    if revision:
        text = f"{text} (revision {revision})"
    created = BASE_TIME + timedelta(minutes=n)
    return {
        "id": f"mock-{n:06d}",
        "seq": n,
        "content": text,
        "topic": topic,
        "author": f"synthetic-user-{rnd.randint(1, 9)}",
        "created_at": created.isoformat(),
        "updated_at": (created + timedelta(seconds=revision)).isoformat(),
        "revision": revision,
    }
