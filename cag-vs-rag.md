# Mikor jobb a CAG, mint a RAG?

Egy helyi RAG helyett Context Augmented Generation-t futtatunk: a teljes tudásanyag
egyszer betöltődik a rendszer promptba, és a modell minden kérdésre a **teljes** anyagra
válaszol. Nincs vektor-DB, nincs embedding, nincs recall hiba.

## Mikor nyerő

**1. Kicsi a corpus, és nem nő.** Ha minden belefér a context ablakba, a CAG egyszerűen
jobb: nem dobhat le releváns részt. A mi 46.6k tokenes anyagunk a 262k ablak 18%-a.

**2. Pontosság > sebesség.** A RAG a recall-lal fizet: ha a kereset nem hozza be a
megfelelő bekezdést, a válasz rossz. A CAG-nál nincs mit be nem találni.

**3. Ismétlődő kérdések ugyanarra az anyagra.** Itt jön a csavar: a prefix cache. A
`SYSTEM` prompt minden kérésnél báj-azonos, ezért a szerver nem dolgozza fel újra.
Mérve, 46.782 tokenes prompt: **99.9%-a cache-ből**, az első token **2.6 s**.

## Mikor nem

- **Nagy corpus.** A CAG a teljes anyagot befizeti minden kérésnél. A mi szerverünk egy
  slotos: 39k token ~20 s, 93k ~47 s. A RAG-nál a prompt a retrieval után pár száz token.
- **Hideg cache.** Az első kérés, vagy ha a corpus módosul, a teljes prompt feldolgozás.
  Ez a CAG adóssága.

## A számok, amik a döntést jelentik

| | CAG | RAG |
| --- | --- | --- |
| prompt token | a teljes corpus (46.7k) | a top-k chunk (néhány száz) |
| first token, warm | 2.6 s (99.9% cache) | a retrieval ideje |
| first token, cold | ~20+ s | nem változik |
| recall hiba | nincs | van |
| infra | nincs vektor-DB | van embedding + DB |

## Mi döntötte el nálunk

A prefix cache. Egy sima "bedobjuk a szöveget" CAG a teljes promptot újrafuttatja minden
kérésnél — 20+ másodperc. Az, hogy a `SYSTEM` promptot szándékosan változtatatlannak
tartjuk (a `load_knowledge` `sorted()` callja nem dekoráció: a sorrend ingadozása
megsemmisítené a cache-t), a CAG fő gyengéjét, a promptfeldolgozás költségét, gyakorlatilag
eltünteti. A 2.6 mp-s first token már a RAG-gel versenyképes, recall hiba nélkül.

Ha a corpusod 100k token fölé megy, vagy ritkán kérdezel ugyanarról az anyagról: maradj a
RAG-nál. Minden más esetben a CAG kevesebb alkatrész és kevesebb hibaforrás.
