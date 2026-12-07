---
name: lag
description: Lag Claude-året 2026, en oppsummering av hvordan brukeren har brukt Claude i år, som én lokal HTML-side med 3D, tall og delebilder i 9:16. Tallene regnes ut fra chattene i ~/.claude/projects på maskinen. Bruk når brukeren ber om «Claude-året», «året mitt med Claude», «year in review», «wrapped» eller en årsoppsummering av Claude-bruken sin, eller ber om «bare tallfilen» fra en annen maskin.
---

# Claude-året 2026

Lag brukerens egen side med `analyse.py` og `mal.html`, som ligger i samme mappe som denne filen. Gjør alt selv. Brukeren skal bare svare ja eller nei på prosjektnavnene. Skriv på brukerens språk, kort og konkret.

## Regler

- **Bare les.** Ikke send, last opp, publiser eller endre noe utenfor `~/Claude-aret-2026/` og iCloud Drive-mappen `Claude-aret-2026`.
- **Ingen tekst fra samtalene.** Siden inneholder bare tall, tidspunkter og prosjektnavn brukeren har godkjent.
- **Ingen personopplysninger i siden.** Ikke vis kundenavn, personnavn, e-poster eller filstier.
- **Private filer.** `data/prosjekter_privat.json` og tallfilene fra andre maskiner har mappenavn i seg. De er bare til brukeren selv og skal ikke deles.

## Steg

1. **Kjør.** Bruk mappen `~/Claude-aret-2026/` og opprett den. Kjør skriptet i bakgrunnen, fordi det kan ta noen minutter med mange chatter:

   ```bash
   python3 "<mappen til denne filen>/analyse.py" --ut ~/Claude-aret-2026
   ```

   Skriptet trenger Python 3.9 eller nyere. Det leser:
   - alle `.jsonl`-filene i `~/.claude/projects/`, med subagenter
   - git-loggene i repoene under hjemmemappen
   - tallfiler fra andre maskiner i iCloud Drive (`Claude-aret-2026/`)

   Det skriver `data/stats.json`, `data/prosjekter_privat.json` og `Claude-aret-2026.html`.

2. **Prosjektnavn.** Les `data/prosjekter_privat.json` og ta de rundt 15 største prosjektene etter tokens og chatter.
   - Foreslå selv et kort visningsnavn for hvert prosjekt, ut fra mappenavnet.
   - Ta bort det som ser ut som kundenavn, personnavn eller noe privat.
   - Finn fornavnet til brukeren fra `git config user.name`, eller fra mappen `/Users/<navn>`.
   - Vis forslaget som én liste, og spør om det er greit eller om noe skal endres eller fjernes. Det er det eneste spørsmålet.

   Skriv svaret til `~/Claude-aret-2026/prosjektnavn.json`:

   ```json
   {
     "navn": "Fornavn",
     "vis": {
       "mappe/relativt/til/hjemmemappen": "Visningsnavn"
     }
   }
   ```

   - Nøklene i `vis` er feltet `mappe` fra `prosjekter_privat.json`.
   - Mapper med samme visningsnavn blir ett prosjekt.
   - Bare de 5 med flest tokens og de 8 med flest chatter får navn i siden. Resten blir «N andre».

3. **Kjør på nytt** med navnene. `--uten-git` gjenbruker git-tallene, så det går raskere:

   ```bash
   python3 "<mappen til denne filen>/analyse.py" --ut ~/Claude-aret-2026 --uten-git
   ```

4. **Vis resultatet.**
   - Gi de viktigste tallene i noen få linjer: periode, meldinger, tokens, linjer kode, subagenter, timer med Claude og lengste rekke.
   - Åpne siden med `open ~/Claude-aret-2026/Claude-aret-2026.html`.
   - Si at hvert kort kan deles som bilde med «Del»-knappen, og at «Lag video» på siste kort lager en video i 9:16 av hele året, med musikk. Musikken starter ved første trykk og slås av med høyttaler-knappen.
   - Si at perioden starter med den eldste chatten på maskinen. Har brukeren brukt Claude Code på en annen maskin også, kan de få den med, se under.

5. **Lenke, hvis du kan publisere artefakter.** Har du verktøy for å publisere en artefakt (som `publish_files` eller `publish_version`), gjør dette uten å spørre:
   - Publiser `~/Claude-aret-2026/Claude-aret-2026.html` som en privat artefakt med tittelen «Claude-året 2026».
   - Gi den nedlasting (`downloads`) hvis verktøyene har det, så knappene for bilde og video virker der.
   - Gi brukeren lenken, og si at den er privat til de selv deler den eller gjør den offentlig på claude.ai.

   Har du ikke slike verktøy, hopp over dette. Siden og videoen kan deles som fil.

## Flere maskiner

Når brukeren ber om «bare tallfilen», eller sier at dette er den andre maskinen, kjør:

```bash
python3 "<mappen til denne filen>/analyse.py" --eksport
```

- **Hva som lagres:** Tallfilen kommer i iCloud Drive, i `Claude-aret-2026/maskin-<id>.json.gz`. Uten iCloud Drive havner den på skrivebordet. Den har tidspunkter, ID-er, antall og mappenavn, men ingen tekst fra samtalene.
- **Hva du sier til brukeren:** Kjør Claude-året på hovedmaskinen etterpå, så blir filen tatt med automatisk når iCloud har synket. Er filen på skrivebordet, må den flyttes til `~/Claude-aret-2026/andre-maskiner/` på hovedmaskinen, for eksempel med AirDrop.
- **Dobbelttelling:** Skjer ikke. Chatter og meldinger som finnes på begge maskinene, telles én gang. Det samme gjelder commits.

## Hvis noe går galt

- **`No module named zoneinfo`:** Python er eldre enn 3.9. Installer en nyere Python, for eksempel med `brew install python`, og prøv igjen.
- **Ingen chatter funnet:** `~/.claude/projects/` er tom eller mangler. Da har brukeren ikke brukt Claude Code på denne maskinen.
- **Siden skal endres:** Ikke rett siden for hånd. Endre `prosjektnavn.json` og kjør steg 3 på nytt. For å bygge siden fra tallene som allerede finnes, kjør med `--bare-side`.
