# Hierarchical Knowledge-Augmented CAG

*Cache-Augmented Generation with Hierarchical Knowledge Navigation.*

Kontextus-alapú kérdező: a `knowledge/` mappába dobott anyagok alapján válaszol, a **már futó**
`shared-local` modellt használva. Nem indít inference engine-t, és nem is tart modellt.

## Gyors kezdés

```bash
./start.sh      # LLM check → PDF conversion → gateway, then corpus size
./stop.sh       # stop (the volume is preserved)
./logs.sh       # logs; ./logs.sh --no-follow gives a snapshot
```

A parancsokat a projekt gyökérkönyvtárában (`/Data/containers/cag`) futtasd. A `start.sh`
ellenőrzi a `shared-local` modellt a `localhost:8013` címen, konvertálja a PDF-eket, majd
felépíti és elindítja a konténereket. A modellnek futnia kell, különben a script kilép.

### Kódmódosítás utáni újraépítés

Ha a gateway vagy a PDF-konverter kódját módosítottad, építsd újra az image-eket és
indítsd újra a konténereket:

```bash
docker compose build
docker compose up -d --no-build --force-recreate pdf-prep knowledge-prep cag-api
```

A `./start.sh` ugyan ezt elvégzi a modell-ellenőrzéssel és a korpusz kiírásával együtt.
A forráslista letöltéséhez és az új tudásbázis betöltéséhez **nem** kell image-t építeni;
használd a `--restart` opciót, ahogy lent olvasható.

### Meglévő tudásbázis kiegészítése

A meglévő dokumentumok megtartása mellett új fájlokat is tehetsz a `knowledge/` mappába,
majd futtathatod a `./start.sh`-t. URL-listából az inkrementális módot használd:

```bash
./fetch-sources.sh --incremental --restart urls.txt
```

Az alapértelmezett mód is inkrementális, ezért a `--incremental` elhagyható. A meglévő
forrásokat a script kihagyja és nem írja felül; csak az újakat tölti le. A `--restart`
építés nélkül konvertálja az új PDF-eket és újraindítja a CAG-ot.

Több tudásbázis esetén add meg a bázis azonosítóját. A `knowledge-bases.json`
alapértelmezetten beolvasásra kerül, így nem kell külön exportálnod a konfigurációt:

```bash
./fetch-sources.sh --knowledge-base ai-java --restart urls-java.txt
./fetch-sources.sh --knowledge-base ai-delphi --restart urls-delphi.txt
```

A `--kb` rövidítés is használható. Ha két bázist egyszerre szeretnél letölteni és csak
utána egyszer újraindítani, használd mindkét parancsnál a `--no-restart` opciót, majd
futtasd a `./start.sh`-t.

### Teljes újra inicializálás

Ha a teljes tudásbázist az URL-listában szereplő forrásokra szeretnéd cserélni:

```bash
./fetch-sources.sh --fresh --restart urls.txt
```

A `--fresh` **törli a kiválasztott bázis forrás-, TXT- és archive-mappáinak teljes tartalmát**.
Alapértelmezett bázisnál ez a `knowledge/`, `knowledge-txt/` és `pdf-archive/`; egy
`--knowledge-base` választásnál a megfelelő bázis mappái. Utána az URL-listából letölti
és konvertálja az új forrásokat. Előtte készíts biztonsági mentést. A parancs interaktívan
megerősítést kér; automatizált futtatáshoz add hozzá a `--yes` opciót:
`./fetch-sources.sh --fresh --yes --restart urls.txt`. A `review-data` kötetet (a
jóváhagyásokat és a dokumentumazonosítókat) a script nem törli.

## Felület

A kérdező és a tudáskezelő oldalon is választható magyar vagy angol felületnyelv, valamint
világos vagy sötét megjelenés. A beállítások a böngésző `localStorage`-ában maradnak meg.
A nyelvválasztó csak a felületet változtatja: a modell válasza továbbra is a kérdés nyelvén
készül, és a különböző nyelvű forrásokat együtt használja.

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

URL-listából is töltheted be a forrásokat. A lista egyszerű UTF-8 szövegfájl, soronként
egy forrással. Három alak elfogadott:

- `https://example.com/dokumentum.pdf` — csak az URL;
- `Cím|https://example.com/dokumentum.pdf` — a `|` választja el a címet az URL-től;
- `Cím: https://example.com/dokumentum.pdf` — a `:` választja el a címet az URL-től.

Hozz létre egy `urls.txt` fájlt a projektgyökérben. Példa a teljes tartalmára:

```text
# Megjegyzés: az üres sorokat és a # jellel kezdődő sorokat kihagyja.
Jókai Mór, Az arany ember|http://mek.oszk.hu/00600/00688/00688.pdf
Mikszáth Kálmán: http://mek.oszk.hu/00800/00898/00898.pdf[8]
https://example.com/kezirat.txt
```

A URL végén lévő `[8]`-szerű számozott lábjegyzet-jelöléseket a script eltávolítja.
Csak HTTP(S) URL-eket fogad el. A PDF, TXT, MD, HTML és HTM formátumokat támogatja;
a HTML-ből UTF-8 TXT készül. A letöltött forrás URL-jét a `<fájlnév>.url`, a megadott
címet a `<fájlnév>.title` mellékfájl tárolja, így a forráslista és a kattintható link
is a megadott értékeket használja.

A default bázisnál a `--restart` vagy a fenti manuális parancs futtatásakor a `pdf-prep`
konvertálja a PDF-et, az eredetit pedig a `pdf-archive/` mappába helyezi. A
`--knowledge-base ai-java` vagy `--knowledge-base ai-delphi` választásnál a PDF már a
letöltéskor konvertálódik a kiválasztott bázis mappájába, az eredeti pedig a
`knowledge-ai-java-archive/` vagy `knowledge-ai-delphi-archive/` mappába kerül. A
`--restart` építés nélkül újraindítja a CAG-ot. Ha nem adod meg, a letöltés után ezt
futtathatod kézzel:

```bash
docker compose up -d --no-build --force-recreate pdf-prep knowledge-prep cag-api
```

A `--no-restart` opció nem indítja újra a konténert. A default bázisnál a PDF-konverziót
akkor a későbbi `pdf-prep` futtatás végzi el; a kiválasztott nem default bázisnál a
letöltés során már elvégzi a PDF-konverziót is.

A `knowledge-txt/` (konvertált szöveg), `pdf-archive/` (archivált PDF-ek) és a belső
`knowledge-all/` mind generált, egyik sincs a gitben — csak a `knowledge/` a te helyi anyagod.
Friss clone ezért üres tudásanyaggal indul.

## API

| Végpont | Mit ad |
| --- | --- |
| `GET /` | chat UI (helyi közvetlen elérés; publikusan a Secure Login gatewayen keresztül) |
| `POST /ask` | `answer`, `sources`, `finish_reason`, `usage`, `knowledge` |
| `POST /ask/stream` | NDJSON: soronként egy JSON (`token`, `usage`, `done`, `answer`, `sources`) |
| `POST /answer/export` | PDF vagy DOCX a megadott `answer` Markdown szövegből; JSON mezők: `answer`, `format` (`pdf` vagy `docx`) |
| `GET /knowledge` | corpus mérete a korláthoz képest (`too_large`, `overflow_tokens`) |

A chat felületen minden befejezett válasz alatt **PDF letöltése** és **DOCX letöltése**
gomb jelenik meg. A letöltés a végleges, forráslistát is tartalmazó választ exportálja;
a szerveren nem keletkezik mentett válaszfájl.

### Beszélgetés memória

A chat felület böngészőnként egy véletlen `conversation_id`-t tárol a `localStorage`-ban, és ezt
küldi el az `/ask` és `/ask/stream` kérésekben. A gateway a process memóriájában beszélgetésenként
legfeljebb 3 sikeres kérdés–válasz párt tart meg; a következő kérésben ezek a változatlan `SYSTEM`
üzenet után, az aktuális kérdés előtt kerülnek a modellhívásba. Az azonosító nélküli API-kérések
továbbra is önállóak maradnak. A forráslista nem kerül a tárolt történetbe. A memória
konténer-újraindításkor törlődik, és maximum 128 beszélgetést tárol; a tudásbázist, a katalógust
és a jóváhagyott javításokat tartalmazó `SYSTEM` prefix byte-onként változatlan marad.

## Forrásmegjelölés

A gateway minden dokumentumhoz stabil `[Dxxx]` azonosítót rendel. A PDF-oldalakhoz
`[Dxxx/Pxx]` hivatkozás tartozik; a Markdown és TXT fájloknál csak dokumentumszintű
`[Dxxx]` hivatkozás érhető el. A modell a hivatkozásokat a válaszában használja, a
gateway pedig ellenőrzi és kigyűjti őket. A `/ask` válasz `Források:` listát és
`sources` mezőt ad, a stream `done` eseménye szintén `sources` mezőt tartalmaz; a UI
listában jeleníti meg őket. A stream `done.answer` mezője is tartalmazza a `Források:`
blokkot, a modell saját forrásrészét pedig a gateway hitelesített listára cseréli.

Az azonos dokumentum egymás utáni oldalait a gateway összevonja: például
`[D013/P114] [D013/P115] ... [D013/P134]` helyett `[D013/114-134]` jelenik meg.
Ha hiányzik egy oldal, a tartományokat külön jelöli, például
`[D013/114-115] [D013/P117]`. A stream `done` eseménye a normalizált `answer`
mezőt is adja, így a felület a végleges, összevont hivatkozásokat mutatja.

Az egyszerű könyvlista- és PDF-oldalszám-kérdéseket a gateway közvetlenül a hiteles
dokumentumkatalógusból válaszolja meg. Ha a kérés más feladatot is tartalmaz, vagy a
megfogalmazás bizonytalan, az `/ask` és az `/ask/stream` a teljes kérdést továbbítja
a modellnek. A gateway ilyenkor minden részkérdéshez külön választ és forrást kér.
A katalógusra vonatkozó emlékeztető a felhasználói üzenetbe kerül, így a közös
rendszerüzenet változatlan marad.

A `[Pxx]` jelölés PDF-oldalt jelöl, nem a
könyv nyomtatott oldalszámát; a katalógus oldalszáma a konvertált PDF utolsó oldaljele.

PDF-ből konvertált szövegnél a forráslistában az eredeti PDF relatív fájlneve jelenik meg,
ha nincs megadva `.title` metaadat. A `.title` fájl egy soros címet tartalmaz; ekkor a
forráslistában és a válasz `Források:` részében ez a cím látszik, és a `.url` alapján
kattintható link készül hozzá.
Ha az eredeti dokumentum nyilvános URL-je ismert, a `knowledge/` mappába helyezz el egy
`<eredeti fájlnév>.url` nevű fájlt, például `knowledge/business-values.pdf.url`. A fájl
egy HTTP(S) URL-t tartalmazzon egy sorban. A konverzió után is működik, mert a `.url`
fájl nem kerül át az archívumba. Már konvertált TXT-forrásnál a `knowledge-txt/`
mappában is elhelyezhető. Ha nincs ilyen metaadat, a rendszer nem találgat URL-t;
a forráslistában az eredeti fájlnév marad.
HTML-forrásnál a konvertált TXT az eredeti HTML nevével és URL-jével jelenik meg.

Példa a `knowledge/business-values.pdf.url` fájl tartalmára:

```text
https://example.com/ai-business-workspace.pdf
```

A `/ask/stream` nem SSE: a szerver a `data:` sorok közé `: keep-alive` kommenteket szúr,
amiket a gateway szűr ki, mielőtt továbbadná.

A `finish_reason` nem dísz: a `length` azt jelenti, hogy a válasz **felmaradt**.

### Basalt és a közös munkamenet-azonosító

Az NVIDIA DGX Sparkon futó helyi Basalt rendszerünkben a közös `x-session-id`
használatakor újraindítás után a motor minden kérdésnél újra feldolgozta a teljes
tudásanyagot. A fejléc kikapcsolása után ismét felhasználta a gyorsítótárazott
közös promptot. Ezért ennél a konfigurációnál hagyd meg a
`CAG_SESSION_AFFINITY=false` alapbeállítást.

Másik motor vagy verzió esetén azonos tudásanyaggal, előmelegítés után tegyél fel
több különböző kérdést mindkét beállítással. Hasonlítsd össze a gyorsítótárból
felhasznált prompttokenek számát és az első tokenig eltelt időt.

A gateway alapértelmezésben nem küld `x-session-id` fejlécet a modellnek.
A `CAG_SESSION_AFFINITY=true ./start.sh` paranccsal bekapcsolható az összehasonlító
méréshez. Ilyenkor az előmelegítés, a `/ask` és a `/ask/stream` ugyanazt a folyamat
indulásakor generált azonosítót használja. A gyorsítótár újrafelhasználása a motortól függ.
Visszaállítás: `CAG_SESSION_AFFINITY=false ./start.sh`. A környezeti változó
módosítását a `docker compose restart` önmagában nem érvényesíti.

### Megosztott Basalt több alkalmazáshoz

`./start.sh` alapértelmezésben `CAG_SHARED_SESSIONS=2` értéket állít be, ezért két
előmelegített, külön `x-session-id` munkamenetet használ. A `CAG_SHARED_SESSIONS=0 ./start.sh`
paranccsal visszakapcsolható a megosztott mód nélküli működés; ilyenkor nincs automatikus
munkamenet-fejléc, és a `CAG_CONCURRENCY` határozza meg a párhuzamos kéréseket. A Compose
közvetlen indításának alapértelmezése szintén 2 megosztott munkamenet.

| Indítás | Előmelegített Basalt-munkamenetek | Egyidejű CAG-kérések felső határa |
| --- | --- | --- |
| `./start.sh` | 2 | 2 |
| `./start.sh --shared` | 1 | 1 |
| `./start.sh --shared 2` | 2 | 2 |
| `./start.sh --shared 3` | 3 | 3 |
| `./start.sh --shared 4` | 4 | 4 |

A `--shared N` elsőbbséget élvez a `CAG_SESSION_AFFINITY` és a `CAG_CONCURRENCY`
értékével szemben. Induláskor a gateway párhuzamosan előmelegíti az N munkamenetet
ugyanazzal a tudásanyaggal. Mindegyik saját `x-session-id` azonosítót kap
(`vizsla-cag-1`, `vizsla-cag-2` stb.) és `x-session-conversations: 1` fejlécet küld.
Az `/ask` és az `/ask/stream` közösen használja a munkameneteket. Ha mind foglalt,
a következő kérés megvárja az első felszabadulót. Egy gateway-folyamattal használd,
mert a korlát folyamatonként érvényes, az azonosítók pedig rögzítettek.

A [Basalt 0.11.0 munkamenet-kezelése](https://github.com/jesdga95/basalt/blob/v0.11.0/docs/api.md)
nem garantál kizárólagos fizikai slotot vagy állandó cache-találatot. N legfeljebb
a ténylegesen rendelkezésre álló slotok száma legyen. A tudásanyag több példánya
növelheti a memóriaigényt és az indulási időt. A Basaltot nem kell újraindítani.
Visszaálláshoz futtasd a `./start.sh` parancsot kapcsoló nélkül.

Ellenőrzéshez futtasd a `curl -fsS localhost:8091/knowledge | jq '{shared_sessions, concurrency}'`
parancsot. A `--shared 2` esetén mindkét érték 2. Ezután két egyidejű kérdésnél
ellenőrizd a Basalt naplójában a slotokat és a `pp=.../...c` gyorsítótár-találatokat.

### Több tudásbázis

A `CAG_KNOWLEDGE_BASES` legfeljebb négy elemből álló JSON tömb. Az első elem a
default bázis; üres érték esetén a meglévő egybázisos beállítás marad érvényben.
A `knowledge_dir` a gateway által olvasott `.md`/`.txt` fa. A `review_dir` és a
`cache_dir` bázisonként elkülöníti a jóváhagyásokat, a hierarchikus térképet,
a relációs térképet és a denoise checkpointokat. A `merge_sources` a map-előkészítő
bemeneti fájljait jelöli; ha elmarad, a `knowledge_dir` használatos.

Példa (a repó a konténerben `/merge` alatt látható):

```bash
export CAG_KNOWLEDGE_BASES='[
  {"id":"scrum","name":"Scrum","knowledge_dir":"/knowledge-all"},
  {"id":"it","name":"IT tudás","knowledge_dir":"/merge/knowledge-it",
   "review_dir":"/review/it","cache_dir":"/review/it",
   "merge_sources":["/merge/knowledge-it"]}
]'
export CAG_SHARED_SESSIONS=4
./start.sh
```

A további bázisokhoz a `/merge` alatt vagy külön mountolt `.md`/`.txt` fákat adj meg.
A `fetch-sources.sh --knowledge-base ID` a bázis `knowledge_dir` `/merge/` alatti útját
a repó megfelelő helyi mappájához, a TXT-t pedig ugyanabba a fához írja. A PDF-ek
archivált változata a megfelelő `*-archive` mellékmappába kerül. A UI-ban egy single-select
választja ki a bázist, a választás a `localStorage`-ban marad. API-kérésben a
`knowledge_base` (vagy `knowledge_base_id`) mező adja meg az azonosítót. A
bázisonkénti jóváhagyási oldal `/kb/<id>/admin/knowledge`; a default oldal
változatlanul `/admin/knowledge`. Az admin felületen is külön tudásbázis-
választó van; a lista betöltése és a módosítások jóváhagyása a kiválasztott
bázis adminisztrátori kulcsával és adataival történik.

A fő UI és az admin felület választója ugyanazt a `cag.knowledgeBase`
`localStorage` értéket használja. Az admin választójának módosítása a megfelelő
bázisú oldalra navigál; a betöltött lista és minden jóváhagyás, visszavonás vagy
törlés csak ezt a bázist érinti. A fő UI-ban beküldött javítás szintén a
kérdés indításakor kiválasztott bázishoz tartozik.

Minden bázisnak saját `review_dir` adathalmaza van: `knowledge.db`
(javaslatok és döntések), `approved-knowledge.md` (jóváhagyott export) és `admin.key`.
Ezek nem oszthatók meg bázisok között. A jóváhagyás és a visszavonás csak a
következő gateway-indításkor kerül be a kiválasztott bázis promptjába; másik
bázis promptját nem módosítja.

Nem kell egy fájlba tudásbázisonkénti szekciókat írni. Készíts külön mappát
minden bázishoz, és abban tarthatod a saját `.md`/`.txt` fájljaidat. Például:

```bash
mkdir -p knowledge-scrum knowledge-it
printf '[P01]\nScrum tudás.\n' > knowledge-scrum/scrum.txt
printf '[P01]\nIT tudás.\n' > knowledge-it/it.txt
export CAG_KNOWLEDGE_BASES='[
  {"id":"scrum","name":"Scrum","knowledge_dir":"/merge/knowledge-scrum",
   "review_dir":"/review/scrum","cache_dir":"/review/scrum",
   "merge_sources":["/merge/knowledge-scrum"]},
  {"id":"it","name":"IT tudás","knowledge_dir":"/merge/knowledge-it",
   "review_dir":"/review/it","cache_dir":"/review/it",
   "merge_sources":["/merge/knowledge-it"]}
]'
export CAG_SHARED_SESSIONS=4
./start.sh
```

A `/merge` a repó gyökere a konténerekben, ezért a fenti mappák a gazdagépen
a `knowledge-scrum/` és `knowledge-it/` könyvtárak. A `knowledge_dir` a
gateway által olvasott fa, a `merge_sources` pedig a térképek előkészítésének
bemenete; mindkettőt a saját bázis mappájára állítsd. A meglévő `knowledge/`
alapbázis megtartásához az első elem maradhat `/knowledge-all` is.

Minden bázis két stabil logikai munkamenetet (`kb-<id>-1`, `kb-<id>-2`) használ.
Több bázis esetén `CAG_SHARED_SESSIONS=2–4` szükséges; két teljesen bemelegített
bázishoz `4` kell, az `./start.sh` alapértéke (`2`) ezért ilyenkor `4`-re állítandó.
Négy sloton legfeljebb két teljes bázis maradhat bent; a többi bázis visszatöltése
újra előfeldolgozást okozhat. A Basalt 0.11.0 nem ad explicit KV-cache mentés/
visszatöltés API-t, ezért a CAG a stabil munkamenet-azonosítókra és a Basalt
lemezes conversation-cache-re épít. Ahhoz a modell szerver konfigurációjában
be kell kapcsolni a `conversation-cache-disk-mib` és `conversation-cache-dir`
beállítást, és ellenőrizni kell a `/metrics` `conversation.disk_mib` értékét.
A CAG ezt a szerveroldali beállítást nem írja felül; disk cache nélkül a
bázisváltás hideg prefixfeldolgozással járhat.

## Beállítás

Mindegyik a `docker-compose.yml`-ben van, és a shellből felülírható:
`CAG_PORT=8095 KNOWLEDGE_MAX_TOKENS=60000 ./start.sh`

| Változó | Default | Miért kell |
| --- | --- | --- |
| `KNOWLEDGE_MAX_TOKENS` | automatikus | üresen a soft korlát a hard ablak 75%-a; értéket adva annak opcionális felső határaként működik |
| `CAG_MAX_TOKENS` | `8192` | válasz+gondolkodás közös kerete |
| `CAG_KNOWLEDGE_MAP` | `1` | `0`: a hierarchikus térkép előállítása és beillesztése kikapcsolva |
| `CAG_RELATION_MAP` | `1` | `0`: a szemantikus kapcsolati térkép előállítása és beillesztése kikapcsolva |
| `CAG_RELATION_MAX_TOKENS` | `20000` | a kapcsolati térkép további felső korlátja |
| `CAG_MAP_MAX_TOKENS` | `20000` | a térkép további felső korlátja |
| `CAG_MAP_REVISION` | `1` | mindkét térkép revíziója; növeld, ha az azonos néven kiszolgált modell változik |
| `CAG_SHARED_SESSIONS` | `2` (Compose és `start.sh`; közvetlen app `0`) | `0` kikapcsolja a megosztott módot; `1–4` előmelegített munkamenetet és ezzel együtt a párhuzamosságot állítja be |
| `CAG_KNOWLEDGE_BASES` | üres (egy default bázis) | legfeljebb 4 bázis JSON listája; lásd a fenti példát |
| `CAG_SESSION_AFFINITY` | `false` | `true` esetén közös `x-session-id` fejléc a modellhívásokon |
| `CAG_CONCURRENCY` | `2` (Compose; közvetlen app `1`) | megosztott módban a `CAG_SHARED_SESSIONS` felülírja; `0` esetén ez a párhuzamossági korlát |
| `CAG_REASONING_EFFORT` | `low` | szerver/model-specifikus érték; a shellben felülírható, `none` = mező kihagyva |
| `CAG_PORT` | `8091` | host port (a `8080`-at az open-webui foglalja) |
| `LLM_URL` | `:8013` | az OpenAI-kompatibilis szerver |
| `CAG_UID`/`CAG_GID` | `1004` | a kontenerok futási joga (lásd `AGENTS.md`) |

A korpusz mérete a hideg prefixfeldolgozás idejét és a szükséges KV-cache memóriát is növeli.
Egy korábbi egy-slotos kiszolgálón 30k token ~15 s, 109k ~60 s volt a hideg feldolgozás.
Az induláskor a `start.sh` becsült (nem mért) hideg időt ír ki. A jelenlegi 1M-es
DGX Spark konfiguráció mért melegcache-eredményeit lásd az A/B benchmarknál.

A modellnek küldött aktuális kérdés végén a gateway rövid válaszadási módszert
ad: a szándék, a hatókör és a teljességi igény azonosítását, a találatok
tartalmi ellenőrzését, valamint a tények és értelmezések elkülönítését kéri.
Ez nem külön LLM-hívás, nem módosítja a stabil rendszerpromptot vagy az eltárolt
beszélgetési előzményeket. Nem garantál teljes körű felismerést; a teljességet
csak igazolható esetben szabad állítani. A közvetlen katalógusválaszok változatlanok.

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
                    knowledge-prep → /review/knowledge-map
                              │
                    merge-knowledge.py (a gateway indulásakor)
                              ▼
                       knowledge-all/  ──▶  SYSTEM prompt  ──▶  shared-local
```

A `cag-api` csak a PDF-konverzió és a `knowledge-prep` térképépítés sikeres
befejezése után indul. Bővebben: `AGENTS.md`.

## Ellenőrzött tudás kipróbálása

A Compose indításakor létrejön a tartós `review-data` kötet. Az API a gazdagépen
alapból csak a 127.0.0.1 címen érhető el. A Caddy továbbra is közvetlenül a Docker-hálózaton
éri el. A korábbi közvetlen LAN-eléréshez a `CAG_BIND` állítható, de a kérdezés és
a javaslatküldés önmagában nincs hitelesítéshez kötve. Használd a Secure Login átjárót.

1. Indítsd el a rendszert a `./start.sh` paranccsal. A kulcsot csak a bíráló olvassa ki.
   ```bash
   docker compose exec -T cag-api cat /review/admin.key
   ```
2. Kérdezd meg, mi a tesztprojekt jelmondata. A válasz alatt válaszd a **Javítás vagy új ismeret**
   gombot. Példaállítás egy próbaadatbázishoz: „A Kékfenyő tesztprojekt jelmondata Zöld hold.”
   A kérdés és a válasz is bekerül az adatbázisba, csak beküldéskor. A bíráló ezeket
   a beküldőtől kapott, ellenőrizendő szövegként kezelje.
3. A **Tudáskezelés** oldalon (`/admin/knowledge`) írd be a kulcsot és a nevedet.
   Töltsd be a listát, nyisd meg a beküldés részleteit, ellenőrizd a forrást.
   Szerkeszd az állítást és hagyd jóvá vagy utasítsd el. A bíráló neve önbevallás,
   a közös kulcs nem igazolja az egyéni személyazonosságot. Csak közös használatra
   alkalmas, ellenőrzött tényt fogadj el. A jóváhagyott szöveg a rendszerüzenet része lesz.
4. Az **Aktiválásra vár** állapotú tétel már benne van az exportban.
   Ellenőrzés és aktiválás a következő parancsokkal:
   ```bash
   docker compose exec -T cag-api cat /review/approved-knowledge.md
   docker compose restart cag-api
   curl -fsS http://127.0.0.1:8091/knowledge
   ```
   A curl parancsot az előmelegítés után futtasd. Az `active_approved` mutatja az aktív
   tételek számát. Az újraindítás rövid leállást okoz. Egy már futó, változatlan
   konténernél a sima `docker compose up` nem feltétlenül indítja újra a folyamatot.
5. Kérdezz újra, és ellenőrizd a tételazonosítót (például `[M0001]`) a forráslistában.
   A gateway a hivatkozás létezését ellenőrzi. A szöveges állítás helyességét a bíráló ellenőrzi.
   Vond vissza a teszttételt és indítsd újra a gatewayt. Addig az előző állítás még aktív.

### Emberi jóváhagyású felülírás

A jóváhagyott `M` tétel alapértelmezésben **kiegészítő ismeret**. Ha a bíráló a
**Felülírandó forrás** mezőbe kifejezetten megad egy `Dxxx`, `Dxxx/Pxx` vagy `Mxxxx`
azonosítót, akkor az M tétel állítása felülírja a megnevezett forrás állítását. A
`Supersedes` mező nélkül nincs automatikus felülírás. A hivatkozott forrás az eredeti
dokumentumban továbbra is megmarad; a prompt szabálya határozza meg az elsőbbséget.
A válasz forráslistájában az ilyen tétel **emberi jóváhagyású felülírásként** látható.

A jóváhagyáskor a **Hatályosság** mezőbe ISO 8601 dátum vagy dátum-idő adható meg.
A dátum az adott nap kezdetét jelenti. Időzóna nélkül a rendszer budapesti idővel
számol, a megadott UTC-eltolást figyelembe veszi. A jövőbeli tétel **Még nem hatályos**
állapotú. A hatálybalépés után indítsd újra a gatewayt a `docker compose restart cag-api`
paranccsal. A futó rendszer promptja időközben változatlan marad.

### Tartós hivatkozások és frissítés

A Compose a `review-data` kötet SQLite-adatbázisában tartja nyilván a dokumentumok
relatív útját és sorszámát. Az első indítás az akkori névsort veszi alapul. Egy új
fájl vagy másik dokumentum törlése nem számozza át a meglévőket. Az átnevezett fájl
új azonosítót kap. Mentsd az adatbázist a dokumentumokkal együtt. A `REVIEW_DIR`
nélküli, bírálat nélküli futtatás továbbra is csak az aktuális névsort használja.

Beküldéskor és jóváhagyáskor a gateway ellenőrzi a dokumentumot, az oldalt vagy
a jóváhagyott M tételt. A D hivatkozás a teljes betöltött dokumentumszöveg
SHA-256 lenyomatához kötődik. Ha a szöveg bárhol változik, az érintett felülírás
és a rá épülő tételek kimaradnak a következő exportból és indításból.
Ugyanez érvényes hiányzó vagy visszavont célra és körkörös hivatkozásra.
A jövőbeli tételt felülíró javítás is megvárja az előzmény hatálybalépését.

**Frissítéskor** a régi adatbázis megmarad. A korábbi D felülírásokhoz nincs
ellenőrizhető verzió, így a rendszer ezeket is elkülöníti. A Tudáskezelés oldalon
szűrj a **Forrásellenőrzés szükséges** állapotra. Ellenőrizd az aktuális dokumentumot,
vond vissza a régi javítást, és küldd be újra a helyes hivatkozással. A régi függő
javaslatokat is újból be kell küldeni, ha ugyanazt a D hivatkozást kívánod megtartani.
A felülírás nélküli jóváhagyott ismereteket ez nem érinti.

A Markdown-export az alábbi formátumot használja:

```markdown
## [M0002]
Approved-By: Sándor
Approved-At: 2026-12-19 10:00:00
Supersedes: D001/P03
Effective-At: 2026-12-19
---
A jelzés ibolya.
```

Ha magát a forrásdokumentumot javítod, arra nincs szükség M tételre: a frissített
`D` forrás önmagában is a tudásanyag részévé válik. A jóváhagyott tételek és a
visszavonások csak a gateway újraindításakor lépnek életbe.

### Üzemeltetés

- A forrás a `/review/knowledge.db` SQLite-adatbázis. A döntések UTC-idővel naplózódnak.
  A jóváhagyás és a visszavonás atomi fájlcserével frissíti a Markdown-exportot.
  Induláskor a gateway ismét előállítja és beolvassa a fájlt. Kézi módosításai elvesznek.
  A kérdés, a modell válasza, az indoklás és a döntési előzmény nem kerül a promptba.
  A bíráló neve és a jóváhagyás ideje azonban igen, mert az export `Approved-By` és
  `Approved-At` mezői a modellnek átadott rendszerüzenet részei. Személyes vagy
  névtelen bírálat esetén ezt vedd figyelembe. A tételek az eredeti dokumentumok
  után kerülnek be, ezért az export nem változtatja meg a D-azonosítókat.
- A **Visszavonás** után a tétel a **Tudáskezelés** oldalon **Végleges törlés** gombbal
  is törölhető. Csak `revoked` állapotú tétel törölhető; a törlés a tételt és az összes
  döntési eseményét eltávolítja az SQLite-adatbázisból. A már futó prompt miatt a
  tényleges eltávolításhoz itt is gateway-újraindítás szükséges.
- Egyetlen gateway-folyamatot használj. A felülvizsgálat nem hívja a modellt.
  Ha az új tételekkel túl nagy lenne a prompt, indítsd `LOAD_APPROVED=0 ./start.sh`
  paranccsal, vond vissza a problémás tételeket, majd futtasd újra a `./start.sh`-t.
- A kötet érzékeny adatokat és az adminisztrátori kulcsot is tartalmazza. Készíts mentést,
  ne használd a `docker compose down -v` parancsot. Kulcscseréhez leállított gateway mellett
  töröld csak az admin.key fájlt a kötetből, újraindításkor új kulcs jön létre.
- Docker nélküli futtatáskor adj meg külön, privát `REVIEW_DIR` könyvtárat a repón és
  a korpuszon kívül. Ha nincs megadva, a jóváhagyási funkció ki van kapcsolva.
- Tesztek a repó gyökeréből, a gateway függőségei és pytest telepítése után:
  `python -m pytest -q cag-api/tests/test_review.py`. A modellhívások szimuláltak.

## Hierarchikus tudástérkép (alapértelmezett, master)

A `./start.sh` most három egymásra épülő lépést futtat:
`pdf-prep → knowledge-prep → cag-api`. Az első lépés változatlanul PDF-ből
szöveget állít elő; a második az eredeti, helyi szövegekhez navigációs
és szemantikus kapcsolati térképet készít (egymástól függetlenül kapcsolhatók); a harmadik változatlan forrásokat olvas be és előmelegíti
a teljes, új, fix rendszerpromptot.

- A `knowledge-prep` az 8013-as porton már futó helyi modellt használja.
  A szövegeket kb. 6000 tokenes, PDF-oldaljelöléseket megőrző blokkokra
  osztja. Blokkonként rövid tematikus címkéket és leírást generál.
  A dokumentum és az oldaltartomány az eredeti fájlból, nem a modelltől származik.
- A cache a `review-data` volume `/review/knowledge-map` könyvtárában
  található, külön a forrásoktól és az ember által jóváhagyott ismeretektől.
  A dokumentum és blokk SHA-256 lenyomata, a séma, a modellazonosító és a
  revízió alapján újrahasznosítja a változatlan eredményeket. A sikeres
  blokkok mentése atomi; megszakítás után a következő indítás folytatható.
  Megváltozott vagy törölt dokumentum régi térképe nem kerül a promptba.
  Sikeres építés után a nem használt generált checkpointok törlődnek; az eredeti
  források és a review adatbázis érintetlenek.
- A rendszerprompt elején rövid témajegyzék, a végén dokumentumonkénti
  oldaltartományos térkép áll. A teljes eredeti szöveg és dokumentumkatalógus
  megmarad. A generált leírás navigációs segédlet, nem hiteles forrás;
  a válasz bizonyítékait továbbra is az eredeti D/P- vagy jóváhagyott M-forrásra
  kell alapozni.
- A térkép legfeljebb `CAG_MAP_MAX_TOKENS` (alapból 20000), illetve a
  bázis méretének 5%-a (kis korpusznál legfeljebb 512 tokenes alsó
  térképkeret), és a hard limit 90%-os indítási küszöbe alatti szabad hely.
  A térkép elhagyása vagy részleges betöltése nem töröl forrásszöveget.
  A `/knowledge` válasz `base_knowledge_tokens` és `knowledge_map`
  mezője külön jelzi a méretet, indexelt dokumentumokat, blokkokat és
  ténylegesen betöltött blokkokat. Nem állítunk teljességet, ha ezek eltérnek.
- Kérdésenként nincs további LLM-hívás; a friss térkép miatt az első
  előmelegítés új prefixet tölt be. A következő kérdések azonos fix prefixet
  kapnak. A cache-hit arányt a konkrét Basalt motoron kell ellenőrizni.

Az első, nagy korpuszos térképépítés percekig vagy tovább tarthat.
A hierarchikus térkép építésének meghiúsulása leállítja az indulást, nem készít észrevétlenül
hiányos új indexet. A kapcsolati réteg egyes modellhiba miatt feldolgozhatatlan
blokkjai jelzett kihagyással kezelhetők; lásd alább. A következő indítás a
korábban elkészült blokkokat felhasználja.
Modellcsere esetén a `CAG_MAP_REVISION` értékét növeld (például
`CAG_MAP_REVISION=2 ./start.sh`), és később is használd ugyanazt a revíziót.
Az indítási várakozás a gateway előmelegítésére alapból 600 próbálkozás
(2 másodperc szünettel), felülírható a `CAG_STARTUP_ATTEMPTS` változóval.

```bash
./start.sh
docker compose logs -f knowledge-prep
curl -s localhost:8091/knowledge | python3 -m json.tool
```

### A két tudásréteg független beállítása

A master alapértelmezésben **mindkét réteget bekapcsolja** (mindkét kapcsoló értéke `1`).

| Konfiguráció | Hierarchikus | Szemantikus kapcsolati |
| --- | --- | --- |
| Teljes CAG (alapértelmezett) | 1 | 1 |
| Csak hierarchikus CAG | 1 | 0 |
| Csak szemantikus CAG | 0 | 1 |
| Egyszerű CAG | 0 | 0 |

```bash
./start.sh                                              # alapértelmezés: mindkettő
CAG_KNOWLEDGE_MAP=1 CAG_RELATION_MAP=1 ./start.sh         # explicit mindkettő
CAG_KNOWLEDGE_MAP=1 CAG_RELATION_MAP=0 ./start.sh         # csak hierarchikus
CAG_KNOWLEDGE_MAP=0 CAG_RELATION_MAP=1 ./start.sh         # csak szemantikus
CAG_KNOWLEDGE_MAP=0 CAG_RELATION_MAP=0 ./start.sh         # egyszerű CAG
```

Tartós konfigurációhoz a Compose projekt `.env` fájljában add meg a két
változót; az explicit shell-értékek felülírják azokat. Csak `0` és `1`
érték támogatott. Docker nélküli futtatáskor az adott cache-könyvtár
(`CAG_MAP_DIR`, illetve `CAG_RELATION_DIR`) megadása is szükséges.

Kikapcsolt rétegnél az offline előfeldolgozás és a promptba illesztés is
kimarad; meglévő checkpointjai nem törlődnek. Újbóli bekapcsoláskor a
változatlan blokkok újrahasználhatók. Mindegyik mód megtartja a teljes
eredeti tudásbázist, a forrásazonosítókat és a fix prefixet. Nincs
kérdésenkénti retrieval vagy többletmodellhívás. A konfigurációváltáshoz
újraindítás és az eltérő prefix előmelegítése szükséges. A `/knowledge`
válaszban a `knowledge_map.enabled` és `relation_map.enabled` mező jelzi
az effektív beállítást, a `tokens` mezők a ténylegesen beillesztett méretet.

A generált térkép nem oldja meg önmagában a szarkazmusfelismerést vagy
a hosszú kontextus pozíciófüggő hibáit. Ezeket a meglévő kérdéssorral
és független referencia-találatokkal kell mérni. Komplex többkörös harness nincs a CAG-ban: a tervezett VIZSLA AI integrációban
az AI-Dashboard feladata a feldolgozási stratégia, a több CAG-hívás és az ellenőrzés.
A CAG önálló alkalmazásként is működik.



## Helyi CAG A/B benchmark (térkép nélkül / térképpel)

A master egy folyamatban, ugyanabból a betöltött tudásból készíti el az eredeti (térkép nélküli baseline) és a
térképes prefixet az alapértelmezett benchmarkban (kapcsolati réteg nélkül). Mindkettőn azonos intent útmutatót, modellt, kérdéseket, válaszkeretet és temperature-t
használ; nincs beszélgetési előzmény. A baseline nem külön Git-checkout. Normál UI-hoz a
`CAG_KNOWLEDGE_MAP=0 CAG_RELATION_MAP=0 ./start.sh` mindkét réteget kikapcsolja.

**Feltételek:** a shared-local Basalt kiszolgáló támogassa a két egyidejű, különálló cache-munkamenetet
(legalább két slot; elegendő KV memória). A benchmark nem indít vagy konfigurál LLM-et.
Ne használj más klienssel párhuzamosan ugyanezt a modellt a mérés alatt.

```bash
./start.sh
./benchmark.sh --repeats 1   # 12 kérdés × 2, gyorsabb próba
./benchmark.sh               # 12 kérdés × 2 × 3, teljes mérés
```

A script átmenetileg leállítja a cag-api szolgáltatást, a modell futva marad; a gateway-t kilépéskor
visszaindítja. A normál gateway konfigurációja nem változik. A bench ugyanazt a két logikai Basalt
session-t használja fixen: base = vizsla-cag-1, map = vizsla-cag-2,
`x-session-conversations: 1`. A fizikai slot-számot az API nem igazolja; a két prefix egyidejű
újrahasználhatóságát két bemelegítő és négy váltott próbakéréssel ellenőrzi. Az alapértelmezett
elfogadási küszöb 98% szerver által jelentett cached/prompt token; hiányzó telemetria, hibás stream vagy
cache miss esetén a mérés leáll, a részeredmény megmarad. Egyedi küszöb: `--min-cache-hit 0.99`.
A `--continue-on-cache-miss` a tartalmi összevetéshez tovább fut, de az érvénytelen időméréseket
kizárja a statisztikából. A modell valós fizikai slot-kiosztását a Basalt naplóival ellenőrizheted.

A tesztsorrend AB/BA váltakozik. A helyi katalógusválaszok nem LLM-hívások, ezért külön jelöltek.
A TTFT az első generált reasoning vagy válasz-delta ideje, az első válaszszöveg ideje külön mező;
a teljes idő a stream lezárásáig tart. A bemelegítés és a próbák nem kerülnek az időstatisztikába.

Az eredmény a helyi, Gitből kizárt `benchmark-results/<UTC-futásazonosító>/` mappában van:
`config.json` (prefix-hash, session, paraméterek), `results.jsonl`, `results.csv`
(minden mérés, válasz, forrás, ellenőrzési szempont és üres manual_score), `summary.json` (mediánok,
érvényes mérések és csonka válaszok száma). A tartalmi igazságot nem pontozzuk automatikusan:
forrásellenőrzéssel adj 0 (hibás), 1 (részleges) vagy 2 (helyes) pontot válaszonként,
külön figyelve a hallucinációkra. A beépített kérdéssor a háromkönyves tesztből indul ki.
Más doménhez saját JSON-lista (id, question, expected) használható:
`./benchmark.sh --questions /merge/sajat-kerdesek.json --repeats 1`.
A kérdéslista ne tartalmazzon bizalmas adatot, ha Gitben követed.


### DGX Spark referenciaeredmény — 2026. december 28.

Helyi Basalt `shared-local`, 1 048 576 tokenes modellablak, válasz- és
gondolkodási keret 4096 token, reasoning effort `low`, temperature 0.2.
Három irodalmi mű, kb. 500k becsült bázistoken; a térkép 3/3 dokumentumot
és 92/92 blokkot fedett le, 17 627 becsült térképtokennel (~3,52% többlet).
A szerver saját tokenizálójával a promptméretek ettől eltérnek.

A három ismétléses mérés 72 választ (66 LLM-hívás, 6 helyi katalógusválasz)
tartalmazott, 34 perc 11 másodperc alatt; az összes LLM-hívás cache-valid,
streamhiba és csonkolás nélkül.

| Mutató (medián) | Baseline | Térképes |
| --- | ---: | ---: |
| Szerver prompt-tokenek | 508898 | 526754 |
| Cache-elt prompt-tokenek | 508611 | 526467 |
| Újrafeldolgozott tokenek | 287 | 287 |
| Cache-találat | 99,9436% | 99,9455% |
| TTFT | 1,212 s | 1,261 s |
| Első látható válasz | 20,78 s | 19,76 s |
| Teljes válaszidő | 31,03 s | 30,95 s |
| Generált tokenek | 1451 | 1514 |

A Basalt-napló a külön naplózott első futás során két külön fizikai slotot
mutatott (baseline s3, map s1); ez megfigyelés, nem állandó slot-hozzárendelés.
A térképes változat teljes válaszidejének mediánja 0,27%-kal rövidebb volt,
de ebből nem következik általános gyorsulás. A 66 LLM-hívásban az eredeti
prefix újrafelhasználása megmaradt.

A három ismétlés tartalmi ellenőrzése során volt javulás egyes távoli
szöveghelyek megtalálásában és szereplők felismerésében, de mindkét változat
tévedett összetett entitás-azonosításnál, fejezetsorrendnél és a szatíra
értelmezésénél. Általános minőségi fölény nem igazolt. Az eredmény csak erre
a modellre, korpuszra és beállításra vonatkozik; új doménhez új referenciateszt
szükséges. A masterbe integrálás oka a kis költségű, opcionális navigáció,
nem a hallucinációmentesség. A nyers helyi válaszok nem kerülnek Gitbe.

### Frissítés a master ágra

```bash
cd /Data/containers/cag
git fetch origin
git switch master
git pull --ff-only origin master
./start.sh
```

A `./start.sh` újraépíti és újraindítja a CAG stack konténereit, nem indítja
újra a külön futó modellszervert. A helyi forrásokat és a review/knowledge-map
volume-okat megtartja; változatlan tudásnál a térkép checkpointjai megmaradnak.

## Szemantikus kapcsolati térkép (alapértelmezett, master)

A szemantikus kapcsolati térkép offline entitás- és kapcsolatkinyerést
végez, a hierarchikus tudásnavigációtól függetlenül is használható. Nem GraphRAG és nem új
inference service: a teljes eredeti tudásbázis a fix prefixben marad, a
térkép a hierarchikus térkép után, annak hiányában az eredeti tudás után kerül a promptba. A cél a távoli
szöveghelyek közötti összefüggések megtalálásának javítása.

- A helyi LLM ugyanazokat a kb. 6000 tokenes, oldaljelöléseket megőrző blokkokat
  dolgozza fel, mint a tudástérkép. Név- és kapcsolatjelölteket kérünk
  szó szerinti forrásrészlettel, beleértve a névváltozatokat is.
- Az idézetnek (a szóközök és Unicode NFC normalizálása után) ténylegesen
  szerepelnie kell a blokkban, és tartalmaznia kell mindkét megnevezést.
  A hibás sorokat elvetjük. Ez **lexikai ellenőrzés**, nem szemantikai bizonyítás.
  A hivatkozás a valódi blokk oldaltartománya; nem kitalált oldalszám.
- A visszatérő névalakokat dokumentumokon át is csoportosítjuk, az egymástól
  távoli előfordulások prioritást kapnak. Az egyező név **nem bizonyított
  azonosság**; nincs automatikus alias-összevonás, következtetett él vagy
  tranzitív állítás. A térkép jelölt kapcsolatokat és navigációs pontokat ad.
- A cache külön `/review/relation-map` könyvtárban marad. Tartalomlenyomat,
  séma, modell és `CAG_MAP_REVISION` alapján újrahasználható, megszakítás
  után a kész blokkokat nem generáljuk újra. Modellhiba esetén a második
  próbálkozás tömörebb JSON-t kér, majd szükség esetén legfeljebb két
  szinten kisebb részleteken próbálja újra a kinyerést. A részleteket
  az eredeti blokkhoz rendeljük vissza, eredeti oldaltartománnyal és
  változatlan sor- és idézetellenőrzéssel. A blokkhatárok és a sikeres
  checkpointok aláírása változatlan.
  Ha ez is sikertelen, csak az érintett blokk kapcsolati és desztillált
  segédlete marad ki: a dokumentumszintű manifestben explicit üres
  fallback-jelölés szerepel, nem sikeres blokk-checkpoint. A teljes
  eredeti dokumentum és a hierarchikus térkép megmarad; a következő
  indítás újrapróbálja a hiányzó blokkot. A napló jelzi a dokumentumot,
  blokkot, a csonkolt/érvénytelen válasz vagy HTTP-hiba típusát, forrásszöveg
  vagy nyers modellválasz kiírása nélkül. I/O-hiba vagy elavult/hiányzó
  bemeneti réteg nem minősül sikeres előfeldolgozásnak.
- A renderelt térkép determinisztikus és csak restartkor változik.
  `CAG_RELATION_MAX_TOKENS` alapértelmezésben 20000, legfeljebb a bázis
  becsült tokenméretének 4%-a (kis korpusznál 512 tokenig), és a kontextus
  90%-os indítási határa alatti szabad hely is korlátozza. A tokenizálás
  becslés; a térkép nem szoríthatja ki az eredeti forrásokat.
- A `/knowledge` válasz `relation_map` mezője mutatja a lefedett dokumentumokat,
  blokkokat, visszatérő neveket, jelölt és ténylegesen beillesztett kapcsolatokat,
  elvetett sorokat, tokenméretet és keretet. A `fallback_blocks` és
  `fallback_locations` mező jelzi a kihagyott kapcsolati blokkokat akkor is,
  ha a nyers térképet a desztillált réteg helyettesíti. Az
  `indexed_documents` és `blocks` a jelzett kihagyásokat is magában
  foglalja; teljes kapcsolati lefedettséghez `fallback_blocks: 0` szükséges.
  A térkép nem új D/M forrás,
  nem módosítja a jóváhagyott ismeretek elsőbbségét.

### Telepítés és mérés

```bash
cd /Data/containers/cag
git fetch origin
git switch master
git pull --ff-only origin master
./start.sh
curl -s localhost:8091/knowledge | python3 -m json.tool
./benchmark.sh --comparison relations --repeats 1
```

Első induláskor minden új blokkhoz további helyi modellhívás szükséges;
ez hosszabb előkészítés lehet. Kövesd a `docker compose logs -f knowledge-prep`
naplót. Mindkét réteg Compose-ban alapból be van kapcsolva.
A kapcsolati réteg önállóan kikapcsolható: `CAG_RELATION_MAP=0 ./start.sh`.
A checkpointokat ez nem törli.

A `--comparison relations` mód két prefixet (hierarchikus térkép vs.
hierarchikus + kapcsolati térkép) és két logikai KV-munkamenetet használ,
nem három slotot. Minden mérés előtt mindkét prefix melegítése és váltott
cache-próbák futnak; a fizikai slotot a szervernapló mutatja, nem garantáljuk.
A kapcsolati és zajszűrési tesztek nem indulnak el, ha hiányos a
dokumentumszintű lefedettség vagy a nyers kapcsolati térképben fallback-blokk van.
A régi `./benchmark.sh` továbbra is az eredeti vs. hierarchikus prefixet
méri; a kapcsolati réteget egyik oldalhoz sem adja hozzá.
A `--comparison semantic` mód az eredeti vs. csak szemantikus prefixet méri.
A benchmark az összehasonlításhoz szükséges már előállított checkpointokat
olvassa be, nem készít új térképeket és nem változtatja meg a gateway
beállításait. Minden mód két logikai KV-munkamenetet használ.

```bash
./benchmark.sh --comparison hierarchy --repeats 3  # egyszerű vs. hierarchikus
./benchmark.sh --comparison relations --repeats 3  # hierarchikus vs. mindkettő
./benchmark.sh --comparison semantic --repeats 3   # egyszerű vs. csak szemantikus
```

Az új kérdések
(`benchmark-relations.json`) távoli szöveghelyek, névváltozatok,
időrendi összefüggések, művek közötti különbségek és hamis előfeltevések
tesztjei. Ha a jelenlegi 3 művel mérsz, a korábbi kérdéseket is használhatod:
`./benchmark.sh --comparison relations --questions /app/benchmark-questions.json --repeats 3`.

A válaszpontossághoz kézi forrásellenőrzés szükséges: külön pontozd az
entitásazonosságot, a távoli bizonyítékok lefedettségét, a kapcsolat
helyességét és a hamis kapcsolatok elutasítását. A cache-mutatók nem
pontossági mutatók. A 2026. december 28-i DGX Spark mérés 9 kapcsolati kérdés három
ismétlését tartalmazta (54 érvényes LLM-kérés, 0 hiba, 0 csonkolás):

| Medián mutató | Hierarchikus | Hierarchikus + kapcsolati |
| --- | ---: | ---: |
| Prompt token | 526 768 | 540 135 |
| Cache hit | 99,9429% | 99,9443% |
| Újra feldolgozott token | 301 | 301 |
| TTFT | 1,262 s | 1,315 s |
| Első látható válasz | 21,18 s | 22,02 s |
| Teljes idő | 36,17 s | 38,98 s |

A kapcsolati réteg 13 367 prompttokennel (+2,54%) növelte a prefixet,
miközben a meleg KV-cache megmaradt. Egy célzott visszatérési/azonossági
kérdéscsoport kézi értékelésében a helyes felismerés 3/9-ről 8/9-re nőtt;
ez nem általános pontossági mérőszám. A téves következtetések nem szűntek
meg. Egyetlen korpuszon és modellen mértünk; a csak szemantikus módot még
nem mértük Sparkon.

## Szemantikus zajszűrés (V3 alapértelmezés)

Az alábbi V2-mechanizmusra épül a szakasz végén leírt, alapértelmezett V3.

A szemantikus zajszűrés a meglévő kapcsolati térkép után egy második,
offline forrásalapú felülvizsgálati lépést ad. A cél **nem a tömörítés**, hanem
a szemantikailag hasznos, kevésbé zajos navigáció. A nyers gráfszerű jelöltek
helyett természetes nyelvű állításjelöltek kerülnek a prefixbe. A nyers réteg
nem kerül melléjük, mert az visszahozná az elvetett zajt.

- Blokkonként a helyi `shared-local` modell az eredeti kb. 6000 tokenes
  szöveget és a nyers kapcsolat-/névjelölteket együtt kapja meg. Ha aktív
  a hierarchikus réteg, az azonos forráslenyomathoz és oldaltartományhoz
  tartozó hierarchikus témák és összefoglaló is bekerülnek, valamint
  legfeljebb négy, név- vagy témaegyezés alapján rangsorolt távolabbi
  bejegyzés ugyanabból a dokumentumból. A cél a hierarchikus összefoglaló
  **kiegészítése**, nem annak megismétlése. A fontos, pontosabb vagy
  távoli kapcsolatot segítő ismétlések megmaradhatnak: a hierarchikus
  térkép is hiányos vagy keret miatt csonka lehet. Ki kell szűrnie a
  jelentéktelen, hibás és félreérthető jelölteket, a tulajdonságokat
  természetes nyelven kell megfogalmaznia; a tagadás, bizonytalanság,
  feltételek és szerepek megőrzése kötelező. Nincs elvárt tömörítési arány.
- Minden állításhoz szó szerinti, az **aktuális eredeti blokkban**
  megtalálható bizonyítékrészlet szükséges. A nyers jelöltazonosító
  felülvizsgálatkor kötelező. Hierarchikus módban a modell új, fontos,
  a nyers térképből kimaradt állítást is felvehet üres jelöltlistával,
  de csak az eredeti blokk bizonyítéka alapján. A hierarchikus összefoglaló
  és a távoli bejegyzések nem bizonyítékok. A program
  ellenőrzi a jelölt hivatkozását, a bizonyíték szöveghűségét és az
  entitások előfordulását. Ez **lexikai ellenőrzés és modellalapú
  felülvizsgálat, nem független szemantikai bizonyítás**.
- A természetes nyelvű állítások és a kiválasztott visszatérő névalakok
  a teljes eredeti szöveg és a választható hierarchikus térkép mellett
  jelennek meg. A valódi oldaltartományokat a forrásblokk adja.
  A távoli névelőfordulások navigációs pontként megmaradnak; jelenleg
  nincs külön dokumentumközi következtető vagy automatikus entitásegyesítő
  lépés. Az azonosságot az eredeti szövegben kell igazolni.
- A nyers térkép checkpointjai változatlanul felhasználhatók. A felülvizsgált
  eredmény külön `/review/semantic-denoise` alatt van, a nyers jelöltek,
  az eredeti blokkok, a felhasznált hierarchikus kontextus, a modell,
  a prompt és a revízió lenyomatához kötve. A hierarchikus mód a
  `/review/semantic-denoise/hierarchy-aware` alkönyvtárba ment. A csak
  szemantikus és a hierarchikus+szemantikus mód checkpointjai külön
  megmaradnak. Megváltozott forrás, nyers térkép vagy felhasznált
  hierarchikus kontextus esetén az érintett blokk újrafut. A
  2-es denoise séma egyszeri újrafeldolgozást igényel, a nyers és a
  hierarchikus checkpointok változatlanul felhasználhatók.
  Hibás dokumentumnál nem publikálunk részleges eredményt; az indítás
  hibával megáll, újrapróbálható. Egy sikeresen felülvizsgált blokkban
  a modell szándékosan elvethet akár minden jelöltet.
- A meglévő 20k nyers térképkeret változatlan. Az új
  `CAG_DENOISE_MAX_TOKENS` alapból 40000 (a rendelkezésre álló kontextus
  limitálja), nem célméret: a tisztított réteg akár nagyobb is lehet.
  Ha nem fér be minden, a `/knowledge` megmutatja a beválogatott
  és a teljes állítás-/névszámot.
- Kérdésenként továbbra is egy helyi LLM-hívás történik változatlan fix
  prefixszel. Az új prefix első előmelegítése szükséges. A cache-hit arányt
  a Sparkon kell mérni.

### Kipróbálás

```bash
cd /Data/containers/cag
git fetch origin
git switch master
git pull --ff-only origin master
CAG_KNOWLEDGE_MAP=1 CAG_RELATION_MAP=1 CAG_SEMANTIC_DENOISE=1 ./start.sh
curl -s localhost:8091/knowledge | python3 -m json.tool
```

A zajszűrés alapból bekapcsolt, ha a kapcsolati réteg aktív.
A verzió alapból V3; az előző változatok külön is kiválaszthatók.
A `CAG_SEMANTIC_DENOISE=0 ./start.sh` visszaállítja a nyers kapcsolati
prefixet a checkpointok törlése nélkül. Ha `CAG_RELATION_MAP=0`, a
zajszűrés sem fut. `CAG_KNOWLEDGE_MAP=0` esetén a zajszűrés
önállóan működik, hierarchikus viszonyítás nélkül. V2-ben ilyenkor
nincs új jelölt nélküli állításkinyerés; V3-ban a pontos forrásidézet
kiválasztása továbbra is lehetséges. Aktív, de hiányos vagy elavult hierarchikus
térkép esetén nincs észrevétlen visszaesés: az indítás megáll.

A `relation_map.included_in_prefix` jelzi, hogy a nyers réteg valóban
bekerült-e; a `semantic_denoise.enabled`, `indexed_documents`, `blocks`,
`candidate_relations`, `retained_candidates`, `omitted_candidates`,
`invalid_rows`, `facts`, `included_facts`, `hierarchy_aware`,
`new_facts` és `tokens` az új réteg
állapotát jelzik. A jelöltszám blokkonként számolt, nem feltétlenül egyedi
kapcsolat; az elvetett jelölt nem szükségszerűen hibás. A
`new_facts` a hierarchikus módban a nyers jelöltek nélkül felvett,
lexikailag ellenőrzött állítássorok száma a dokumentumszintű
deduplikálás és prefixkeret alkalmazása előtt
(a renderelt állítások száma ettől eltérhet). A metrikák nem
pontossági százalékok.

### A/B mérés, minőségellenőrzés

```bash
./benchmark.sh --comparison denoise --repeats 1
./benchmark.sh --comparison denoise --repeats 3
```

A két összehasonlított prefix azonos teljes forrásszöveget és hierarchikus
térképet használ; az egyik nyers kapcsolati, a másik zajszűrt
kapcsolati réteget. A két logikai KV-slot előmelegítése és ellenőrzése
változatlan. A korábbi benchmarkmódok nem használják a zajszűrést.
Az A/B teszt ugyanazt a kapcsolati kérdéssort használja, mint a korábbi
`relations` mérés. A lefedettséget az indításkor ellenőrzi.

```bash
docker compose exec -T -e MERGE_SOURCES= cag-api python -c '
import sys
from contextlib import redirect_stdout
with redirect_stdout(sys.stderr):
    import app
print(app.denoise_tail)
' > denoise-map.txt
docker compose cp cag-api:/review/semantic-denoise ./semantic-denoise
tar -czf semantic-denoise.tar.gz semantic-denoise
```

A promptban lévő állításjelölteket és a checkpointokban tárolt szó szerinti
bizonyítékokat ellenőrizd az eredeti forrásokkal. Külön mérd a hibás
állításokat, a helyesen megtartott fontos információkat, a tévesen
eldobott információkat, a névfeloldást és a távoli források megtalálását.
A kisebb rétegméret önmagában nem siker. A V2/V3 összehasonlító Spark-mérés eredménye lent olvasható.


### V3 – információmegőrző szemantikus desztilláció (alapértelmezett)

A V2 hierarchiafüggő zajszűrés javíthatja a kiegészítő információk
megtalálását, de eldobhat korábban hasznos V1-jelölteket. A V3 nem
generál egy harmadik szabad szöveges összefoglalót. Az offline munkafolyamat:

1. Az eredeti forráson, a változatlan nyers kapcsolati térképen és a
   már elkészült V1/V2 checkpointokon dolgozik. V1 a régi, hierarchiától
   független felülvizsgálat, V2 a hierarchiához igazított felülvizsgálat.
2. A teljes V1-réteg a meglévő determinisztikus keretezéssel védett
   alap. V3 nem írhatja át vagy törölheti a V1-ben már beválogatott
   névalakokat és állításokat. Ez konzervatív: a V1 esetleges zaját nem
   tekintjük bizonyítottan eltávolítottnak.
3. A helyi modell csak V2-sorazonosítókat választhat ki és legfeljebb
   két, az eredeti blokkban szereplő, szó szerinti forrásrészletet
   jelölhet ki. Külön figyel a hiányzó névazonosságra, állapotváltozásra,
   időrendre és távoli kapcsolódásra. A hierarchikus térkép navigációs
   támpont, nem bizonyíték. Új szabad szöveges állítás nem engedélyezett.
   A program kiszűri az egzakt ismétléseket, ellenőrzi a hivatkozott
   indexeket, az idézet tényleges előfordulását (NFC és whitespace
   normalizálás után) és az entitáshorgonyokat. A jelentés és a
   nem szó szerinti ismétlések szűrése továbbra is modellfüggő.
4. A kiegészítéseket csak a megmaradt tokenkeretből válogatja be.
   A forrásrészletek külön `FORRÁSRÉSZLET-JELÖLT`, az új névpozíciók
   `NÉVALAK-KIEGÉSZÍTÉS` jelölést kapnak. A teljes forrásszöveg,
   katalógus és opcionális hierarchikus térkép változatlan, és a
   nyers kapcsolati térkép nem kerül a desztillált réteg mellé.
5. A V1/V2 és V3 dokumentumlenyomatokhoz, bemeneti eredményekhez,
   modellhez és prompthoz kötött checkpointok újrafelhasználhatók.
   V3 külön `/review/semantic-denoise/consensus-v3/` könyvtárban
   tárolódik, külön hierarchikus és önálló módban. A korábbi V1
   és a hierarchikus V2 cache formátuma és helye megmarad. Az önálló
   V2 új `standalone-v2/` helyet használ, így nem ütközhet V1-gyel;
   korábbi gyökérben tárolt önálló V2 egyszer újraépülhet.
   Meglévő érvényes V1/V2 esetén csak a V3 kiválasztása fut le.
   Új tudásbázison mindhárom offline menet szükséges. A hiányos vagy
   elavult forrás/checkpoint továbbra is blokkolja az indítást. A nyers
   kapcsolati modellhiba fent leírt explicit fallback-jelölése kivétel:
   az érintett blokkot egyik desztillációs menet sem egészíti ki,
   az eredeti forrásszöveg viszont továbbra is elérhető. Ha viszont
   egy V3 modell-felülvizsgálat három próbálkozás után sem használható,
   az érintett blokk csak a már ellenőrzött V1-alapot használja, új
   kiegészítés nélkül. A rendszer figyelmeztetést ad, és a következő
   előkészítéskor újrapróbálja kizárólag az ilyen blokkokat. A sikeres
   checkpointokat megtartja.

#### 1. Offline tudásbázis-előkészítés

```mermaid
flowchart TD
    S["Eredeti dokumentumok"]
    S --> H["Hierarchikus tudástérkép (opcionális)"]
    S --> R["Nyers kapcsolati térkép"]
    S --> V1["V1: forrásalapú felülvizsgálat"]
    R --> V1
    S --> V2["V2: hierarchiához igazított felülvizsgálat"]
    R --> V2
    H -. "Navigációs támpont" .-> V2
    V1 --> V3["V3: információmegőrző desztilláció"]
    V2 --> V3
    S --> V3
    H -. "Navigációs támpont" .-> V3
    V3 --> C["V3 checkpointok"]
```

A hierarchikus térkép és a nyers kapcsolati térkép az eredeti
dokumentumokból épül. A V1/V2/V3 offline modellhívások eredményei
tartós checkpointok; változatlan bemenetnél újrafelhasználhatók.
A dokumentumkatalógust a gateway determinisztikusan állítja össze,
nem a modell generálja.

#### 2. A végleges system prompt és a kérdés

A gateway indításkor a következő sorrendben állítja össze a prefixet
(alapértelmezett V3, bekapcsolt hierarchia):

```text
┌───────────────────────────────────────────────┐
│ Rendszerutasítások                            │
├───────────────────────────────────────────────┤
│ Navigációs témajegyzék (hierarchikus core)     │
├───────────────────────────────────────────────┤
│ Teljes eredeti tudásanyag                     │
│ (például ~500 195 token a három könyvnél)       │
├───────────────────────────────────────────────┤
│ Dokumentumkatalógus (hiteles metaadat)         │
├───────────────────────────────────────────────┤
│ Emberi jóváhagyású ismeretek (ha vannak)        │
├───────────────────────────────────────────────┤
│ Hierarchikus tudástérkép (részletek)            │
├───────────────────────────────────────────────┤
│ V3 szemantikus zajszűrt tudásréteg             │
│   • védett V1 névalakok és állításjelöltek     │
│   • kiválasztott V2 kiegészítések              │
│   • eredeti forrásrészletek                    │
│   • kiegészítő névhivatkozások                 │
└───────────────────────────────────────────────┘
         ÁLLANDÓ, CACHE-ELHETŐ SYSTEM PREFIX
═════════════════════════════════════════════════
         Kérésfüggő rész (pl. kérdés, előzmény)
                         ↓
              Egyetlen LLM-hívás*
```

\* A tisztán katalógusjellegű kérdésekre a gateway modellhívás nélkül
is válaszolhat. Az illusztráció nem méretarányos.

A V1 és V2 nem kerül teljes egészében, külön rétegként a modell
kontextusába. Csak a V3 egyesített, tokenkeretbe illesztett eredménye
kerül a szemantikus rétegbe; a nyers kapcsolati térkép kimarad.
A navigációs rétegek nem hiteles források: az eredeti dokumentumok
és a jóváhagyási szabályok az irányadók. A gateway a fix prefixből
dolgozik; normál kérdésnél nincs újabb desztilláció, retrieval vagy
többlépcsős LLM-hívás. A KV-cache tényleges újrafelhasználását
a backend mérései igazolják.

A `/knowledge` végponton olvasható a `semantic_denoise.version`,
a `protected_v1_facts` és `protected_v1_included`, illetve a
`protected_v1_names` és `protected_v1_names_included`. Ezek egyezése
mutatja, hogy a teljes V1-alap belefért; a
`protected_v1_budget_limited` jelzi, ha nem. A
`added_facts`, `included_added_facts`, `evidence_quotes`,
`included_evidence_quotes`, `added_names`, `included_added_names`
és `v3_invalid_rows` az új réteg eredményét és keretét mutatják,
nem szemantikai pontossági mérőszámok. A `fallback_blocks` és
`fallback_locations` jelzi azokat a V3 blokkokat, amelyeknél a modell
felülvizsgálata nem sikerült, és csak a V1-alap került a prefixbe.
A teljes V3 minőségi benchmarkhoz `fallback_blocks=0` kívánatos.

```bash
# V3 (default, hierarchikus térképpel)
CAG_DENOISE_VERSION=3 ./start.sh
# Korábbi módszerek reprodukálása:
CAG_DENOISE_VERSION=1 ./start.sh
CAG_DENOISE_VERSION=2 ./start.sh
# Csak szemantikus V3, hierarchia nélkül:
CAG_KNOWLEDGE_MAP=0 CAG_DENOISE_VERSION=3 ./start.sh
# Nyers kapcsolat, desztilláció nélkül:
CAG_SEMANTIC_DENOISE=0 ./start.sh
```

A V3 nem kérdésenként futó harness vagy RAG: a teljes állandó
prefix a KV-cache-ben marad. Egy kérdéshez továbbra is egy modellhívás
szükséges. A V3 nagyobb lehet V1/V2-nél; hideg prefix-előmelegítés
szükséges, a meleg KV-cache gyorsulását mérni kell.

Végső A/B ellenőrzés a korábbi kérdéssorral, ugyanabban a konténerben:

```bash
./benchmark.sh --comparison denoise-v3 --repeats 3
# Közvetlenül összevethető a korábbi raw-v2 futással:
./benchmark.sh --comparison denoise --repeats 3
```

Az első V2-t és V3-at, a második a nyers kapcsolati és az aktív
zajszűrt réteget hasonlítja össze, változatlan alap/hierarchikus
prefixszel. Két logikai session, váltott sorrend, előmelegítés és
cache-hit preflight marad. A fizikai slotot csak a backend logja
igazolja. A döntéshez külön ellenőrizni kell a források alapján a
helyes azonosságot, távoli összefüggést és a hamis állításokat,
valamint a V1-megőrzést és a cache-hit arányt. A V3 általános szemantikai fölénye nem bizonyított; a következő validálásnak más dokumentumtípusokra is ki kell terjednie.


### V3 validálás DGX Sparkon (2026-12-29)

Három irodalmi mű, kb. 500 195 becsült alap-token, 92 blokk,
1 048 576 tokenes modellablak, `shared-local`, `reasoning_effort=low`,
4096 generálási token. A `denoise-v3` A/B benchmark kilenc kérdést
háromszor ismételt meg mindkét változaton (27+27 mérés).
Minden LLM-teszt érvényes, a cache-előellenőrzés sikeres, a V3-ban
nincs fallback és minden V1-állítás belefért.

| Mért mutató | V2 | V3 |
|---|---:|---:|
| Érvényes LLM-tesztek | 27 | 27 |
| Medián teljes válaszidő | 37,30 s | 37,72 s |
| Medián TTFT | 1,272 s | 1,318 s |
| Medián első válaszszöveg ideje | 21,32 s | 21,27 s |
| Medián cache-hit | 99,945% | 99,946% |
| Medián nem cache-elt bemeneti token | 301 | 301 |
| Csonka válasz / hiba | 0 / 0 | 0 / 0 |
| Szemantikus réteg (becsült token) | 17 267 | 29 061 |
| Teljes becsült prefix (token) | 535 086 | 546 880 |

A V3 szemantikus réteg mérete 68,3%-kal nőtt a V2-höz képest,
miközben a teljes prefix csak 2,2%-kal, a medián teljes válaszidő
pedig 1,1%-kal nőtt ebben a mérésben. A V3 megőrizte mind a 157 V1
állításjelöltet és 92 visszatérő V1 névalakot; 78 új állításjelöltet,
75 szó szerinti forrásrészletet és 35 névkiegészítést tartalmaz.
A renderelt 235 állítássor szövege között nem volt egzakt ismétlés,
de szemantikai átfedés maradt.

A manuális részszempontú válaszellenőrzés eredménye:

| Ellenőrzött részszempont | V2 | V3 |
|---|---:|---:|
| Dirmák Éva / Evila / Evelina azonossága | 3/3 | 3/3 |
| Félix kapcsolatának helyes névazonosítása | 1/3 | 3/3 |
| Szajna-parti jelenet és visszatérés egyértelmű összekapcsolása | 2/3 | 1/3 |
| Cinna felismerése a kaftány viselőjeként | 3/3 | 3/3 |
| Hamis művek közötti szereplőazonosság elutasítása | 3/3 | 3/3 |
| Nem létező találkozás elutasítása | 3/3 | 3/3 |

Ezek nem teljes körű, minden állítást és hivatkozást auditáló
pontossági pontszámok. Mindkét változat tévedhet, különösen a
regényzárlat értelmezésében. Az eredmény a V3 információmegőrző
architektúráját és a meleg KV-cache hatékonyságát támasztja alá,
nem bizonyítja a V3 általános minőségi fölényét. A V3 a további
üzleti dokumentumokon végzendő tesztek kiinduló, alapértelmezett
változata; a V1, V2, nyers kapcsolati és hierarchia nélküli
konfigurációk továbbra is rendelkezésre állnak.

