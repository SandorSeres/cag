# Quickguide: tudásbázisok definiálása és bővítése

## Alapelv

Nem kell egy fájlba tudásbázisonkénti szekciókat írni. Minden tudásbázisnak
legyen saját mappája, amelyben a saját `.md` és `.txt` fájljai vannak. A
gateway legfeljebb négy bázist kezel; az első elem a default bázis.

A `CAG_KNOWLEDGE_BASES` értékét a `./start.sh` futtatása előtt állítsd be.
A benne szereplő elérési utak a konténerekben értelmezendők.

## 1. Készítsd el a bázisok mappáit

```bash
cd /Data/containers/cag
mkdir -p knowledge-scrum knowledge-it
printf '[P01]\nScrum tudás.\n' > knowledge-scrum/scrum.txt
printf '[P01]\nIT tudás.\n' > knowledge-it/it.txt
```

A `/merge` a repó gyökere a konténerekben, ezért a fenti mappák a
`/merge/knowledge-scrum` és `/merge/knowledge-it` útvonalon érhetők el.

## 2. Definiáld a bázisokat

```bash
export CAG_KNOWLEDGE_BASES='[
  {"id":"scrum","name":"Scrum",
   "knowledge_dir":"/merge/knowledge-scrum",
   "review_dir":"/review/scrum","cache_dir":"/review/scrum",
   "merge_sources":["/merge/knowledge-scrum"]},
  {"id":"it","name":"IT tudás",
   "knowledge_dir":"/merge/knowledge-it",
   "review_dir":"/review/it","cache_dir":"/review/it",
   "merge_sources":["/merge/knowledge-it"]}
]'
export CAG_SHARED_SESSIONS=4
```

Fontos mezők:

- `id`: egyedi, betűből, számból, `_` vagy `-` karakterekből álló azonosító;
  ez jelenik meg az URL-ekben és az API-kérésekben.
- `name`: a UI-ban látható név.
- `knowledge_dir`: a gateway által olvasott `.md`/`.txt` fa.
- `review_dir`: a bázis jóváhagyásainak, döntéseinek és adminisztrátori
  kulcsának adathalmaza.
- `cache_dir`: a hierarchikus, relációs és denoise checkpointok helye.
- `merge_sources`: a térképek offline előkészítésének bemeneti mappái; általában
  ugyanaz, mint `knowledge_dir`.

A `review_dir` és `cache_dir` bázisonkénti megadása ajánlott, mert így nem
osztoznak jóváhagyáson, kulcson vagy checkpointon a bázisok.

## 3. Indítsd el

A LLM-nek már futnia kell a `localhost:8013` címen:

```bash
./start.sh
```

Két teljesen bemelegített bázishoz `CAG_SHARED_SESSIONS=4` szükséges. A
`./start.sh` ellenőrzi a modellt, újraépíti és újraindítja a CAG szolgáltatásokat.

## Meglévő alapbázis megtartása

Ha a jelenlegi `knowledge/` tartalmát nem szeretnéd lecserélni, az első elem
maradhat a default `/knowledge-all` bázis, és csak egy új bázist adj hozzá:

```bash
export CAG_KNOWLEDGE_BASES='[
  {"id":"default","name":"Alap","knowledge_dir":"/knowledge-all"},
  {"id":"it","name":"IT tudás",
   "knowledge_dir":"/merge/knowledge-it",
   "review_dir":"/review/it","cache_dir":"/review/it",
   "merge_sources":["/merge/knowledge-it"]}
]'
export CAG_SHARED_SESSIONS=4
./start.sh
```

## Kész hárombázisú konfiguráció

A `knowledge-bases.json` a jelenlegi AI assisted IT bázist, valamint az AI
assisted Java development és AI assisted Delphi development bázisokat definiálja.
A Java- és Delphi-mappák kezdetben üresek: töltsd fel őket `.md` vagy `.txt`
fájlokkal, mielőtt elindítod a konfigurációt.

A repóban a két letöltési lista is készen áll, fontossági sorrendben:

- `urls-java.txt` – 18 forrás: AI-támogatott fejlesztés, Java SE biztonság,
  banki számítások és tranzakciók, Spring, JUnit, Android.
- `urls-delphi.txt` – 22 forrás: AI-támogatott fejlesztés, Object Pascal,
  régi Borland/Delphi kód korszerűsítése, FireDAC, memóriakezelés, biztonság, DUnitX.

A két önálló prefixben szándékosan ismétlődnek az alapvető AI- és
biztonsági irányelvek. A közösségi AI-skill dokumentumok tájékoztató jellegűek,
nem helyettesítik a bank jóváhagyott szabályait vagy a konkrét fordítóverzió
ellenőrzését. A GitHubos Markdown-források commitra rögzítettek.
A docwiki közvetlen letöltését a korábbi 403-as tapasztalat miatt nem tesszük
kötelezővé; a tényleges letölthetőséget és tokenméretet a Sparkon kell ellenőrizni.

URL-listából a `fetch-sources.sh` is betöltheti őket; a `knowledge-bases.json`
alapértelmezetten beolvasásra kerül:

```bash
export CAG_KNOWLEDGE_BASES="$(cat knowledge-bases.json)"
./fetch-sources.sh --knowledge-base ai-java --restart urls-java.txt
./fetch-sources.sh --knowledge-base ai-delphi --restart urls-delphi.txt
```

Első betöltéskor ajánlott egyetlen újraindítás a két letöltés után.
A `--no-restart` inkrementális mód nem törli a meglévő default bázist, és
újra futtatható: csak a még nem létező forrásokat tölti le.

```bash
export CAG_KNOWLEDGE_BASES="$(cat knowledge-bases.json)"
./fetch-sources.sh --knowledge-base ai-java --no-restart urls-java.txt &&
./fetch-sources.sh --knowledge-base ai-delphi --no-restart urls-delphi.txt &&
CAG_SHARED_SESSIONS=4 ./start.sh
```

A modellkiszolgálónak négy párhuzamos munkamenetet kell támogatnia. Három
bázis esetén négy slottal nem garantálható mindhárom bázis két-két KV-cache-ének
folyamatos rezidenciája. A `CAG_KNOWLEDGE_BASES` exportálását új shellben
meg kell ismételni.

Az első bázis az eddigi `default` azonosítóval marad meg, így a meglévő API-
hívások és linkek továbbra is működnek. A másik kettő azonosítója `ai-java`
és `ai-delphi`.

## Használat

- A fő UI-ban a **Tudásbázis** single-select segítségével választható ki a
  bázis; a választás a `cag.knowledgeBase` localStorage értéket frissíti.
- API-kérésben add meg a `knowledge_base` vagy `knowledge_base_id` mezőt, például
  `{"question":"Mi a Scrum?","knowledge_base":"scrum"}`.
- Az admin felületen is külön tudásbázis-választó van. A lista betöltése és a
  jóváhagyás a kiválasztott bázis `review_dir` adatait és adminisztrátori
  kulcsát használja.
- A jóváhagyott módosítások a következő gateway-indításkor kerülnek be a
  kiválasztott bázis promptjába; másik bázis promptját nem módosítják.

## PDF-ek és hibaelhárítás

A default bázis PDF-jeit a szokásos `pdf-prep` konvertálja a `knowledge-txt/` mappába,
az eredetit a `pdf-archive/` mappába helyezi. A `--knowledge-base ID` választásnál a
letöltéskor a kiválasztott bázis mappájába kerül a konvertált `.txt`, az eredeti PDF
pedig a `knowledge-<bázis>-archive/` mellékmappába. A `--no-restart` nem indítja újra
a CAG-ot, de a nem default bázis PDF-jét már letölti és konvertálja.
Az URL-lista külön fájlleíróról olvasódik; a PDF-konvertáló nem kapja meg
bemenetként, így a letöltés háttérben (`nohup`) is végigfut a listán.
A végén ellenőrizd a letöltött + kihagyott + hibás sorok számát.

Ha egy új bázis nem jelenik meg:

1. Ellenőrizd, hogy a `CAG_KNOWLEDGE_BASES` JSON érvényes és a `start.sh`
   előtt exportálva lett.
2. Nézd meg a konténerbeli útvonalakat: `docker compose logs --no-follow`.
3. Ellenőrizd, hogy a mappa `.md` vagy `.txt` fájlokat tartalmaz.
4. Kérdezd le a bázis státuszát:

```bash
curl -s 'http://localhost:8091/knowledge?knowledge_base=it'
```

Ha a bázis nem szerepel a visszaadott `knowledge_bases` listában, a konfiguráció
nem került át a futó konténerbe; futtasd újra a `./start.sh`-t.
