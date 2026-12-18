#!/bin/bash
# PDF -> szoveg konvertalaskent indulo egyszori szolgalat.
# A cag-api a "service_completed_successfully" feltetellel var ra.
# FIGYELEM: bash kell, a Debian /bin/sh (dash) nem ismeri a `read -d` es a
# `mapfile` ertelmet, es egy ilyen hiba a konverziot NEM hallgandoan 0 fajllal
# futja le, a cag-api pedig ures tudassal indul el.
set -eu

IN=${PDF_IN:-/pdf-in}
OUT=${TXT_OUT:-/txt-out}
ARCH=${PDF_ARCHIVE:-/archive}

mkdir -p "$OUT"

# Az archivum is bemenet: a mar atett PDF igy is felderul, ha a konvertalt szoveg
# el veszett (maskepp a "UJRA..." ag sose futna le, mert a find csak a knowledge/-ot
# latna, az pedig a konverzio utan ures).
mapfile -d '' -t ARCH_PDFS < <(find "$ARCH" -type f -iname '*.pdf' -print0 2>/dev/null | LC_ALL=C sort -z)

# A fajlnevek szokozt es mas egyeb karaktereket is tartalmazhatnak ("The Day Apple
# Turned..."), ezert a lista NULL karakterrel valasztott: a sor alapu valogatas ilyen
# neveket fel darabolna, es a konvercio osszetorve, felrevezeto hibaüzenetekkel futna.
# (Az indexelt forras es az archivum kulon listaja a fajlnevek tab-karakteret is birja.)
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

    # Az mv a forrast az archivumba teszi, ezert az archivum a forras: a checkpoint
    # az idobeleg. Az mv megtartja a forras mtime-jat, igy az archivum SOHA nem lehet
    # ujabb a konverzialanál (a korábbi cp -u-ás változat éppen ezen bukott el, mert a
    # cp a másolatnak frissebb időt adott).
    # Az archivumban levo, de a konvertaltfa el veszett PDF-et is elofazuk: az
    # archivum a forras, igy nem kell hozzanyulni a knowledge/-hoz.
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
    # -layout: az oszlop- es tabelazatelrendezest megtartja. A hibat ne nyeljuk el:
    # a 2>/dev/null a jogosadatlan irast "szkennelt kep"-kent kozolte volna.
    if python3 /usr/local/bin/convert_pdf.py "$pdf" "$dst" "$rel"; then
        if [ -s "$dst" ]; then
            count=$((count + 1))
            # Az archívumba áttesszük (mv, nem cp), hogy a PDF ne maradjon
            # kétszer a lemezen. Csak a成功的 konverzió után: a sikertelen
            # PDF a knowledge/-ban marad, hogy a hiba javítás után újra mehessen.
            mkdir -p "$(dirname "$archived")"
            [ "$pdf" = "$archived" ] || mv "$pdf" "$archived"
            echo "OK   $rel -> ${rel%.*}.txt (archiválva: ${rel})"
        else
            # Konvertalhato volt, de nincs szovege: ures vagy csupan kep a PDF.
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

# A konvertalt szoveg a txt-out-ba kerul, az eredeti PDF az archive-ba (mv), igy a
# cag-api soha nem lat binarist, es minden PDF egyszer van a lemezen.

echo "pdf-prep: kesz ($count konvertalva, $skipped kihagyva, $fail hibas)"
# Ha van PDF de egyik sem konvertalhato, az hiba: igy a cag-api nem indul ures tudassal.
[ "$fail" -gt 0 ] && [ "$count" -eq 0 ] && exit 1
exit 0
