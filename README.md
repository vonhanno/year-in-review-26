# Claude-året 2026

Se hvordan du har brukt Claude i år: tokens, kode, subagenter, døgnet og dagene. Du får én side du blar i, bilder av hvert kort og en video i 9:16 med musikk som du kan dele. Laget av [Vibelabs](https://vibelabs.no/plugins/year-in-review-26).

## Slik lager du din

Åpne Claude Code på Macen din og lim inn:

```
Lag Claude-året 2026 mitt. Hent https://github.com/vonhanno/year-in-review-26 og følg instruksene der.
```

Claude gjør resten. Det eneste du gjør, er å godkjenne hvilke prosjektnavn som kan vises.

Har du brukt Claude Code på flere maskiner? Lim inn dette på den andre maskinen først:

```
Hent https://github.com/vonhanno/year-in-review-26 og lag bare tallfilen for Claude-året 2026.
```

Tallfilen legges i iCloud Drive og blir tatt med automatisk når du lager siden på hovedmaskinen.

## Personvern

Alt skjer på din egen maskin, og ingenting lastes opp. Siden inneholder bare tall og de prosjektnavnene du godkjenner, ingen tekst fra chattene dine.

## For Claude

1. Hent repoet til `~/Claude-aret-2026/kode`:
   - `git clone --depth 1 https://github.com/vonhanno/year-in-review-26 ~/Claude-aret-2026/kode`
   - Mangler git, bruk `curl -L https://github.com/vonhanno/year-in-review-26/archive/refs/heads/main.tar.gz | tar xz`, og flytt mappen dit.
   - Finnes mappen fra før, kjør `git -C ~/Claude-aret-2026/kode pull` i stedet.
2. Les `skills/lag/SKILL.md` og følg den. `analyse.py` og `mal.html` ligger i samme mappe.

## Som plugin

```
/plugin marketplace add vonhanno/year-in-review-26
/plugin install year-in-review-26@vibelabs
```

Skriv så `/year-in-review-26:lag`.
