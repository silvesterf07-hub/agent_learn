from __future__ import annotations

import re
from pathlib import Path

import yaml


class SkillRegistry:
    def __init__(self, roots: list[Path]):
        self.roots = roots
        self.skills: dict[str, dict] = {}

    def scan(self) -> None:
        self.skills.clear()
        for root in self.roots:
            if not root.exists():
                continue
            for manifest in sorted(root.rglob("SKILL.md")):
                raw = manifest.read_text(encoding="utf-8")
                meta, body = self._parse(raw)
                name = str(meta.get("name") or manifest.parent.name)
                description = str(
                    meta.get("description")
                    or self._first_heading(body)
                    or "No description"
                )
                self.skills[name] = {
                    "name": name,
                    "description": description,
                    "path": str(manifest),
                    "content": raw,
                }

    def catalog(self) -> str:
        if not self.skills:
            return "(no skills found)"
        return "\n".join(
            f"- {skill['name']}: {skill['description']}"
            for skill in self.skills.values()
        )

    def load(self, name: str) -> str:
        skill = self.skills.get(name)
        if not skill:
            available = ", ".join(self.skills.keys()) or "(none)"
            return f"Skill not found: {name}. Available: {available}"
        return str(skill["content"])

    @staticmethod
    def _parse(raw: str) -> tuple[dict, str]:
        if raw.startswith("---"):
            parts = raw.split("---", 2)
            if len(parts) >= 3:
                try:
                    meta = yaml.safe_load(parts[1]) or {}
                except yaml.YAMLError:
                    meta = {}
                return meta if isinstance(meta, dict) else {}, parts[2].strip()
        return {}, raw

    @staticmethod
    def _first_heading(body: str) -> str:
        match = re.search(r"^#\s+(.+)$", body, flags=re.MULTILINE)
        return match.group(1).strip() if match else ""
