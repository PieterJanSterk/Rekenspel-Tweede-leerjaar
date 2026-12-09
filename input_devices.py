"""
input_devices.py

Gives us TWO independent cursors (one per player), each with an (x, y)
position and a "just fired" flag.

Why light guns are read directly:
  pygame's own mouse API (pygame.mouse.get_pos()) only ever sees ONE cursor,
  because the OS merges every pointing device into a single system cursor.
  That is fine for a single Sinden gun, but breaks the moment you plug in a
  second one. To get two truly independent cursors we bypass pygame.mouse
  for the guns and read each gun as its own raw input device via `evdev`
  (Linux only - this is what Batocera runs on).

Where each player's pointer comes from (first match wins):

  LIGHT GUNS (Batocera, with Sinden guns plugged in)
      We scan /dev/input for devices that report absolute X/Y axes
      (ABS_X / ABS_Y) - that's how Sinden guns and most lightguns present
      themselves. The first two we find become Player 1 and Player 2.

  TOUCH (tablets, phones, touch screens, interactive whiteboards)
      Every finger on the screen is a pointer. The FIRST finger on the screen
      is Player 1; a SECOND finger while the first is still down is Player 2
      (so two children can touch at the same time). A tap fires.

  KEYBOARD
      Player 1:  W A S D to move, E to fire   (the same physical keys on an
                 AZERTY keyboard, where they are labelled Z Q S D)
      Player 2:  the arrow keys to move, Enter to fire
      Both move a crosshair at a fixed speed (pixels per SECOND, so it feels
      the same on every device and frame rate).

  MOUSE
      The system mouse is Player 1 (left click fires). It works together with
      the keyboard: whichever you used last controls Player 1.

Everything works at the same time, so any device is enough on its own: a
laptop (mouse + keyboard), a keyboard alone (two children side by side), a
touch screen, or guns. Nothing needs to be configured.

KEYBOARD LAYOUTS (AZERTY / QWERTY). The keys are bound to PHYSICAL positions
(scancodes), not to letters, so WASD and ZQSD are the same four keys and both
work without any setting. What does differ is the LABEL we show in the hint
("WASD" or "ZQSD"): it starts from a guess (the operating system's keyboard
layout or language) and is corrected the moment you press one of those keys,
because the key event tells us which letter was printed on it.

If you only have ONE gun plugged in (e.g. testing solo), Player 2
automatically uses the keyboard, so you never get stuck.
"""

import locale
import os
import sys

import pygame

try:
    import evdev
    from evdev import ecodes
    EVDEV_AVAILABLE = True
except ImportError:
    # evdev is Linux-only and won't be installed on e.g. Windows dev machines.
    EVDEV_AVAILABLE = False

# How fast a keyboard-driven crosshair moves, in pixels per second (the
# screen is 1280 wide, so it crosses it in about two seconds).
KEY_CURSOR_SPEED = 650.0

# Physical key positions (scancodes) for the two keyboard players.
P1_UP, P1_LEFT, P1_DOWN, P1_RIGHT = pygame.KSCAN_W, pygame.KSCAN_A, pygame.KSCAN_S, pygame.KSCAN_D
P1_FIRE = (pygame.KSCAN_E,)
P2_UP, P2_LEFT, P2_DOWN, P2_RIGHT = (pygame.KSCAN_UP, pygame.KSCAN_LEFT,
                                     pygame.KSCAN_DOWN, pygame.KSCAN_RIGHT)
P2_FIRE = (pygame.KSCAN_RETURN, pygame.KSCAN_KP_ENTER)
P1_MOVE_KEYS = (P1_UP, P1_LEFT, P1_DOWN, P1_RIGHT)       # order used for the label: W A S D

# Some platforms report no scancode (0); then the layout-independent keys
# still work through their key codes.
_KEYCODE_TO_SCANCODE = {
    pygame.K_w: pygame.KSCAN_W, pygame.K_a: pygame.KSCAN_A, pygame.K_s: pygame.KSCAN_S,
    pygame.K_d: pygame.KSCAN_D, pygame.K_e: pygame.KSCAN_E,
    pygame.K_UP: pygame.KSCAN_UP, pygame.K_DOWN: pygame.KSCAN_DOWN,
    pygame.K_LEFT: pygame.KSCAN_LEFT, pygame.K_RIGHT: pygame.KSCAN_RIGHT,
    pygame.K_RETURN: pygame.KSCAN_RETURN, pygame.K_KP_ENTER: pygame.KSCAN_KP_ENTER,
}

# Windows keyboard-layout language ids that are AZERTY: fr-FR, fr-BE, nl-BE, fr-LU.
_AZERTY_LANGIDS = {0x040C, 0x080C, 0x0813, 0x140C}
_AZERTY_REGIONS = ("_be", "_fr", "_lu", "belgi", "france", "french")


def guess_layout_from_locale(text):
    """"azerty" for the French/Belgian/Luxembourg locales ("nl_BE", "fr_FR",
    "Dutch_Belgium", ...), else "qwerty". Only a first guess for the hint."""
    text = (text or "").lower()
    return "azerty" if any(region in text for region in _AZERTY_REGIONS) else "qwerty"


def detect_layout_guess():
    """Best guess of the keyboard layout BEFORE any key was pressed."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            handle = ctypes.windll.user32.GetKeyboardLayout(0)
            return "azerty" if (handle & 0xFFFF) in _AZERTY_LANGIDS else "qwerty"
        except Exception:
            pass
    for source in (os.environ.get("LC_ALL"), os.environ.get("LANG")):
        if source:
            return guess_layout_from_locale(source)
    try:
        return guess_layout_from_locale(locale.getlocale()[0])
    except Exception:
        return "qwerty"


class Cursor:
    """One player's pointer: where it is, and whether it just fired."""

    def __init__(self, player_id, color):
        self.player_id = player_id
        self.color = color          # used to draw a distinct crosshair
        self.x = 0.0
        self.y = 0.0
        self.fired = False          # True for exactly one frame per trigger pull / tap
        self.down = False           # True while the trigger / button / finger is held
        self.visible = player_id == 1   # draw a crosshair? (hidden until a device is used)
        self.shared = False         # a touch pointer: it belongs to nobody in particular
        self._was_down = False      # tracks button state so we can edge-detect
        self._pending_tap = False   # a tap that began and ended between two frames

    def _set_button(self, is_down):
        """Turn a raw 'button is down' reading into a one-frame 'fired' pulse."""
        self.fired = is_down and not self._was_down
        self.down = is_down
        self._was_down = is_down

    def _apply_pending_tap(self):
        """A finger that touched and lifted within one frame still fires."""
        if self._pending_tap:
            self.fired = True
            self._pending_tap = False


class _EvdevGun:
    """Wraps one raw evdev device and tracks its absolute position + button."""

    def __init__(self, device):
        self.device = device
        device.grab_nonblocking = True
        try:
            device.set_nonblocking(True)
        except Exception:
            pass
        abs_caps = dict(device.capabilities().get(ecodes.EV_ABS, []))
        x_info = abs_caps.get(ecodes.ABS_X)
        y_info = abs_caps.get(ecodes.ABS_Y)
        # Remember the device's own reported range so we can scale it to
        # whatever resolution the game window actually is.
        self.x_min, self.x_max = (x_info.min, x_info.max) if x_info else (0, 1)
        self.y_min, self.y_max = (y_info.min, y_info.max) if y_info else (0, 1)
        self.raw_x = (self.x_min + self.x_max) / 2
        self.raw_y = (self.y_min + self.y_max) / 2
        self.button_down = False

    def poll(self):
        """Drain any pending events from this device. Never blocks."""
        try:
            for event in self.device.read():
                if event.type == ecodes.EV_ABS:
                    if event.code == ecodes.ABS_X:
                        self.raw_x = event.value
                    elif event.code == ecodes.ABS_Y:
                        self.raw_y = event.value
                elif event.type == ecodes.EV_KEY:
                    # Lightguns typically report BTN_LEFT for the trigger.
                    if event.code in (ecodes.BTN_LEFT, ecodes.BTN_GAMEPAD,
                                       ecodes.BTN_TRIGGER):
                        self.button_down = bool(event.value)
        except BlockingIOError:
            pass
        except OSError:
            pass  # device unplugged mid-game - just stop updating it

    def scaled_position(self, screen_w, screen_h):
        norm_x = (self.raw_x - self.x_min) / max(1, (self.x_max - self.x_min))
        norm_y = (self.raw_y - self.y_min) / max(1, (self.y_max - self.y_min))
        return norm_x * screen_w, norm_y * screen_h


def _find_gun_devices(max_count=2):
    """Look for real absolute-pointer hardware (Sinden guns etc)."""
    if not EVDEV_AVAILABLE:
        return []
    found = []
    for path in evdev.list_devices():
        try:
            dev = evdev.InputDevice(path)
            caps = dev.capabilities().get(ecodes.EV_ABS, [])
            has_xy = any(code == ecodes.ABS_X for code, _ in caps) and \
                     any(code == ecodes.ABS_Y for code, _ in caps)
            if has_xy:
                found.append(_EvdevGun(dev))
        except Exception:
            continue
        if len(found) >= max_count:
            break
    return found


class InputManager:
    """
    Owns Player 1 and Player 2 cursors and updates them every frame.

        for event in pygame.event.get():
            manager.handle_event(event)        # keys, fingers, mouse activity
        manager.update(screen_w, screen_h, dt_ms)
        ... read manager.player1 / manager.player2 ...

    handle_event only records what happened (which keys are down, where the
    fingers are); update turns that into one pointer per player.
    """

    PLAYER_COLORS = [(255, 60, 60), (60, 140, 255)]  # red, blue

    def __init__(self):
        self.player1 = Cursor(1, self.PLAYER_COLORS[0])
        self.player2 = Cursor(2, self.PLAYER_COLORS[1])

        self._guns = _find_gun_devices(max_count=2)
        self.hardware_mode = len(self._guns) >= 1
        if self.hardware_mode:
            print(f"[input] Found {len(self._guns)} lightgun-style device(s); "
                  f"using hardware mode for that many player(s).")
        else:
            print("[input] No lightgun devices found - using mouse, touch and "
                  "keyboard.")

        # ---- keyboard: PHYSICAL keys currently held (scancodes), from events
        self._down = set()
        self.layout = detect_layout_guess()      # "azerty" / "qwerty": a guess, then learned
        self._key_labels = {}                    # scancode -> the letter printed on that key
        self._p1_keyboard = False                # True while Player 1 is steered by WASD
        self._p1_kb_wanted = False               # a movement key was PRESSED: take over from the mouse
        self._p1_virtual = [0.0, 0.0]            # ...and this is where its crosshair is
        self._p2_used = False                    # has the arrow-key pointer ever been used?
        self._real_mouse_seen = False

        # ---- touch: finger id -> {"player", "nx", "ny", "down"} (normalised 0..1)
        self._fingers = {}
        self.touch_seen = False                  # a touch screen is being used
        self._mouse_is_touch = False             # mouse state is just a finger in disguise

    # ------------------------------------------------------------ events
    @staticmethod
    def _scancode_of(event):
        """The physical key of a key event (falls back to the key code where the
        platform reports no scancode)."""
        scancode = getattr(event, "scancode", 0)
        return scancode if scancode else _KEYCODE_TO_SCANCODE.get(getattr(event, "key", 0), 0)

    def handle_event(self, event):
        """Record what a pygame event says about keys, fingers and the mouse."""
        kind = event.type
        if kind == pygame.KEYDOWN:
            scancode = self._scancode_of(event)
            if scancode:
                self._down.add(scancode)
                self._learn_layout(scancode, getattr(event, "key", 0))
                if scancode in P1_MOVE_KEYS:
                    # Pressing a movement key hands Player 1 to the keyboard; merely
                    # still HOLDING one while the mouse moves does not (the mouse
                    # wins until the next key press - no sudden jumps).
                    self._p1_kb_wanted = True
        elif kind == pygame.KEYUP:
            self._down.discard(self._scancode_of(event))
        elif kind == getattr(pygame, "WINDOWFOCUSLOST", None):
            self._down.clear()                   # a key released elsewhere must not stay "held"
        elif kind in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN):
            if not getattr(event, "touch", False):   # a REAL mouse (not a finger pretending)
                self._real_mouse_seen = True
                self._p1_keyboard = False            # the mouse takes Player 1 back
                self._p1_kb_wanted = False
                self._mouse_is_touch = False
        elif kind == pygame.FINGERDOWN:
            self._finger_down(event)
        elif kind == pygame.FINGERMOTION:
            finger = self._fingers.get(event.finger_id)
            if finger:
                finger["nx"], finger["ny"] = event.x, event.y
        elif kind == pygame.FINGERUP:
            finger = self._fingers.get(event.finger_id)
            if finger:
                finger["nx"], finger["ny"] = event.x, event.y
                finger["down"] = False           # removed after update() has seen the tap

    def _learn_layout(self, scancode, keycode):
        """The letter printed on a key tells us the layout: where QWERTY has W and
        A, AZERTY has Z and Q."""
        if scancode in P1_MOVE_KEYS or scancode in P1_FIRE:
            label = pygame.key.name(keycode).upper() if keycode else ""
            if len(label) == 1:
                self._key_labels[scancode] = label
                if scancode in (pygame.KSCAN_W, pygame.KSCAN_A):
                    self.layout = "azerty" if label in ("Z", "Q") else "qwerty"

    def _finger_down(self, event):
        self.touch_seen = True
        self._mouse_is_touch = True
        in_use = {f["player"] for f in self._fingers.values() if f["down"]}
        for player in (1, 2):                    # first free player: 1st finger = P1, 2nd = P2
            if player not in in_use:
                self._fingers[event.finger_id] = {"player": player, "nx": event.x,
                                                  "ny": event.y, "down": True}
                (self.player1 if player == 1 else self.player2)._pending_tap = True
                return                           # a third finger finds no free player: ignored

    # ------------------------------------------------------------ labels for the hint
    def p1_move_label(self):
        """What Player 1's four movement keys are called on THIS keyboard."""
        if all(k in self._key_labels for k in P1_MOVE_KEYS):
            return "".join(self._key_labels[k] for k in P1_MOVE_KEYS)
        return "ZQSD" if self.layout == "azerty" else "WASD"

    def p1_fire_label(self):
        return self._key_labels.get(pygame.KSCAN_E, "E")

    # ------------------------------------------------------------ per frame
    def _finger_position(self, finger, screen_w, screen_h):
        """A finger's normalised position in screen pixels. A window that is
        larger or differently shaped than the 1280x720 picture shows it
        centred with bars (pygame.SCALED), so the bars are taken off."""
        try:
            win_w, win_h = pygame.display.get_window_size()
        except Exception:
            win_w, win_h = screen_w, screen_h
        scale = min(win_w / screen_w, win_h / screen_h)
        off_x, off_y = (win_w - screen_w * scale) / 2, (win_h - screen_h * scale) / 2
        return ((finger["nx"] * win_w - off_x) / scale, (finger["ny"] * win_h - off_y) / scale)

    def _finger_of(self, player):
        for finger in self._fingers.values():
            if finger["player"] == player:
                return finger
        return None

    def _held(self, scancodes):
        return any(code in self._down for code in scancodes)

    def _key_vector(self, up, left, down, right):
        """Direction (-1/0/1 per axis, diagonal normalised) of four held keys."""
        dx = (right in self._down) - (left in self._down)
        dy = (down in self._down) - (up in self._down)
        if dx and dy:
            dx, dy = dx * 0.7071, dy * 0.7071    # a diagonal is not faster
        return dx, dy

    def update(self, screen_w, screen_h, dt_ms=1000 / 60):
        step = KEY_CURSOR_SPEED * dt_ms / 1000.0    # pixels to move THIS frame (time-based)
        clamp = lambda cursor: (setattr(cursor, "x", max(0.0, min(screen_w, cursor.x))),
                                setattr(cursor, "y", max(0.0, min(screen_h, cursor.y))))

        # --- Player 1: gun, else a finger, else the keyboard / mouse ---
        p1, finger1 = self.player1, self._finger_of(1)
        p1.shared = False
        if len(self._guns) >= 1:
            gun = self._guns[0]
            gun.poll()
            p1.x, p1.y = gun.scaled_position(screen_w, screen_h)
            p1._set_button(gun.button_down)
            p1.visible = True
        elif finger1 is not None:
            p1.x, p1.y = self._finger_position(finger1, screen_w, screen_h)
            p1._set_button(finger1["down"])
            p1.shared, p1.visible = True, False      # a finger needs no crosshair
        else:
            dx, dy = self._key_vector(P1_UP, P1_LEFT, P1_DOWN, P1_RIGHT)
            if self._p1_kb_wanted and not self._p1_keyboard:
                # start steering from where the mouse is (the middle of the
                # screen when there is no mouse at all)
                if self._real_mouse_seen:
                    self._p1_virtual[:] = pygame.mouse.get_pos()
                else:
                    self._p1_virtual[:] = (screen_w / 2, screen_h / 2)
                self._p1_keyboard = True
            mouse_down = False
            if self._p1_keyboard:
                self._p1_virtual[0] += dx * step
                self._p1_virtual[1] += dy * step
                p1.x, p1.y = self._p1_virtual
                clamp(p1)
                self._p1_virtual[:] = (p1.x, p1.y)
            elif not self._mouse_is_touch:
                p1.x, p1.y = pygame.mouse.get_pos()
                mouse_down = pygame.mouse.get_pressed()[0]
            p1._set_button(mouse_down or self._held(P1_FIRE))
            p1.visible = True
        self._p1_kb_wanted = False
        p1._apply_pending_tap()

        # --- Player 2: gun, else a finger, else the arrow keys ---
        p2, finger2 = self.player2, self._finger_of(2)
        p2.shared = False
        if len(self._guns) >= 2:
            gun = self._guns[1]
            gun.poll()
            p2.x, p2.y = gun.scaled_position(screen_w, screen_h)
            p2._set_button(gun.button_down)
            p2.visible = True
        elif finger2 is not None:
            p2.x, p2.y = self._finger_position(finger2, screen_w, screen_h)
            p2._set_button(finger2["down"])
            p2.shared, p2.visible = True, False
        else:
            dx, dy = self._key_vector(P2_UP, P2_LEFT, P2_DOWN, P2_RIGHT)
            if dx or dy or self._held(P2_FIRE):
                self._p2_used = True
            p2.x += dx * step
            p2.y += dy * step
            clamp(p2)
            p2._set_button(self._held(P2_FIRE))
            p2.visible = self._p2_used               # no stray crosshair until it is used
        p2._apply_pending_tap()

        # fingers that lifted this frame have now been seen (their tap fired)
        for finger_id in [i for i, f in self._fingers.items() if not f["down"]]:
            del self._fingers[finger_id]
