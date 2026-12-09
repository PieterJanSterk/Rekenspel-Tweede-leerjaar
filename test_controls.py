"""
test_controls.py - dev-only tests for how the new controls show up in the screens:
the "how to play" hint, typing a name on a physical keyboard, hidden crosshairs.
Run:  python test_controls.py   (uses temp files only)
"""
import json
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
import input_devices
import keyboard_input
import keuzescherm
import main as main_module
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


def manager():
    m = input_devices.InputManager()
    m._guns = []
    return m


def choice_screen(language="nl", controls=None):
    with open(keuzescherm.SETTINGS_PATH, "w") as f:
        json.dump({"language": language}, f)
    return keuzescherm.Keuzescherm(1280, 720, theme=Theme("dark"), controls=controls)


def key_event(key, unicode="", scancode=0, kind=pygame.KEYDOWN):
    return pygame.event.Event(kind, key=key, unicode=unicode, scancode=scancode, mod=0)


# ------------------------------------------------------------------ the hint
@test
def the_hint_names_the_keys_of_this_keyboard_and_adds_the_touch_line_only_when_touch_is_used():
    k = choice_screen("nl")                                    # no input manager: sensible defaults
    assert k.control_hint_lines() == ["Speler 1: muis, aanraking of WASD + E",
                                      "Speler 2: pijltjestoetsen + Enter"]
    m = manager()
    m.layout = "qwerty"
    k = choice_screen("nl", m)
    assert "WASD + E" in k.control_hint_lines()[0] and len(k.control_hint_lines()) == 2
    m.handle_event(key_event(pygame.K_z, "z", pygame.KSCAN_W))   # a Belgian AZERTY keyboard shows itself
    assert "ZQSD + E" in k.control_hint_lines()[0], "the hint follows the keyboard that is really used"
    m.handle_event(pygame.event.Event(pygame.FINGERDOWN, finger_id=1, touch_id=1, x=.5, y=.5,
                                      dx=0, dy=0, pressure=1))
    assert k.control_hint_lines()[-1] == "Twee vingers = twee spelers" and len(k.control_hint_lines()) == 3


@test
def the_hint_is_translated_and_drawn_inside_the_free_corner_in_every_language():
    m = manager()
    m.handle_event(key_event(pygame.K_z, "z", pygame.KSCAN_W))
    m.handle_event(pygame.event.Event(pygame.FINGERDOWN, finger_id=1, touch_id=1, x=.5, y=.5,
                                      dx=0, dy=0, pressure=1))
    for language, expected in (("nl", "Speler 2: pijltjestoetsen + Enter"), ("en", "Player 2: arrow keys + Enter")):
        with Audit() as audit:
            k = choice_screen(language, m)
            k.draw(audit.screen())
        area = pygame.Rect(16, 12, k.title_rect.left - 32, 66)
        lines = k.control_hint_lines()
        assert expected in lines
        for line in lines:
            drawn = audit.rect_of(line)
            assert drawn is not None and area.contains(drawn), (language, line, drawn)
        assert not area.colliderect(k.language_rect) and not area.colliderect(k.title_rect)


# ------------------------------------------------------------------ crosshairs
@test
def a_cursor_that_is_not_visible_draws_nothing_and_a_visible_one_does():
    surface = pygame.Surface((200, 200))
    surface.fill((0, 0, 0))
    cursor = input_devices.Cursor(2, (255, 0, 0))
    cursor.x, cursor.y = 100, 100
    cursor.visible = False
    main_module.draw_cursor(surface, cursor)
    assert surface.get_at((100, 100))[:3] == (0, 0, 0)
    cursor.visible = True
    main_module.draw_cursor(surface, cursor)
    assert surface.get_at((100, 100))[:3] == (255, 0, 0)


# ------------------------------------------------------------------ typing a name
def typing_screen(players=1):
    return keyboard_input.OnScreenKeyboard(1280, 720, "x", theme=Theme("dark"))


def type_text(kb, text):
    for ch in text:
        kb.handle_key_event(key_event(ord(ch.lower()) if ch.isascii() else 0, ch))


@test
def a_physical_keyboard_types_letters_digits_and_spaces_in_capitals():
    kb = typing_screen()
    type_text(kb, "Jan 2")
    assert kb.text == "JAN 2"
    kb.handle_key_event(key_event(pygame.K_BACKSPACE))
    assert kb.text == "JAN "


@test
def accented_letters_typed_on_an_azerty_keyboard_are_kept():
    kb = typing_screen()
    for ch in "Zoë":
        kb.handle_key_event(key_event(0, ch))
    assert kb.text == "ZOË"
    kb.handle_key_event(key_event(0, "é"))
    assert kb.text.endswith("É")


@test
def other_keys_are_ignored_and_the_name_length_is_limited():
    kb = typing_screen()
    for junk in ("!", "@", "-", "\t", "", "ab"):                 # symbols, tab, no text, two characters
        assert kb.handle_key_event(key_event(0, junk)) is False
    assert kb.text == ""
    type_text(kb, "A" * 30)
    assert len(kb.text) == keyboard_input.MAX_NAME_LENGTH
    assert kb.handle_key_event(pygame.event.Event(pygame.KEYUP, key=ord("a"), unicode="a", mod=0)) is False


@test
def enter_finishes_only_when_there_is_a_name_so_it_stays_available_as_a_fire_key():
    kb = typing_screen()
    assert kb.handle_key_event(key_event(pygame.K_RETURN)) is False and not kb.done
    assert kb.handle_key_event(key_event(pygame.K_KP_ENTER)) is False and not kb.done
    kb.handle_key_event(key_event(0, " "))
    assert kb.handle_key_event(key_event(pygame.K_RETURN)) is False and not kb.done, "spaces alone are no name"
    type_text(kb, "Sam")
    assert kb.handle_key_event(key_event(pygame.K_RETURN)) is True and kb.done
    assert kb.result() == "SAM"


@test
def two_players_type_their_names_one_after_the_other_and_the_finishing_enter_is_reported():
    entry = keyboard_input.MultiNameEntry(1280, 720, 2, theme=Theme("dark"), scores={1: 5, 2: 3})
    events = [key_event(0, c) for c in "Jan"] + [key_event(pygame.K_RETURN)]
    assert entry.handle_events(events) is True, "the caller must ignore pointer clicks this frame"
    entry.update([])
    assert not entry.done, "now it is Player 2's turn"
    events = [key_event(0, c) for c in "Sam"]
    assert entry.handle_events(events) is False
    assert entry.handle_events([key_event(pygame.K_RETURN)]) is True
    entry.update([])
    assert entry.done and entry.names == {1: "JAN", 2: "SAM"}


@test
def the_on_screen_keys_still_work_next_to_the_physical_keyboard():
    kb = typing_screen()
    type_text(kb, "Em")
    assert kb.text == "EM"
    key_rect = next(rect for rect, action in kb.key_rects if action == "A")    # (rect, char or action)
    cursor = input_devices.Cursor(1, (255, 0, 0))
    cursor.x, cursor.y = key_rect.center
    cursor.fired = True
    kb.update([cursor])
    assert kb.text == "EMA", "clicking the on-screen A still adds an A"
    done_rect = next(rect for rect, action in kb.key_rects if action == "DONE")
    cursor.x, cursor.y = done_rect.center
    kb.update([cursor])
    assert kb.done


if __name__ == "__main__":
    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    if FAILED:
        print("FAILED:", ", ".join(FAILED))
        sys.exit(1)
