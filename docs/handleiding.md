# Handleiding Accustrategie

Installeren staat in de [README](../README.md#installeren).

- [Dashboard zelf aanpassen](#dashboard-zelf-aanpassen)
- [Alle instellingen](#alle-instellingen)
- [Hoe de opdrachten werken](#hoe-de-opdrachten-werken)
- [Problemen oplossen](#problemen-oplossen)

## Dashboard zelf aanpassen

Het meegeleverde dashboard werkt mee met elke nieuwe versie. Wil je het aanpassen, maak dan een leeg dashboard, kies het potlood, daarna **⋮ → Ruwe configuratie-editor**, en plak de inhoud van [`dashboard.yaml`](../custom_components/accustrategie/dashboard.yaml). Die kopie werkt niet vanzelf bij, en gebruikt de standaardnamen van de entiteiten.

## Alle instellingen

| Instelling | Betekenis |
|---|---|
| Opslag leverancier, Energiebelasting | Per kWh, zonder btw |
| Btw | Over de importprijs |
| Exportvergoeding | Vergoeding (+) of kosten (−) per teruggeleverde kWh |
| Zonbonus terugleveren, percentage | Extra op de exportprijs overdag bij een positieve prijs. Vraagt de integratie Zon |
| Uurprijzen | Aan als je leverancier per uur afrekent |
| Minimale winstmarge | Wat laden uit het net minstens moet opleveren per kWh |
| Slijtagekosten | Per ontladen kWh |
| Lengte planblok | 15 tot 120 minuten |
| Voorzichtigheid zonvoorspelling | 0% = middenschatting, 100% = pessimistisch |
| Rendement laden, ontladen | Waar het plan mee rekent. Het gemeten rendement van Accupilot staat er ter info bij |
| Eigen verbruik in rust | Wat de batterij in rust zelf verbruikt |
| Laad- en ontlaadvermogen los kwartier | Nooit meer dan het snelle en het maximale vermogen van Accupilot |
| Laad- en ontlaadvermogen bij reeks | Bij twee of meer kwartieren achter elkaar. Nooit meer dan bij een los kwartier |
| Leertempo verbruiksprofiel | 0 = niet bijleren, bijvoorbeeld tijdens vakantie |
| Verbruiksprofiel, Apparaatprofiel per uur | 24 waarden in W, met de hand te wijzigen. Leeg = opnieuw leren |

Bronnen wijzig je later via **Configureren** bij de integratie. Instellingen en profielen blijven dan staan.

## Hoe de opdrachten werken

- **Dagwissel:** om middernacht loopt de vorige opdracht nog een minuut door. Om 00:01 zijn alle prijzen en voorspellingen om en kiest hij de modus.
- **Reeks:** duurt snel laden of ontladen meerdere kwartieren achter elkaar, dan gaat de opdracht *Snel laden* of *Snel ontladen* met het laad- of ontlaadvermogen bij reeks.
- **Maximum:** het maximale laad- en ontlaadvermogen van Accupilot en van de omvormer geldt altijd, ook voor een los kwartier. Verlaag je het, dan werkt dat meteen door in de lopende opdracht.
- **Naadloos:** een nieuwe opdracht vervangt de vorige direct.
- **Vol** is het maximale laadpercentage van Accupilot. Bij een maximum van 100% laadt de batterij door tot Accupilot *Laadlimiet bereikt* meldt.
- **Na vol** plant Accustrategie pas weer snel laden als de batterij meer dan 5 procent onder het maximum zit, bij 100% dus onder 95%. Laden op zonne-overschot mag altijd.
- **Valt het plan weg,** dan loopt de opdracht nog 5 minuten door. Daarna geldt de eigen modus van Accupilot.
- **Na een herstart van Home Assistant** geldt een paar seconden de eigen modus van Accupilot, tot het plan weer stuurt.
- **Eerste dag:** het verbruik begint op 0 W en elk uur neemt de eerste meetdag de gemeten waarde over. Tot alle 24 uur gemeten zijn is het plan een schatting; zet *Strategie actief* liever pas daarna aan.
- **Leren:** het apparaatprofiel leert alleen als *Apparaat vandaag* aan staat. Om middernacht neemt vandaag de stand van morgen over.

## Problemen oplossen

| Probleem | Oplossing |
|---|---|
| Geen plan | Kijk in het blok *Controle* wat er ontbreekt |
| Nordpool wordt geweigerd | Gebruik een sensor per kWh zonder extra kosten (`additional_costs`) |
| Plan verspringt rond 13:00 | Normaal: de prijzen van morgen zijn binnen |
| Prijsverwachting van 5 dagen niet zichtbaar | Alleen met EpexPredictor |
| Opmaak van *Planning in tijden* of *Kosten* ontbreekt soms (doorgestreepte bedragen, "nu" in felgeel) | Laad card-mod ook via `frontend:` → `extra_module_url:` in `configuration.yaml`, met het adres uit **Instellingen → Dashboards → Bronnen** |
