"""
test_input.py - dev-only tests for the input system (input_devices.py).
Run:  python test_input.py

Everything is simulated with pygame events and fake devices, so no keyboard,
touch screen or light gun is needed. What is checked:
  * the keys are PHYSICAL positions: WASD on QWERTY and the same four keys on
    AZERTY (labelled ZQSD) behave identically, the keys that merely carry the
    letters W/A on an AZERTY keyboard do nothing
  * the layout (and so the hint label) is learned from the keys pressed
  * movement is per SECOND, not per frame; diagonals are not faster; the
    crosshair stays on screen
  * firing is a one-frame pulse; Enter / keypad Enter fire for Player 2 only
  * the mouse, keyboard, fingers and guns take over from each other correctly
  * multi-touch: first finger = Player 1, second = Player 2, taps shorter than
    a frame still fire, window letterboxing is compensated
"""
import os
import sys
import traceback

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

pygame.init()
pygame.display.set_mode((1280, 720))

import input_devices as dev
from input_devices import InputManager, KEY_CURSOR_SPEED

W, H = 1280, 720
PASSED, FAILED = [], []
REAL_GET_POS = pygame.mouse.get_pos
REAL_GET_PRESSED = pygame.mouse.get_pressed
REAL_WINDOW_SIZE = pygame.display.get_window_size


def test(fn):
    try:
        fn()
        PASSED.append(fn.__name__)
    except Exception:
        FAILED.append(fn.__name__)
        print(f"FAIL {fn.__name__}")
        traceback.print_exc()
    finally:
        pygame.mouse.get_pos = REAL_GET_POS
        pygame.mouse.get_pressed = REAL_GET_PRESSED
        pygame.display.get_window_size = REAL_WINDOW_SIZE
    return fn


def manager():
    m = InputManager()
    m._guns = []                       # never depend on devices of the machine running the tests
    return m


def key_down(m, scancode, key=0, unicode=""):
    m.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, scancode=scancode, unicode=unicode, mod=0))


def key_up(m, scancode, key=0):
    m.handle_event(pygame.event.Event(pygame.KEYUP, key=key, scancode=scancode, mod=0))


def run(m, seconds, step_ms=10):
    """Advance exactly `seconds` of time in frames of `step_ms` (it must divide evenly)."""
    frames, rest = divmod(round(seconds * 1000), step_ms)
    assert rest == 0, f"{seconds}s is not a whole number of {step_ms}ms frames"
    for _ in range(frames):
        m.update(W, H, step_ms)


def pos(cursor):
    return round(cursor.x), round(cursor.y)


# QWERTY and AZERTY: the physical position of each key and what is printed on it
QWERTY = {"up": (pygame.KSCAN_W, pygame.K_w), "left": (pygame.KSCAN_A, pygame.K_a),
          "down": (pygame.KSCAN_S, pygame.K_s), "right": (pygame.KSCAN_D, pygame.K_d),
          "fire": (pygame.KSCAN_E, pygame.K_e)}
AZERTY = {"up": (pygame.KSCAN_W, pygame.K_z), "left": (pygame.KSCAN_A, pygame.K_q),
          "down": (pygame.KSCAN_S, pygame.K_s), "right": (pygame.KSCAN_D, pygame.K_d),
          "fire": (pygame.KSCAN_E, pygame.K_e)}


def press(m, layout, name):
    scancode, key = layout[name]
    key_down(m, scancode, key)


def release(m, layout, name):
    scancode, key = layout[name]
    key_up(m, scancode, key)


# ------------------------------------------------------------------ keyboard, Player 1
@test
def wasd_moves_player_one_in_all_four_directions_at_a_fixed_speed():
    for name, (dx, dy) in {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}.items():
        m = manager()
        press(m, QWERTY, name)
        run(m, 0.4)
        step = KEY_CURSOR_SPEED * 0.4                  # starts in the middle (no mouse seen)
        assert pos(m.player1) == (round(640 + dx * step), round(360 + dy * step)), (name, pos(m.player1))


@test
def an_azerty_keyboard_gives_exactly_the_same_movement_through_the_same_physical_keys():
    for name in ("up", "down", "left", "right"):
        a, b = manager(), manager()
        press(a, QWERTY, name)
        press(b, AZERTY, name)
        run(a, 0.5)
        run(b, 0.5)
        assert pos(a.player1) == pos(b.player1), name
    m = manager()                                      # a combination, as a child would use it
    press(m, AZERTY, "up")
    press(m, AZERTY, "left")
    run(m, 0.3)
    assert m.player1.x < 640 and m.player1.y < 360


@test
def the_keys_that_only_carry_the_letters_w_and_a_on_an_azerty_keyboard_do_nothing():
    m = manager()
    key_down(m, pygame.KSCAN_Z, pygame.K_w)            # the key labelled W on AZERTY (physical Z)
    key_down(m, pygame.KSCAN_Q, pygame.K_a)            # the key labelled A on AZERTY (physical Q)
    run(m, 0.5)
    assert not m._p1_keyboard, "those physical keys are not Player 1's movement keys"


@test
def the_layout_and_the_hint_label_are_learned_from_the_keys_that_are_pressed():
    m = manager()
    m.layout = "qwerty"
    assert m.p1_move_label() == "WASD"
    key_down(m, pygame.KSCAN_W, pygame.K_z)            # Z printed where QWERTY has W
    assert m.layout == "azerty" and m.p1_move_label() == "ZQSD"    # guessed from one key
    key_down(m, pygame.KSCAN_A, pygame.K_q)
    key_down(m, pygame.KSCAN_S, pygame.K_s)
    key_down(m, pygame.KSCAN_D, pygame.K_d)
    key_down(m, pygame.KSCAN_E, pygame.K_e)
    assert m.p1_move_label() == "ZQSD" and m.p1_fire_label() == "E"
    q = manager()
    q.layout = "azerty"                                # a wrong guess is corrected
    key_down(q, pygame.KSCAN_W, pygame.K_w)
    assert q.layout == "qwerty" and q.p1_move_label() == "WASD"


@test
def the_first_guess_of_the_layout_comes_from_the_language_and_region():
    for text, expected in (("nl_BE.UTF-8", "azerty"), ("fr_FR", "azerty"), ("fr_BE", "azerty"),
                           ("Dutch_Belgium", "azerty"), ("French_France", "azerty"),
                           ("nl_NL.UTF-8", "qwerty"), ("en_US.UTF-8", "qwerty"),
                           ("de_DE", "qwerty"), ("", "qwerty"), (None, "qwerty")):
        assert dev.guess_layout_from_locale(text) == expected, text


# ------------------------------------------------------------------ movement physics
@test
def movement_depends_on_time_not_on_the_number_of_frames():
    results = []
    for step_ms in (4, 12, 50, 100):
        m = manager()
        press(m, QWERTY, "right")
        run(m, 0.6, step_ms)
        results.append(m.player1.x)
    assert max(results) - min(results) <= 2, results
    assert abs(results[0] - (640 + KEY_CURSOR_SPEED * 0.6)) <= 2


@test
def a_diagonal_is_no_faster_than_a_straight_line():
    m = manager()
    press(m, QWERTY, "up")
    press(m, QWERTY, "right")
    run(m, 0.5)
    travelled = ((m.player1.x - 640) ** 2 + (m.player1.y - 360) ** 2) ** 0.5
    assert abs(travelled - KEY_CURSOR_SPEED * 0.5) <= 3, travelled


@test
def opposite_keys_cancel_and_the_crosshair_stays_on_screen():
    m = manager()
    press(m, QWERTY, "left")
    press(m, QWERTY, "right")
    run(m, 0.3)
    assert pos(m.player1) == (640, 360)
    release(m, QWERTY, "right")
    run(m, 10)                                          # far longer than needed to hit the edge
    assert m.player1.x == 0 and 0 <= m.player1.y <= H
    release(m, QWERTY, "left")
    press(m, QWERTY, "down")
    press(m, QWERTY, "right")
    run(m, 10)
    assert pos(m.player1) == (W, H), "stops at the bottom-right corner"


@test
def releasing_a_key_stops_the_crosshair():
    m = manager()
    press(m, QWERTY, "up")
    run(m, 0.2)
    release(m, QWERTY, "up")
    y = m.player1.y
    run(m, 0.5)
    assert m.player1.y == y


@test
def losing_the_window_focus_releases_all_keys():
    m = manager()
    press(m, QWERTY, "right")
    run(m, 0.1)
    m.handle_event(pygame.event.Event(pygame.WINDOWFOCUSLOST))
    x = m.player1.x
    run(m, 0.5)
    assert m.player1.x == x, "a key let go while another window had focus must not stick"


@test
def keys_without_a_scancode_still_work_through_their_key_code():
    m = manager()
    m.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_d, scancode=0, unicode="d", mod=0))
    m.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, scancode=0, unicode="\r", mod=0))
    m.update(W, H, 500)
    assert m.player1.x > 640 and m.player2.fired


# ------------------------------------------------------------------ firing and Player 2
@test
def firing_is_a_one_frame_pulse_per_key_press():
    m = manager()
    press(m, QWERTY, "fire")
    m.update(W, H, 16)
    assert m.player1.fired and m.player1.down
    m.update(W, H, 16)
    assert not m.player1.fired and m.player1.down, "held: no repeated shots"
    release(m, QWERTY, "fire")
    m.update(W, H, 16)
    assert not m.player1.fired and not m.player1.down
    press(m, QWERTY, "fire")
    m.update(W, H, 16)
    assert m.player1.fired, "a new press fires again"


@test
def player_two_moves_with_the_arrows_and_fires_with_either_enter_key():
    m = manager()
    assert not m.player2.visible, "no stray crosshair before the arrow keys are used"
    key_down(m, pygame.KSCAN_RIGHT, pygame.K_RIGHT)
    key_down(m, pygame.KSCAN_DOWN, pygame.K_DOWN)
    run(m, 0.5)
    assert m.player2.visible
    assert abs(((m.player2.x) ** 2 + (m.player2.y) ** 2) ** 0.5 - KEY_CURSOR_SPEED * 0.5) <= 3
    for enter in (pygame.KSCAN_RETURN, pygame.KSCAN_KP_ENTER):
        key_down(m, enter, pygame.K_RETURN)
        m.update(W, H, 16)
        assert m.player2.fired, enter
        key_up(m, enter, pygame.K_RETURN)
        m.update(W, H, 16)
    assert not m._p1_keyboard, "the arrows never move Player 1"


@test
def each_keyboard_player_has_their_own_keys_and_they_do_not_interfere():
    m = manager()
    press(m, QWERTY, "right")                                  # Player 1
    key_down(m, pygame.KSCAN_LEFT, pygame.K_LEFT)              # Player 2 (starts at 0, stays at the wall)
    key_down(m, pygame.KSCAN_DOWN, pygame.K_DOWN)
    run(m, 0.4)
    assert m.player1.x > 640 and m.player1.y == 360
    assert m.player2.x == 0 and m.player2.y > 0
    press(m, QWERTY, "fire")
    m.update(W, H, 16)
    assert m.player1.fired and not m.player2.fired
    key_down(m, pygame.KSCAN_RETURN, pygame.K_RETURN)
    m.update(W, H, 16)
    assert m.player2.fired and not m.player1.fired


# ------------------------------------------------------------------ mouse and keyboard together
def fake_mouse(position, pressed=False):
    pygame.mouse.get_pos = lambda: position
    pygame.mouse.get_pressed = lambda *a, **k: (pressed, False, False)


def real_mouse_motion(m, position=(0, 0)):
    m.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=position, rel=(1, 1), buttons=(0, 0, 0),
                                      touch=False))


@test
def the_mouse_controls_player_one_and_the_keyboard_takes_over_when_used_and_back():
    m = manager()
    fake_mouse((300, 200))
    real_mouse_motion(m, (300, 200))
    m.update(W, H, 16)
    assert pos(m.player1) == (300, 200)
    press(m, QWERTY, "right")                                  # the keyboard starts at the mouse
    run(m, 0.2)
    assert m.player1.x > 300 and abs(m.player1.y - 200) < 1
    fake_mouse((900, 500))                                     # the mouse moves again (key still held) ...
    real_mouse_motion(m, (900, 500))
    m.update(W, H, 16)
    assert pos(m.player1) == (900, 500), "... and takes Player 1 back, without the held key stealing it"
    release(m, QWERTY, "right")
    press(m, QWERTY, "right")                                  # a NEW key press hands it to the keyboard
    run(m, 0.1)
    assert m.player1.x > 900


@test
def the_mouse_button_and_the_e_key_both_fire_player_one():
    m = manager()
    fake_mouse((100, 100), pressed=True)
    real_mouse_motion(m, (100, 100))
    m.update(W, H, 16)
    assert m.player1.fired
    fake_mouse((100, 100), pressed=False)
    m.update(W, H, 16)
    press(m, QWERTY, "fire")                                   # E fires at the MOUSE position
    m.update(W, H, 16)
    assert m.player1.fired and pos(m.player1) == (100, 100)


# ------------------------------------------------------------------ light guns
class FakeGun:
    def __init__(self, x, y):
        self.x, self.y, self.button_down = x, y, False

    def poll(self):
        pass

    def scaled_position(self, w, h):
        return self.x, self.y


@test
def a_light_gun_is_player_one_and_the_keyboard_keeps_player_two():
    m = manager()
    gun = FakeGun(400, 300)
    m._guns = [gun]
    press(m, QWERTY, "right")                                  # WASD must not steer a gun's player
    key_down(m, pygame.KSCAN_RIGHT, pygame.K_RIGHT)
    run(m, 0.3)
    assert pos(m.player1) == (400, 300) and m.player1.visible
    assert m.player2.x > 0, "with one gun the arrow keys still drive Player 2"
    gun.button_down = True
    m.update(W, H, 16)
    assert m.player1.fired


@test
def with_two_guns_the_keyboard_does_not_steer_anybody():
    m = manager()
    m._guns = [FakeGun(100, 100), FakeGun(900, 600)]
    key_down(m, pygame.KSCAN_RIGHT, pygame.K_RIGHT)
    press(m, QWERTY, "right")
    run(m, 0.3)
    assert pos(m.player1) == (100, 100) and pos(m.player2) == (900, 600)
    assert m.player1.visible and m.player2.visible


# ------------------------------------------------------------------ touch
def finger(m, kind, finger_id, x, y):
    m.handle_event(pygame.event.Event(kind, finger_id=finger_id, touch_id=1, x=x, y=y,
                                      dx=0.0, dy=0.0, pressure=1.0))


@test
def the_first_finger_is_player_one_and_a_second_finger_is_player_two():
    m = manager()
    finger(m, pygame.FINGERDOWN, 11, 0.25, 0.5)
    m.update(W, H, 16)
    assert m.player1.fired and pos(m.player1) == (320, 360)
    assert m.player1.shared and not m.player1.visible, "a finger is nobody's own and needs no crosshair"
    assert not m.player2.fired
    finger(m, pygame.FINGERDOWN, 12, 0.75, 0.25)               # while the first is still down
    m.update(W, H, 16)
    assert m.player2.fired and pos(m.player2) == (960, 180) and m.player2.shared
    assert not m.player1.fired, "the held finger does not fire again"
    finger(m, pygame.FINGERDOWN, 13, 0.5, 0.5)                 # a third finger finds no free player
    m.update(W, H, 16)
    assert not m.player1.fired and not m.player2.fired


@test
def fingers_follow_their_player_and_free_the_place_when_lifted():
    m = manager()
    finger(m, pygame.FINGERDOWN, 1, 0.1, 0.1)
    finger(m, pygame.FINGERDOWN, 2, 0.9, 0.9)
    m.update(W, H, 16)
    finger(m, pygame.FINGERMOTION, 1, 0.5, 0.2)
    m.update(W, H, 16)
    assert pos(m.player1) == (640, 144) and m.player1.down
    finger(m, pygame.FINGERUP, 1, 0.5, 0.2)
    m.update(W, H, 16)
    assert not m.player1.down and pos(m.player2) == (1152, 648) and m.player2.down
    finger(m, pygame.FINGERDOWN, 3, 0.3, 0.3)                  # the freed place is Player 1's again
    m.update(W, H, 16)
    assert m.player1.fired and pos(m.player1) == (384, 216)


@test
def a_tap_that_starts_and_ends_between_two_frames_still_fires_exactly_once():
    m = manager()
    finger(m, pygame.FINGERDOWN, 5, 0.5, 0.5)
    finger(m, pygame.FINGERUP, 5, 0.5, 0.5)                    # all before the next update
    m.update(W, H, 16)
    assert m.player1.fired and pos(m.player1) == (640, 360)
    m.update(W, H, 16)
    assert not m.player1.fired
    assert m._fingers == {}, "a lifted finger is forgotten"


@test
def while_touching_the_system_mouse_is_ignored_until_a_real_mouse_moves():
    m = manager()
    fake_mouse((5, 5))                                         # what a finger-emulated mouse would report
    finger(m, pygame.FINGERDOWN, 1, 0.5, 0.5)
    finger(m, pygame.FINGERUP, 1, 0.5, 0.5)
    m.update(W, H, 16)
    m.update(W, H, 16)
    assert pos(m.player1) == (640, 360), "it must not jump to the emulated mouse position"
    m.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(5, 5), button=1, touch=True))
    m.update(W, H, 16)
    assert pos(m.player1) == (640, 360), "a mouse event that is really a finger changes nothing"
    fake_mouse((700, 400))
    real_mouse_motion(m, (700, 400))
    m.update(W, H, 16)
    assert pos(m.player1) == (700, 400), "a real mouse takes over again"


@test
def touch_positions_are_corrected_for_a_window_with_black_bars():
    # a 1920x1200 window shows the 1280x720 picture 1.5x, centred with 60px bars above and below
    pygame.display.get_window_size = lambda: (1920, 1200)
    m = manager()
    finger(m, pygame.FINGERDOWN, 1, 0.5, 0.5)
    m.update(W, H, 16)
    assert pos(m.player1) == (640, 360), "the middle of the window is the middle of the picture"
    finger(m, pygame.FINGERMOTION, 1, 0.0, 0.05)               # y 60 px = exactly the top of the picture
    m.update(W, H, 16)
    assert pos(m.player1) == (0, 0)
    finger(m, pygame.FINGERMOTION, 1, 1.0, 0.95)               # bottom-right corner of the picture
    m.update(W, H, 16)
    assert pos(m.player1) == (1280, 720)


@test
def touch_players_and_keyboard_players_share_the_two_places_sensibly():
    m = manager()
    key_down(m, pygame.KSCAN_RIGHT, pygame.K_RIGHT)            # Player 2 on the keyboard ...
    run(m, 0.2)
    finger(m, pygame.FINGERDOWN, 1, 0.2, 0.2)                  # ... and a child touching as Player 1
    m.update(W, H, 16)
    assert m.player1.fired and m.player1.shared
    assert not m.player2.shared and m.player2.visible


@test
def an_idle_manager_updates_without_errors_and_hides_unused_cursors():
    m = manager()
    for _ in range(5):
        m.update(W, H)
    assert not m.player1.fired and not m.player2.fired and not m.player2.visible
    assert m.touch_seen is False


if __name__ == "__main__":
    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    if FAILED:
        print("FAILED:", ", ".join(FAILED))
        sys.exit(1)
