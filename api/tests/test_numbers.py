"""A model that compares two numbers wrongly must not reach the customer."""

import pytest
from cited_engine.llm import Model, ModelsUnavailable, ask_live

from bot.numbers import Checked, wrong_comparison

GEMINI, NEXT = Model("fake", "gemini", 5), Model("fake", "next", 5)


@pytest.mark.parametrize("text", [  # all but the last four were really written by a model
    "40 days is over the 60 day limit for unopened items [1].",
    "40 days is over the 30-day limit for opened items [1] and over the 60-day limit for "
    "unopened items [2].",
    "40 days is over the 30-day limit for opened items [1] and the 60-day limit for unopened "
    "items [2].",
    "Yes, 5 years is under the 3-year limit [1].",
    "No, 1 pm on Tuesday is after 2 pm on a working day [1].",
    "40 days [1] is over the 60‑day limit.", "£60 is under the £50 limit [1].",
    "40 days exceeds the 60-day limit [1].", "3,500 metres is below the 3,000 metres limit [1]."])
def test_wrong_comparisons_are_found(text):
    assert wrong_comparison(text)


@pytest.mark.parametrize("text", [
    "40 days is under the 60-day limit [1].", "60 days is within the 60-day limit [1].",
    "2 and a half years is under the 3-year warranty limit [1].", "60 is over the 50 limit [1].",
    "£45 is not over the £50 limit for free standard delivery [1].",
    "Wednesday at 4 pm is later than the 2 pm cutoff time [1].",
    "Tuesday 1 pm is before 2 pm, so it will leave today [1].", "11 am is before 2 pm [1].",
    "12 pm is before 2 pm [1].", "3,500 metres is over the 3,000 metres limit [1].",
    "40 days is over the 30-day limit for opened items [1] and the 60-day limit applies to "
    "unopened items [2].",
    "2 weeks is under the 30-day limit [1].", "It costs £3.95 [1], and is free over £50 [1].",
    "It is kept for 7 days after 2 attempts [1].", "40 days is over the 30-day limit [1]. "
    "A parcel is under the 60-day limit [2]."])
def test_right_or_unclear_comparisons_pass(text):
    assert not wrong_comparison(text)


def test_the_next_model_answers_instead(ask_model):
    ask_model.answer = "40 days is over the 60-day limit [1]."
    with pytest.raises(ModelsUnavailable, match="gemini: WrongNumbers; next: WrongNumbers"):
        ask_live((Checked(GEMINI), Checked(NEXT)), "s", "u")
    ask_model.answer = "40 days is under the 60-day limit [1]."
    assert ask_live((Checked(GEMINI),), "s", "u").text == ask_model.answer


def test_the_bot_checks_every_model(bot):
    assert all(isinstance(m, Checked) for m in bot.models)
