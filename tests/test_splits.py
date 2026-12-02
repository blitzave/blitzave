"""The split rule (refine/splits.py): pure, whole cents, made-up category ids."""

import pytest

from blitzave.refine.splits import percents, split_cents, whole_shares

SHARE_MAPS = [
    {1: 1},
    {1: 1, 2: 1},
    {1: 1, 2: 2},
    {1: 30, 2: 30, 3: 30, 4: 10},
    {1: 33, 2: 33, 3: 34},
    dict.fromkeys(range(1, 8), 1),
    {1: 99, 2: 1},
]


def test_ten_oh_one_in_half_is_five_oh_one_and_five_oh_oh():
    assert split_cents(-1001, {3: 50, 7: 50}) == {3: -501, 7: -500}
    assert split_cents(-1001, whole_shares({3: 0.5, 7: 0.5})) == {3: -501, 7: -500}


def test_a_hundred_dollars_at_one_share_to_two_is_33_33_and_66_67():
    assert split_cents(-10000, {4: 1, 9: 2}) == {9: -6667, 4: -3333}
    assert split_cents(10000, {4: 1, 9: 2}) == {9: 6667, 4: 3333}


def test_five_cents_at_30_30_30_10_rounds_the_larger_parts_down_instead():
    shares = {1: 30, 2: 30, 3: 30, 4: 10}
    assert split_cents(5, shares) == {1: 1, 2: 1, 3: 1, 4: 2}
    assert split_cents(-5, shares) == {1: -1, 2: -1, 3: -1, 4: -2}


def test_seven_cents_at_30_30_30_10_keeps_half_up():
    assert split_cents(7, {1: 30, 2: 30, 3: 30, 4: 10}) == {1: 2, 2: 2, 3: 2, 4: 1}


def test_33_33_34_adds_up_on_an_odd_cent():
    shares = {3: 33, 7: 33, 9: 34}
    assert split_cents(-1001, shares) == {9: -340, 3: -330, 7: -331}
    assert split_cents(-1000, shares) == {9: -340, 3: -330, 7: -330}


def test_equal_shares_go_by_category_id_lowest_first():
    result = split_cents(-1001, {7: 1, 3: 1})
    assert result == {3: -501, 7: -500}
    assert list(result) == [3, 7]


def test_one_category_takes_the_whole_amount():
    assert split_cents(-1234, {7: 1}) == {7: -1234}
    assert split_cents(-1234, {7: 33}) == {7: -1234}


def test_a_part_can_be_zero_cents():
    assert split_cents(1, {3: 1, 7: 1}) == {3: 1, 7: 0}
    assert split_cents(-1, {3: 33, 7: 33, 9: 34}) == {9: 0, 3: 0, 7: -1}


def test_a_negative_amount_is_the_same_split_with_its_sign():
    for amount in (1, 5, 1001, 10000):
        for shares in SHARE_MAPS:
            positive = split_cents(amount, shares)
            assert split_cents(-amount, shares) == {k: -v for k, v in positive.items()}


def test_every_split_adds_up_to_its_amount_and_no_part_changes_sign():
    for amount in range(-300, 301):
        if amount == 0:
            continue
        for shares in SHARE_MAPS:
            parts = split_cents(amount, shares)
            assert sum(parts.values()) == amount
            assert all(part * amount >= 0 for part in parts.values())


def test_only_the_ratio_of_shares_matters():
    results = [split_cents(-1001, s) for s in ({3: 1, 7: 1}, {3: 50, 7: 50}, {3: 7, 7: 7})]
    assert results[0] == results[1] == results[2]


@pytest.mark.parametrize("shares", [{}, {3: 0}, {3: -1}, {3: 1.5}, {3: True}])
def test_a_split_needs_whole_shares_above_zero(shares):
    with pytest.raises(ValueError):
        split_cents(-1001, shares)


def test_whole_shares_read_each_number_as_the_decimal_it_is_written_as():
    assert whole_shares({1: 0.33, 2: 0.33, 3: 0.34}) == {1: 33, 2: 33, 3: 34}
    assert whole_shares({1: 0.5, 2: 0.5}) == {1: 1, 2: 1}
    assert whole_shares({1: 1.0, 2: 2}) == {1: 1, 2: 2}
    assert whole_shares({1: 0.3, 2: 0.3, 3: 0.3, 4: 0.1}) == {1: 3, 2: 3, 3: 3, 4: 1}
    assert whole_shares({3: 33, 7: 67}) == {3: 33, 7: 67}


def test_shares_are_read_as_written_so_35_percent_of_10_cents_rounds_up():
    # The float 0.35 is really 0.34999...; as a share it must still be 35/100.
    assert split_cents(10, whole_shares({1: 0.35, 2: 0.3, 3: 0.35})) == {1: 4, 3: 4, 2: 2}


@pytest.mark.parametrize("bad", [0, -0.5, float("inf"), float("nan"), True, "0.5"])
def test_whole_shares_refuse_anything_but_a_number_above_zero(bad):
    with pytest.raises(ValueError):
        whole_shares({3: bad})


def test_percents_add_up_to_100():
    assert percents({3: -501, 7: -500}) == {3: 50, 7: 50}
    assert percents({9: -340, 3: -330, 7: -331}) == {9: 34, 3: 33, 7: 33}
    assert percents({1: 1, 2: 1, 3: 1}) == {1: 33, 2: 33, 3: 34}
    assert percents({3: 1, 7: 0}) == {3: 100, 7: 0}
    assert percents({7: -1234}) == {7: 100}
    assert percents({}) == {}


def test_percents_give_back_the_whole_percentages_that_were_split():
    splits = [
        {3: 50, 7: 50},
        {3: 33, 7: 33, 9: 34},
        {3: 60, 7: 40},
        {3: 10, 7: 90},
        {3: 25, 7: 25, 9: 50},
    ]
    for amount in (1001, 1000, 12101, 5000, 999, 250):
        for p in splits:
            assert percents(split_cents(-amount, p)) == p
    assert percents({1: 1, 2: 1, 3: 1, 4: 2}) == {1: 20, 2: 20, 3: 20, 4: 40}
