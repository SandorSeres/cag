# Teendők

- [ ] Fejezet- és oldalhely-keresés determinisztikus metadata-indexe
  - Különbség a teljes dokumentum oldalszáma és a fejezet kezdő-, illetve végoldala között.
  - A „melyik oldalon…” és „melyik oldalszámon…” kérdések helyes routingja.
  - A PDF-oldal (`[Pxx]`) és a könyv nyomtatott oldalszámának megkülönböztetése.
- [ ] Regressziós tesztek
  - Fejezet kezdő- és végoldala.
  - Több fejezet és azonos című dokumentumok esetén.
  - A metadata-kérdések ne hívják meg a modellt.
