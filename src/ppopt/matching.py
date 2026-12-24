"""Name normalization, team/stat lookup and parsing of user-entered picks."""

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .models import PromoLeg

_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}
_GAME_SEPARATOR = re.compile(r"\s+vs?\.?\s+|\s*@\s*|\s*-\s*", re.IGNORECASE)
_PICK = re.compile(r"^\s*(over|under|more|less)\s+(\d+(?:\.\d+)?)\s+(.+?)(?:\s+@\s*(\d+(?:\.\d+)?)x?)?\s*$", re.IGNORECASE)
_SIDES = {"over": "over", "more": "over", "under": "under", "less": "under"}


def _clean(text: str) -> str:
    """Lowercase, strip accents and punctuation, collapse whitespace."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"[^a-z0-9\s]", "", text)
    return " ".join(text.split())


def normalize_name(name: str) -> str:
    """Player-name key: accents, punctuation and generational suffixes removed."""
    words = _clean(name).split()
    while len(words) > 1 and words[-1] in _SUFFIXES:
        words.pop()
    return " ".join(words)


def config_file(root: str | Path, name: str) -> Path:
    """`root/config/name` if the user dropped an edited copy there, else the built-in `root/name`."""
    root = Path(root)
    override = root / "config" / name
    return override if override.is_file() else root / name


def _load(path: Path) -> dict:
    return {k: v for k, v in json.loads(path.read_text()).items() if not k.startswith("_")}


@dataclass
class Config:
    teams: dict[str, dict[str, list[str]]]
    stats: dict[str, dict]
    aliases: dict[str, str]

    @classmethod
    def load(cls, root: str | Path) -> "Config":
        root = Path(root)
        return cls(
            teams=_load(config_file(root, "teams.json")),
            stats=_load(config_file(root, "stats.json")),
            aliases=_load(config_file(root, "aliases.json")),
        )

    def player_key(self, name: str) -> str:
        key = normalize_name(name)
        return self.aliases.get(key, key)

    def resolve_team(self, sport: str, text: str) -> str | None:
        """Canonical abbreviation for an abbreviation, full name or nickname."""
        needle = _clean(text)
        suffix_match = None
        for abbr, aliases in self.teams.get(sport, {}).items():
            names = [_clean(a) for a in [abbr, *aliases]]
            if needle in names:
                return abbr
            for name in names:
                # "LA Clippers" -> "clippers"; skip short abbreviations to avoid false hits.
                if len(name) > 4 and needle.endswith(" " + name):
                    if suffix_match is None or len(name) > suffix_match[1]:
                        suffix_match = (abbr, len(name))
        return suffix_match[0] if suffix_match else None

    def platform_stat(self, platform: str, sport: str, name: str) -> str | None:
        """Canonical stat for a platform's own name for it, or None if unmapped."""
        mapping = self.stats.get(sport, {}).get(platform, {})
        wanted = name.strip().lower()
        for listed, canonical in mapping.items():
            if listed.lower() == wanted or canonical == wanted:
                return canonical
        return None

    def stat_label(self, sport: str, stat: str) -> str:
        """PrizePicks' display name for a canonical stat."""
        for name, canonical in self.stats.get(sport, {}).get("prizepicks", {}).items():
            if canonical == stat:
                return name
        return stat

    def stat_model(self, sport: str, stat: str) -> tuple[str, float | None]:
        spec = self.stats[sport]["models"][stat]
        return spec["model"], spec.get("cv")


def game_id(sport: str, teams: frozenset[str]) -> str:
    return f"{sport}:{'-'.join(sorted(teams))}"


def matchup_label(gid: str) -> str:
    """'NFL:CHI-NE' -> 'CHI vs NE' (inverse of game_id)."""
    return " vs ".join(gid.split(":", 1)[1].split("-"))


def parse_game(sport: str, text: str, cfg: Config) -> frozenset[str]:
    """'CHI vs NE' / 'NE @ CHI' / 'Bears - Patriots' -> {'CHI', 'NE'}."""
    parts = [p for p in _GAME_SEPARATOR.split(text.strip()) if p]
    if len(parts) != 2:
        raise ValueError(f"can't read game {text!r}; use e.g. 'CHI vs NE'")
    teams = []
    for part in parts:
        abbr = cfg.resolve_team(sport, part)
        if abbr is None:
            raise ValueError(f"unknown {sport} team {part!r} in {text!r}")
        teams.append(abbr)
    if teams[0] == teams[1]:
        raise ValueError(f"game {text!r} lists the same team twice")
    return frozenset(teams)


def parse_pick(sport: str, text: str, cfg: Config) -> tuple[str, float, str, float | None]:
    """'Over 215.5 Pass Yards' -> ('over', 215.5, 'pass_yards', None). With '@1.78' after it, 1.78 is the pick's
    multiplier."""
    m = _PICK.match(text)
    if not m:
        raise ValueError(f"can't read pick {text!r}; use e.g. 'Over 215.5 Pass Yards'")
    side, line, stat_name = _SIDES[m[1].lower()], float(m[2]), m[3]
    if line % 1 != 0.5:
        raise ValueError(f"line {line} in {text!r} must be a half-point line (e.g. {int(line)}.5)")
    stat = cfg.platform_stat("prizepicks", sport, stat_name)
    if stat is None and stat_name in cfg.stats[sport]["models"]:  # one PrizePicks has no name for
        stat = stat_name
    if stat is None:
        raise ValueError(f"unknown {sport} stat {stat_name!r}; add it to stats.json")
    multiplier = float(m[4]) if m[4] else None
    if multiplier == 0:
        raise ValueError(f"the multiplier in {text!r} must be more than 0")
    return side, line, stat, multiplier


def parse_promo_leg(values: list[str], cfg: Config, platform: str = "prizepicks") -> PromoLeg:
    """Parse the four --promoLeg values: SPORT GAME PLAYER PICK."""
    sport_raw, game, player, pick = values
    sport = sport_raw.strip().upper()
    if sport not in cfg.stats:
        raise ValueError(f"unknown sport {sport_raw!r}; choose from {', '.join(cfg.stats)}")
    side, line, stat, multiplier = parse_pick(sport, pick, cfg)
    return PromoLeg(
        sport=sport,
        teams=parse_game(sport, game, cfg),
        player=player.strip(),
        stat=stat,
        line=line,
        side=side,
        platform=platform,
        multiplier=multiplier,
    )
