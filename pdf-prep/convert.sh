#!/bin/bash
# One-shot service that converts PDF to text.
# cag-api waits for the "service_completed_successfully" condition.
# WARNING: bash is required; Debian /bin/sh (dash) does not understand `read -d`
# or `mapfile`. Such an error silently runs conversion with zero files, and cag-api
# then starts with an empty knowledge base.
set -eu

IN=${PDF_IN:-/pdf-in}
OUT=${TXT_OUT:-/txt-out}
ARCH=${PDF_ARCHIVE:-/archive}

mkdir -p "$OUT"

# The archive is also input: an already moved PDF is rediscovered if its converted
# text was lost (otherwise the "REDO..." branch would never run, because find only
# sees knowledge/, which is empty after conversion).
mapfile -d '' -t ARCH_PDFS < <(find "$ARCH" -type f -iname '*.pdf' -print0 2>/dev/null | LC_ALL=C sort -z)

# Filenames can contain spaces and other characters ("The Day Apple Turned..."),
# so the list is NUL-delimited: line-based iteration would split such names and
# run conversion with broken, misleading error messages.
# (The indexed source and archive each have separate lists that can contain tabs.)
mapfile -d '' -t IN_PDFS < <(find "$IN" -type f -iname '*.pdf' -print0 | LC_ALL=C sort -z)
PDFS=("${IN_PDFS[@]}" "${ARCH_PDFS[@]}")

if [ ${#PDFS[@]} -eq 0 ]; then
    echo "pdf-prep: nincs PDF itten: $IN"
fi

count=0
fail=0
skipped=0
for pdf in "${PDFS[@]}"; do
    rel=${pdf#"$IN"/}
    rel=${rel#"$ARCH"/}
    dst="$OUT/${rel%.*}.txt"
    archived="$ARCH/${rel}"

    # mv moves the source into the archive, so the archive is the source: the
    # checkpoint is timestamp-based. mv preserves the source mtime, so the archive
    # can NEVER be newer than the conversion (the previous cp -u version failed
    # because cp gave the copy a newer timestamp).
    # We also rediscover PDFs in the archive whose converted text was lost: the
    # archive is the source, so knowledge/ does not need to be touched.
    if [ -f "$archived" ]; then
        if [ -f "$dst" ] && [ "$(stat -c %Y "$dst")" -ge "$(stat -c %Y "$archived")" ] \
                && grep -q '^\[P[0-9]' "$dst"; then
            skipped=$((skipped + 1))
            echo "KIHAGY $rel (mar konvertalva: $dst)"
            continue
        fi
        echo "UJRA $rel (az archivumbol, mert a szoveg hianyzoik vagy ocsanyabb)"
        pdf="$archived"
    fi
    if ! mkdir -p "$(dirname "$dst")"; then
        echo "HIBA $rel: nem hozhato letre a celkonyvtar (UID problema? lasd AGENTS.md)" >&2
        exit 1
    fi
    # -layout preserves column and table layout. Do not suppress errors:
    # 2>/dev/null previously reported a permission failure as "scanned image".
    if python3 /usr/local/bin/convert_pdf.py "$pdf" "$dst" "$rel"; then
        if [ -s "$dst" ]; then
            count=$((count + 1))
            # Move it into the archive (mv, not cp), so the PDF is not stored twice.
            # Only after successful conversion: a failed PDF stays in knowledge/
            # so it can be retried after the error is fixed.
            mkdir -p "$(dirname "$archived")"
            [ "$pdf" = "$archived" ] || mv "$pdf" "$archived"
            echo "OK   $rel -> ${rel%.*}.txt (archiválva: ${rel})"
        else
            # Conversion was possible, but there is no text: the PDF is empty or image-only.
            fail=$((fail + 1))
            rm -f "$dst"
            echo "SKIP $rel (üres szöveg: szkennelt vagy csak kepet tartalmazo PDF, ahhoz OCR kell)" >&2
        fi
    else
        fail=$((fail + 1))
        rm -f "$dst"
        echo "SKIP $rel (a fenti pdftotext hiba okat kell nezni: titkos/serult PDF, vagy nem irhato a $OUT)" >&2
    fi
done

# Converted text goes to txt-out, the original PDF goes to the archive (mv), so
# cag-api never sees a binary and each PDF exists only once on disk.

echo "pdf-prep: kesz ($count konvertalva, $skipped kihagyva, $fail hibas)"
# If PDFs exist but none can be converted, that is an error: cag-api must not start
# with an empty knowledge base.
[ "$fail" -gt 0 ] && [ "$count" -eq 0 ] && exit 1
exit 0
