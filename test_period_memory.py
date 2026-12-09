"""
test_period_memory.py - dev-only tests: the scoreboard remembers which period tab
(Vandaag / Deze week / Deze maand / Dit jaar / Altijd) was shown last.
Run:  python test_period_memory.py      (temp files only)
"""
import json
import os
import sys
import tempfile
import traceback
from datetime import datetime, timedelta

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

pygame.init()
pygame.display.set_mode((1280, 720))

import keuzescherm
import leaderboard
import leaderboard_screen as ls
import main as main_module
from theme import Theme

SETTINGS = os.path.join(tempfile.mkdtemp(), "settings.json")
keuzescherm.SETTINGS_PATH = SETTINGS
PASSED, FAILED = [], []


def test(fn):
    try:
        if os.path.exists(SETTINGS):
            os.remove(SETTINGS)
        fn()
        PASSED.append(fn.__name__)
    except Exception:
        FAILED.append(fn.__name__)
        print(f"FAIL {fn.__name__}")
        traceback.print_exc()
    return fn


class Pointer:
    def __init__(self, x, y):
        self.x, self.y, self.fired, self.down = x, y, True, True


def saved():
    with open(SETTINGS, encoding="utf-8") as f:
        return json.load(f)


def choice():
    return keuzescherm.Keuzescherm(1280, 720, theme=Theme("dark"))


def open_board(k=None):
    return main_module._make_leaderboard(k or choice(), None, Theme("dark"), "klok", "tafels", 1)


def click_tab(screen, period):
    screen.update([Pointer(*screen.period_rects[period].center)])


# ------------------------------------------------------------------ the screen
@test
def a_board_opens_on_all_time_unless_told_otherwise_and_repairs_a_bad_value():
    assert ls.LeaderboardScreen(1280, 720, theme=Theme("dark")).period == "all"
    for period in ("day", "week", "month", "year", "all"):
        assert ls.LeaderboardScreen(1280, 720, theme=Theme("dark"), initial_period=period).period == period
    for bad in ("hour", "", None, 5):
        assert ls.LeaderboardScreen(1280, 720, theme=Theme("dark"), initial_period=bad).period == "all"


@test
def clicking_a_period_tab_reports_the_change_once_and_only_when_it_is_a_change():
    reported = []
    s = ls.LeaderboardScreen(1280, 720, theme=Theme("dark"), initial_period="week",
                             on_period_change=reported.append)
    click_tab(s, "day")
    click_tab(s, "day")                      # the same tab again: nothing new to remember
    click_tab(s, "month")
    assert s.period == "month" and reported == ["day", "month"]
    quiet = ls.LeaderboardScreen(1280, 720, theme=Theme("dark"))   # nobody listening: no error
    click_tab(quiet, "year")
    assert quiet.period == "year"


@test
def the_remembered_period_really_filters_the_shown_scores():
    path = os.path.join(tempfile.mkdtemp(), "lb.json")
    leaderboard.add_score("Vandaag", 5, "1", [2], "Keer (x)", game="klok", path=path)
    old = (datetime.now() - timedelta(days=400)).isoformat(timespec="seconds")
    rows = json.load(open(path))
    rows.append(dict(rows[0], id="old", name="Lang geleden", date=old))
    json.dump(rows, open(path, "w"))
    kwargs = dict(initial_mode="1", leaderboard_path=path, initial_tables=[2],
                  initial_som_type="Keer (x)", theme=Theme("dark"), game="klok")
    on_day = ls.LeaderboardScreen(1280, 720, initial_period="day", **kwargs)
    on_all = ls.LeaderboardScreen(1280, 720, initial_period="all", **kwargs)
    assert [e["name"] for e in on_day._entries()] == ["Vandaag"]
    assert {e["name"] for e in on_all._entries()} == {"Vandaag", "Lang geleden"}


# ------------------------------------------------------------------ settings.json
@test
def one_setting_can_be_saved_without_losing_the_others_and_back():
    keuzescherm.save_setting("game", "memory")
    keuzescherm.save_setting("leaderboard_period", "day")
    keuzescherm.save_setting("leaderboard_period", "week")
    assert saved() == {"game": "memory", "leaderboard_period": "week"}
    assert keuzescherm.get_saved_setting("leaderboard_period") == "week"
    assert keuzescherm.get_saved_setting("missing", "dflt") == "dflt"


@test
def the_choice_screen_saving_its_own_choices_keeps_the_remembered_period():
    keuzescherm.save_setting("leaderboard_period", "month")
    k = choice()
    k.game = "hoeden"
    k._persist()
    k.selected_tables = {3}
    k._persist()
    data = saved()
    assert data["leaderboard_period"] == "month", "an unrelated setting must survive"
    assert data["game"] == "hoeden" and data["selected_tables"] == [3]
    # a corrupt file is simply replaced by a fresh one, not a crash
    with open(SETTINGS, "w") as f:
        f.write("{not json")
    k._persist()
    assert saved()["game"] == "hoeden"


# ------------------------------------------------------------------ the whole chain
@test
def the_scoreboard_comes_back_on_the_period_that_was_viewed_last():
    first = open_board()
    assert first.period == "all", "the very first time"
    click_tab(first, "day")
    assert saved()["leaderboard_period"] == "day"
    second = open_board()                                    # e.g. after the next match
    assert second.period == "day", "stays on 'today' ..."
    click_tab(second, "month")                               # ... until another period is viewed
    third = open_board()
    assert third.period == "month" and saved()["leaderboard_period"] == "month"
    click_tab(third, "all")
    assert open_board().period == "all"


@test
def both_ways_into_the_scoreboard_use_the_remembered_period():
    keuzescherm.save_setting("leaderboard_period", "week")
    k = choice()
    from_choice = main_module._leaderboard_for_choice(k, None, Theme("dark"))   # the Scorebord button
    after_match = main_module._make_leaderboard(k, None, Theme("dark"), "memory", "plusmin", 2)
    assert from_choice.period == "week" and after_match.period == "week"
    click_tab(after_match, "year")
    assert main_module._leaderboard_for_choice(choice(), None, Theme("dark")).period == "year"


@test
def the_remembered_period_applies_to_every_game_and_kind_of_board():
    click_tab(open_board(), "day")
    k = choice()
    for game in keuzescherm.GAMES:
        for content in ("tafels", "plusmin"):
            for players in (1, 2):
                board = main_module._make_leaderboard(k, None, Theme("dark"), game, content, players)
                assert board.period == "day", (game, content, players)


if __name__ == "__main__":
    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    if FAILED:
        print("FAILED:", ", ".join(FAILED))
        sys.exit(1)
