#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
KNOWLEDGE_DIR=${FETCH_KNOWLEDGE_DIR:-$ROOT_DIR/knowledge}
TXT_DIR=${FETCH_TXT_DIR:-$ROOT_DIR/knowledge-txt}
PDF_ARCHIVE_DIR=${FETCH_PDF_ARCHIVE_DIR:-$ROOT_DIR/pdf-archive}
KB_CONFIG=${FETCH_KB_CONFIG:-$ROOT_DIR/knowledge-bases.json}
selected_kb=""
selected_kb_root=""

usage() {
    cat <<'EOF'
Használat: ./fetch-sources.sh [opciók] URL_LISTA

Az URL_LISTA soronként egy HTTP(S) URL-t, vagy `cím|URL` / `cím: URL` formátumot tartalmazhat.
A URL végén lévő `[8]`-szerű lábjegyzet-jelöléseket eltávolítja.
Alapértelmezett mód: inkrementális, meglévő fájlokat nem ír felül.

  --incremental   Csak a még nem létező forrásokat tölti le (alapértelmezett).
  --fresh         Törli a kiválasztott bázis forrás-, TXT- és archive-mappáit,
                  majd az URL-listából újra mindent letölt.
  --yes           A --fresh megerősítését kihagyja automatizáláshoz.
  --restart       Építés nélkül újraindítja a CAG-ot az új tudásbázissal.
  --no-restart    Csak letölt és konvertál, a konténert nem indítja újra.
  --knowledge-base ID
                  A forrásokat a megadott tudásbázis mappájába tölti.
                  A config a knowledge-bases.json vagy CAG_KNOWLEDGE_BASES.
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
        --knowledge-base|--kb)
            if [[ $# -lt 2 ]]; then
                echo "HIBA: a --knowledge-base opcióhoz ID kell." >&2
                exit 2
            fi
            selected_kb=$2
            shift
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

if [[ -n "$selected_kb" && -z "${CAG_KNOWLEDGE_BASES:-}" && -f "$KB_CONFIG" ]]; then
    export CAG_KNOWLEDGE_BASES="$(cat "$KB_CONFIG")"
fi

if [[ -n "$selected_kb" && "$selected_kb" != default ]]; then
    if [[ ! -f "$KB_CONFIG" && -z "${CAG_KNOWLEDGE_BASES:-}" ]]; then
        echo "HIBA: a knowledge-bases.json nem található, pedig --knowledge-base meg lett adva." >&2
        exit 2
    fi
    kb_root=$(python3 - "$selected_kb" "$KB_CONFIG" <<'PY'
import json
import os
import sys
from pathlib import Path

kb_id, config_path = sys.argv[1:]
try:
    raw = os.environ.get("CAG_KNOWLEDGE_BASES", "").strip()
    if raw:
        config = json.loads(raw)
    else:
        config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    if not isinstance(config, list):
        raise ValueError("a konfiguráció nem JSON lista")
    spec = next((item for item in config if isinstance(item, dict) and item.get("id") == kb_id), None)
    if spec is None:
        raise ValueError(f"ismeretlen tudásbázis: {kb_id}")
    knowledge_dir = spec.get("knowledge_dir", "")
    prefix = "/merge/"
    if not knowledge_dir.startswith(prefix) or len(knowledge_dir) <= len(prefix):
        raise ValueError("a knowledge_dir nem /merge/ alatti elérési út")
    relative = knowledge_dir[len(prefix):]
    if (relative.startswith("/") or not Path(relative).parts
            or ".." in Path(relative).parts):
        raise ValueError("érvénytelen knowledge_dir elérési út")
    print(relative)
except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
    print(f"HIBA: {exc}", file=sys.stderr)
    raise SystemExit(2)
PY
) || exit $?
    KNOWLEDGE_DIR="$ROOT_DIR/$kb_root"
    TXT_DIR="$KNOWLEDGE_DIR"
    selected_kb_root=$kb_root
    PDF_ARCHIVE_DIR="$ROOT_DIR/$kb_root-archive"
    echo "=> Tudásbázis: $selected_kb ($KNOWLEDGE_DIR)"
fi

mkdir -p "$KNOWLEDGE_DIR" "$TXT_DIR" "$PDF_ARCHIVE_DIR"

if [[ "$mode" == fresh ]]; then
    if [[ "$assume_yes" != true ]]; then
        printf 'FIGYELMEZTETÉS: a --fresh törli a kiválasztott bázis forrás-, TXT- és archive-mappáit. Folytatod? [y/N] '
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
    fresh_dirs=()
    for dir in "$KNOWLEDGE_DIR" "$TXT_DIR" "$PDF_ARCHIVE_DIR"; do
        duplicate=false
        for existing in "${fresh_dirs[@]}"; do
            if [[ "$dir" == "$existing" ]]; then
                duplicate=true
                break
            fi
        done
        if [[ "$duplicate" == false ]]; then
            fresh_dirs+=("$dir")
        fi
    done
    for dir in "${fresh_dirs[@]}"; do
        if [[ -d "$dir" ]]; then
            find "$dir" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
        fi
    done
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

cleanup_download() {
    rm -f -- "$raw_path" "$converted_path" "$sidecar_path" "$title_path"
    if [[ "$kind" == pdf && -n "$selected_kb_root" ]]; then
        rm -f -- "$PDF_ARCHIVE_DIR/$filename"
    fi
    if [[ -n "$converted_sidecar_path" ]]; then
        rm -f -- "$converted_sidecar_path"
    fi
}

convert_kb_pdf() {
    local relative_path=$1
    if [[ -z "$selected_kb_root" ]]; then
        return 0
    fi
    if ! command -v docker >/dev/null 2>&1; then
        echo "HIBA: a PDF-konverzióhoz a docker is szükséges." >&2
        return 1
    fi
    echo "=> PDF-konverzió [$selected_kb]: $relative_path"
    # Compose must not inherit the source-list stream in unattended runs.
    (cd "$ROOT_DIR" && docker compose run --rm --no-deps -T \
        -e PDF_IN="/merge/$selected_kb_root" \
        -e TXT_OUT="/merge/$selected_kb_root" \
        -e PDF_ARCHIVE="/merge/$selected_kb_root-archive" \
        pdf-prep </dev/null 3<&-)
}

downloaded=0
skipped=0
failed=0

# Read the URL list on its own descriptor; child commands may consume stdin.
while IFS= read -r -u 3 line || [[ -n "$line" ]]; do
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
    if [[ "$kind" == pdf && -n "$selected_kb_root" ]]; then
        if ! convert_kb_pdf "$filename"; then
            cleanup_download
            ((failed += 1))
            continue
        fi
        if [[ ! -s "$converted_path" ]]; then
            echo "HIBA: a PDF-konverzió nem hozott létre szöveget: $url" >&2
            cleanup_download
            ((failed += 1))
            continue
        fi
    fi
    if [[ "$kind" == html ]] && ! mv -- "$converted_temp" "$converted_path"; then
        cleanup_download
        echo "HIBA: a konvertált fájl nem menthető: $converted_path" >&2
        ((failed += 1))
        continue
    fi
    if ! write_url "$sidecar_path" "$url"; then
        cleanup_download
        ((failed += 1))
        continue
    fi
    if [[ -n "$converted_sidecar_path" ]] && ! write_url "$converted_sidecar_path" "$url"; then
        cleanup_download
        ((failed += 1))
        continue
    fi
    if ! write_title "$title_path" "$title"; then
        cleanup_download
        ((failed += 1))
        continue
    fi

    if [[ -n "$title" ]]; then
        echo "OK $title -> $filename"
    else
        echo "OK $url -> $filename"
    fi
    ((downloaded += 1))
done 3< "$url_list"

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

