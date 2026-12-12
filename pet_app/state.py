"""Small, UI-independent model for the bunny's persistent needs."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass
class PetState:
    mood: float = 82.0
    affection: float = 82.0
    saved_at: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PetState":
        return cls(
            mood=_bounded_number(data.get("mood"), 82.0),
            affection=_bounded_number(data.get("affection"), 82.0),
            saved_at=data.get("saved_at", "")
            if isinstance(data.get("saved_at", ""), str)
            else "",
        )

    def decay(self, seconds: float) -> None:
        """Apply gentle decay, with a floor so she never returns in distress."""
        hours = max(0.0, seconds) / 3600.0
        self.mood = max(30.0, self.mood - hours * 0.30)
        self.affection = max(25.0, self.affection - hours * 0.40)

    def reward(self, mood: float = 0.0, affection: float = 0.0) -> None:
        """Raise play stats without allowing an interaction to push them past 100."""
        self.mood = min(100.0, self.mood + max(0.0, mood))
        self.affection = min(100.0, self.affection + max(0.0, affection))

    def apply_offline_time(self, now: datetime | None = None) -> None:
        if not self.saved_at:
            return
        try:
            previous = datetime.fromisoformat(self.saved_at)
            if previous.tzinfo is None:
                previous = previous.replace(tzinfo=timezone.utc)
            current = now or datetime.now(timezone.utc)
            if current.tzinfo is None:
                current = current.replace(tzinfo=timezone.utc)
        except ValueError:
            return
        self.decay((current - previous).total_seconds())

    def to_dict(self) -> dict[str, Any]:
        return {
            "mood": round(self.mood, 2),
            "affection": round(self.affection, 2),
            "saved_at": datetime.now(timezone.utc).isoformat(),
        }


def _bounded_number(value: Any, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(0.0, min(100.0, float(value)))
