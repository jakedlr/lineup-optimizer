import itertools
import math
import random

import pytest

from ppopt.models import Leg
from ppopt.payouts import FixedTable, PerPick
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
