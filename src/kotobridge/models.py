from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json


@dataclass(slots=True)
class TranslationEntry:
    entry_id: str
    file: str
    source: str
    target: str = ""
    context: str = ""
    speaker: str = ""
    status: str = "untranslated"
    locator: list[str | int] = field(default_factory=list)

    @classmethod
    def make(cls, file: str, locator: list[str | int], source: str, **kwargs):
        stable = json.dumps([file, locator, source], ensure_ascii=False, separators=(",", ":"))
        entry_id = hashlib.sha256(stable.encode("utf-8")).hexdigest()[:20]
        return cls(entry_id=entry_id, file=file, locator=locator, source=source, **kwargs)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict) -> "TranslationEntry":
        return cls(**value)
