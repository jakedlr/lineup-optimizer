import itertools
import json
import math
from pathlib import Path

import pytest

from ppopt.payouts import (
    load_base_table,
    load_payouts,
    boost_tiers,
    hit_distribution,
    expected_return,
    slip_ev,
    break_even,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def table():
    return load_payouts(ROOT / "payouts.json")


def test_load_payouts_uses_int_keys(table):
    assert table["power"][3] == {3: 6.0}
    assert table["flex"][6] == {6: 25.0, 5: 2.0, 4: 0.4}
    assert table["flex"][2] == {2: 2.0, 1: 0.5}


def test_load_payouts_ignores_comment_keys(table):
    assert set(table) == {"power", "flex"}


def test_boost_matches_user_example():
    # 3-leg power 6x with a 1.4x boost pays 6 + 0.4 * 5 = 8x.
    assert boost_tiers({3: 6.0}, 1.4) == {3: pytest.approx(8.0)}


def test_boost_leaves_tiers_at_or_below_one_unchanged():
    assert boost_tiers({6: 25.0, 5: 2.0, 4: 0.4}, 1.4) == {
        6: pytest.approx(34.6),
        5: pytest.approx(2.4),
        4: 0.4,
    }
    assert boost_tiers({3: 3.0, 2: 1.0}, 2.0)[2] == 1.0


def test_hit_distribution_sums_to_one():
    dist = hit_distribution([0.6, 0.55, 0.7])
    assert sum(dist) == pytest.approx(1.0)
    assert len(dist) == 4


def test_hit_distribution_values():
    dist = hit_distribution([0.5, 0.5])
    assert dist == pytest.approx([0.25, 0.5, 0.25])


def test_expected_return_power():
    # P(all 3 hit) * 6
    assert expected_return([0.6, 0.6, 0.6], {3: 6.0}) == pytest.approx(0.216 * 6)


def test_slip_ev_cash_entry():
    ev, pct = slip_ev([0.6, 0.6, 0.6], {3: 6.0}, stake=10)
    assert ev == pytest.approx(10 * (0.216 * 6 - 1))
    assert pct == pytest.approx(0.216 * 6 - 1)


def test_slip_ev_bonus_entry_pays_profit_only():
    ev, pct = slip_ev([0.6, 0.6, 0.6], {3: 6.0}, stake=10, bonus=True)
    assert ev == pytest.approx(10 * 0.216 * 5)
    assert pct == pytest.approx(0.216 * 5)


def test_slip_ev_bonus_ignores_tiers_below_stake():
    # Flex 5: 3/5 at 0.4x returns nothing on a free entry.
    probs = [0.5] * 5
    tiers = {5: 10.0, 4: 2.0, 3: 0.4}
    ev, _ = slip_ev(probs, tiers, stake=1, bonus=True)
    assert ev == pytest.approx((1 / 32) * 9 + (5 / 32) * 1)


def test_slip_ev_boost():
    ev, _ = slip_ev([0.6, 0.6, 0.6], {3: 6.0}, stake=10, boost=1.4)
    assert ev == pytest.approx(10 * (0.216 * 8 - 1))


def test_bonus_and_boost_are_exclusive():
    with pytest.raises(ValueError):
        slip_ev([0.6, 0.6], {2: 3.0}, stake=10, bonus=True, boost=1.4)


def test_break_even_power_two():
    # 3x two-pick: p^2 * 3 = 1
    assert break_even({2: 3.0}, 2) == pytest.approx(3 ** -0.5)


def test_break_even_with_boost_is_lower():
    assert break_even({3: 6.0}, 3, boost=1.4) < break_even({3: 6.0}, 3)


def test_break_even_flex_six(table):
    p = break_even(table["flex"][6], 6)
    ev, _ = slip_ev([p] * 6, table["flex"][6], stake=1)
    assert ev == pytest.approx(0.0, abs=1e-9)
    assert 0.5 < p < 0.6


# --- picks that pay individually (Sleeper) ----------------------------------------------------
# Every figure below was read off the app (docs/EXPANSION.md §3), not worked out here.

NFL = (1.77, 1.62, 1.79, 1.86, 1.78, 1.78, 6.09, 1.87)
NHL = (1.78, 1.78, 1.81, 1.81, 1.75)
UNFITTED = (2.88, 3.96, 3.31, 3.11, 3.72)  # seen after the rule was written down


def sleeper():
    from ppopt.payouts import load_per_pick

    return load_per_pick(Path(__file__).resolve().parents[1] / "sleeper_payouts.json")


@pytest.mark.parametrize("multipliers, paid", [
    (NFL[:2], 2.86), (NFL[:3], 5.54), (NFL[:4], 9.92), (NFL[:5], 19.09), (NFL[:6], 33.87), (NFL[:7], 211.84),
    (NFL, 413.36), (NHL[:3], 6.19), (NHL[:4], 10.79), (NHL, 20.40),
    ((2.90, 3.96), 11.48), ((2.89, 3.96, 3.31), 40.91), ((2.89, 3.96, 3.31, 3.11), 122.52), (UNFITTED, 490.67),
    ((2.11, 1.85, 1.65), 6.95), ((1.78, 2.10, 1.82, 1.60, 1.78, 1.75), 37.97),
])
def test_max_pays_what_sleeper_showed(multipliers, paid):
    assert sleeper().payout("power", len(multipliers), multipliers) == pytest.approx(paid, rel=0.001, abs=0.01)


@pytest.mark.parametrize("multipliers, paid", [
    (NFL[:3], 2.98), (NFL[:4], 5.87), (NFL[:5], 9.78), (NFL[:6], 23.94), (NFL[:7], 142.50), (NFL, 279.40),
    (NHL[:3], 3.20), (NHL[:4], 6.25), (NHL, 10.30),
    ((2.89, 3.96, 3.31), 11.37), ((2.89, 3.96, 3.31, 3.11), 38.88), (UNFITTED, 155.29),
    ((2.11, 1.85, 1.65), 3.48), ((1.78, 2.10, 1.82, 1.60, 1.78, 1.75), 26.62),
])
def test_flex_pays_what_sleeper_showed_when_every_pick_hits(multipliers, paid):
    assert sleeper().payout("flex", len(multipliers), multipliers) == pytest.approx(paid, rel=0.01)


def test_flex_pays_only_the_combinations_that_hit():
    # The unfitted ladder's 3-pick, one miss: the app showed 3.66, its average over which pick missed.
    picks = (2.89, 3.96, 3.31)
    misses = [sleeper().payout("flex", 3, picks[:i] + picks[i + 1:]) for i in range(3)]
    assert sum(misses) / 3 == pytest.approx(3.66, rel=0.04)
    assert sleeper().payout("flex", 3, picks[:1]) == 0


@pytest.mark.parametrize("slip_type, cap", [("power", 1000), ("flex", 600)])
def test_a_sleeper_payout_is_capped(slip_type, cap):
    longshots = (2.88, 3.96, 3.31, 3.11, 3.72, 3.73)  # 1,824x by the rule; the app stopped at 1000x and 600x
    assert sleeper().payout(slip_type, 6, longshots) == cap


def test_the_cap_counts_in_the_ev():
    capped = sleeper().ev([(1.0, 4.0)] * 6, "power", 10)  # certain to hit, 4,096x and more without the cap
    assert capped == (pytest.approx(9990), pytest.approx(999))


@pytest.mark.parametrize("slip_type, size, needed", [("power", 2, 0.562), ("power", 3, 0.548)])
def test_what_a_usual_sleeper_pick_needs_to_break_even(slip_type, size, needed):
    assert sleeper().break_even(slip_type, size) / 1.78 == pytest.approx(needed, abs=0.0006)


def test_a_per_pick_flex_breaks_even_where_equal_picks_are_worth_the_stake():
    worth = sleeper().break_even("flex", 5)
    assert sleeper().ev([(worth / 1.78, 1.78)] * 5, "flex", 10)[0] == pytest.approx(0, abs=1e-6)


# --- Underdog: a base table, times the modifiers of the picks that hit ---------------------------

UNDERDOG = Path(__file__).resolve().parents[1] / "underdog_payouts.json"


def underdog():
    return load_base_table(UNDERDOG)


NHL_LADDER = [1.0, 0.88, 1.08, 1.07, 1.09, 1.13, 1.06, 0.86]
NBA_LADDER = [1.0, 0.91, 1.04, 1.0, 1.0, 1.05]


@pytest.mark.parametrize("modifiers, standard, flex", [  # read off the app on 2026-12-23, flex by number of misses
    ([0.91, 1.0, 1.0], 5.91, (2.95, 1.09)),
    (NHL_LADDER[:2], 3.08, ()),
    (NHL_LADDER[:3], 6.17, (3.08, 1.17)),
    (NHL_LADDER[:4], 12.2, (7.32, 1.61)),
    (NHL_LADDER[:5], 22.16, (11.08, 3.14)),
    (NHL_LADDER[:6], 43.83, (31.31, 3.70, 0.35)),
    (NHL_LADDER[:7], 86.3, (53.1, 4.14, 0.75)),
    (NHL_LADDER, 137.01, (91.34, 3.98, 1.50)),
    (NBA_LADDER[:2], 3.18, ()),
    (NBA_LADDER[:3], 6.15, (3.07, 1.13)),
    (NBA_LADDER[:4], 11.35, (6.81, 1.45)),
    (NBA_LADDER[:5], 18.92, (9.46, 2.60)),
    (NBA_LADDER, 34.78, (24.84, 2.83, 0.27)),
])
def test_a_slip_shows_what_underdog_showed(modifiers, standard, flex):
    model, size = underdog(), len(modifiers)
    # The app cuts digits off, and its "up to" figures have the lowest modifiers miss.
    def cut(paid):
        return int(paid * 100 + 1e-6) / 100

    assert cut(model.shown("power", size, modifiers)) == standard
    best_first = sorted(modifiers, reverse=True)
    assert tuple(cut(model.shown("flex", size, best_first[:size - miss])) for miss in range(len(flex))) == flex


def test_a_flex_that_misses_pays_only_the_modifiers_of_its_hits():
    [ev, share] = underdog().ev([(1.0, 1.1), (1.0, 1.0), (0.0, 5.0)], "flex", 10)
    assert share == pytest.approx(0.95 * 1.09 * 1.1 - 1) and ev == pytest.approx(10 * share)


def test_the_payout_factor_scales_what_comes_back_and_is_read_from_the_file(tmp_path):
    raw = json.loads(UNDERDOG.read_text())
    (tmp_path / "mine.json").write_text(json.dumps({**raw, "payout_factor": 0.5}))
    mine, picks = load_base_table(tmp_path / "mine.json"), [(0.6, 1.0), (0.55, 1.06), (0.5, 1.2)]
    for slip_type in ("power", "flex"):
        usual, halved = underdog().ev(picks, slip_type, 10)[1] + 1, mine.ev(picks, slip_type, 10)[1] + 1
        assert halved / usual == pytest.approx(0.5 / 0.95)


@pytest.mark.parametrize("factor", [None, 0, -1, "0.95", True])
def test_a_payout_factor_that_cannot_be_used_is_refused(tmp_path, factor):
    (tmp_path / "mine.json").write_text(json.dumps({**json.loads(UNDERDOG.read_text()), "payout_factor": factor}))
    with pytest.raises(ValueError, match="payout_factor needs a number above 0"):
        load_base_table(tmp_path / "mine.json")


def test_what_an_underdog_pick_needs_to_break_even():
    model = underdog()
    assert model.break_even("power", 3) == pytest.approx(0.545, abs=0.0005)
    for slip_type, size in (("power", 5), ("flex", 3), ("flex", 6), ("flex", 8)):
        worth = model.break_even(slip_type, size)
        assert model.ev([(worth, 1.0)] * size, slip_type, 10)[0] == pytest.approx(0, abs=1e-6)


@pytest.mark.parametrize("modifier", [0.6, 0.9, 1.0, 1.06, 1.5, 4.0])
@pytest.mark.parametrize("slip_type, size", [("power", 3), ("flex", 3), ("flex", 6)])
def test_a_legs_break_even_is_where_it_leaves_an_even_slip_even(slip_type, size, modifier):
    model = underdog()
    even = model.break_even(slip_type, size)
    needed = model.leg_break_even(slip_type, size, modifier)
    if needed <= 1:
        others = [(even, 1.0)] * (size - 1)
        assert model.ev([*others, (needed, modifier)], slip_type, 10)[0] == pytest.approx(0, abs=1e-9)
        assert model.leg_value(slip_type, size, needed, modifier) == pytest.approx(1)


def test_a_payout_factor_typed_as_a_percentage_is_refused(tmp_path):
    (tmp_path / "mine.json").write_text(json.dumps({**json.loads(UNDERDOG.read_text()), "payout_factor": 95}))
    with pytest.raises(ValueError, match="0.95 means 95%"):
        load_base_table(tmp_path / "mine.json")


# --- promos where picks pay their own multipliers ------------------------------------------------

def _enumerated(model, picks, slip_type, turned):
    """The average of `turned(payout)` over every outcome, told apart one by one."""
    size, total = len(picks), 0.0
    for hits in itertools.product((True, False), repeat=size):
        won = [m for (_, m), hit in zip(picks, hits) if hit]
        shown = model.payout(slip_type, size, won) if hasattr(model, "payout") else 0.95 * model.shown(slip_type, size, won)
        total += math.prod(p if hit else 1 - p for (p, _), hit in zip(picks, hits)) * turned(shown)
    return total


@pytest.mark.parametrize("platform", ["sleeper", "underdog"])
@pytest.mark.parametrize("slip_type, size", [("power", 2), ("power", 5), ("flex", 3), ("flex", 6)])
def test_a_boost_raises_the_profit_and_a_bonus_entry_pays_the_profit_only(platform, slip_type, size):
    model, scale = (sleeper(), 1.78) if platform == "sleeper" else (underdog(), 1.0)
    picks = [(0.45 + 0.03 * i, scale * (1.12 - 0.04 * i)) for i in range(size)]
    boosted = _enumerated(model, picks, slip_type, lambda x: 1 + 1.25 * (x - 1) if x > 1 else x) - 1
    assert model.ev(picks, slip_type, 10, boost=1.25) == pytest.approx((10 * boosted, boosted))
    free = _enumerated(model, picks, slip_type, lambda x: max(x - 1, 0))
    assert model.ev(picks, slip_type, 10, bonus=True) == pytest.approx((10 * free, free))


def test_a_boost_counts_the_payout_cap():
    assert sleeper().ev([(1.0, 4.0)] * 6, "power", 1, boost=1.5)[1] == pytest.approx(1 + 1.5 * 999 - 1)


def test_a_sleeper_slip_with_a_promo_pick_gets_no_size_bonus():
    picks = [2.07, 1.98, 1.78]  # slip A in docs/EXPANSION.md: its third pick was free
    assert sleeper().payout("power", 3, picks, promo_pick=True) == pytest.approx(7.29, abs=0.01)
    assert sleeper().payout("flex", 3, picks, promo_pick=True) == pytest.approx(3.77, abs=0.01)
    certain = [(1.0, m) for m in picks]
    assert sleeper().ev(certain, "power", 1, promo_pick=True)[1] < sleeper().ev(certain, "power", 1)[1]
    assert sleeper().payout("flex", 8, [1.0] * 8, promo_pick=True) == pytest.approx(1)  # the entry, spread and no more


@pytest.mark.parametrize("platform, multiplier", [("sleeper", 1.5), ("sleeper", 2.6), ("underdog", 0.85), ("underdog", 1.4)])
@pytest.mark.parametrize("slip_type, size", [("power", 3), ("flex", 3), ("flex", 6)])
def test_a_legs_break_even_under_a_boost_leaves_an_even_slip_even(platform, multiplier, slip_type, size):
    model, usual = (sleeper(), 1.78) if platform == "sleeper" else (underdog(), 1.0)
    even = model.break_even(slip_type, size, 1.25)
    assert even < model.break_even(slip_type, size)
    needed = model.leg_break_even(slip_type, size, multiplier, 1.25)
    slip = [(even / usual, usual)] * (size - 1) + [(needed, multiplier)]
    assert model.ev(slip, slip_type, 1, boost=1.25)[1] == pytest.approx(0, abs=1e-9)
    assert model.leg_value(slip_type, size, needed, multiplier, 1.25) == pytest.approx(1)


@pytest.mark.parametrize("slip_type, size", [("power", 3), ("flex", 5), ("flex", 8)])
def test_a_sleeper_promo_picks_break_even_counts_the_size_bonus_its_slip_loses(slip_type, size):
    even = sleeper().break_even(slip_type, size) / 1.78
    needed = sleeper().leg_break_even(slip_type, size, 2.05, promo_pick=True)
    slip = [(even, 1.78)] * (size - 1) + [(needed, 2.05)]
    assert sleeper().ev(slip, slip_type, 1, promo_pick=True)[1] == pytest.approx(0, abs=1e-9)
    assert needed > sleeper().leg_break_even(slip_type, size, 2.05)
    assert sleeper().leg_value(slip_type, size, needed, 2.05, promo_pick=True) == pytest.approx(1)
    assert sleeper().leg_value(slip_type, size, even, 1.78) == pytest.approx(1)  # on one scale with the others
