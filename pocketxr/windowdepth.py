"""Depth between windows: on the Deck's screen shown in the glasses, each window a little behind the one in front.

The Deck's screen in the Space is one flat picture of a desktop, so every window on it is at the screen's own
distance. With this on, in 3D, the picture is cut along the windows' edges: the front window stays at the screen's
distance, each window behind it is drawn one level further away, and the desktop behind them all. A level further away
is the same picture drawn larger and further from the head, so from the middle of the head nothing moves; each eye is a
little to one side of the middle, so the two eyes see the levels shifted against each other, as they see real things at
different distances.

Worked out from where the windows are and their order front to back; nothing is read from inside a window. The same
logic and numbers as Pocket XR for Windows' and for Mac's WindowDepth, name for name where Python allows. Their
renderers cut the picture in a shader; this one has none, so the picture is cut into pieces here (pieces()).

No X11 and no OpenGL here, so it is checked without a screen (tests/test_window_depth.py).
"""
import math
from collections import namedtuple

# One window on the desktop as the X server lists it: where it is in the X screen's own pixels (x right, y down), the
# window it belongs to (a dialog goes with the window it is for; a window of its own is its own group), and whether it
# is kept above the others (the panel, a menu, a window set to stay on top).
DeskWindow = namedtuple("DeskWindow", "id group x y width height always_on_top")

# One window's part of one screen: its edges on that screen (0 to 1, the top left 0, 0) and how many levels behind the
# front it is drawn.
WindowLayer = namedtuple("WindowLayer", "id x0 y0 x1 y1 level")

# One piece of a level to draw: where it is on the screen (0 to 1), the part of the picture it shows (which is the
# same place, but for a picture carried on under a window's edge), and how light it is at its left, right, top and
# bottom edges (1 as the picture is).
Piece = namedtuple("Piece", "x0 y0 x1 y1 tx0 ty0 tx1 ty1 left right top bottom")

MAX_LAYERS = 12  # the most windows one screen is cut into; windows further back than these stay with the desktop
MAX_LEVELS = 6  # the most levels behind the front; windows further back share the last, the desktop is one behind
AMOUNT_MIN, AMOUNT_MAX = 0.1, 1.0  # how much depth: a fraction of FULL_STEP for each level
AMOUNT_STEP = 0.1  # one press of the control panel's - or +
DEFAULT_AMOUNT = 0.5
# One level at the full amount, in dioptres (1 / metres): each level is that much less of 1 / distance. Equal steps of
# 1 / distance are equal shifts between the eyes whatever the screen's distance: 0.05 with eyes 64 mm apart is 0.18
# degrees a level, about 5 pixels of a 1920 wide eye.
FULL_STEP = 0.05
FARTHEST = 50.0  # no level is drawn further away than this, metres
HIDDEN_BELOW = 64.0  # a window showing less than this of itself (square pixels) is taken as hidden
SETTLE_S = 0.12  # how long a window takes to settle at a new level (the time to cover about two thirds of the way)
# How far a level's picture is kept from the edge of a window in front, in the picture's pixels. The picture is drawn
# with mipmaps, which mix each pixel with its neighbours: read right up to the edge, a dark window behind a light one
# has a light line down its edge (seen in Pocket XR for Mac's, 7 Dec 2026).
CLEAR_PX = 2.0
DARKEST = 0.5  # the picture carried on under a window's edge, at its furthest under


def amount(v):
    """How much depth, from settings.json: kept in 0.1 to 1; anything that is not a number is the default."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return DEFAULT_AMOUNT
    if v != v:  # NaN
        return DEFAULT_AMOUNT
    return round(min(max(v, AMOUNT_MIN), AMOUNT_MAX), 2)


def _showing(rect, above):
    """What is left of rect (x0, y0, x1, y1) outside every one of above: a list of rectangles."""
    parts = [rect]
    for a in above:
        left = []
        for p in parts:
            if a[0] >= p[2] or a[2] <= p[0] or a[1] >= p[3] or a[3] <= p[1]:
                left.append(p)
                continue
            # What is left of p around a: the strips above and below it, then those beside it.
            if a[1] > p[1]:
                left.append((p[0], p[1], p[2], a[1]))
            if a[3] < p[3]:
                left.append((p[0], a[3], p[2], p[3]))
            top, bottom = max(a[1], p[1]), min(a[3], p[3])
            if a[0] > p[0]:
                left.append((p[0], top, a[0], bottom))
            if a[2] < p[2]:
                left.append((a[2], top, p[2], bottom))
        parts = left
        if not parts:
            break
    return parts


def layers(windows, x, y, width, height):
    """The windows of one screen, front first: windows as the X server lists them (front first, the X screen's own
    pixels), cut to the screen at x, y, width by height. A window wholly behind others is left out. The front window
    is level 0 and each window behind it one more; windows of one group share a level, and so do those kept above the
    others (level 0, as they are always in front)."""
    out = []
    if width <= 0 or height <= 0:
        return out
    above = []
    levels = {}
    for w in windows:
        x0, y0 = max(w.x, x), max(w.y, y)
        x1, y1 = min(w.x + w.width, x + width), min(w.y + w.height, y + height)
        if x1 <= x0 or y1 <= y0:
            continue
        rect = (x0, y0, x1, y1)
        seen = sum((p[2] - p[0]) * (p[3] - p[1]) for p in _showing(rect, above))
        if seen < min(HIDDEN_BELOW, (x1 - x0) * (y1 - y0)):
            continue
        above.append(rect)
        level = 0
        if not w.always_on_top:
            if w.group not in levels:
                levels[w.group] = min(len(levels), MAX_LEVELS - 1)
            level = levels[w.group]
        if len(out) < MAX_LAYERS:
            out.append(WindowLayer(w.id, (x0 - x) / width, (y0 - y) / height, (x1 - x) / width, (y1 - y) / height, level))
    return out


def desktop_level(layers_):
    """The desktop's level: one behind the deepest window on the screen."""
    return min(max([l.level for l in layers_], default=0) + 1, MAX_LEVELS)


def scale(level, amount_, distance):
    """How many times further from the head than the screen itself a level is drawn, for a screen distance metres
    away: 1 at level 0. level need not be whole (a window on its way between two levels)."""
    if level <= 0 or amount_ <= 0 or distance <= 0:
        return 1.0
    nearness = 1 / distance - level * amount_ * FULL_STEP
    return max(1.0, 1 / (distance * max(nearness, 1 / FARTHEST)))


def shift_rad(level, amount_, distance, ipd):
    """How far a level is shifted between the two eyes' pictures against the screen itself, in radians, for eyes ipd
    metres apart looking straight at it: what the depth is seen by."""
    if distance <= 0:
        return 0.0
    far = distance * scale(level, amount_, distance)
    return 2 * (math.atan(ipd / 2 / distance) - math.atan(ipd / 2 / far))


def settle(level, target, seconds):
    """level moved toward target over seconds, settling as SETTLE_S says."""
    if seconds <= 0:
        return level
    nxt = target + (level - target) * math.exp(-seconds / SETTLE_S)
    return target if abs(nxt - target) < 0.005 else nxt


class Levels:
    """The level each window of the screen is drawn at now: a window that changes level (another was brought in front
    of it) moves there over a moment rather than jumping. A window seen for the first time starts at its level."""

    def __init__(self):
        self.shown = {}
        self.desktop = -1.0

    def step(self, layers_, seconds):
        """The levels to draw layers_ at, seconds after the last call, in the same order; and the desktop's."""
        now = []
        kept = {}
        for l in layers_:
            level = settle(self.shown[l.id], l.level, seconds) if l.id in self.shown else float(l.level)
            now.append(level)
            kept[l.id] = level
        self.shown = kept
        target = desktop_level(layers_)
        self.desktop = float(target) if self.desktop < 0 else settle(self.desktop, target, seconds)
        return now, self.desktop


def reach(level, amount_, distance, width_m, eye_m):
    """How far a level can be seen under the edge of a window at the screen's own distance, as a part of the screen's
    width: an eye is eye_m from the middle, and sees the level moved by that much less its nearer share of it. Half as
    much again, for a curved or turned screen."""
    if width_m <= 0:
        return 0.0
    return 1.5 * eye_m * (1 - 1 / scale(level, amount_, distance)) / width_m


def pieces(layers_, reach_x, reach_y, clear_x, clear_y):
    """The screen cut into what each level shows, back to front: a list of (which, [Piece, ...]), which being -1 for
    the desktop and else the window's place in layers_ (front first). Drawn in this order, each as far back as its
    level, every window hides what is behind it.

    A piece is a rectangle of the screen with the picture that is there. Where a level meets the edge of a window that
    is nearer than it, an eye can see a little way under that edge, and nothing was captured there: the level's own
    picture from beside the edge is carried on under it as in a mirror, for reach_x (reach_y up and down) of the screen,
    darker the further under. It starts clear_x (clear_y) short of the edge, so the window's own pixels are not mixed
    in. Windows at one level meet with nothing between them, so a maximised window and the panel are the picture as it
    was."""
    rects = [(l.x0, l.y0, l.x1, l.y1) for l in layers_]
    desk = desktop_level(layers_)
    out = []
    for which in [-1] + list(range(len(layers_) - 1, -1, -1)):
        own = (0.0, 0.0, 1.0, 1.0) if which < 0 else rects[which]
        level = desk if which < 0 else layers_[which].level
        above = rects if which < 0 else rects[:which]
        nearer = [a for a, l in zip(above, layers_) if l.level < level]
        found = []
        for f in _showing(own, above):
            found.append(Piece(f[0], f[1], f[2], f[3], f[0], f[1], f[2], f[3], 1.0, 1.0, 1.0, 1.0))
        # Under the edges of nearer windows, after the pieces themselves: each is drawn over the last clear_x of its piece.
        for f in _showing(own, above):
            for a in nearer:
                lo, hi = max(f[1], a[1]), min(f[3], a[3])
                if hi > lo:
                    if abs(f[2] - a[0]) < 1e-9:  # the window is to the right of this piece
                        found += _under(f[2], +1, f[2] - f[0], a[2] - a[0], reach_x, clear_x, lo, hi, True)
                    if abs(f[0] - a[2]) < 1e-9:  # to its left
                        found += _under(f[0], -1, f[2] - f[0], a[2] - a[0], reach_x, clear_x, lo, hi, True)
                lo, hi = max(f[0], a[0]), min(f[2], a[2])
                if hi > lo:
                    if abs(f[3] - a[1]) < 1e-9:  # below it
                        found += _under(f[3], +1, f[3] - f[1], a[3] - a[1], reach_y, clear_y, lo, hi, False)
                    if abs(f[1] - a[3]) < 1e-9:  # above it
                        found += _under(f[1], -1, f[3] - f[1], a[3] - a[1], reach_y, clear_y, lo, hi, False)
        if found:
            out.append((which, found))
    return out


def _under(edge, way, own, room, reach_, clear, lo, hi, across):
    """The picture carried on under a nearer window's edge: from clear short of edge to reach_ past it (way +1 right
    or down, -1 left or up), showing the piece's own picture as far back from where it starts as it is past it. No
    further than the window is wide (room), and no more picture than the piece has (own). lo to hi along the edge;
    across for a left or right edge."""
    clear = min(clear, own / 2)
    far = min(reach_, room, own - 2 * clear)
    if far <= 0:
        return []
    start = edge - way * clear  # where the mirror stands
    end = edge + way * far
    back = start - (end - start)  # the picture at the far end
    a, b = (start, end) if way > 0 else (end, start)
    ta, tb = (start, back) if way > 0 else (back, start)
    la, lb = (1.0, DARKEST) if way > 0 else (DARKEST, 1.0)
    if across:
        return [Piece(a, lo, b, hi, ta, lo, tb, hi, la, lb, 1.0, 1.0)]
    return [Piece(lo, a, hi, b, lo, ta, hi, tb, 1.0, 1.0, la, lb)]


def level_at(layers_, levels, desktop, u, v):
    """The level drawn at the point u, v of the screen (0 to 1): the front window's there, else the desktop's."""
    for l, level in zip(layers_, levels):
        if l.x0 <= u < l.x1 and l.y0 <= v < l.y1:
            return level
    return desktop
