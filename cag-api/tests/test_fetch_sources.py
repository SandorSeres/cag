"""Regression test for URL-list isolation during PDF conversion."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / "fetch-sources.sh"

CURL = """#!/usr/bin/env python3
from pathlib import Path
import sys
args = sys.argv[1:]
url = args[-1]
output = Path(args[args.index("--output") + 1])
if url.endswith(".pdf"):
    output.write_bytes(b"%PDF-1.4 fake test PDF")
    print("application/pdf")
else:
    output.write_text("# Test document\\n")
    print("text/markdown")
print(url, end="")
"""

DOCKER = """#!/usr/bin/env python3
from pathlib import Path
import sys
# Simulate Compose attaching the child to its caller's stdin.
sys.stdin.read()
args = sys.argv[1:]
settings = dict(arg.split("=", 1) for arg in args if arg.startswith(("PDF_IN=", "TXT_OUT=", "PDF_ARCHIVE=")))
root = Path.cwd()
source = root / settings["PDF_IN"].removeprefix("/merge/")
target = root / settings["TXT_OUT"].removeprefix("/merge/")
archive = root / settings["PDF_ARCHIVE"].removeprefix("/merge/")
for pdf in source.glob("*.pdf"):
    (target / (pdf.stem + ".txt")).write_text("[P01] Test text\\n")
    pdf.rename(archive / pdf.name)
"""


class FetchSourcesTests(unittest.TestCase):
    def test_pdf_conversion_does_not_consume_remaining_url_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            shutil.copyfile(SCRIPT, root / SCRIPT.name)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            for name, content in (("curl", CURL), ("docker", DOCKER)):
                path = bin_dir / name
                path.write_text(content, encoding="utf-8")
                path.chmod(0o755)
            (root / "knowledge-bases.json").write_text(json.dumps([
                {"id": "test", "knowledge_dir": "/merge/knowledge-test"}
            ]), encoding="utf-8")
            (root / "urls.txt").write_text(
                "# Three sources, last row without newline\n"
                "First | https://example.test/first.pdf\n"
                "Second | https://example.test/second.pdf\n"
                "Third | https://example.test/third.md",
                encoding="utf-8",
            )
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith("FETCH_") and k != "CAG_KNOWLEDGE_BASES"}
            env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]
            command = ["bash", str(root / SCRIPT.name), "--knowledge-base",
                       "test", "--no-restart", str(root / "urls.txt")]
            for downloaded, skipped in ((3, 0), (0, 3)):
                result = subprocess.run(command, cwd=root, env=env,
                                        stdin=subprocess.DEVNULL,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(f"Kész: {downloaded} letöltve/konvertálva, "
                              f"{skipped} kihagyva, 0 hibás.", result.stdout)
                self.assertEqual(
                    sorted(p.name for p in (root / "knowledge-test").iterdir()
                           if p.suffix in {".txt", ".md"}),
                    ["first.txt", "second.txt", "third.md"],
                )


if __name__ == "__main__":
    unittest.main()
