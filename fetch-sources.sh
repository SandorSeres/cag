#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
KNOWLEDGE_DIR=${FETCH_KNOWLEDGE_DIR:-$ROOT_DIR/knowledge}
TXT_DIR=${FETCH_TXT_DIR:-$ROOT_DIR/knowledge-txt}
PDF_ARCHIVE_DIR=${FETCH_PDF_ARCHIVE_DIR:-$ROOT_DIR/pdf-archive}

usage() {
    cat <<'EOF'
Használat: ./fetch-sources.sh [opciók] URL_LISTA

Az URL_LISTA soronként egy HTTP(S) URL-t, vagy `cím|URL` / `cím: URL` formátumot tartalmazhat.
A URL végén lévő `[8]`-szerű lábjegyzet-jelöléseket eltávolítja.
Alapértelmezett mód: inkrementális, meglévő fájlokat nem ír felül.

  --incremental   Csak a még nem létező forrásokat tölti le (alapértelmezett).
  --fresh         Törli a knowledge/, knowledge-txt/ és pdf-archive/ tartalmát,
                  majd az URL-listából újra mindent letölt.
  --yes           A --fresh megerősítését kihagyja automatizáláshoz.
  --restart       Építés nélkül újraindítja a CAG-ot az új tudásbázissal.
  --no-restart    Csak letölt és konvertál, a konténert nem indítja újra.
  -h, --help      Ezt a súgót mutatja.

PDF, TXT, MD, HTML és HTM forrásokat támogat. A HTML-ből UTF-8 TXT készül.
Ha megadjuk a címet, az a forrásmegjelölésben is megjelenik.
EOF
}

mode=incremental
restart=false
assume_yes=false
url_list=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --incremental)
            mode=incremental
            ;;
        --fresh|--clean)
            mode=fresh
            ;;
        --yes)
            assume_yes=true
            ;;
        --restart)
            restart=true
            ;;
        --no-restart)
            restart=false
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        -*)
            echo "HIBA: ismeretlen opció: $1" >&2
            usage >&2
            exit 2
            ;;
        *)
            if [[ -n "$url_list" ]]; then
                echo "HIBA: több URL-lista is meg lett adva." >&2
                exit 2
            fi
            url_list=$1
            ;;
    esac
    shift
done

if [[ -z "$url_list" ]]; then
    usage >&2
    exit 2
fi
if [[ ! -f "$url_list" || ! -r "$url_list" ]]; then
    echo "HIBA: az URL-lista nem olvasható: $url_list" >&2
    exit 2
fi
if ! command -v curl >/dev/null 2>&1; then
    echo "HIBA: a curl nem érhető el." >&2
    exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
    echo "HIBA: a python3 nem érhető el." >&2
    exit 1
fi
if [[ "$restart" == true ]] && ! command -v docker >/dev/null 2>&1; then
    echo "HIBA: a docker nem érhető el, pedig a --restart aktív." >&2
    exit 1
fi

mkdir -p "$KNOWLEDGE_DIR" "$TXT_DIR" "$PDF_ARCHIVE_DIR"

if [[ "$mode" == fresh ]]; then
    if [[ "$assume_yes" != true ]]; then
        printf 'FIGYELMEZTETÉS: a --fresh törli a knowledge/, knowledge-txt/ és pdf-archive/ teljes tartalmát. Folytatod? [y/N] '
        confirmation=""
        read -r confirmation || true
        case "$confirmation" in
            y|Y|yes|YES|igen|IGEN)
                ;;
            *)
                echo "A művelet meg lett szakítva." >&2
                exit 1
                ;;
        esac
    fi
    find "$KNOWLEDGE_DIR" "$TXT_DIR" "$PDF_ARCHIVE_DIR" \
        -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
    echo "A forráskönyvtárak ki lettek üríve."
fi

work_dir=$(mktemp -d "${TMPDIR:-/tmp}/cag-fetch-sources.XXXXXX")
cleanup() {
    rm -rf -- "$work_dir"
}
trap cleanup EXIT

parse_source_line() {
    python3 - "$1" <<'PY'
import re
import sys
from urllib.parse import urlsplit

line = sys.argv[1].strip()
match = re.search(r"https?://[^\s]+", line)
if match is None:
    raise SystemExit("HIBA: nem található HTTP(S) URL a sorban.")

url = re.sub(r"(?:\[\d+\])+$", "", match.group(0))
parsed = urlsplit(url)
if parsed.scheme not in {"http", "https"} or not parsed.netloc:
    raise SystemExit("HIBA: érvénytelen HTTP(S) URL.")
if any(ord(character) < 32 or ord(character) == 127 for character in url):
    raise SystemExit("HIBA: vezérlő karakter az URL-ben.")

prefix = line[:match.start()].strip()
title = ""
if prefix:
    if prefix.endswith(":"):
        title = prefix[:-1].strip()
    elif prefix.endswith("|"):
        title = prefix[:-1].strip()
    else:
        raise SystemExit("HIBA: a cím és az URL közé `|` vagy `:` kell.")
title = " ".join(title.split())
if not title:
    title = "-"
print(title + "\x1f" + url)
PY
}

candidate_filename() {
    python3 - "$1" <<'PY'
import hashlib
import re
import sys
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

url = sys.argv[1]
parsed = urlsplit(url)
if parsed.scheme not in {"http", "https"} or not parsed.netloc:
    raise SystemExit("HIBA: csak HTTP(S) URL-ek megengedettek.")
if any(ord(character) < 32 or ord(character) == 127 for character in url):
    raise SystemExit("HIBA: vezérlő karakter az URL-ben.")

name = unquote(PurePosixPath(parsed.path).name)
name = re.sub(r"[\x00-\x1f\x7f/\\]", "_", name).strip().lstrip(".")
suffix = PurePosixPath(name).suffix.lower()
supported = {".pdf", ".txt", ".md", ".html", ".htm"}
if suffix in supported and name not in {"", ".", ".."}:
    stem = name[:-len(suffix)][:100].rstrip(" .") or "download"
    print(stem + suffix)
else:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
    print("download-" + digest)
PY
}

detect_download() {
    python3 - "$1" "$2" "$3" "$4" <<'PY'
import re
import sys
from pathlib import Path, PurePosixPath

candidate = sys.argv[1]
content_type = sys.argv[2].split(";", 1)[0].strip().lower()
download_path = Path(sys.argv[4])
with download_path.open("rb") as source_file:
    beginning = source_file.read(8192)

suffix = PurePosixPath(candidate).suffix.lower()
supported = {".pdf", ".txt", ".md", ".html", ".htm"}
if suffix not in supported:
    suffix = ""

html_sample = beginning.decode("latin-1", errors="ignore")
is_html = re.search(r"<(?:!doctype\s+html|html|head|body)\b", html_sample, re.I) is not None
if beginning.startswith(b"%PDF-") or content_type == "application/pdf":
    kind = "pdf"
elif content_type in {"text/html", "application/xhtml+xml"} or is_html:
    kind = "html"
elif suffix == ".pdf":
    kind = "pdf"
elif suffix in {".html", ".htm"}:
    kind = "html"
elif suffix == ".md" or content_type == "text/markdown":
    kind = "md"
elif suffix == ".txt" or content_type == "text/plain":
    kind = "txt"
else:
    raise SystemExit("HIBA: nem támogatott tartalomtípus: " + (content_type or "ismeretlen"))

extension = {"pdf": ".pdf", "html": ".html", "md": ".md", "txt": ".txt"}[kind]
if kind == "html" and suffix == ".htm":
    extension = ".htm"
if suffix:
    stem = candidate[:-len(suffix)][:100].rstrip(" .") or "download"
    filename = stem + extension
else:
    filename = candidate + extension
print(kind + "\t" + filename)
PY
}

html_to_text() {
    python3 - "$1" "$2" <<'PY'
import re
import sys
from html.parser import HTMLParser
from pathlib import Path


class TextExtractor(HTMLParser):
    block_tags = {
        "article", "aside", "blockquote", "body", "div", "footer", "h1", "h2",
        "h3", "h4", "h5", "h6", "header", "main", "nav", "ol", "p", "pre",
        "section", "table", "tr", "ul",
    }
    suppressed_tags = {"script", "style", "noscript", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.suppressed = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.suppressed_tags:
            self.suppressed += 1
            return
        if self.suppressed:
            return
        if tag == "br":
            self.parts.append("\n")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in {"td", "th"}:
            self.parts.append(" ")
        elif tag in self.block_tags:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.suppressed_tags and self.suppressed:
            self.suppressed -= 1
            return
        if self.suppressed:
            return
        if tag == "li" or tag in self.block_tags:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.suppressed:
            self.parts.append(data)


extractor = TextExtractor()
extractor.feed(Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace"))
extractor.close()
text = "".join(extractor.parts)
text = re.sub(r"[\t\f\v ]+", " ", text)
text = re.sub(r" *\n *", "\n", text)
text = re.sub(r"\n{3,}", "\n\n", text).strip()
if not text:
    raise SystemExit("HIBA: az HTML-ből nem kinyerhető szöveg.")
Path(sys.argv[2]).write_text(text + "\n", encoding="utf-8")
PY
}

source_exists() {
    local candidate=$1
    local stem=$candidate
    local extension=""
    if [[ "$candidate" == *.* ]]; then
        stem=${candidate%.*}
        extension=${candidate##*.}
    fi

    local paths=()
    if [[ -n "$extension" ]]; then
        paths+=("$KNOWLEDGE_DIR/$candidate" "$PDF_ARCHIVE_DIR/$candidate")
    else
        local suffix
        for suffix in pdf html htm txt md; do
            paths+=("$KNOWLEDGE_DIR/$candidate.$suffix" "$PDF_ARCHIVE_DIR/$candidate.$suffix")
        done
    fi
    paths+=("$KNOWLEDGE_DIR/$stem.txt" "$TXT_DIR/$stem.txt")

    local path
    for path in "${paths[@]}"; do
        if [[ -f "$path" ]]; then
            return 0
        fi
    done
    return 1
}

write_url() {
    local destination=$1
    local url=$2
    if [[ -e "$destination" ]]; then
        echo "HIBA: a cél már létezik: $destination" >&2
        return 1
    fi
    printf '%s\n' "$url" > "$destination"
}

write_title() {
    local destination=$1
    local title=$2
    if [[ "$title" == "-" || -z "$title" ]]; then
        return 0
    fi
    if [[ -e "$destination" ]]; then
        echo "HIBA: a cél már létezik: $destination" >&2
        return 1
    fi
    printf '%s\n' "$title" > "$destination"
}

downloaded=0
skipped=0
failed=0

while IFS= read -r line || [[ -n "$line" ]]; do
    line=${line%$'\r'}
    source_line=${line#"${line%%[![:space:]]*}"}
    source_line=${source_line%"${source_line##*[![:space:]]}"}
    if [[ -z "$source_line" || "$source_line" == \#* ]]; then
        continue
    fi

    if ! parsed_source=$(parse_source_line "$source_line"); then
        echo "HIBA: érvénytelen forrássor: $source_line" >&2
        ((failed += 1))
        continue
    fi
    IFS=$'\x1f' read -r title url <<< "$parsed_source"
    if [[ "$title" == "-" ]]; then
        title=""
    fi

    if ! candidate=$(candidate_filename "$url"); then
        echo "HIBA: érvénytelen URL: $url" >&2
        ((failed += 1))
        continue
    fi
    if source_exists "$candidate"; then
        echo "KIHAGY $url (már létezik: $candidate)"
        ((skipped += 1))
        continue
    fi

    temp_file="$work_dir/download"
    metadata_file="$work_dir/metadata"
    rm -f -- "$temp_file" "$metadata_file"
    if ! curl --fail --location --silent --show-error \
        --proto '=http,https' --proto-redir '=http,https' \
        --connect-timeout "${FETCH_CONNECT_TIMEOUT:-15}" \
        --max-time "${FETCH_TIMEOUT:-120}" \
        --retry "${FETCH_RETRIES:-3}" \
        --output "$temp_file" \
        --write-out '%{content_type}\n%{url_effective}' \
        "$url" > "$metadata_file"; then
        echo "HIBA: a letöltés sikertelen: $url" >&2
        ((failed += 1))
        continue
    fi

    mapfile -t metadata < "$metadata_file"
    content_type=${metadata[0]:-}
    final_url=${metadata[1]:-${metadata[0]:-}}
    if ! detection=$(detect_download "$candidate" "$content_type" "$final_url" "$temp_file"); then
        echo "HIBA: a letöltött tartalom nem azonosítható: $url" >&2
        ((failed += 1))
        continue
    fi
    IFS=$'\t' read -r kind filename <<< "$detection"
    stem=${filename%.*}

    case "$kind" in
        pdf)
            raw_path="$KNOWLEDGE_DIR/$filename"
            converted_path="$TXT_DIR/$stem.txt"
            sidecar_path="$KNOWLEDGE_DIR/$filename.url"
            converted_sidecar_path=""
            title_path="$KNOWLEDGE_DIR/$filename.title"
            ;;
        html)
            raw_path="$KNOWLEDGE_DIR/$filename"
            converted_path="$KNOWLEDGE_DIR/$stem.txt"
            sidecar_path="$KNOWLEDGE_DIR/$filename.url"
            converted_sidecar_path="$KNOWLEDGE_DIR/$stem.txt.url"
            title_path="$KNOWLEDGE_DIR/$filename.title"
            ;;
        txt|md)
            raw_path="$KNOWLEDGE_DIR/$filename"
            converted_path=$raw_path
            sidecar_path="$KNOWLEDGE_DIR/$filename.url"
            converted_sidecar_path=""
            title_path="$KNOWLEDGE_DIR/$filename.title"
            ;;
        *)
            echo "HIBA: ismeretlen tartalomtípus: $kind" >&2
            ((failed += 1))
            continue
            ;;
    esac

    if [[ -e "$raw_path" || -e "$converted_path" || -e "$sidecar_path" ||
          -e "$title_path" ||
          ( -n "$converted_sidecar_path" && -e "$converted_sidecar_path" ) ]]; then
        echo "KIHAGY $url (a cél már létezik: $filename)"
        ((skipped += 1))
        continue
    fi

    if [[ "$kind" == html ]]; then
        converted_temp="$work_dir/converted.txt"
        rm -f -- "$converted_temp"
        if ! html_to_text "$temp_file" "$converted_temp"; then
            echo "HIBA: a HTML-konverzió sikertelen: $url" >&2
            ((failed += 1))
            continue
        fi
    fi

    if ! mv -- "$temp_file" "$raw_path"; then
        echo "HIBA: a letöltött fájl nem menthető: $raw_path" >&2
        ((failed += 1))
        continue
    fi
    if [[ "$kind" == html ]] && ! mv -- "$converted_temp" "$converted_path"; then
        rm -f -- "$raw_path"
        echo "HIBA: a konvertált fájl nem menthető: $converted_path" >&2
        ((failed += 1))
        continue
    fi
    if ! write_url "$sidecar_path" "$url"; then
        rm -f -- "$raw_path"
        if [[ "$kind" == html ]]; then
            rm -f -- "$converted_path"
        fi
        ((failed += 1))
        continue
    fi
    if [[ -n "$converted_sidecar_path" ]] && ! write_url "$converted_sidecar_path" "$url"; then
        rm -f -- "$raw_path" "$converted_path" "$sidecar_path"
        ((failed += 1))
        continue
    fi
    if ! write_title "$title_path" "$title"; then
        rm -f -- "$raw_path" "$sidecar_path"
        if [[ "$kind" == html ]]; then
            rm -f -- "$converted_path" "$converted_sidecar_path"
        fi
        ((failed += 1))
        continue
    fi

    if [[ -n "$title" ]]; then
        echo "OK $title -> $filename"
    else
        echo "OK $url -> $filename"
    fi
    ((downloaded += 1))
done < "$url_list"

echo "Kész: $downloaded letöltve/konvertálva, $skipped kihagyva, $failed hibás."

if [[ "$restart" == true ]]; then
    echo "=> CAG frissítése építés nélkül"
    if ! (cd "$ROOT_DIR" && docker compose up -d --no-build --force-recreate pdf-prep knowledge-prep cag-api); then
        echo "HIBA: a CAG építés nélküli újraindítása sikertelen." >&2
        exit 1
    fi
else
    echo "A CAG frissítéséhez futtasd: docker compose up -d --no-build --force-recreate pdf-prep knowledge-prep cag-api"
fi

if ((failed > 0)); then
    exit 1
fi

