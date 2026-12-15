"""Authoritative offline Country, AS Number & Intelligence Jurisdiction catalogue (Phase 14)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

JurisdictionBloc = Literal["five_eyes", "nine_eyes", "fourteen_eyes", "non_aligned"]
RiskLevel = Literal["low", "moderate", "high", "critical"]


@dataclass(frozen=True)
class CountryProfile:
    code: str
    iso3: str
    name: str
    region: str
    lat: float
    lon: float
    as_number: str
    as_org: str
    jurisdiction_bloc: JurisdictionBloc
    hub_city: str

    def to_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "iso3": self.iso3,
            "name": self.name,
            "region": self.region,
            "lat": self.lat,
            "lon": self.lon,
            "as_number": self.as_number,
            "as_org": self.as_org,
            "jurisdiction_bloc": self.jurisdiction_bloc,
            "hub_city": self.hub_city,
        }


COUNTRIES_CATALOGUE: list[CountryProfile] = [
    # Five Eyes
    CountryProfile(
        "US",
        "USA",
        "United States",
        "North America",
        39.0438,
        -77.4874,
        "AS3356",
        "Lumen Technologies",
        "five_eyes",
        "Ashburn",
    ),
    CountryProfile(
        "GB",
        "GBR",
        "United Kingdom",
        "Europe",
        51.5074,
        -0.1278,
        "AS5089",
        "Virgin Media / LINX",
        "five_eyes",
        "London",
    ),
    CountryProfile(
        "CA",
        "CAN",
        "Canada",
        "North America",
        43.6532,
        -79.3832,
        "AS577",
        "Bell Canada",
        "five_eyes",
        "Toronto",
    ),
    CountryProfile(
        "AU", "AUS", "Australia", "Oceania", -33.8688, 151.2093, "AS1221", "Telstra", "five_eyes", "Sydney"
    ),
    CountryProfile(
        "NZ",
        "NZL",
        "New Zealand",
        "Oceania",
        -36.8485,
        174.7633,
        "AS4771",
        "Spark NZ",
        "five_eyes",
        "Auckland",
    ),
    # Nine Eyes (additional 4 beyond Five Eyes)
    CountryProfile(
        "FR", "FRA", "France", "Europe", 48.8566, 2.3522, "AS12876", "Scaleway / Online", "nine_eyes", "Paris"
    ),
    CountryProfile(
        "NL",
        "NLD",
        "Netherlands",
        "Europe",
        52.3676,
        4.9041,
        "AS16276",
        "OVH / AMS-IX",
        "nine_eyes",
        "Amsterdam",
    ),
    CountryProfile(
        "DK", "DNK", "Denmark", "Europe", 55.6761, 12.5683, "AS3292", "TDC Holding", "nine_eyes", "Copenhagen"
    ),
    CountryProfile(
        "NO", "NOR", "Norway", "Europe", 59.9139, 10.7522, "AS2119", "Telenor", "nine_eyes", "Oslo"
    ),
    # Fourteen Eyes (additional 5 beyond Nine Eyes)
    CountryProfile(
        "DE",
        "DEU",
        "Germany",
        "Europe",
        50.1109,
        8.6821,
        "AS24940",
        "Hetzner Online",
        "fourteen_eyes",
        "Frankfurt",
    ),
    CountryProfile(
        "SE",
        "SWE",
        "Sweden",
        "Europe",
        59.3293,
        18.0686,
        "AS1299",
        "Arelion (Telia)",
        "fourteen_eyes",
        "Stockholm",
    ),
    CountryProfile(
        "BE", "BEL", "Belgium", "Europe", 50.8503, 4.3517, "AS5432", "Proximus", "fourteen_eyes", "Brussels"
    ),
    CountryProfile(
        "IT", "ITA", "Italy", "Europe", 45.4642, 9.1900, "AS3269", "TIM Sparkle", "fourteen_eyes", "Milan"
    ),
    CountryProfile(
        "ES", "ESP", "Spain", "Europe", 40.4168, -3.7038, "AS3352", "Telefonica", "fourteen_eyes", "Madrid"
    ),
    # Privacy-Strong / Non-Aligned Europe
    CountryProfile(
        "CH",
        "CHE",
        "Switzerland",
        "Europe",
        47.3769,
        8.5417,
        "AS3303",
        "Swisscom / Zurich IX",
        "non_aligned",
        "Zurich",
    ),
    CountryProfile(
        "IS",
        "ISL",
        "Iceland",
        "Europe",
        64.1466,
        -21.9426,
        "AS6677",
        "Siminn / Advania",
        "non_aligned",
        "Reykjavik",
    ),
    CountryProfile(
        "RO", "ROU", "Romania", "Europe", 44.4268, 26.1025, "AS8708", "RCS & RDS", "non_aligned", "Bucharest"
    ),
    CountryProfile(
        "FI",
        "FIN",
        "Finland",
        "Europe",
        60.1699,
        24.9384,
        "AS24940",
        "Hetzner Helsinki",
        "non_aligned",
        "Helsinki",
    ),
    CountryProfile(
        "AT", "AUT", "Austria", "Europe", 48.2082, 16.3738, "AS8447", "A1 Telekom", "non_aligned", "Vienna"
    ),
    CountryProfile(
        "PL", "POL", "Poland", "Europe", 52.2297, 21.0122, "AS5617", "Orange Polska", "non_aligned", "Warsaw"
    ),
    CountryProfile(
        "PT",
        "PRT",
        "Portugal",
        "Europe",
        38.7223,
        -9.1393,
        "AS3243",
        "MEO / EllaLink",
        "non_aligned",
        "Lisbon",
    ),
    CountryProfile(
        "IE", "IRL", "Ireland", "Europe", 53.3498, -6.2603, "AS5466", "Eircom", "non_aligned", "Dublin"
    ),
    CountryProfile(
        "CZ",
        "CZE",
        "Czechia",
        "Europe",
        50.0755,
        14.4378,
        "AS6830",
        "CESNET / NIX.CZ",
        "non_aligned",
        "Prague",
    ),
    CountryProfile(
        "UA", "UKR", "Ukraine", "Europe", 50.4501, 30.5234, "AS6849", "Ukrtelecom", "non_aligned", "Kyiv"
    ),
    CountryProfile(
        "TR",
        "TUR",
        "Turkey",
        "Europe/Asia",
        41.0082,
        28.9784,
        "AS9121",
        "Turk Telekom",
        "non_aligned",
        "Istanbul",
    ),
    CountryProfile(
        "RU", "RUS", "Russia", "Eurasia", 55.7558, 37.6173, "AS12389", "Rostelecom", "non_aligned", "Moscow"
    ),
    # Asia-Pacific & Middle East
    CountryProfile(
        "PK",
        "PAK",
        "Pakistan",
        "South Asia",
        24.8607,
        67.0011,
        "AS17557",
        "PTCL / PIE Karachi",
        "non_aligned",
        "Karachi",
    ),
    CountryProfile(
        "IN",
        "IND",
        "India",
        "South Asia",
        19.0760,
        72.8777,
        "AS9498",
        "Bharti Airtel",
        "non_aligned",
        "Mumbai",
    ),
    CountryProfile(
        "SG",
        "SGP",
        "Singapore",
        "Southeast Asia",
        1.3521,
        103.8198,
        "AS7473",
        "Singtel",
        "non_aligned",
        "Singapore",
    ),
    CountryProfile(
        "JP",
        "JPN",
        "Japan",
        "East Asia",
        35.6762,
        139.6503,
        "AS2497",
        "IIJ Internet Initiative",
        "non_aligned",
        "Tokyo",
    ),
    CountryProfile(
        "KR",
        "KOR",
        "South Korea",
        "East Asia",
        37.5665,
        126.9780,
        "AS4766",
        "Korea Telecom",
        "non_aligned",
        "Seoul",
    ),
    CountryProfile(
        "TW",
        "TWN",
        "Taiwan",
        "East Asia",
        25.0330,
        121.5654,
        "AS3462",
        "Chunghwa Telecom",
        "non_aligned",
        "Taipei",
    ),
    CountryProfile(
        "CN",
        "CHN",
        "China",
        "East Asia",
        39.9042,
        116.4074,
        "AS4134",
        "China Telecom",
        "non_aligned",
        "Beijing",
    ),
    CountryProfile(
        "IR", "IRN", "Iran", "Middle East", 35.6892, 51.3890, "AS12880", "TIC / DCI", "non_aligned", "Tehran"
    ),
    CountryProfile(
        "AE",
        "ARE",
        "United Arab Emirates",
        "Middle East",
        25.2048,
        55.2708,
        "AS5384",
        "Etisalat / UAE-IX",
        "non_aligned",
        "Dubai",
    ),
    CountryProfile(
        "SA",
        "SAU",
        "Saudi Arabia",
        "Middle East",
        21.4858,
        39.1925,
        "AS25019",
        "Saudi Telecom",
        "non_aligned",
        "Jeddah",
    ),
    CountryProfile(
        "ID",
        "IDN",
        "Indonesia",
        "Southeast Asia",
        -6.2088,
        106.8456,
        "AS7713",
        "Telkom Indonesia",
        "non_aligned",
        "Jakarta",
    ),
    CountryProfile(
        "MY",
        "MYS",
        "Malaysia",
        "Southeast Asia",
        3.1390,
        101.6869,
        "AS4788",
        "TM Net",
        "non_aligned",
        "Kuala Lumpur",
    ),
    CountryProfile(
        "VN", "VNM", "Vietnam", "Southeast Asia", 21.0285, 105.8542, "AS45899", "VNPT", "non_aligned", "Hanoi"
    ),
    # Africa
    CountryProfile(
        "EG",
        "EGY",
        "Egypt",
        "North Africa",
        31.2001,
        29.9187,
        "AS8452",
        "Telecom Egypt",
        "non_aligned",
        "Alexandria",
    ),
    CountryProfile(
        "ZA",
        "ZAF",
        "South Africa",
        "Southern Africa",
        -33.9249,
        18.4241,
        "AS3741",
        "Internet Solutions",
        "non_aligned",
        "Cape Town",
    ),
    CountryProfile(
        "NG",
        "NGA",
        "Nigeria",
        "West Africa",
        6.5244,
        3.3792,
        "AS37148",
        "MainOne Lagos",
        "non_aligned",
        "Lagos",
    ),
    CountryProfile(
        "KE",
        "KEN",
        "Kenya",
        "East Africa",
        -4.0435,
        39.6682,
        "AS33771",
        "Safaricom Mombasa",
        "non_aligned",
        "Mombasa",
    ),
    CountryProfile(
        "MA",
        "MAR",
        "Morocco",
        "North Africa",
        33.5731,
        -7.5898,
        "AS6713",
        "Maroc Telecom",
        "non_aligned",
        "Casablanca",
    ),
    # Latin America
    CountryProfile(
        "BR",
        "BRA",
        "Brazil",
        "South America",
        -23.5505,
        -46.6333,
        "AS26599",
        "Telefonica Brasil",
        "non_aligned",
        "Sao Paulo",
    ),
    CountryProfile(
        "AR",
        "ARG",
        "Argentina",
        "South America",
        -34.6037,
        -58.3816,
        "AS7303",
        "Telecom Argentina",
        "non_aligned",
        "Buenos Aires",
    ),
    CountryProfile(
        "CL",
        "CHL",
        "Chile",
        "South America",
        -33.4489,
        -70.6693,
        "AS7418",
        "Telefonica Chile",
        "non_aligned",
        "Santiago",
    ),
    CountryProfile(
        "MX",
        "MEX",
        "Mexico",
        "North America",
        19.4326,
        -99.1332,
        "AS8151",
        "Uninet / Telmex",
        "non_aligned",
        "Mexico City",
    ),
]

COUNTRIES_BY_CODE: dict[str, CountryProfile] = {c.code: c for c in COUNTRIES_CATALOGUE}
COUNTRIES_BY_CODE["UK"] = COUNTRIES_BY_CODE["GB"]

BLOC_LABELS: dict[JurisdictionBloc, str] = {
    "five_eyes": "Five Eyes",
    "nine_eyes": "Nine Eyes",
    "fourteen_eyes": "Fourteen Eyes",
    "non_aligned": "Non-Aligned",
}


def resolve_country(code: str | None) -> CountryProfile | None:
    if not code:
        return None
    norm = code.strip().upper()
    if norm == "UK":
        norm = "GB"
    return COUNTRIES_BY_CODE.get(norm)


def nearest_country_for_coords(lat: float, lon: float) -> CountryProfile:
    """Resolve the nearest curated country profile for arbitrary (lat, lon) coordinates."""
    best = COUNTRIES_CATALOGUE[0]
    best_dist = float("inf")
    for c in COUNTRIES_CATALOGUE:
        d = (c.lat - lat) ** 2 + (c.lon - lon) ** 2
        if d < best_dist:
            best_dist = d
            best = c
    return best


def evaluate_path_jurisdiction_risk(
    *,
    guard_country: str | None,
    guard_as: str | None,
    guard_bloc: JurisdictionBloc | None,
    exit_country: str | None,
    exit_as: str | None,
    exit_bloc: JurisdictionBloc | None,
    shared_cable_corridor: bool = False,
) -> dict[str, object]:
    """Evaluate End-to-End Timing Correlation jurisdiction & AS risk for a Guard→Exit pair."""
    reasons: list[str] = []
    risk_level: RiskLevel = "low"

    if guard_as and exit_as and guard_as == exit_as:
        risk_level = "critical"
        reasons.append(f"Guard and Exit share the same Autonomous System ({guard_as}).")

    if guard_country and exit_country and guard_country == exit_country:
        risk_level = "critical"
        c = resolve_country(guard_country)
        cname = c.name if c else guard_country
        reasons.append(f"Guard and Exit are both located in {cname} ({guard_country}).")

    # Five Eyes is a subset of Nine Eyes, which is a subset of Fourteen Eyes
    if guard_bloc and exit_bloc:
        if guard_bloc == exit_bloc and guard_bloc != "non_aligned":
            if risk_level != "critical":
                risk_level = "high"
            reasons.append(
                f"Guard and Exit both operate inside the {BLOC_LABELS[guard_bloc]} intelligence bloc."
            )
        elif guard_bloc != "non_aligned" and exit_bloc != "non_aligned":
            if risk_level not in ("critical", "high"):
                risk_level = "high"
            reasons.append(
                f"Guard ({BLOC_LABELS[guard_bloc]}) and Exit ({BLOC_LABELS[exit_bloc]}) "
                "both fall within the Fourteen Eyes signals-intelligence umbrella."
            )

    if shared_cable_corridor:
        if risk_level == "low":
            risk_level = "moderate"
        reasons.append("Both circuit legs traverse the same submarine cable chokepoint corridor.")

    if not reasons:
        reasons.append("Guard and Exit span disjoint countries, ASes, and non-overlapping blocs.")

    return {
        "risk_level": risk_level,
        "reasons": reasons,
        "guard_country": guard_country,
        "guard_as": guard_as,
        "guard_bloc": guard_bloc,
        "exit_country": exit_country,
        "exit_as": exit_as,
        "exit_bloc": exit_bloc,
    }
