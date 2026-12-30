"""
How each team appears in the game: by its home city only, never its team name.

Keyed by the NBA's own abbreviation (what stats.nba.com returns), mapped to
(city, short code). Los Angeles has two teams, so the one that plays in
Inglewood (Intuit Dome) is listed by that city.
"""

CITIES: dict[str, tuple[str, str]] = {
    "ATL": ("Atlanta", "ATL"),
    "BKN": ("Brooklyn", "BKN"),
    "BOS": ("Boston", "BOS"),
    "CHA": ("Charlotte", "CHA"),
    "CHI": ("Chicago", "CHI"),
    "CLE": ("Cleveland", "CLE"),
    "DAL": ("Dallas", "DAL"),
    "DEN": ("Denver", "DEN"),
    "DET": ("Detroit", "DET"),
    "GSW": ("San Francisco", "SF"),
    "HOU": ("Houston", "HOU"),
    "IND": ("Indianapolis", "IND"),
    "LAC": ("Inglewood", "ING"),
    "LAL": ("Los Angeles", "LA"),
    "MEM": ("Memphis", "MEM"),
    "MIA": ("Miami", "MIA"),
    "MIL": ("Milwaukee", "MIL"),
    "MIN": ("Minneapolis", "MIN"),
    "NOP": ("New Orleans", "NOL"),
    "NYK": ("New York", "NYC"),
    "OKC": ("Oklahoma City", "OKC"),
    "ORL": ("Orlando", "ORL"),
    "PHI": ("Philadelphia", "PHI"),
    "PHX": ("Phoenix", "PHX"),
    "POR": ("Portland", "POR"),
    "SAC": ("Sacramento", "SAC"),
    "SAS": ("San Antonio", "SA"),
    "TOR": ("Toronto", "TOR"),
    "UTA": ("Salt Lake City", "SLC"),
    "WAS": ("Washington", "WAS"),
}
