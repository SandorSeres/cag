#!/usr/bin/env python3
"""Merge read-only sources into a writable view. Usage: merge.py <dest> <source>...

The cag-api previously saw only one read-only KNOWLEDGE_DIR. PDFs are converted
by a separate container, so there are now two read-only directories: curated
.md/.txt sources and converted text. The gateway globs expect one root, so we
create a merged copy here without modifying the sources.
"""
import os
import shutil
import sys
from pathlib import Path

dest = Path(sys.argv[1])
sources = [Path(p) for p in sys.argv[2:]]

# Allow only text into the knowledge base. The gateway reads the full content
# and pastes it into the prompt, so an injected binary (for example, a PDF) would
# end up in the answer.
TEXT_SUFFIXES = {".md", ".txt"}

if dest.exists():
    shutil.rmtree(dest, ignore_errors=True)
dest.mkdir(parents=True, exist_ok=True)

copied = {}
skipped = []
for src in sources:
    if not src.is_dir():
        print(f"merge: kihagyva (nem konyvtar): {src}")
        continue
    for path in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = path.relative_to(src)
        if rel.name.startswith("."):
            continue
        if rel.suffix.lower() not in TEXT_SUFFIXES:
            skipped.append(str(rel))
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        copied.setdefault(str(rel), []).append(str(src))

print(f"merge: {len(copied)} fajl -> {dest}")
if skipped:
    print(f"merge: kihagyva {len(skipped)} nem szoveg fajl: {', '.join(sorted(skipped))}")
for rel, origins in sorted(copied.items()):
    if len(origins) > 1:
        # Two sources have the same relative path: a later source overwrote the earlier one.
        print(f"merge: FIGYELEM utkozes: {rel} forrasok: {', '.join(origins)}")
