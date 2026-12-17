#!/usr/bin/env python3
"""Read-only forrasok egyesitese irhato nezett. Futtasa: merge.py <cel> <forras>...

A cag-api korabban csak egy read-only KNOWLEDGE_DIR-et latott. A PDF-eket egy kulon
kontener szovegge alakitja, igy most ket kulon read-only konyvtar van: a kezelt
.md/.txt forras es a konvertalt szoveg. A gateway globjai egy gyokeret varnek, ezert
ide egy egyesitett keplet nelkuli masolatot keszitunk.
"""
import os
import shutil
import sys
from pathlib import Path

dest = Path(sys.argv[1])
sources = [Path(p) for p in sys.argv[2:]]

# Csak szoveget engedunk a tudasmnyagba. A gateway a teljes tartalmat read_file-ol
# es bemásolja a promptba, ezert egy beszurt bináris (pl. PDF) a valaszba kerulne.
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
        # Ket forras azonos eleresi uton: a tovabbi forrasunk felulirta az elozot
        print(f"merge: FIGYELEM utkozes: {rel} forrasok: {', '.join(origins)}")
