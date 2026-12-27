# Changelog

## Nog niet uitgebracht

- Dashboard: bij *Max. laden* en *Max. ontladen* staat alleen nog iets achter het vermogen als er een reeks loopt

## 0.4.0 (27 december 2026)

- Bij een reeks stel je het laad- en ontlaadvermogen nu apart in. De waarde van *Vermogen bij reeks* wordt voor allebei overgenomen; gebruik je die instelling in een eigen dashboard of automatisering, pas dat dan aan
- Een reeks stuurt Accupilot nu ook met *Snel laden* of *Snel ontladen*, met het reeksvermogen erbij, in plaats van met *Handmatig*
- Nieuwe sensoren *Laadvermogen nu* en *Ontlaadvermogen nu*: het vermogen dat op dit moment geldt, voor een reeks of een los kwartier
- Het maximale laad- en ontlaadvermogen van Accupilot en van de omvormer geldt nu ook voor een los kwartier. Verlaag je het, dan werkt dat meteen door
- Dashboard: *Max. laden* en *Max. ontladen* tonen het vermogen dat op dit moment geldt

## 0.3.2 (27 december 2026)

- Na middernacht kiest Accustrategie pas om 00:01 een nieuwe modus. Tot dan loopt de vorige opdracht door. Zo stuurt hij niet een kwartier lang op een plan waarin prijzen en zonvoorspelling nog niet allemaal om zijn
- Staat dezelfde dag even in beide zonvoorspellingen, dan telt de zon maar één keer

## 0.3.1 (26 december 2026)

- Is de batterij vol geweest, dan plant Accustrategie pas weer snel laden als hij meer dan 5 procent onder het maximum zit (bij 100% dus onder 95%). Laden op zonne-overschot mag altijd
- Dashboard: prijzen in de grafieken weer op 3 decimalen

## 0.3.0 (24 december 2026)

- Meteen na installatie toont het plan al iets: het verbruik begint op 0 W. De eerste meetdag neemt elk uur de gemeten waarde over, daarna leert het met het leertempo
- Hetzelfde geldt voor het aparte apparaat

## 0.2.0 (24 december 2026)

- Het dashboard zit in de integratie: kies bij **Dashboard toevoegen** onder *Community-dashboards* **Accustrategie**. Het werkt mee met elke nieuwe versie.
- Het dashboardbestand is verhuisd naar `custom_components/accustrategie/dashboard.yaml`.

## 0.1.3 (24 december 2026)

- Nieuw logo met turkooise tekst, leesbaar op licht en donker
- README herschreven. De uitleg over instellingen en problemen oplossen staat nu in docs/handleiding.md, met schermafbeeldingen in de README
- Dashboard: prijzen in de grafieken op 2 decimalen, zon en verbruik lopen door tot 24:00
- Dashboard: kleuren en dekking volgen het lichte of donkere thema

## 0.1.2 (22 december 2026)

Kleine update van de testversie. De berekening en de sturing zijn niet veranderd.

- Nieuw: de integratie onthoudt per kwartier van vandaag welke modus bij het begin gekozen is. De grafieken tonen kwartieren die voorbij zijn in de kleur van die modus, maar doorzichtig. Grijs is niet bekend, zoals de kwartieren van vóór de update
- Dashboard: de grafiek Vandaag stopt om 24:00; op mobiel stond het eerste kwartier van morgen er nog bij
- Dashboard: iconen van laden en importprijs rood, van ontladen en exportprijs groen
- Dashboard: tegel Reeks nu weg, de grafiek laat dat al zien

## 0.1.1 (21 december 2026)

Kleine update van de testversie. De berekening en de sturing zijn niet veranderd.

- Logo en icoon voor Accustrategie, in dezelfde stijl als Accupilot
- Dashboard: knop Externe opdrachten weg, die hoort bij Accupilot
- Dashboard: melding over de sturing staat onder de zonverwachting, over de volle breedte

## 0.1.0 (21 december 2026)

Eerste testversie. Rekent en leert mee; Strategie actief staat na de installatie uit.

- Plan per kwartier op dynamische prijzen, zonvoorspelling en eigen verbruik
- Stuurt de batterij via Accupilot (0.2 of nieuwer)
- Overnemen van instellingen, profielen en kosten uit batterijstrategie v0.5
- Dashboard in de map dashboard

Getest met een nagebootste Accupilot, nog niet op een echte batterij. Zie de README voor installeren en overstappen.
