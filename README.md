# Accustrategie

Slimme laad- en ontlaadstrategie voor een Zendure-thuisbatterij, als Home
Assistant-integratie. De strategie kijkt naar de dynamische stroomprijzen, de
zonvoorspelling en het eigen verbruik, maakt per kwartier of per blok een plan
en geeft de batterij opdrachten via de integratie Accupilot.

**In aanbouw.** Dit is de opvolger van batterijstrategie v0.5 (Jinja-pakket).

## Stand

- Stap 1: de rekenkern (prijzen, invoer, planner, simulatie, reeks en gewenste
  modus) in puur Python, met het bewijs dat de uitkomst gelijk is aan v0.5.
- Stap 2: aansluiting op Accupilot. De planner rekent met de start- en
  stopgrenzen en marges van Nul op de meter; een los kwartier snel laden of
  ontladen wordt Snel laden/ontladen, een reeks Handmatig met het
  reeksvermogen. De fasebeperking vervalt: die doet Accupilot, en de
  strategie plant elk kwartier opnieuw vanaf het werkelijke percentage.
  `python -m tests.kern.vergelijk` vergelijkt de kosten met v0.5.
- Stap 3: de integratie zelf: bronnen kiezen, instellingen en profielen als
  entiteit, meten en bijleren, werkelijke kosten, sturen via Accupilot en
  overnemen uit v0.5 (actie `accustrategie.overnemen_uit_v05`).
- Nog te doen: dashboard en handleiding.

## Tests

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest
```

`tests/v05` laat het pakket van v0.5 (een ongewijzigde kopie in
`tests/v05/bron`) rekenen in een nagebootst Home Assistant en vergelijkt de
uitkomst met de kern, ook voor meten, bijleren en kosten. `tests/integratie`
test de integratie met een nagebootste Accupilot. Met `V05_AANTAL=500` draaien er meer scenario's.

## Licentie

Niet-commercieel gebruik, zie [LICENSE](LICENSE).
