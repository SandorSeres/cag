import subprocess
import sys
from pathlib import Path


def main():
    if len(sys.argv) != 4:
        print("usage: convert_pdf.py PDF OUTPUT RELATIVE_PATH", file=sys.stderr)
        return 2

    pdf_path, output_path, relative_path = sys.argv[1:]
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", pdf_path, "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        print(f"pdftotext nem indítható: {exc}", file=sys.stderr)
        return 1

    if result.returncode:
        sys.stderr.write(result.stderr)
        return result.returncode

    pages = []
    for page_number, text in enumerate(result.stdout.split("\f"), start=1):
        if not text.strip():
            continue
        pages.append(f"[P{page_number:02d}]\n{text.strip()}")

    if not pages:
        print(f"Nincs kinyerhető szöveg: {relative_path}", file=sys.stderr)
        return 1

    try:
        Path(output_path).write_text("\n\n".join(pages) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"A kimenet nem írható: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
