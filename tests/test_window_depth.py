"""Depth between windows (pocketxr/windowdepth.py): which window is at which level, how far back a level is, the
picture cut into pieces, and the setting. No glasses and no screen. The levels' checks are Pocket XR for Windows'
WindowDepthChecks, one for one; the pieces are this app's own (its renderer has no shader to cut the picture in)."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from pocketxr import windowdepth as WD  # noqa: E402

W, H = 1920.0, 1080.0  # one 1920 x 1080 screen at the X screen's origin, and a second to its right


def win(i, x, y, w, h, group=None, top=False):
    return WD.DeskWindow(i, i if group is None else group, x, y, w, h, top)


def on(*windows):
    return WD.layers(list(windows), 0, 0, W, H)


def near(a, b, tolerance=1e-6):
    return abs(a - b) <= tolerance


TWO = on(win(1, 192, 108, 960, 540), win(2, 576, 270, 960, 540))  # two windows that overlap, front first


def test_no_windows():
    assert on() == [], "no windows, no layers"
    assert WD.desktop_level(on()) == 1, "the desktop alone is one level back"
    assert WD.layers([win(1, 0, 0, 100, 100)], 0, 0, 0, 0) == [], "a screen with no size has no layers"


def test_front_first():
    assert [l.id for l in TWO] == [1, 2], "windows kept in their order, front first"
    assert [l.level for l in TWO] == [0, 1], "the front window at the screen, the next one level back"
    assert WD.desktop_level(TWO) == 2, "the desktop one level behind the deepest window"
    a = TWO[0]
    assert near(a.x0, 0.1) and near(a.y0, 0.1) and near(a.x1, 0.6) and near(a.y1, 0.6), "a window's edges as parts of the screen"


def test_hidden_windows_are_left_out():
    behind = on(win(1, 0, 0, 1000, 1000), win(2, 100, 100, 300, 300), win(3, 900, 0, 500, 500))
    assert [l.id for l in behind] == [1, 3], "a window wholly behind another is left out"
    assert behind[1].level == 1, "a hidden window takes no level"
    shared = on(win(1, 0, 0, 600, 1080), win(2, 600, 0, 600, 1080), win(3, 200, 200, 800, 400), win(4, 1000, 0, 500, 500))
    assert [l.id for l in shared] == [1, 2, 4], "a window behind two that cover it between them is left out"
    peeking = on(win(1, 0, 0, 600, 1080), win(2, 600, 0, 600, 1080), win(3, 200, 200, 1100, 400))
    assert len(peeking) == 3 and peeking[2].level == 2, "a window showing a part of itself is kept"
    assert len(on(win(1, 0, 0, 600, 600), win(2, 0, 0, 606, 10))) == 1, "a corner too small to see is left out"


def test_groups_and_windows_kept_on_top():
    owned = on(win(1, 0, 0, 800, 600), win(2, 700, 300, 400, 300, group=3), win(3, 500, 200, 1200, 800))
    assert [l.level for l in owned] == [0, 1, 1], "a dialog shares its owner's level"
    top = on(win(9, 0, 1032, 1920, 48, top=True), win(1, 0, 0, 800, 600), win(2, 400, 300, 800, 600))
    assert [l.level for l in top] == [0, 0, 1], "a window kept on top is at the front and takes no level"
    assert WD.desktop_level(on(win(9, 0, 1032, 1920, 48, top=True))) == 1, "the panel alone leaves the desktop one level back"


def test_cut_to_the_screen():
    across = [win(1, 1500, 100, 1000, 500), win(2, 2500, 0, 800, 800), win(3, 100, 100, 500, 500)]
    left, right = WD.layers(across, 0, 0, W, H), WD.layers(across, 1920, 0, W, H)
    assert [l.id for l in left] == [1, 3] and [l.id for l in right] == [1, 2], "each screen has the windows that are on it"
    assert near(left[0].x0, 1500 / W) and left[0].x1 == 1 and right[0].x0 == 0 and near(right[0].x1, 580 / W), \
        "a window across two screens gives each its part"
    assert left[1].level == 1 and right[1].level == 1, "levels are counted on each screen by itself"


def test_no_more_levels_or_layers_than_the_most():
    deep = on(*[win(i + 1, 40.0 * i, 40.0 * i, 800, 600) for i in range(9)])
    assert [l.level for l in deep] == [0, 1, 2, 3, 4, 5, 5, 5, 5], "windows past the last level share it"
    assert WD.desktop_level(deep) == WD.MAX_LEVELS, "the desktop no deeper than the most levels"
    tiles = on(*[win(i + 1, 120.0 * i, 0, 120, 1080) for i in range(16)])
    assert len(tiles) == WD.MAX_LAYERS, "no more layers than the most"


def test_how_far_back_a_level_is():
    assert WD.scale(0, 1, 1.4) == 1 and WD.scale(3, 0, 1.4) == 1, "level 0, or no depth, is the screen itself"
    a, b, c = WD.scale(1, 0.5, 1.4), WD.scale(2, 0.5, 1.4), WD.scale(3, 0.5, 1.4)
    assert a > 1 and b > a and c > b, "each level further away than the one before"
    assert near(1 / 1.4 - 1 / (1.4 * a), 0.025) and near(1 / (1.4 * a) - 1 / (1.4 * b), 0.025) \
        and near(1 / (1.4 * b) - 1 / (1.4 * c), 0.025), "each level the same step of 1 / distance"
    assert near(6 * WD.scale(6, 1, 6), WD.FARTHEST), "nothing drawn further away than the farthest"
    assert a < WD.scale(1.5, 0.5, 1.4) < b, "a window between two levels is between their distances"
    close, far = WD.shift_rad(1, 1, 1.4, 0.063), WD.shift_rad(1, 1, 3, 0.063)
    assert near(close, 0.063 * 0.05, 1e-5) and near(far, close, 1e-5), "one level shifts the eyes' pictures the same at any distance"
    assert near(math.degrees(close), 0.18, 0.005), "a level at the full amount is 0.18 degrees between the eyes"
    assert WD.shift_rad(0, 1, 1.4, 0.063) == 0, "the front window is not shifted"


def test_a_change_of_level_is_moved_to():
    assert WD.settle(2, 2, 0.1) == 2 and WD.settle(0, 2, 0) == 0, "settled stays, and no time moves nothing"
    moved = WD.settle(0, 2, 0.011)
    assert 0 < moved < 2 and WD.settle(moved, 2, 0.011) > moved, "a level moves toward its new place"
    assert WD.settle(0, 2, 2) == 2, "and arrives"
    levels = WD.Levels()
    first, desktop = levels.step(TWO, 0.011)
    assert first == [0.0, 1.0] and desktop == 2, "windows seen first start at their levels"
    swapped = on(win(2, 576, 270, 960, 540), win(1, 192, 108, 960, 540))  # the second window brought to the front
    nxt, _ = levels.step(swapped, 0.011)
    assert 0 < nxt[0] < 1 and 0 < nxt[1] < 1, "windows that swap places pass each other"
    assert near(nxt[0] + nxt[1], 1), "one comes forward as the other goes back"
    last, desktop = levels.step(swapped, 3)
    assert last == [0.0, 1.0] and desktop == 2, "and settle at their levels"
    _, emptied = levels.step(on(), 0.011)
    assert 1 < emptied < 2, "the desktop comes forward when the windows go"
    again, _ = levels.step(TWO, 0.011)
    assert again == [0.0, 1.0], "a window that went and came back starts at its level"


def test_the_amount_from_settings():
    assert WD.amount(0.5) == 0.5 and WD.amount("0.8") == 0.8, "a number, or a number as text"
    assert WD.amount(7) == 1.0 and WD.amount(-1) == 0.1, "held in its range"
    assert WD.amount(None) == WD.DEFAULT_AMOUNT and WD.amount("deep") == WD.DEFAULT_AMOUNT \
        and WD.amount(float("nan")) == WD.DEFAULT_AMOUNT, "anything else is the default"
    assert WD.amount(WD.amount(0.5) + WD.AMOUNT_STEP) == 0.6 and WD.amount(0.1 - WD.AMOUNT_STEP) == 0.1, "a step, and no step below the least"


# ---- the picture cut into pieces ----

def area(pieces):
    return sum((p.x1 - p.x0) * (p.y1 - p.y0) for p in pieces)


def plain(pieces):
    """The pieces that are the picture where it is, not carried on under an edge."""
    return [p for p in pieces if (p.tx0, p.ty0, p.tx1, p.ty1) == (p.x0, p.y0, p.x1, p.y1)]


def test_the_whole_screen_once():
    assert WD.pieces([], 0.01, 0.02, 0.001, 0.002) == [(-1, [WD.Piece(0, 0, 1, 1, 0, 0, 1, 1, 1, 1, 1, 1)])], \
        "no windows: the desktop is the whole picture"
    for layers in (TWO, on(win(1, 300, 200, 600, 400)), on(*[win(i + 1, 40.0 * i, 40.0 * i, 800, 600) for i in range(9)]),
                   on(win(9, 0, 1032, 1920, 48, top=True), win(1, 100, 100, 700, 500), win(2, 500, 300, 900, 600))):
        cut = WD.pieces(layers, 0.01, 0.02, 0.001, 0.002)
        assert near(sum(area(plain(found)) for _, found in cut), 1.0, 1e-9), "every point of the screen is in one piece and no more"
        assert [which for which, _ in cut][0] == -1, "the desktop is drawn first"
        order = [which for which, _ in cut][1:]
        assert order == sorted(order, reverse=True), "then the windows from the back to the front"


def test_a_window_in_the_middle():
    one = on(win(1, 480, 270, 960, 540))  # the middle half of the screen, each way
    cut = dict(WD.pieces(one, 0.01, 0.02, 0.001, 0.002))
    assert cut[0] == [WD.Piece(0.25, 0.25, 0.75, 0.75, 0.25, 0.25, 0.75, 0.75, 1, 1, 1, 1)], "the window is its own picture, whole"
    desk = cut[-1]
    assert len(plain(desk)) == 4 and near(area(plain(desk)), 0.75), "the desktop is what is round it"
    under = [p for p in desk if p not in plain(desk)]
    assert len(under) == 4, "and is carried on under each of the window's four edges"
    left = next(p for p in under if near(p.x0, 0.249))  # under the window's left edge, from the piece to its left
    assert near(left.x1, 0.26) and (left.y0, left.y1) == (0.25, 0.75), "from just short of the edge to as far under as an eye can see"
    assert near(left.tx0, 0.249) and near(left.tx1, 0.238), "showing the desktop beside the edge, as in a mirror"
    assert (left.left, left.right) == (1.0, WD.DARKEST) and (left.top, left.bottom) == (1.0, 1.0), "darker the further under"
    right = next(p for p in under if near(p.x1, 0.751))
    assert near(right.x0, 0.74) and near(right.tx0, 0.762) and near(right.tx1, 0.751) and (right.left, right.right) == (WD.DARKEST, 1.0), \
        "the same the other way under the right edge"
    top = next(p for p in under if near(p.y0, 0.248))
    assert near(top.y1, 0.27) and near(top.ty1, 0.226) and (top.top, top.bottom) == (1.0, WD.DARKEST) and (top.x0, top.x1) == (0.25, 0.75), \
        "and under the top edge, as far as an eye can see up and down"


def test_windows_at_one_level_meet_with_nothing_between():
    full = on(win(9, 0, 1032, 1920, 48, top=True), win(1, 0, 0, 1920, 1032))  # a maximised window and the panel
    cut = WD.pieces(full, 0.01, 0.02, 0.001, 0.002)
    assert [which for which, _ in cut] == [1, 0], "nothing of the desktop shows, so none of it is drawn"
    assert all(found == plain(found) and len(found) == 1 for _, found in cut), "each is its own picture, with nothing carried on under the other"
    assert near(sum(area(found) for _, found in cut), 1.0, 1e-9), "and together they are the screen as it was"


def test_under_an_edge_no_further_than_there_is_room():
    # A window behind, showing a strip 0.002 of the screen wide beside the front one: there is no more picture than that.
    narrow = on(win(1, 960, 0, 960, 1080), win(2, 956.16, 0, 963.84, 1080))
    cut = dict(WD.pieces(narrow, 0.01, 0.02, 0.0005, 0.001))
    under = [p for p in cut[1] if p not in plain(cut[1])]
    assert len(under) == 1 and near(under[0].x1 - 0.5, 0.001) and near(under[0].tx1, 0.498), "no more is carried on than the piece has"
    # A small window in front: what is carried on under it stops at its far side.
    small = on(win(1, 960, 400, 9.6, 200))  # 0.005 of the screen wide
    cut = dict(WD.pieces(small, 0.01, 0.02, 0.0005, 0.001))
    assert all(p.x0 >= 0.5 - 0.0005 - 1e-9 and p.x1 <= 0.505 + 0.0005 + 1e-9 for p in cut[-1] if p not in plain(cut[-1]) and p.y0 >= 400 / H - 1e-9
               and p.y1 <= 600 / H + 1e-9), "no further under a window than it is wide"


def test_nearer_windows_only():
    # The window behind is carried on under the front window's edge, and the front window under nothing.
    cut = dict(WD.pieces(TWO, 0.01, 0.02, 0.001, 0.002))
    assert cut[0] == plain(cut[0]), "the front window has nothing in front of it"
    assert any(p not in plain(cut[1]) for p in cut[1]), "the window behind goes on under the front one's edge"


def test_the_level_at_a_point():
    levels, desktop = [0.0, 1.0], 2.0
    assert WD.level_at(TWO, levels, desktop, 0.2, 0.2) == 0.0, "over the front window"
    assert WD.level_at(TWO, levels, desktop, 0.5, 0.5) == 0.0, "where both are, the front one"
    assert WD.level_at(TWO, levels, desktop, 0.7, 0.7) == 1.0, "over the window behind"
    assert WD.level_at(TWO, levels, desktop, 0.95, 0.95) == 2.0, "over the desktop"


def test_how_far_under_an_edge():
    assert WD.reach(0, 1, 2.0, 1.28, 0.032) == 0, "the front level shows under nothing"
    r = WD.reach(2, 1, 2.0, 1.28, 0.032)
    seen = 0.032 * (1 - 1 / WD.scale(2, 1, 2.0)) / 1.28  # how far an eye sees level 2 moved, as a part of the screen's width
    assert near(r, 1.5 * seen) and r > 0, "half as much again as an eye sees the level moved"
    assert WD.reach(2, 1, 2.0, 0, 0.032) == 0, "a screen with no width has none"


# ---- the app's part, with the capture stood in (app.py loads SDL: on the Deck and Linux only) ----

def test_the_app_gives_the_space_the_windows_only_when_they_show():
    try:
        from pocketxr import app
    except (ImportError, OSError) as e:
        print(f"   (app.py does not load here: {e})")
        return
    from pocketxr.panels import Frame, Panel

    class Fake:
        pass
    a = Fake()
    a.settings = dict(app.DEFAULTS, window_depth=True, window_depth_amount=0.8)
    a._depth = None
    a.capture = Fake()
    a.capture.want_windows = False
    a.capture.desk_windows = (1, [win(1, 100, 100, 600, 400), win(2, 300, 200, 600, 400)])
    deck = Panel("deck", "Deck screen")
    deck.root_x, deck.root_y, deck.w, deck.h = 0, 0, 1280, 800
    deck.frame = Frame(b"", 1280, 800, 1)
    got = app.App._window_depth(a, [deck], True, 10.0)
    assert a.capture.want_windows and got is not None, "on, two eyes, the Deck's screen shown: the windows are read and given"
    layers, levels, desktop, how_much, eye = got
    assert [l.level for l in layers] == [0, 1] and levels == [0.0, 1.0] and desktop == 2 and how_much == 0.8 and eye == app.EYE_M
    assert app.App._window_depth(a, [deck], True, 10.02)[0] is layers, "the same list while the windows stay as they are"
    a.capture.desk_windows = (2, [win(2, 300, 200, 600, 400), win(1, 100, 100, 600, 400)])  # the second brought to the front
    layers2, levels2, _, _, _ = app.App._window_depth(a, [deck], True, 10.04)
    assert layers2 is not layers and [l.id for l in layers2] == [2, 1], "a new list when they change"
    assert 0 < levels2[0] < 1 and 0 < levels2[1] < 1, "and the windows move to their new levels"
    assert app.App._window_depth(a, [deck], False, 10.06) is None and not a.capture.want_windows, "one picture for both eyes: none, and not read"
    a.settings["window_depth"] = False
    assert app.App._window_depth(a, [deck], True, 10.08) is None and not a.capture.want_windows, "off: none, and not read"
    a.settings["window_depth"] = True
    other = Panel(123, "an app")
    other.frame, other.w, other.h = Frame(b"", 800, 600, 1), 800, 600
    assert app.App._window_depth(a, [other], True, 10.1) is None and not a.capture.want_windows, "the Deck's screen not shown: none"
    del a.capture.desk_windows  # a capture that cannot read the windows (GNOME on Wayland)
    assert app.App._window_depth(a, [deck], True, 10.12) is None, "where the windows cannot be read: none"
    # settings.json by hand: the amount is kept in its range
    assert app.DEFAULTS["window_depth"] is False and app.DEFAULTS["window_depth_amount"] == WD.DEFAULT_AMOUNT, "off at first"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
