"""Vaste waarden en de lijst instellingen."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.const import Platform

DOMAIN = "accustrategie"
NAAM = "Accustrategie"
VERSIE = "0.4.0"

PLATFORMS = [Platform.NUMBER, Platform.SENSOR, Platform.SWITCH, Platform.TEXT]

# Bronnen (config flow)
CONF_NORDPOOL = "nordpool"
CONF_P1_AFNAME = "p1_afname"
CONF_P1_TERUGLEVERING = "p1_teruglevering"
CONF_ZON_VANDAAG = "zon_vandaag"
CONF_ZON_MORGEN = "zon_morgen"
CONF_ZON_OPBRENGST = "zon_opbrengst"
CONF_APPARAAT_ENERGIE = "apparaat_energie"
CONF_APPARAAT_NAAM = "apparaat_naam"
CONF_OVERNEMEN = "overnemen_v05"

METER_EENHEDEN = {"Wh": 0.001, "kWh": 1.0, "MWh": 1000.0}


@dataclass(frozen=True)
class Instelling:
    """Een instelling als getal, met dezelfde grenzen en stap als v0.5."""

    key: str
    naam: str
    laag: float
    hoog: float
    stap: float
    eenheid: str
    icon: str
    schuif: bool = False
    v05: str | None = None  # input_number van v0.5, voor het overnemen
    begin: float | None = None  # None = eerst zelf invullen


INSTELLINGEN: tuple[Instelling, ...] = (
    # Prijzen
    Instelling("opslag", "Opslag leverancier", 0, 0.5, 0.001, "€/kWh", "mdi:cash-plus", v05="strategie_opslag_leverancier"),
    Instelling("energiebelasting", "Energiebelasting", 0, 1, 0.001, "€/kWh", "mdi:cash-plus", v05="strategie_energiebelasting"),
    Instelling("btw", "Btw", 0, 50, 0.1, "%", "mdi:percent", v05="strategie_btw"),
    Instelling("exportvergoeding", "Exportvergoeding", -0.25, 0.25, 0.001, "€/kWh", "mdi:transmission-tower-export", v05="strategie_exportvergoeding"),
    Instelling("zonbonus_percentage", "Zonbonus percentage", 0, 25, 1, "%", "mdi:percent", v05="strategie_zonbonus_percentage"),
    # Beslissing
    Instelling("winstmarge", "Minimale winstmarge", 0, 0.5, 0.001, "€/kWh", "mdi:cash-check", v05="strategie_minimale_winstmarge"),
    Instelling("slijtage", "Slijtagekosten", 0, 0.2, 0.0001, "€/kWh", "mdi:battery-heart-variant", v05="strategie_slijtagekosten"),
    Instelling("planblok", "Lengte planblok", 15, 120, 15, "min", "mdi:timer-cog-outline", v05="strategie_planblok_minuten"),
    Instelling("zon_voorzichtigheid", "Voorzichtigheid zonvoorspelling", 0, 100, 5, "%", "mdi:weather-partly-cloudy", schuif=True, v05="strategie_zon_voorzichtigheid"),
    # Batterij
    Instelling("rendement_laden", "Rendement laden", 50, 100, 0.5, "%", "mdi:battery-arrow-up", v05="strategie_rendement_laden"),
    Instelling("rendement_ontladen", "Rendement ontladen", 50, 100, 0.5, "%", "mdi:battery-arrow-down", v05="strategie_rendement_ontladen"),
    Instelling("eigen_verbruik", "Eigen verbruik in rust", 0, 50, 1, "W", "mdi:battery-clock-outline", v05="strategie_eigen_verbruik_batterij"),
    # Vermogen
    Instelling("laadvermogen_los", "Laadvermogen los kwartier", 400, 12000, 10, "W", "mdi:battery-charging-high", v05="strategie_laadvermogen_planning"),
    Instelling("ontlaadvermogen_los", "Ontlaadvermogen los kwartier", 400, 12000, 10, "W", "mdi:battery-arrow-up", v05="strategie_ontlaadvermogen_planning"),
    # Bewust een eigen beginwaarde, niet uit v0.5: daar gold de fasebeperking nog.
    Instelling("laadvermogen_reeks", "Laadvermogen bij reeks", 400, 12000, 10, "W", "mdi:battery-charging-high", begin=3500),
    Instelling("ontlaadvermogen_reeks", "Ontlaadvermogen bij reeks", 400, 12000, 10, "W", "mdi:battery-arrow-up", begin=3500),
    # Profiel
    Instelling("leertempo", "Leertempo verbruiksprofiel", 0, 30, 1, "% per dag", "mdi:school-outline", schuif=True, v05="strategie_profiel_leertempo"),
)  # fmt: skip


@dataclass(frozen=True)
class Schakelaar:
    """Een aan/uit-instelling."""

    key: str
    naam: str
    icon: str
    v05: str | None = None  # input_boolean van v0.5, voor het overnemen


SCHAKELAARS: tuple[Schakelaar, ...] = (
    # Strategie actief wordt bewust niet overgenomen: standaard uit.
    Schakelaar("actief", "Strategie actief", "mdi:battery-sync"),
    Schakelaar("zonbonus", "Zonbonus terugleveren", "mdi:white-balance-sunny", "strategie_zonbonus_terugleveren"),
    Schakelaar("uurprijzen", "Uurprijzen", "mdi:clock-time-four-outline", "strategie_uurprijzen"),
    Schakelaar("apparaat_vandaag", "Apparaat vandaag", "mdi:power-plug-outline", "strategie_apparaat_meenemen"),
    Schakelaar("apparaat_morgen", "Apparaat morgen", "mdi:calendar-arrow-right", "strategie_apparaat_meenemen_morgen"),
)  # fmt: skip

# Tot en met 0.3 één instelling voor laden en ontladen samen
OUD_VERMOGEN_REEKS = "vermogen_reeks"

# Opslag van v0.5 (input_text), voor het overnemen
V05_PROFIEL = "input_text.strategie_verbruiksprofiel_per_uur"
V05_APPARAAT_PROFIEL = "input_text.strategie_apparaat_profiel_per_uur"
V05_KWARTIERMETING = "input_text.strategie_kwartiermeting"
V05_APPARAAT_METING = "input_text.strategie_apparaat_meting"
V05_WERKELIJK_VANDAAG = "input_text.strategie_werkelijk_vandaag"
V05_WERKELIJK_DAG = "input_text.strategie_werkelijk_dag_{}"

# Accupilot: entiteiten op unique_id 'accupilot_<sleutel>'
ACCUPILOT = "accupilot"
AP_SOC = ("sensor", "laadpercentage")
AP_CAPACITEIT = ("sensor", "totale_capaciteit")
AP_VERMOGEN = ("sensor", "vermogen")
AP_SOC_LIMIET = ("sensor", "soc_limiet")
AP_ENERGIE_IMPORT = ("sensor", "energie_import")  # geladen
AP_ENERGIE_EXPORT = ("sensor", "energie_export")  # ontladen
AP_OPDRACHT = ("sensor", "opdracht")
AP_MIN_SOC = ("number", "minimaal_laadpercentage")
AP_MAX_SOC = ("number", "maximaal_laadpercentage")
AP_MAX_LAAD = ("number", "max_laadvermogen")
AP_MAX_ONTLAAD = ("number", "max_ontlaadvermogen")
AP_OMVORMER_LAAD = ("number", "omvormer_max_laden")
AP_OMVORMER_ONTLAAD = ("number", "omvormer_max_ontladen")
AP_SNEL_LAAD = ("number", "snel_laadvermogen")
AP_SNEL_ONTLAAD = ("number", "snel_ontlaadvermogen")
AP_LADEN_STARTEN = ("number", "laden_starten_bij")
AP_LADEN_STOPPEN = ("number", "laden_stoppen_onder")
AP_OPLAADMARGE = ("number", "oplaadmarge")
AP_ONTLADEN_STARTEN = ("number", "ontladen_starten_bij")
AP_ONTLADEN_STOPPEN = ("number", "ontladen_stoppen_onder")
AP_ONTLAADMARGE = ("number", "ontlaadmarge")
AP_EXTERNE_OPDRACHTEN = ("switch", "externe_opdrachten")
AP_STURING = ("switch", "sturing")
AP_MODUS = ("select", "modus")

SOC_LIMIET = {"Normale werking": 0, "Laadlimiet bereikt": 1, "Ontlaadlimiet bereikt": 2}
EIGEN_MODUS_GEWENST = "Nul op de meter"
