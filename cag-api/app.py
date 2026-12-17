import os, glob, httpx
import subprocess
import sys

import tiktoken
from fastapi import FastAPI
from pydantic import BaseModel

LLM = os.environ["LLM_URL"]
KDIR = os.environ["KNOWLEDGE_DIR"]

# A mergerol: a cag-api Dockerfile-ja csak az app.py-t masolja be, ezert a merge.py
# kulon read-only mounton jon (a compose a repo gyokeret /merge-re). Ha lemaradna,
# a gateway egy forrassal is elindul, csak kevesebb tudassal.
MERGE = os.environ.get("MERGE_SCRIPT", "/merge/merge-knowledge.py")
MERGE_SOURCES = [s for s in os.environ.get("MERGE_SOURCES", "").split(":") if s]

# Corpus meretenek felso korlata. A teljes tudasmnyag minden keresnel a prompt eleje
# megy, igy a meret nem a context ablakot (262144 token) jelenti, hanem a keres valasz
# idejet: egy slotos szerveren a prompt feldolgozasa sorban all.
# Merve a shared-localon: 39k token ~20s, 78k ~38s, 157k ~80s.
KNOWLEDGE_MAX_TOKENS = int(os.environ.get("KNOWLEDGE_MAX_TOKENS", "100000"))

# A shared-local tokenizeret a tiktoken o200k_base 1.00x-ra adja (merve: 36987 szerver
# vs 36824 tiktoken a teljes corpuson). A cl100k 1.19x, a gpt2 1.52x — azok nem kellenek.
_ENC = tiktoken.get_encoding("o200k_base")

if MERGE_SOURCES and os.path.exists(MERGE):
    subprocess.run([sys.executable, MERGE, KDIR, *MERGE_SOURCES], check=True)
elif MERGE_SOURCES:
    print(f"FIGYELEM: merge szkript nem talalhato: {MERGE}", file=sys.stderr)

def load_knowledge():
    parts = []
    for p in sorted(glob.glob(f"{KDIR}/**/*.md", recursive=True) +
                    glob.glob(f"{KDIR}/**/*.txt", recursive=True)):
        parts.append(f"### {os.path.relpath(p, KDIR)}\n{open(p, encoding='utf-8').read()}")
    return "\n\n".join(parts)

def est_tokens(text):
    """Valodi tokenmeres a shared-local tokenizerenek megfelelo kodollessel.

    A regibb 2.26 karakter/token becsles a PDF szovegen 2.4x-syre tulbecsult, a
    teljes corpuson 1.52x-syre: a korlat tul koran szolalt volna. A kodoles a
    special tokenek nelkuli szovegre szolgal; a chatml wrapper (im_start/im_end)
    kulon jonnek, azokat a + overhead fedi lent."""
    return len(_ENC.encode(text, disallowed_special=()))

# A prefix mindig bájra azonos legyen, különben nincs cache találat
SYSTEM = ("Csak az alábbi tudásanyag alapján válaszolj.\n\n"
          "=== TUDÁSANYAG ===\n" + load_knowledge())

# A wrapper: minden uzenet im_start/im_end keretben jon (merve: ~5 token/uizenet),
# ez a szoveg kodolesen kivul esik, mert a tiktoken a special tokeneket nem ismeri fol.
CHATML_OVERHEAD_TOKENS = 20

KNOWLEDGE_TOKENS = est_tokens(SYSTEM) + CHATML_OVERHEAD_TOKENS
KNOWLEDGE_OVERFLOW = KNOWLEDGE_TOKENS - KNOWLEDGE_MAX_TOKENS

if KNOWLEDGE_OVERFLOW > 0:
    print(
        f"FIGYELEM: a tudásanyag kb. {KNOWLEDGE_TOKENS} token, a korlat {KNOWLEDGE_MAX_TOKENS}. "
        f"Kb. {KNOWLEDGE_OVERFLOW} tokennyivel tul grande. A valasz minoseg es a prefix cache "
        f"teljesule romlik: szedj szet a {KDIR} konyvtarat (kevesebb PDF/torzs szoveg), "
        f"vagy emeld a KNOWLEDGE_MAX_TOKENS erteket, ha a modell ablaga birja.",
        file=sys.stderr)

app = FastAPI()
client = httpx.AsyncClient(timeout=300)

class Q(BaseModel):
    question: str

@app.get("/knowledge")
async def knowledge_status():
    """A corpus merete a korlathoz kepest. A felhasznaló innen tudja, hogy folcsere
    vagy szeteses szukseges."""
    return {"knowledge_dir": KDIR,
            "estimated_tokens": KNOWLEDGE_TOKENS,
            "max_tokens": KNOWLEDGE_MAX_TOKENS,
            "overflow_tokens": max(0, KNOWLEDGE_OVERFLOW),
            "too_large": KNOWLEDGE_OVERFLOW > 0}

# A shared-local a gondolatmenetet is a max_tokens keretebol fizeti: a szerver a
# thinking budget-t automatikusan a keret ~45%-ara allitja ("output cap 512 (answer-room
# auto)"), igy 512 tokennel a valasz ~250 tokennyi, es a valasz csendben felmarodik
# (finish_reason: length). Ket kulon koltsegkeret kell nekik.
MAX_TOKENS = int(os.environ.get("CAG_MAX_TOKENS", "4096"))
REASONING_EFFORT = os.environ.get("CAG_REASONING_EFFORT", "").strip()

async def ask(q: str, max_tokens=None):
    body = {
        "model": os.environ.get("LLM_MODEL", "shared-local"),
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": q}],
        "max_tokens": max_tokens or MAX_TOKENS, "temperature": 0.2}
    # "none": a gondolatmenet kikapcsolasa, igy a teljes keret a valasz. A kulcsot csak
    # akkor kuljuk, ha be volt allitva: ures ertekkel a szervertol fugoen mas viselkedik.
    if REASONING_EFFORT:
        body["reasoning_effort"] = REASONING_EFFORT
    r = await client.post(f"{LLM}/chat/completions", json=body)
    r.raise_for_status()
    return r.json()

@app.on_event("startup")
async def warmup():
    # max_tokens=1: a szerver a thinking budget-t ekkor ~0-ra allitja, igy a warmup
    # is egy valodi, teljes promptu keres marad, es a prefix cache is betelik.
    await ask("Szia", max_tokens=1)

@app.post("/ask")
async def ask_endpoint(q: Q):
    d = await ask(q.question)
    choice = d["choices"][0]
    # A length jelzi, hogy a valasz felmarodott: enelkul a felhasznalat csonka szoveget
    # kap, ami ep valasznek tunik.
    return {"answer": choice["message"]["content"],
            "finish_reason": choice.get("finish_reason"),
            "usage": d["usage"],
            # a korlat tullepese minden valaszban jelen van, ne csak a GET/-en
            "knowledge": {"estimated_tokens": KNOWLEDGE_TOKENS,
                          "max_tokens": KNOWLEDGE_MAX_TOKENS,
                          "too_large": KNOWLEDGE_OVERFLOW > 0}}
