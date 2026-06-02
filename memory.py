from __future__ import annotations

import json
import time
import uuid
from pathlib import Path


class MemoryStore:
    def __init__(self, memory_dir: Path):
        self.memory_dir = memory_dir

    def add(self, content: str, tags: list[str] | None = None) -> str:
        self.memory_dir.mkdir(parents=True, exist_ok=True)
        memory_id = f"mem_{uuid.uuid4().hex[:10]}"
        record = {
            "id": memory_id,
            "content": content.strip(),
            "tags": tags or [],
            "created_at": time.time(),
        }
        (self.memory_dir / f"{memory_id}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return memory_id

    def list(self) -> list[dict]:
        if not self.memory_dir.exists():
            return []
        records = []
        for path in sorted(self.memory_dir.glob("mem_*.json")):
            try:
                records.append(json.loads(path.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                continue
        return records

    def search(self, query: str, limit: int = 5) -> list[dict]:
        terms = [term.lower() for term in query.split() if term.strip()]
        if not terms:
            return self.list()[:limit]
        scored = []
        for record in self.list():
            haystack = " ".join(
                [record.get("content", ""), " ".join(record.get("tags", []))]
            ).lower()
            score = sum(1 for term in terms if term in haystack)
            if score:
                scored.append((score, record))
        scored.sort(key=lambda item: (-item[0], item[1].get("created_at", 0)))
        return [record for _, record in scored[:limit]]

    def render_relevant(self, query: str) -> str:
        records = self.search(query)
        if not records:
            return ""
        return "\n".join(f"- {item['content']}" for item in records)
