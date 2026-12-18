# CAG — Context Augmented Generation

Kontextus-alapú kérdező: a `knowledge/` mappába dobott anyagok alapján válaszol, a **már futó**
`shared-local` modellt használva. Nem indít inference engine-t, és nem is tart modellt.

## Gyors kezdés

```bash
./start.sh      # LLM-ellenőrzés → PDF-konverzió → gateway, majd a corpus mérete
./stop.sh       # leállítás (a volume megmarad)
./logs.sh       # naplók; ./logs.sh --no-follow egy pillanatképet ad
```

A `shared-local` szervernek élnie kell a `:8013`-on, különben a `start.sh` elindulás nélkül
kilép. Kérdés:

```bash
curl -s localhost:8091/ask -H 'content-type: application/json' \
  -d '{"question":"Mit csinál az alkalmazás?"}'
```

## Secure Login gateway

A jelenlegi publikus elérés: **https://cag.code.hu**. A CAG a Secure Login
`cag` azonosítóval szerepel, és az `sseres` felhasználóhoz van hozzárendelve.
A bejelentkezett Secure Login sessionnel a
`https://ai.code.hu/applications/cag/launch` címen indítható.

| Beállítás | Érték |
| --- | --- |
| Nyilvános URL | `https://cag.code.hu` |
| Belső upstream | `http://cag-cag-api-1:8080` |
| Docker-hálózat | `cag_default` |

A CAG a `/knowledge` és `/ask/stream` gyökér absolute URL-jeit használja, ezért
saját hostnéven fut, nem a `research.code.hu/apps/cag` prefix alatt. A Caddy a
`cag_default` hálózaton éri el az upstream-et. A gateway újrakonfigurálása:

```bash
cd /Data/containers/secure-login
docker compose -f docker-compose.yaml -f compose.app-gateway.yaml \
  up -d --no-deps --force-recreate caddy
```

Helyi ellenőrzés hitelesítő süti nélkül (a várt válasz `401`):

```bash
curl -k --connect-to cag.code.hu:443:127.0.0.1:443 \
  -o /dev/null -w '%{http_code}\n' https://cag.code.hu/
```

A CAG API önmagában hitelesítés nélküli; a publikus hozzáférést a Secure Login
gatewaynek kell védenie.

## Tudásanyag

Dobj fájlokat a `knowledge/` mappába, majd futtasd újra a `./start.sh`-t:

- `.md` / `.txt` — közvetlenül a tudásanyag részévé válnak.
- `.pdf` — a `pdf-prep` kontener `pdftotext -layout`-tel szöveggé alakítja, az eredetit pedig
  átteszi a `pdf-archive/`-ba, így nem marad kétszer a lemezen. Az oldalakat rövid `[Pxx]`
  jelölésekkel látja el.

A `knowledge-txt/` (konvertált szöveg), `pdf-archive/` (archivált PDF-ek) és a belső
`knowledge-all/` mind generált, egyik sincs a gitben — csak a `knowledge/` a te helyi anyagod.
Friss clone ezért üres tudásanyaggal indul.

## API

| Végpont | Mit ad |
| --- | --- |
| `GET /` | chat UI (helyi közvetlen elérés; publikusan a Secure Login gatewayen keresztül) |
| `POST /ask` | `answer`, `sources`, `finish_reason`, `usage`, `knowledge` |
| `POST /ask/stream` | NDJSON: soronként egy JSON (`token`, `usage`, `done`, `sources`) |
| `GET /knowledge` | corpus mérete a korláthoz képest (`too_large`, `overflow_tokens`) |

## Forrásmegjelölés

A gateway minden dokumentumhoz stabil `[Dxxx]` azonosítót rendel. A PDF-oldalakhoz
`[Dxxx/Pxx]` hivatkozás tartozik; a Markdown és TXT fájloknál csak dokumentumszintű
`[Dxxx]` hivatkozás érhető el. A modell a hivatkozásokat a válaszában használja, a
gateway pedig ellenőrzi és kigyűjti őket. A `/ask` válasz `Források:` listát és
`sources` mezőt ad, a stream `done` eseménye szintén `sources` mezőt tartalmaz; a UI
listában jeleníti meg őket.

A `/ask/stream` nem SSE: a szerver a `data:` sorok közé `: keep-alive` kommenteket szúr,
amiket a gateway szűr ki, mielőtt továbbadná.

A `finish_reason` nem dísz: a `length` azt jelenti, hogy a válasz **felmaradt**.

## Beállítás

Mindegyik a `docker-compose.yml`-ben van, és a shellből felülírható:
`CAG_PORT=8095 KNOWLEDGE_MAX_TOKENS=60000 ./start.sh`

| Változó | Default | Miért kell |
| --- | --- | --- |
| `KNOWLEDGE_MAX_TOKENS` | automatikus | üresen a soft korlát a hard ablak 75%-a; értéket adva annak opcionális felső határaként működik |
| `CAG_MAX_TOKENS` | `4096` | válasz+gondolkodás közös kerete |
| `CAG_CONCURRENCY` | `2` (Compose) | a CAG párhuzamos LLM-kéréseinek száma; a modell `MAX_SEQS` értékét nem lépheti túl |
| `CAG_REASONING_EFFORT` | nincs alapértelmezett | opcionális, szerver/model-specifikus érték; üres vagy `none` = mező kihagyva |
| `CAG_PORT` | `8091` | host port (a `8080`-at az open-webui foglalja) |
| `LLM_URL` | `:8013` | az OpenAI-kompatibilis szerver |
| `CAG_UID`/`CAG_GID` | `1004` | a kontenerok futási joga (lásd `AGENTS.md`) |

A corpus méretét elsősorban a válaszido korlátozza, nem az ablak: a szerver egy slotos, így
30k token ~15 s, 109k ~60 s. Az induláskor a `start.sh` ki is írja a becsült időt.

A hard korlát a modell által jelentett kontextusablak és a `CAG_MAX_TOKENS` különbsége:
`modell_context − CAG_MAX_TOKENS`. Ezt a `/knowledge` `context_limit` mezője adja; a gateway
először a szerver `/health`, szükség esetén `/v1/models` válaszából olvassa ki.

A korlátok:

- **soft:** alapértelmezetten `hard × 0.75`; ha `KNOWLEDGE_MAX_TOKENS` értéket kap,
  akkor a beállított érték és a `hard × 0.75` közül a kisebbik — válaszidő/minőség;
- **figyelmeztetés:** a corpus eléri a soft korlát 85%-át (`warning_threshold`);
- **indítási tiltás:** a corpus eléri a hard korlát 90%-át (`startup_refusal_threshold`);
  ekkor a gateway hibaüzenettel kilép, és csökkenteni kell a tudásbázist.

A puha korlát túllépése figyelmeztetés, nem azonnali leállás; a hard korlát 90%-a felett viszont
a gateway nem indul el. Részletek: `AGENTS.md`.

A párhuzamos kérések emeléséhez a modell szerver `MAX_SEQS` értékét is át kell állítani
(a `nemo-spark` compose-jában), majd mindkét szolgáltatást újra kell indítani. A 2-es
érték az első biztonságos lépés; 3–4 csak megfelelő GPU-/KV-cache-tartalék és terheléses
teszt után javasolt.

## Felépítés

```
knowledge/  ──pdf-prep──▶  knowledge-txt/ + pdf-archive/
                              │
                    merge-knowledge.py (a gateway indulásakor)
                              ▼
                       knowledge-all/  ──▶  SYSTEM prompt  ──▶  shared-local
```

A `cag-api` csak azután indul, hogy a `pdf-prep` sikeresen leállt. Bővebben: `AGENTS.md`.
