"""
Team colors for the web page: the crowd's shirts, the court paint, the jumbotron.

Presentation only, so it lives in web/ rather than the engine.
(primary, secondary) as hex. Keyed by city code (see scripts/cities.py); tweak freely.
"""

TEAM_COLORS: dict[str, tuple[str, str]] = {
    "ATL": ("#E03A3E", "#C1D32F"),
    "BKN": ("#000000", "#FFFFFF"),
    "BOS": ("#007A33", "#BA9653"),
    "CHA": ("#1D1160", "#00788C"),
    "CHI": ("#CE1141", "#000000"),
    "CLE": ("#860038", "#FDBB30"),
    "DAL": ("#00538C", "#B8C4CA"),
    "DEN": ("#0E2240", "#FEC524"),
    "DET": ("#C8102E", "#1D42BA"),
    "SF": ("#1D428A", "#FFC72C"),
    "HOU": ("#CE1141", "#C4CED4"),
    "IND": ("#002D62", "#FDBB30"),
    "ING": ("#C8102E", "#1D428A"),
    "LA": ("#552583", "#FDB927"),
    "MEM": ("#5D76A9", "#12173F"),
    "MIA": ("#98002E", "#F9A01B"),
    "MIL": ("#00471B", "#EEE1C6"),
    "MIN": ("#0C2340", "#78BE20"),
    "NOL": ("#0C2340", "#C8102E"),
    "NYC": ("#006BB6", "#F58426"),
    "OKC": ("#007AC1", "#EF3B24"),
    "ORL": ("#0077C0", "#C4CED4"),
    "PHI": ("#006BB6", "#ED174C"),
    "PHX": ("#1D1160", "#E56020"),
    "POR": ("#E03A3E", "#000000"),
    "SAC": ("#5A2D81", "#63727A"),
    "SA": ("#C4CED4", "#000000"),
    "TOR": ("#CE1141", "#000000"),
    "SLC": ("#4E2A84", "#000000"),
    "WAS": ("#002B5C", "#E31837"),
}

FALLBACK = ("#8B96A8", "#E8ECF2")


def colors_for(abbreviation: str) -> dict[str, str]:
    """A team's colors as {"primary", "secondary"}; gray for an unknown code."""
    primary, secondary = TEAM_COLORS.get(abbreviation, FALLBACK)
    return {"primary": primary, "secondary": secondary}
