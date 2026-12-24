import itertools
import math
import random
import time
from dataclasses import replace
from pathlib import Path

import pytest

from ppopt.models import Leg
from ppopt.payouts import FixedTable, PerPick, load_base_table, load_per_pick
from ppopt.slips import best_slips
from ppopt.slips import best_slip as best_slip_under

POWER = {2: {2: 3.0}, 3: {3: 6.0}, 4: {4: 10.0}}
TABLE = FixedTable({"power": POWER, "flex": {3: {3: 3.0, 2: 1.0}}})


def best_slip(legs, slip_type, tiers, stake):
    size = max(tiers)
    return best_slip_under(legs, FixedTable({slip_type: {size: tiers}}), slip_type, size, stake)


def leg(game, prob, player=None, promo=False):
    return Leg(
        sport="NBA",
        game_id=game,
        player=player or f"{game}-{prob}",
        stat="points",
        line=20.5,
        side="over",
        prob=prob,
        promo=promo,
    )


def test_one_leg_per_game():
    legs = [leg("A", 0.70), leg("A", 0.68), leg("B", 0.60), leg("C", 0.55)]
    slip = best_slip(legs, "power", POWER[3], stake=10)
    games = [l.game_id for l in slip.legs]
    assert len(set(games)) == len(games) == 3
    assert {l.prob for l in slip.legs} == {0.70, 0.60, 0.55}


def test_picks_best_leg_per_game():
    legs = [leg("A", 0.60), leg("A", 0.70), leg("B", 0.65)]
    slip = best_slip(legs, "power", POWER[2], stake=10)
    assert {l.prob for l in slip.legs} == {0.70, 0.65}


def test_not_enough_games_returns_none():
    legs = [leg("A", 0.7), leg("A", 0.6)]
    assert best_slip(legs, "power", POWER[2], stake=10) is None


def test_ev_is_computed():
    legs = [leg("A", 0.6), leg("B", 0.6)]
    slip = best_slip(legs, "power", POWER[2], stake=10)
    assert slip.ev == pytest.approx(10 * (0.36 * 3 - 1))


def test_at_most_one_promo_leg():
    legs = [leg("A", 0.9, promo=True), leg("B", 0.85, promo=True), leg("C", 0.55), leg("D", 0.52)]
    slip = best_slip(legs, "power", POWER[3], stake=10)
    assert sum(l.promo for l in slip.legs) == 1
    assert {l.prob for l in slip.legs} == {0.9, 0.55, 0.52}


def test_promo_slot_falls_back_to_non_promo_leg_in_same_game():
    # Promo B is used, so B's non-promo leg can't be; A's best non-promo leg is used instead.
    legs = [leg("A", 0.95, promo=True), leg("A", 0.60), leg("B", 0.90, promo=True), leg("C", 0.50)]
    slip = best_slip(legs, "power", POWER[3], stake=10)
    assert {l.prob for l in slip.legs} == {0.90, 0.60, 0.50}


def _brute_force(legs, tiers, size):
    from ppopt.payouts import slip_ev

    best = None
    for combo in itertools.combinations(legs, size):
        if len({l.game_id for l in combo}) < size or sum(l.promo for l in combo) > 1:
            continue
        ev = slip_ev([l.prob for l in combo], tiers, stake=10)[0]
        best = ev if best is None else max(best, ev)
    return best


@pytest.mark.parametrize("seed", range(20))
def test_matches_brute_force(seed):
    import random

    rng = random.Random(seed)
    legs = [
        leg(rng.choice("ABCDEF"), round(rng.uniform(0.4, 0.8), 3), player=str(i), promo=rng.random() < 0.2)
        for i in range(12)
    ]
    for size, tiers in POWER.items():
        slip = best_slip(legs, "power", tiers, stake=10)
        brute = _brute_force(legs, tiers, size)
        if brute is None:
            assert slip is None
        else:
            assert slip.ev == pytest.approx(brute)


def test_best_slips_sorted_by_ev_and_filters():
    legs = [leg(g, 0.6) for g in "ABCD"]
    slips = best_slips(legs, TABLE, stake=10)
    assert [s.ev for s in slips] == sorted((s.ev for s in slips), reverse=True)
    assert {(s.slip_type, s.size) for s in slips} == {("power", 2), ("power", 3), ("power", 4), ("flex", 3)}

    only = best_slips(legs, TABLE, stake=10, types=["power"], sizes=[3])
    assert [(s.slip_type, s.size) for s in only] == [("power", 3)]


def test_best_slips_bonus_skips_flex():
    legs = [leg(g, 0.6) for g in "ABCD"]
    slips = best_slips(legs, TABLE, stake=10, bonus=True)
    assert slips and all(s.slip_type == "power" for s in slips)
    assert best_slips(legs, TABLE, stake=10, bonus=True, types=["flex"]) == []


def test_best_slips_passes_promo_options():
    legs = [leg(g, 0.6) for g in "AB"]
    boosted = best_slips(legs, TABLE, stake=10, types=["power"], sizes=[2], boost=1.4)[0]
    assert boosted.ev == pytest.approx(10 * (0.36 * (1 + 1.4 * 2) - 1))


# --- platforms that price picks individually --------------------------------------------------

SLEEPER = PerPick({"power": {2: {2: 1.0}, 3: {3: 1.08}, 5: {5: 1.1235}},
                   "flex": {3: {2: 1.0}, 5: {3: 0.72, 4: 0.19, 5: 0.235}}}, caps={"power": 1000, "flex": 600})


def paying(game, prob, multiplier, player):
    return Leg(sport="NBA", game_id=game, player=player, stat="points", line=20.5, side="over", prob=prob,
               multiplier=multiplier, platform="sleeper")


def test_a_longer_shot_that_pays_enough_beats_a_likelier_leg_in_the_same_game():
    legs = [paying("A", 0.60, 1.55, "likelier"), paying("A", 0.45, 2.20, "worth more"), paying("B", 0.55, 1.80, "b")]
    slip = best_slip_under(legs, SLEEPER, "power", 2, stake=10)
    assert {l.player for l in slip.legs} == {"worth more", "b"}
    # 0.45 x 2.20 = 0.99 and 0.55 x 1.80 = 0.99: a slip worth 0.9801 of its stake.
    assert slip.ev == pytest.approx(-0.199)


def _slow_ev(combo, weights):
    """Every outcome in turn: what the hits pay, times how likely that outcome is."""
    n, total = len(combo), 0.0
    for hits in itertools.product((True, False), repeat=n):
        chance = 1.0
        for leg, hit in zip(combo, hits):
            chance *= leg.prob if hit else 1 - leg.prob
        won = [leg.multiplier for leg, hit in zip(combo, hits) if hit]
        for k, weight in weights.items():
            groups = list(itertools.combinations(range(n), k))
            total += chance * weight * sum(math.prod(won_group) for won_group in itertools.combinations(won, k)) / len(groups)
    return 10 * (total - 1)


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("slip_type, size", [("power", 3), ("flex", 3), ("power", 5), ("flex", 5)])
def test_a_per_pick_slip_matches_brute_force_on_nine_games(seed, slip_type, size):
    rng = random.Random(seed)
    legs = []
    for game in "ABCDEFGHI":
        for n in range(rng.choice((1, 2))):
            multiplier = round(rng.uniform(1.5, 3.2), 2)
            legs.append(paying(game, rng.uniform(0.85, 1.1) / multiplier, multiplier, f"{game}{n}"))
    best = max(_slow_ev(combo, SLEEPER.table[slip_type][size]) for combo in itertools.combinations(legs, size)
               if len({l.game_id for l in combo}) == size)
    assert best_slip_under(legs, SLEEPER, slip_type, size, stake=10).ev == pytest.approx(best)


UNDERDOG = load_base_table(Path(__file__).resolve().parents[1] / "underdog_payouts.json")
REAL_SLEEPER = load_per_pick(Path(__file__).resolve().parents[1] / "sleeper_payouts.json")


def _underdog_board(rng, games, per_game, least=0.3):
    return [paying(f"g{g}", p := rng.uniform(least, 0.68), max(0.6, rng.gauss(0.54, 0.02) / p), f"p{g}-{i}")
            for g in range(games) for i in range(per_game)]


def _brute_best(legs, model, slip_type, size):
    by_game = {}
    for l in legs:
        by_game.setdefault(l.game_id, []).append(l)
    return max(model.ev([(l.prob, l.multiplier) for l in chosen], slip_type, 1)[1]
               for games in itertools.combinations(by_game.values(), size) for chosen in itertools.product(*games))


@pytest.mark.parametrize("least", [0.3, 0.05], ids=["usual picks", "long shots, to 10x and more"])
@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("slip_type, size", [("power", 3), ("flex", 3), ("flex", 4), ("flex", 5), ("flex", 6)])
def test_a_base_table_slip_matches_brute_force_on_nine_games(seed, slip_type, size, least):
    legs = _underdog_board(random.Random(seed), 9, 3, least)
    slip = best_slip_under(legs, UNDERDOG, slip_type, size, 1)
    assert len({l.game_id for l in slip.legs}) == size
    lost = _brute_best(legs, UNDERDOG, slip_type, size) - slip.ev_pct
    assert lost == pytest.approx(0, abs=1e-9)


def test_a_flex_reaches_every_game_when_one_game_has_most_of_the_best_legs():
    legs = [paying("busy", 0.6, 1.1, f"b{i}") for i in range(30)] + [paying(f"g{i}", 0.5, 1.0, f"q{i}") for i in range(7)]
    assert {s.size for s in best_slips(legs, UNDERDOG, 1, types=["flex"])} == set(range(3, 9))


def test_every_size_of_a_big_board_is_built_quickly():
    legs = _underdog_board(random.Random(1), 14, 60)
    started = time.perf_counter()
    slips = best_slips(legs, UNDERDOG, 1)
    assert len(slips) == 13 and time.perf_counter() - started < 3


@pytest.mark.parametrize("seed", range(3))
@pytest.mark.parametrize("promo", [{"bonus": True}, {"boost": 1.25}, {"boost": 3.0}], ids=["bonus", "25% boost", "3x boost"])
@pytest.mark.parametrize("platform, slip_type, size", [
    ("sleeper", "power", 3), ("sleeper", "flex", 4), ("underdog", "power", 3), ("underdog", "flex", 4)])
def test_the_best_slip_under_a_promo_matches_brute_force(seed, promo, platform, slip_type, size):
    model, scale = (REAL_SLEEPER, 1.78) if platform == "sleeper" else (UNDERDOG, 1.0)
    legs = [paying(l.game_id, l.prob, l.multiplier * scale, l.player)
            for l in _underdog_board(random.Random(seed), 7, 3, least=0.15)]
    by_game = {}
    for l in legs:
        by_game.setdefault(l.game_id, []).append(l)
    best = max(model.ev([(l.prob, l.multiplier) for l in chosen], slip_type, 1, **promo)[1]
               for games in itertools.combinations(by_game.values(), size) for chosen in itertools.product(*games))
    assert best_slip_under(legs, model, slip_type, size, 1, **promo).ev_pct == pytest.approx(best)


@pytest.mark.parametrize("platform", ["sleeper", "underdog"])
def test_a_flex_around_a_promo_pick_matches_brute_force(platform):
    model, scale = (REAL_SLEEPER, 1.78) if platform == "sleeper" else (UNDERDOG, 1.0)
    legs = [paying(l.game_id, l.prob, l.multiplier * scale, l.player)
            for l in _underdog_board(random.Random(3), 7, 3, least=0.15)]
    free = replace(paying("g0", 0.97, scale, "free"), promo=True)
    others = [l for l in legs if l.game_id != "g0"]
    best = max(model.ev([(l.prob, l.multiplier) for l in (free, *chosen)], "flex", 1, promo_pick=True)[1]
               for chosen in itertools.combinations(others, 3) if len({l.game_id for l in chosen}) == 3)
    slip = best_slip_under([*legs, free], model, "flex", 4, 1)
    assert slip.legs[0].promo and slip.ev_pct == pytest.approx(best)


def test_a_big_board_under_a_boost_is_built_quickly():
    legs = [paying(l.game_id, l.prob, l.multiplier * 1.78, l.player) for l in _underdog_board(random.Random(1), 14, 60, 0.1)]
    started = time.perf_counter()
    best_slips(legs, REAL_SLEEPER, 1, boost=1.25)
    best_slips(legs, UNDERDOG, 1, boost=1.25)
    assert time.perf_counter() - started < 8


@pytest.mark.parametrize("seed", range(20))
def test_the_best_slip_is_close_to_brute_force_when_the_payout_cap_bites(seed):
    rng = random.Random(seed)
    legs = [paying(f"g{g}", p, 0.95 / p * rng.uniform(0.9, 1.1), f"p{g}{i}")
            for g in range(6) for i, p in enumerate((rng.uniform(0.05, 0.12), rng.uniform(0.15, 0.3), rng.uniform(0.4, 0.55)))]
    games = [[l for l in legs if l.game_id == f"g{g}"] for g in range(6)]
    best = max(REAL_SLEEPER.ev([(l.prob, l.multiplier) for l in chosen], "power", 1)[1]
               for four in itertools.combinations(games, 4) for chosen in itertools.product(*four))
    assert best_slip_under(legs, REAL_SLEEPER, "power", 4, 1).ev_pct == pytest.approx(best, abs=0.05)
