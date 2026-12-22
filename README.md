# Accustrategie

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/accustrategie/brand/dark_logo.png">
  <img src="custom_components/accustrategie/brand/logo.png" alt="Logo van Accustrategie" height="96">
</picture>

Slimme laad- en ontlaadstrategie voor een Zendure-thuisbatterij, als Home
Assistant-integratie. Accustrategie kijkt naar de dynamische stroomprijzen, de
zonvoorspelling en je eigen verbruik, maakt een plan per kwartier en geeft de
batterij opdrachten via de integratie [Accupilot](https://github.com/chrisv99/accupilot).

Versie 0.1.2. De opvolger van batterijstrategie v0.5 (YAML-pakket).

- [Installeren](#installeren)
- [Overnemen uit v0.5](#overnemen-uit-v05)
- [Naast v0.5 laten meerekenen](#naast-v05-laten-meerekenen)
- [Overstappen](#overstappen)
- [Overrulen: zelf bepalen wat de batterij doet](#overrulen-zelf-bepalen-wat-de-batterij-doet)
- [Teruggaan naar v0.5](#teruggaan-naar-v05)
- [Hoe het werkt](#hoe-het-werkt)
- [Instellingen](#instellingen)
- [Verschillen met v0.5](#verschillen-met-v05)
- [Problemen oplossen](#problemen-oplossen)

## Installeren

**Nodig**

- Home Assistant 2026.10 of nieuwer.
- Accupilot 0.2 of nieuwer, werkend met je batterij.
- Een Nordpool-sensor (HACS) met de **kale prijs** per kWh: zonder opslag,
  belasting, btw of extra kosten. Die stel je in Accustrategie in.
- Een P1-meter met de totale afname en teruglevering als meterstand.
- Optioneel: Solcast (vandaag en morgen), een meterstand van je
  zonne-opbrengst, en de energiemeter van één apart apparaat, zoals de airco.
- Voor het dashboard: echarts-card (4 of nieuwer) en card-mod, beide via HACS.
  Optioneel EpexPredictor (regio NL, opslag en belasting op 0) voor de
  prijsverwachting van 5 dagen.

**Stappen**

1. Voeg `https://github.com/chrisv99/accustrategie` toe als eigen repository in
   HACS (Marketplace), categorie *Integratie*. Installeer *Accustrategie* en
   herstart Home Assistant.
2. Ga naar **Instellingen > Apparaten en diensten > Integratie toevoegen** en
   kies **Accustrategie**.
3. Kies je bronnen. Klopt een sensor niet, dan staat erbij wat er mis is.
   Later wijzigen kan via **Configureren**; instellingen en profielen blijven
   dan staan.
4. Maak een leeg dashboard en plak in de ruwe configuratie-editor de inhoud van
   [`dashboard/accustrategie_dashboard.yaml`](dashboard/accustrategie_dashboard.yaml).
   Het gebruikt de standaardnamen van de entiteiten. Heb je die hernoemd, pas ze
   dan ook in het dashboard aan.
5. Vul op het tabblad **Instellingen** alles in. Het blok **Controle** laat zien
   wat er nog ontbreekt.

Strategie actief staat na de installatie uit: alles rekent mee, er wordt niets
gestuurd.

## Overnemen uit v0.5

Zet bij de installatie het vinkje **overnemen uit v0.5** aan. Of doe het later
met de actie `accustrategie.overnemen_uit_v05` (Ontwikkelaarshulpmiddelen >
Acties).

| Wat | Hoe |
|---|---|
| Instellingen | Zoals ze in v0.5 staan |
| Verbruiksprofiel | De 24 geleerde uurwaarden, zonder het aparte apparaat |
| Apparaatprofiel (airco) | De 24 geleerde uurwaarden |
| Knoppen apparaat vandaag en morgen, zonbonus, uurprijzen | Zoals ze staan |
| Laatste meterstanden | Zodat de volgende meting aansluit |
| Werkelijke kosten | Vandaag en de vier dagen daarvoor |

**Niet** overgenomen: Strategie actief, het vermogen bij een reeks (begint op
3500 W) en de fasebeperking (die zit in Accupilot).

> **Heb je een apart apparaat, kies dan ook zijn energiemeter bij de bronnen.**
> Het gewone profiel uit v0.5 is het huis zonder dat apparaat. Zonder meter telt
> het apparaat niet mee en rekent het plan met te weinig verbruik. Het blok
> Controle waarschuwt daarvoor.

Doe je de actie nog een keer, dan overschrijft hij de waarden en profielen in
Accustrategie. In v0.5 verandert niets.

## Naast v0.5 laten meerekenen

Laat Strategie actief in Accustrategie uit. Beide strategieën rekenen dan naast
elkaar, elk met een eigen dashboard en een eigen profiel dat verder leert.

- **Het plan mag iets verschillen.** Accustrategie rekent met de start- en
  stopgrenzen van Accupilot en met 3500 W in een reeks.
- **De werkelijke kosten** moeten vrijwel gelijk zijn: beide lezen dezelfde
  meters.
- **De apparaatknoppen zijn los van elkaar.** Een automatisering die
  `input_boolean.strategie_apparaat_meenemen` of `..._morgen` zet, verandert
  niets in Accustrategie. Het blok Controle meldt het als ze verschillen. Pas
  die automatisering aan naar `switch.accustrategie_apparaat_vandaag` en
  `switch.accustrategie_apparaat_morgen`.

## Overstappen

Er mag maar één regeling tegelijk de batterij sturen.

1. Zet in v0.5 **Strategie Actief** uit.
2. Zet de automatisering van Gielz die de batterij regelt uit, en de
   automatisering *Zendure Strategie - vermogen* van v0.5. Heb je zelf nog
   automatiseringen die de batterij sturen, zet die dan ook uit.
3. Zet in Accupilot de eigen modus op **Nul op de meter** en zet **Sturing** aan.
   Kijk of de batterij goed regelt.
4. Controleer dat het blok Controle geen rode melding heeft.
5. Zet **Strategie actief** aan in Accustrategie. *Sturing door het plan* staat
   dan op **Stuurt**.

Verwijder v0.5 pas als alles een tijd goed loopt.

## Overrulen: zelf bepalen wat de batterij doet

Zet in Accupilot **Externe opdrachten** uit. De batterij volgt dan de modus die
je zelf in Accupilot kiest.

- Accustrategie zet die schakelaar nooit zelf aan of uit, ook niet na een
  herstart.
- Het plan rekent door. Het dashboard toont dat het genegeerd wordt.
- Zet je de schakelaar weer aan, dan stuurt het plan direct verder.

De modus in Accupilot kiezen terwijl Externe opdrachten aan staat, verandert het
plan niet.

| Sturing door het plan | Betekenis |
|---|---|
| Stuurt | De batterij volgt het plan |
| Genegeerd | Externe opdrachten staat uit |
| Leest alleen mee | Sturing staat uit in Accupilot |
| Geen plan | Er ontbreekt iets; zie het blok Controle |
| Uit | Strategie actief staat uit |

**Na een herstart van Home Assistant** geldt een paar seconden de eigen modus van
Accupilot, tot het plan weer stuurt. Laat die daarom op Nul op de meter staan.

## Teruggaan naar v0.5

1. Zet **Strategie actief** uit in Accustrategie. De lopende opdracht stopt
   meteen.
2. Zet **Sturing** uit in Accupilot.
3. Zet de automatiseringen die je bij het overstappen uitzette weer aan.
4. Zet in v0.5 **Strategie Actief** aan.

v0.5 heeft intussen gewoon doorgemeten, zolang je hem had laten staan.

## Hoe het werkt

1. **Prijzen:** import = (kaal + opslag + energiebelasting) × (1 + btw); export =
   kaal + exportvergoeding, overdag eventueel met zonbonus.
2. **Invoer:** zon uit Solcast, verbruik uit het geleerde profiel, plus het
   aparte apparaat op de dagen dat het meetelt.
3. **Plan:** per blok de voordeligste keuze tot het eind van de bekende prijzen.
4. **Sturen:** elke minuut wordt het plan opnieuw berekend, maar per kwartier
   valt één besluit.

| Letter | Opdracht aan Accupilot |
|---|---|
| N | Nul op de meter |
| H | Alleen laden (alleen zonne-overschot) |
| O | Alleen ontladen |
| C | Snel laden; in een reeks Handmatig met het vermogen bij reeks |
| X | Snel ontladen (houdt 5% reserve); in een reeks Handmatig |

- **Terugkijken:** de grafiek toont voor kwartieren die voorbij zijn de modus die bij
  het begin gekozen is, in dezelfde kleur maar doorzichtig. Grijs is niet bekend.
- **Naadloos:** een nieuwe opdracht vervangt de vorige direct. Dezelfde opdracht
  wordt elke 5 minuten verlengd en geldt 12 minuten.
- **Binnen een kwartier** wisselt hij alleen als de accu vol is of op de reserve
  komt.
- **Vol** is het maximale laadpercentage van Accupilot. Bij een maximum van 100%
  laadt hij door tot Accupilot *Laadlimiet bereikt* meldt.
- **Valt het plan weg,** dan loopt de opdracht nog 5 minuten door. Daarna geldt de
  eigen modus van Accupilot, tot er weer een plan is.
- **Leren:** elk kwartier schuift het profiel van dat uur een stukje richting het
  gemeten verbruik. Het apparaatprofiel leert alleen als *Apparaat vandaag* aan
  staat. Om middernacht neemt vandaag de stand van morgen over.
- **Geen aangenomen waarden:** ontbreekt een bron of instelling, dan is er geen
  plan in plaats van een plan met verkeerde cijfers.

## Instellingen

| Instelling | Betekenis |
|---|---|
| Opslag leverancier, Energiebelasting | Per kWh, zonder btw |
| Btw | Over de importprijs |
| Exportvergoeding | Vergoeding (+) of kosten (−) per teruggeleverde kWh |
| Zonbonus terugleveren, percentage | Extra op de exportprijs overdag bij een positieve prijs |
| Uurprijzen | Aan als je leverancier per uur afrekent |
| Minimale winstmarge | Wat laden uit het net minstens moet opleveren per kWh |
| Slijtagekosten | Per ontladen kWh |
| Lengte planblok | 15 tot 120 minuten |
| Voorzichtigheid zonvoorspelling | 0% = middenschatting, 100% = pessimistisch |
| Rendement laden, ontladen | Waar het plan mee rekent. Het gemeten rendement van Accupilot staat er ter info bij |
| Eigen verbruik in rust | Wat de batterij in rust zelf verbruikt |
| Laad- en ontlaadvermogen los kwartier | Nooit meer dan het snelle vermogen van Accupilot |
| Vermogen bij reeks | Bij twee of meer kwartieren achter elkaar |
| Leertempo verbruiksprofiel | 0 = niet bijleren, bijvoorbeeld tijdens vakantie |
| Verbruiksprofiel, Apparaatprofiel per uur | 24 waarden in W, met de hand te wijzigen. Leeg = opnieuw leren |

## Verschillen met v0.5

- De fasebeperking zit in Accupilot.
- De automatiseringen en de losse modules zitten in de integratie.
- De modusnamen zijn die van Accupilot.
- De kosten van het kwartier van 23:45 gebruiken de prijs van dat kwartier. v0.5
  nam de prijs van 00:00.
- Een zonvoorspelling met een ongeldige waarde maakt het plan niet beschikbaar.
  v0.5 telde die soms als 0.

## Problemen oplossen

| Probleem | Oplossing |
|---|---|
| Geen plan | Kijk in het blok Controle wat er ontbreekt |
| Nordpool wordt geweigerd | Gebruik een sensor per kWh zonder extra kosten (`additional_costs`) |
| Plan verspringt rond 13:00 | Normaal: de prijzen van morgen zijn binnen |
| Prijsverwachting 5 dagen niet zichtbaar | Alleen met EpexPredictor |

## Tests

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest
```

`tests/v05` laat het pakket en de automatiseringen van v0.5 (een ongewijzigde
kopie in `tests/v05/bron`) rekenen in een nagebootst Home Assistant en vergelijkt
de uitkomst. Met `V05_AANTAL=500` draaien er meer scenario's. `tests/integratie`
test de integratie en het dashboard met een nagebootste Accupilot.
`python -m tests.kern.vergelijk` vergelijkt de verwachte kosten met v0.5.

## Licentie

Niet-commercieel gebruik, zie [LICENSE](LICENSE).
