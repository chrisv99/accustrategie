# Accustrategie

<img src="custom_components/accustrategie/brand/logo.png" alt="Logo van Accustrategie" height="96">

Bepaalt per kwartier wat je Zendure-thuisbatterij moet doen, op basis van dynamische stroomprijzen, de zonvoorspelling en je eigen verbruik. De opdrachten gaan naar de batterij via [Accupilot](https://github.com/chrisv99/accupilot).

[Installeren](#installeren) · [Functies](#functies) · [Accupilot en zelf ingrijpen](#accupilot-en-zelf-ingrijpen) · [Veiligheidsfuncties](#veiligheidsfuncties) · [Schermen](#schermen) · [Handleiding](docs/handleiding.md)

Gemaakt voor een dynamisch energiecontract met prijzen per kwartier of per uur.

## Installeren

### Wat je nodig hebt

**Software**

- Home Assistant 2026.10 of nieuwer
- [Accupilot](https://github.com/chrisv99/accupilot) 0.2 of nieuwer, werkend met je batterij
- de Marketplace (voorheen HACS)
- de [Nordpool-integratie](https://github.com/custom-components/nordpool) voor de stroomprijzen

**Sensoren uit je eigen Home Assistant**

| Sensor | Apparaatklasse | Eenheid | Waarde | Nodig |
|---|---|---|---|---|
| Nordpool-prijs | `monetary` | EUR/kWh | De **kale prijs**, zonder opslag, belasting, btw of extra kosten | Verplicht |
| P1: totale afname | `energy` | Wh, kWh of MWh | Meterstand | Verplicht |
| P1: totale teruglevering | `energy` | Wh, kWh of MWh | Meterstand | Verplicht |
| Solcast: voorspelling vandaag en morgen | | | Voorspelling van [Solcast](https://github.com/BJReplay/ha-solcast-solar) | Optioneel, met zonnepanelen |
| Zonne-opbrengst | `energy` | Wh, kWh of MWh | Meterstand van alle zonnepanelen samen | Nodig met zonnepanelen |
| Apart apparaat, bijvoorbeeld de airco of laadpaal | `energy` | Wh, kWh of MWh | Meterstand van dat apparaat | Optioneel |

De sensoren moeten aan het volgende voldoen:

- Een meterstand is een oplopende teller, geen vermogen in W.
- De Nordpool-sensor heeft de attributen `raw_today`, `raw_tomorrow` en `tomorrow_valid`, en `additional_costs_current_hour` staat op 0. Opslag, belasting en btw vul je in Accustrategie in.
- De Solcast-sensoren hebben het attribuut `detailedForecast`.
- Heb je zonnepanelen, kies dan ook de meterstand van de opbrengst. Zonder die meter schat Accustrategie je verbruik overdag te laag.

**Voor het dashboard**

| Kaart of integratie | Nodig | Installeren |
|---|---|---|
| [echarts-card](https://github.com/tvcsantos/echarts-card) 4 of nieuwer | Verplicht | Voeg `https://github.com/tvcsantos/echarts-card` in de Marketplace toe als eigen repository, categorie *Dashboard* |
| [card-mod](https://github.com/thomasloven/lovelace-card-mod) | Verplicht | Via de Marketplace |
| [EpexPredictor](https://github.com/b3nn0/EpexPredictor) | Optioneel, voor de prijsverwachting van 5 dagen | Via de Marketplace. Kies regio NL en zet opslag en belasting op 0 |

### Stappen

1. Installeer echarts-card en card-mod.
2. Voeg `https://github.com/chrisv99/accustrategie` toe als eigen repository in de Marketplace, categorie *Integratie*, en installeer *Accustrategie*.
3. Herstart Home Assistant.
4. Ga naar **Instellingen → Apparaten & diensten → Integratie toevoegen**, kies *Accustrategie* en kies je sensoren. Klopt een sensor niet, dan staat erbij wat er mis is.
5. Voeg het dashboard toe, zie hieronder.
6. Vul op het tabblad *Instellingen* je prijzen en batterijgegevens in. Het blok *Controle* toont wat nog ontbreekt.

### Dashboard toevoegen

Het dashboard zit in de integratie, je hoeft niets te kopiëren.

1. Ververs na het herstarten de pagina in je browser.
2. Ga naar **Instellingen → Dashboards → Dashboard toevoegen**.
3. Kies onder *Community-dashboards* **Accustrategie**, geef een titel en bevestig.

Het dashboard werkt mee met elke nieuwe versie. Wil je het zelf aanpassen, zie de [handleiding](docs/handleiding.md#dashboard-zelf-aanpassen).

Na het installeren staat *Strategie actief* uit: het plan wordt berekend, maar er gaat niets naar de batterij tot jij dat aanzet.

## Functies

### Hoe het werkt

1. **Prijzen:** importprijs = (kale prijs + opslag + energiebelasting) × (1 + btw). De exportprijs is de kale prijs plus de exportvergoeding, overdag eventueel met zonbonus.
2. **Verwachting:** de zon komt uit Solcast, het verbruik uit je geleerde profiel.
3. **Plan:** voor elk blok de voordeligste keuze, tot het eind van de bekende prijzen.
4. **Sturen:** het plan wordt elke minuut opnieuw berekend. Per kwartier valt één besluit.

| Keuze van het plan | Wat de batterij doet |
|---|---|
| Nul op de meter | Laadt met zonne-overschot en ontlaadt naar het huis |
| Alleen laden | Laadt met zonne-overschot, ontlaadt niet |
| Alleen ontladen | Ontlaadt naar het huis, laadt niet |
| Snel laden | Laadt ook van het net |
| Snel ontladen | Ontlaadt ook naar het net |

Duurt snel laden of ontladen meerdere kwartieren achter elkaar, dan geldt het *laadvermogen* of *ontlaadvermogen bij reeks*. Die kun je lager zetten dan het vermogen voor een los kwartier. Het dashboard toont welk vermogen op dit moment geldt.

### Verbruik leren

Na installatie begint het verbruik op 0 W, zodat je meteen een plan ziet. De eerste dag neemt elk uur de gemeten waarde over; uren die nog niet gemeten zijn krijgen het gemiddelde. Daarna past Accustrategie het profiel elk kwartier een stukje aan. Hoe snel, stel je in met het leertempo.

Een groot apparaat, zoals de airco of laadpaal, kun je apart laten leren. Met de schakelaars *Apparaat vandaag* en *Apparaat morgen* bepaal je of het plan er rekening mee houdt. Die kun je ook vanuit een automatisering bedienen.

### Meekijken

Staat *Strategie actief* uit, dan **rekent Accustrategie alleen**. Je ziet het plan en de kosten, zonder dat er iets naar de batterij gaat. Zo controleer je je instellingen zonder risico.

### Dashboard

- **Planning:** prijs, plan, laadpercentage, zon en verbruik van vandaag en morgen. Voorbije kwartieren tonen doorzichtig wat er gekozen was.
- **Planning in tijden:** per periode wat de batterij doet en waarom.
- **Prijsverwachting:** vijf dagen vooruit, met EpexPredictor. Het plan gebruikt deze verwachting niet.
- **Kosten:** verwacht voor vandaag en morgen, en werkelijk voor vandaag en de vier dagen daarvoor.
- **Instellingen:** alle instellingen, met een controle op wat ontbreekt.

Alle instellingen staan in de [handleiding](docs/handleiding.md#alle-instellingen).

## Accupilot en zelf ingrijpen

[Accupilot](https://github.com/chrisv99/accupilot) stuurt de batterij aan. Accustrategie geeft het tijdelijke opdrachten met `accupilot.geef_opdracht` en past geen instellingen van de batterij aan.

Wil je zelf bepalen wat de batterij doet, zet dan in Accupilot *Externe opdrachten* uit. De batterij volgt dan de modus die je in Accupilot kiest. Het plan rekent door, en na het aanzetten stuurt het direct weer.

| Sturing door het plan | Betekenis |
|---|---|
| Stuurt | De batterij volgt het plan |
| Genegeerd | *Externe opdrachten* staat uit |
| Leest alleen mee | *Sturing* staat uit in Accupilot |
| Geen plan | Er ontbreekt iets, zie het blok *Controle* |
| Uit | *Strategie actief* staat uit |

## Veiligheidsfuncties

| Beveiliging | Werking |
|---|---|
| Niets zonder toestemming | *Strategie actief* staat na het installeren uit. Accustrategie zet *Externe opdrachten* nooit zelf aan |
| Geen aangenomen waarden | Ontbreekt een verplichte sensor of instelling, dan is er geen plan |
| Opdrachten lopen af | Een opdracht geldt 12 minuten en wordt elke 5 minuten vernieuwd. Stopt Accustrategie, dan neemt de eigen modus van Accupilot het over |
| Plan valt weg | Na 5 minuten zonder plan stopt de opdracht |
| Niet heen en weer | Een nieuwe berekening verandert de opdracht pas vanaf het volgende kwartier |

Vermogensgrenzen, laadgrenzen en fasebewaking regelt Accupilot, zie de [veiligheidsfuncties van Accupilot](https://github.com/chrisv99/accupilot#veiligheidsfuncties).

> [!WARNING]
> Laat nooit twee systemen tegelijk sturen. Zet andere strategieën en pakketten uit voordat je *Strategie actief* aanzet.

Het plan rust op voorspellingen van zon en verbruik. Een besparing is niet gegarandeerd.

## Schermen

Het dashboard zit in de integratie. Kleuren en achtergrond hangen af van je thema.

**Planning:** prijs en plan voor vandaag en morgen.

<img src="docs/schermen/breed-plan.jpg" alt="Grafiek met prijs, plan, laadpercentage, zon en verbruik van vandaag en morgen" width="880">

**Vooruit:** de prijsverwachting van vijf dagen en de planning in tijden.

<img src="docs/schermen/breed-verwachting.jpg" alt="Prijsverwachting van vijf dagen en de planning in tijden" width="880">

**Kosten:** verwacht en werkelijk, hier met voorbeeldcijfers.

<img src="docs/schermen/breed-kosten.jpg" alt="Verwachte en werkelijke kosten" width="880">

**Instellingen:** prijzen, vermogen, rendement en verbruiksprofiel.

<img src="docs/schermen/breed-instellingen.jpg" alt="Instellingen op een breed scherm" width="880">

**Op de telefoon**

| Status | Vandaag |
|:---:|:---:|
| <img src="docs/schermen/status.jpg" alt="Status op de telefoon" width="380"> | <img src="docs/schermen/vandaag.jpg" alt="Grafiek van vandaag op de telefoon" width="380"> |

## Licentie

Deze integratie is gratis voor persoonlijk, niet-commercieel gebruik. Zie [LICENSE](LICENSE).
