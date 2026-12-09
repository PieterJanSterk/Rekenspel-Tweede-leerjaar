"""
test_main_keyboard.py - dev-only. Drives the REAL main() loop (headless) with nothing but
simulated KEYBOARD events, to prove the game can be operated without a mouse:

   Player 1's keys (the physical W A S D positions, AZERTY: Z Q S D) move a crosshair
   to the "2 players" button; E presses it; the crosshair goes to Start; E starts a
   2-player game; the arrow keys bring Player 2's crosshair to life.

Keys are posted as pygame events with an AZERTY key layout (the key at the physical
W position carries a "z"), so this also proves the keys are bound to positions.
Run:  python test_main_keyboard.py   (takes a few seconds; settings go to a temp file)
"""
import os
import sys
import tempfile
import threading
import time
import traceback

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

pygame.init()

import input_devices
import keuzescherm
import klok
import main as main_module
from theme import Theme

keuzescherm.SETTINGS_PATH = os.path.join(tempfile.mkdtemp(), "settings.json")

seen = {"screen": None, "info": {}, "p1": (0, 0), "p2_visible": False, "p2": (0, 0)}
problems = []

# --- what the loop is showing / where the crosshairs are
for cls, name, describe in (
        (keuzescherm.Keuzescherm, "choice", lambda s: {"players": s.num_players, "mode": s.mode}),
        (klok.KlokGame, "klok", lambda s: {"players": s.num_players, "kind": s.problems.kind})):
    original = cls.draw

    def make(original, name, describe):
        def draw(self, screen, *a, **k):
            seen["screen"], seen["info"] = name, describe(self)
            return original(self, screen, *a, **k)
        return draw
    cls.draw = make(original, name, describe)

_real_update = input_devices.InputManager.update


def watching_update(self, *args, **kwargs):
    result = _real_update(self, *args, **kwargs)
    seen["p1"] = (self.player1.x, self.player1.y)
    seen["p2"], seen["p2_visible"] = (self.player2.x, self.player2.y), self.player2.visible
    return result


input_devices.InputManager.update = watching_update

# an AZERTY keyboard: (physical position, character printed on it)
KEYS = {"up": (pygame.KSCAN_W, pygame.K_z, "z"), "left": (pygame.KSCAN_A, pygame.K_q, "q"),
        "down": (pygame.KSCAN_S, pygame.K_s, "s"), "right": (pygame.KSCAN_D, pygame.K_d, "d"),
        "fire": (pygame.KSCAN_E, pygame.K_e, "e"),
        "arrow_right": (pygame.KSCAN_RIGHT, pygame.K_RIGHT, ""), "arrow_down": (pygame.KSCAN_DOWN, pygame.K_DOWN, "")}


def post(kind, name):
    scancode, key, char = KEYS[name]
    pygame.event.post(pygame.event.Event(kind, key=key, scancode=scancode, unicode=char, mod=0))


def check(condition, message):
    if not condition:
        problems.append(message)
        print("  FAIL:", message)


def wait_for(condition, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


def tap(name, hold=0.12):
    post(pygame.KEYDOWN, name)
    time.sleep(hold)
    post(pygame.KEYUP, name)
    time.sleep(0.15)


def goto(target, tolerance=18):
    """Steer Player 1's crosshair to `target` using only the movement keys."""
    deadline = time.time() + 10
    held = set()
    while time.time() < deadline:
        x, y = seen["p1"]
        want = set()
        if x < target[0] - tolerance: want.add("right")
        if x > target[0] + tolerance: want.add("left")
        if y < target[1] - tolerance: want.add("down")
        if y > target[1] + tolerance: want.add("up")
        for name in held - want:
            post(pygame.KEYUP, name)
        for name in want - held:
            post(pygame.KEYDOWN, name)
        held = want
        if not want:
            time.sleep(0.12)                       # settle, then re-check (it may coast one frame)
            x, y = seen["p1"]
            if abs(x - target[0]) <= tolerance and abs(y - target[1]) <= tolerance:
                return True
        time.sleep(0.005)
    for name in held:
        post(pygame.KEYUP, name)
    return False


def script():
    try:
        geometry = keuzescherm.Keuzescherm(1280, 720, theme=Theme("dark"))
        if os.path.exists(keuzescherm.SETTINGS_PATH):
            os.remove(keuzescherm.SETTINGS_PATH)
        check(wait_for(lambda: seen["screen"] == "choice"), "the choice screen shows first")
        check(seen["info"].get("players") == 1, "starts with 1 player")
        check(not seen["p2_visible"], "no stray Player 2 crosshair before it is used")

        check(goto(geometry.players_rect.center), "the keyboard can steer the crosshair to the players button")
        tap("fire")
        check(wait_for(lambda: seen["info"].get("players") == 2), "E presses the button: now 2 players")

        check(goto(geometry.start_rect.center), "the keyboard can steer the crosshair to Start")
        tap("fire")
        check(wait_for(lambda: seen["screen"] == "klok"), "E on Start launches the game")
        check(seen["info"].get("players") == 2 and seen["info"].get("kind") == "tafels",
              f"a 2-player tables game (got {seen['info']})")

        check(not seen["p2_visible"], "Player 2 has not touched the arrow keys yet")
        before = seen["p2"]
        post(pygame.KEYDOWN, "arrow_right")
        post(pygame.KEYDOWN, "arrow_down")
        time.sleep(0.4)
        post(pygame.KEYUP, "arrow_right")
        post(pygame.KEYUP, "arrow_down")
        check(seen["p2_visible"] and seen["p2"][0] > before[0] + 100 and seen["p2"][1] > before[1] + 100,
              f"the arrow keys move Player 2's crosshair into view ({before} -> {seen['p2']})")
    except Exception:
        problems.append("exception in the script: " + traceback.format_exc())
    finally:
        pygame.event.post(pygame.event.Event(pygame.QUIT))


threading.Thread(target=script, daemon=True).start()
try:
    main_module.main()
except SystemExit:
    pass
except Exception:
    problems.append("main() crashed: " + traceback.format_exc().strip().splitlines()[-1])
    print("  FAIL: main() crashed")
    traceback.print_exc()

print(f"\n{'FAILED' if problems else 'keyboard-only flow OK'}: {len(problems)} problem(s)")
sys.exit(1 if problems else 0)
