"""Validation and default paths for the gateway's knowledge-base registry."""
import json
import os
import re
from pathlib import Path


def load_specs(knowledge_dir, review_dir, source_root):
    raw = os.getenv("CAG_KNOWLEDGE_BASES", "").strip()
    if not raw:
        return [{"id": "default", "name": "Alap tudásbázis",
                 "knowledge_dir": knowledge_dir, "review_dir": review_dir,
                 "source_root": source_root}]
    try:
        configured = json.loads(raw)
    except ValueError as exc:
        raise ValueError("CAG_KNOWLEDGE_BASES must be a JSON array") from exc
    if not isinstance(configured, list) or not 1 <= len(configured) <= 4:
        raise ValueError("CAG_KNOWLEDGE_BASES must contain between 1 and 4 knowledge bases")
    specs = []
    seen = set()
    for index, value in enumerate(configured):
        if not isinstance(value, dict):
            raise ValueError("Each knowledge base must be a JSON object")
        spec = dict(value)
        kb_id = spec.get("id") or ("default" if index == 0 else f"kb{index + 1}")
        if not isinstance(kb_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", kb_id):
            raise ValueError("Knowledge base ids must use letters, numbers, '_' or '-'")
        if kb_id in seen:
            raise ValueError(f"Duplicate knowledge base id: {kb_id}")
        seen.add(kb_id)
        spec["id"] = kb_id
        spec["name"] = spec.get("name") or kb_id
        spec["knowledge_dir"] = spec.get("knowledge_dir") or (knowledge_dir if index == 0 else None)
        if not spec["knowledge_dir"]:
            raise ValueError(f"Knowledge base {kb_id} needs knowledge_dir")
        for key in ("knowledge_dir", "review_dir", "source_root", "cache_dir"):
            if key in spec and spec[key] is not None and not isinstance(
                    spec[key], (str, os.PathLike)):
                raise ValueError(f"Knowledge base {kb_id} {key} must be a path string")
        if "review_dir" not in spec:
            spec["review_dir"] = (review_dir if index == 0 else
                                  str(Path(review_dir) / kb_id) if review_dir else None)
        spec.setdefault("source_root", source_root)
        cache_root = spec.get("cache_dir")
        if cache_root is None and index:
            cache_root = spec["review_dir"] or (str(Path(review_dir) / kb_id) if review_dir else None)
        if cache_root is not None:
            spec.setdefault("CAG_MAP_DIR", str(Path(cache_root) / "knowledge-map"))
            spec.setdefault("CAG_RELATION_DIR", str(Path(cache_root) / "relation-map"))
            spec.setdefault("CAG_DENOISE_DIR", str(Path(cache_root) / "semantic-denoise"))
        elif index:
            spec.setdefault("CAG_MAP_DIR", "")
            spec.setdefault("CAG_RELATION_DIR", "")
            spec.setdefault("CAG_DENOISE_DIR", "")
        for key, environment_key in {
                "knowledge_max_tokens": "KNOWLEDGE_MAX_TOKENS",
                "map_max_tokens": "CAG_MAP_MAX_TOKENS",
                "relation_max_tokens": "CAG_RELATION_MAX_TOKENS",
                "denoise_max_tokens": "CAG_DENOISE_MAX_TOKENS",
                "map_revision": "CAG_MAP_REVISION",
                "map_enabled": "CAG_KNOWLEDGE_MAP",
                "relation_enabled": "CAG_RELATION_MAP",
                "denoise_enabled": "CAG_SEMANTIC_DENOISE",
                "denoise_version": "CAG_DENOISE_VERSION"}.items():
            if key in spec:
                spec[environment_key] = spec.pop(key)
        specs.append(spec)
    return specs
