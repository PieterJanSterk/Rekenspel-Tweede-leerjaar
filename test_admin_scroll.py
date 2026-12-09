"""
test_admin_scroll.py - dev-only tests for the scoreboard's management (gear) screen:
every score must be reachable, however many there are.   Run: python test_admin_scroll.py
Temp files only - never your real leaderboard.
"""
import os
import sys
import tempfile
import traceback

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

pygame.init()
pygame.display.set_mode((1280, 720))

import i18n
import keuzescherm
import leaderboard
import leaderboard_screen as ls
from theme import Theme
from theme_audit import Audit

keuzescherm.SETTINGS_PATH = os.path.join(tempfile.mkdtemp(), "settings.json")
PASSED, FAILED = [], []


def test(fn):
    try:
        fn()
        PASSED.append(fn.__name__)
    except Exception:
        FAILED.append(fn.__name__)
        print(f"FAIL {fn.__name__}")
        traceback.print_exc()
    finally:
        i18n.set_language("nl")
    return fn


class Pointer:
    def __init__(self, x, y, fired=False, down=False):
        self.x, self.y, self.fired, self.down = x, y, fired, down


def board(count=60, game="klok"):
    path = os.path.join(tempfile.mkdtemp(), "lb.json")
    for i in range(count):
        leaderboard.add_score(f"Kind {i + 1}", 1000 - i, "1", [2, 3], "Keer (x)", game=game, path=path)
    screen = ls.LeaderboardScreen(1280, 720, initial_mode="1", leaderboard_path=path,
                                  theme=Theme("dark"), game=game)
    screen.settings_open = True
    return screen


def drawn_names(screen):
    with Audit() as audit:
        pass
    with Audit() as audit:
        screen2 = ls.LeaderboardScreen(1280, 720, initial_mode="1", leaderboard_path=screen.leaderboard_path,
                                       theme=Theme("dark"), game=screen.game)
        screen2.settings_open = True
        screen2.settings_scroll = screen.settings_scroll
        screen2.draw(audit.screen())
    return [what for kind, _w, what, *_ in audit.log if kind == "text" and what.startswith("Kind ")]


def press(screen, rect_or_pos):
    pos = rect_or_pos.center if hasattr(rect_or_pos, "center") else rect_or_pos
    screen.update([Pointer(*pos, fired=True, down=True)])


def release(screen):
    screen.update([Pointer(0, 0, fired=False, down=False)])


# ------------------------------------------------------------------ the window of rows
@test
def only_the_rows_that_fit_are_listed_and_they_never_run_into_the_buttons_below():
    s = board(60)
    top, bottom, visible, up_rect, down_rect, track = s._admin_geometry()
    assert visible == 15 and bottom == 720 - 150 - 14
    names = drawn_names(s)
    assert names[0].startswith("Kind 1 ") and len(names) == visible
    assert top + visible * ls.ADMIN_ROW_H <= bottom, "the last row ends above the Reset button"
    reset = pygame.Rect(1280 // 2 - 140, 720 - 150, 280, 50)
    assert bottom <= reset.top


@test
def a_short_list_shows_everything_and_cannot_scroll():
    s = board(7)
    assert len(drawn_names(s)) == 7
    s.scroll(5)
    assert s.settings_scroll == 0
    thumb = s._thumb_rect(s._admin_geometry()[5], 7, 15)
    assert thumb == s._admin_geometry()[5], "the handle fills the whole bar when nothing can scroll"


@test
def every_score_is_reachable_by_scrolling_down_and_the_bottom_stops():
    s = board(60)
    seen = set()
    for _ in range(80):
        seen.update(n.split(" - ")[0] for n in drawn_names(s))
        s.scroll(1)
    assert seen == {f"Kind {i}" for i in range(1, 61)}, "all 60 scores were on screen at some point"
    assert s.settings_scroll == 60 - 15, "it stops at the end instead of scrolling past it"
    s.scroll(-1000)
    assert s.settings_scroll == 0


@test
def the_counter_tells_which_scores_are_in_view_in_both_languages():
    for language, word in (("nl", "van"), ("en", "of")):
        i18n.set_language(language)
        with Audit() as audit:                      # (the screen's fonts must be created inside it)
            s = board(60)
            s.scroll(10)
            s.draw(audit.screen())
        texts = [what for kind, _w, what, *_ in audit.log if kind == "text"]
        assert f"11-25 {word} 60" in texts, (language, [t for t in texts if "-" in t][:3])


# ------------------------------------------------------------------ the controls
@test
def the_arrow_buttons_scroll_one_row_per_press_and_hold_to_repeat():
    s = board(60)
    clock = {"ms": 1000}
    s._now = lambda: clock["ms"]
    _t, _b, _v, up_rect, down_rect, track = s._admin_geometry()
    press(s, down_rect)
    assert s.settings_scroll == 1
    clock["ms"] += 200                                      # still inside the first delay
    s.update([Pointer(*down_rect.center, down=True)])
    assert s.settings_scroll == 1
    clock["ms"] += 200                                      # 400 ms held: the first repeat is due
    s.update([Pointer(*down_rect.center, down=True)])
    assert s.settings_scroll == 2
    clock["ms"] += 400                                      # 0.4 s more: about 5 more rows
    s.update([Pointer(*down_rect.center, down=True)])
    assert 6 <= s.settings_scroll <= 8, s.settings_scroll
    release(s)
    before = s.settings_scroll
    clock["ms"] += 2000
    s.update([Pointer(*down_rect.center, down=False)])
    assert s.settings_scroll == before, "letting go stops the repeating"
    press(s, up_rect)
    assert s.settings_scroll == before - 1


@test
def tapping_the_bar_above_or_below_the_handle_moves_a_page():
    s = board(60)
    top, bottom, visible, up_rect, down_rect, track = s._admin_geometry()
    press(s, (track.centerx, track.bottom - 3))             # far below the handle
    assert s.settings_scroll == visible - 1
    thumb = s._thumb_rect(track, 60, visible)
    press(s, (track.centerx, thumb.top - 3))                # just above the handle
    assert s.settings_scroll == 0


@test
def the_mouse_wheel_and_page_keys_scroll_through_the_public_methods():
    s = board(60)
    s.scroll(3)                                              # (main.py calls this for each wheel notch)
    assert s.settings_scroll == 3
    s.scroll(s.page_rows())
    assert s.settings_scroll == 3 + 14
    s.scroll(-s.page_rows())
    assert s.settings_scroll == 3
    closed = board(60)
    closed.settings_open = False
    closed.scroll(5)
    assert closed.settings_scroll == 0, "the wheel does nothing unless the management screen is open"


@test
def dragging_the_list_with_a_finger_scrolls_it_like_a_touch_list():
    s = board(60)
    top = ls.ADMIN_LIST_TOP
    s.update([Pointer(600, top + 200, fired=True, down=True)])           # finger down on the rows
    s.update([Pointer(600, top + 200 - 5 * ls.ADMIN_ROW_H, down=True)])    # dragged up 5 rows
    assert s.settings_scroll == 5
    s.update([Pointer(600, top + 200 + 2 * ls.ADMIN_ROW_H, down=True)])    # ... and back past the start
    assert s.settings_scroll == 0
    release(s)
    s.update([Pointer(600, top + 50, down=True)])
    assert s.settings_scroll == 0, "after lifting, moving a held pointer does not scroll"


# ------------------------------------------------------------------ deleting from a scrolled list
@test
def a_delete_button_deletes_the_score_in_its_own_row_not_one_from_the_top():
    s = board(60)
    s.scroll(30)
    top, _b, visible, *_ = s._admin_geometry()
    entries = s._admin_entries()
    for row in (0, 7, visible - 1):
        s.confirm_delete_id = None
        press(s, pygame.Rect(1280 - 190, top + row * ls.ADMIN_ROW_H, 90, 26))
        assert s.confirm_delete_id == entries[30 + row]["id"], row
        assert s.confirm_delete_id != entries[row]["id"]


@test
def the_very_last_score_can_be_deleted_and_the_list_then_stays_valid():
    s = board(20)
    s.scroll(100)
    assert s.settings_scroll == 5
    entries = s._admin_entries()
    top, _b, visible, *_ = s._admin_geometry()
    last_row = len(entries) - 1 - s.settings_scroll
    press(s, pygame.Rect(1280 - 190, top + last_row * ls.ADMIN_ROW_H, 90, 26))
    assert s.confirm_delete_id == entries[-1]["id"]
    yes_rect = s._confirm_button_rects()[0]
    press(s, yes_rect)
    assert len(s._admin_entries()) == 19
    assert s.settings_scroll <= max(0, 19 - visible)
    assert drawn_names(s)[-1].startswith("Kind 19 ") or len(drawn_names(s)) >= 4


@test
def while_a_question_is_open_the_list_does_not_scroll_and_the_buttons_do_nothing():
    s = board(60)
    s.confirm_delete_id = s._admin_entries()[0]["id"]
    s.scroll(10)
    assert s.settings_scroll == 0
    top, bottom, visible, up_rect, down_rect, track = s._admin_geometry()
    s.update([Pointer(*down_rect.center, fired=True, down=True)])
    assert s.settings_scroll == 0
    assert s.confirm_delete_id is not None


@test
def opening_the_screen_always_starts_at_the_top():
    s = board(60)
    s.scroll(40)
    s.settings_open = False
    s.update([Pointer(*s.gear_rect.center, fired=True)])
    assert s.settings_open and s.settings_scroll == 0


@test
def the_screen_for_another_game_and_player_count_has_its_own_list_and_position():
    s = board(60)
    for i in range(5):
        leaderboard.add_score(f"Ballon {i}", 10 + i, "1", [2], "Keer (x)", game="ballon", path=s.leaderboard_path)
    s.scroll(20)
    s.game = "ballon"
    assert len(s._admin_entries()) == 5
    s._clamp_scroll(5, 15)
    assert s.settings_scroll == 0


if __name__ == "__main__":
    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    if FAILED:
        print("FAILED:", ", ".join(FAILED))
        sys.exit(1)
