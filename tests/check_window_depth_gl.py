"""Depth between windows drawn for real, with no glasses and no Deck: needs a screen (an X display with OpenGL), so it
is not one of the test_ files.

    python3 tests/check_window_depth_gl.py [OUT.png]

A made-up Deck screen (1280 x 800: a panel kept on top, a window, one behind it, each with a bar of a colour of its
own) is drawn off screen by the Space's own drawing (SpaceView._depth_surface), two eyes side by side as the glasses
get them, with the depth at the most. Each bar is then looked for in each eye's half of the picture: it should be
where its level says, worked out here apart from OpenGL. It is drawn flat, curved and turned to one side. Then a
maximised window with the panel is drawn with the depth and without, and the two pictures compared: they should be the
same, but for a pixel or two on the screen's own edge. With OUT.png the first picture is saved there. Nothing that is on a screen is read; no window is shown.
"""
import ctypes
import math
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from pocketxr import space as S  # noqa: E402
from pocketxr import windowdepth as WD  # noqa: E402
from pocketxr.gl import (GL_BGRA, GL_CLAMP_TO_EDGE, GL_COLOR_BUFFER_BIT, GL_LINEAR, GL_MODELVIEW, GL_PROJECTION,  # noqa: E402
                         GL_RGBA, GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_TEXTURE_MIN_FILTER, GL_TEXTURE_WRAP_S,
                         GL_TEXTURE_WRAP_T, GL_UNSIGNED_BYTE, SDL_INIT_VIDEO, SDL_WINDOW_OPENGL, gl, sdl)
from pocketxr.spaceview import SpaceView, _array_calls  # noqa: E402

SDL_WINDOW_HIDDEN = 0x8
GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_COMPLETE = 0x8D40, 0x8CE0, 0x8CD5
GL_LINEAR_MIPMAP_LINEAR, GL_PACK_ALIGNMENT = 0x2703, 0x0D05
FOV_V_DEG, EYE_M = 38.0, 0.032  # as app.py draws: each eye's picture, and each eye's place beside the middle
SW, SH = 1280, 800  # the made-up Deck screen
OUT_W, OUT_H = 3840, 1080

# The made-up desktop, front first: a panel kept on top, a window, and one behind it.
WINDOWS = [WD.DeskWindow(1, 1, 0, 756, 1280, 44, True), WD.DeskWindow(2, 2, 160, 100, 600, 400, False),
           WD.DeskWindow(3, 3, 520, 300, 600, 400, False)]
# A bar on each and on the desktop, 6 wide: what, which window (0 the desktop), left, top, height, red, green, blue.
BARS = [("the panel", 1, 640, 762, 32, 0xFF, 0x80, 0x00), ("the front window", 2, 330, 170, 260, 0xFF, 0x00, 0xFF),
        ("the window behind", 3, 1000, 380, 260, 0x00, 0xFF, 0xFF), ("the desktop", 0, 1200, 200, 400, 0xFF, 0xFF, 0x00)]


def pattern(windows, bars):
    """The made-up screen's picture: blue, green, red, alpha, top row first."""
    p = bytearray(SW * SH * 4)

    def fill(x, y, w, h, r, g, b):
        x0, y0, x1, y1 = max(int(x), 0), max(int(y), 0), min(int(x + w), SW), min(int(y + h), SH)
        row = bytes((b, g, r, 255)) * max(x1 - x0, 0)
        for yy in range(y0, y1):
            p[(yy * SW + x0) * 4:(yy * SW + x1) * 4] = row

    fill(0, 0, SW, SH, 0xD8, 0xD8, 0xD8)
    fill(6, 6, SW - 12, SH - 12, 0x1C, 0x60, 0x40)
    for w in reversed(windows):  # back to front, as a desktop is drawn
        if w.always_on_top:
            fill(w.x, w.y, w.width, w.height, 0x20, 0x24, 0x2C)
        else:
            front = w.id == 2
            fill(w.x, w.y, w.width, w.height, *((0x50, 0x60, 0x80) if front else (0x80, 0x70, 0x50)))
            fill(w.x + 2, w.y + 2, w.width - 4, w.height - 4, *((0xE4, 0xEA, 0xF6) if front else (0xF2, 0xE6, 0xD0)))
        for b in bars:
            if b[1] == w.id:
                fill(b[2], b[3], 6, b[4], b[5], b[6], b[7])
    for b in bars:
        if b[1] == 0:
            fill(b[2], b[3], 6, b[4], b[5], b[6], b[7])
    return bytes(p)


def texture(data):
    tex = ctypes.c_uint(0)
    gl.glGenTextures(1, ctypes.byref(tex))
    gl.glBindTexture(GL_TEXTURE_2D, tex)
    gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR)  # as app.py makes a panel's
    gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
    gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
    gl.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, SW, SH, 0, GL_BGRA, GL_UNSIGNED_BYTE, data)
    gl.glGenerateMipmap(GL_TEXTURE_2D)
    return tex.value


def draw(view, pose, tex, depth):
    """Both eyes' pictures as app.py's _draw_space lays them out; the picture read back, top row first."""
    gl.glViewport(0, 0, OUT_W, OUT_H)
    gl.glClearColor(0.0, 0.0, 0.0, 1.0)
    gl.glClear(GL_COLOR_BUFFER_BIT)
    for eye_x, vx, vw in ((-EYE_M, 0, OUT_W // 2), (EYE_M, OUT_W // 2, OUT_W // 2)):
        gl.glViewport(vx, 0, vw, OUT_H)
        gl.glMatrixMode(GL_PROJECTION)
        gl.glLoadIdentity()
        near = 0.05
        top = near * math.tan(math.radians(FOV_V_DEG) / 2)
        gl.glFrustum(-top * vw / OUT_H, top * vw / OUT_H, -top, top, near, 100.0)
        gl.glMatrixMode(GL_MODELVIEW)
        gl.glLoadIdentity()
        gl.glTranslatef(-eye_x, 0.0, 0.0)
        gl.glRotatef(pose.yaw, 0.0, 1.0, 0.0)
        gl.glRotatef(pose.pitch, 1.0, 0.0, 0.0)
        if depth:
            view._depth_surface(pose, tex, 1.0, depth, (SW, SH))
        else:
            view._surface(pose, tex, 1.0)
    gl.glFinish()
    buf = (ctypes.c_ubyte * (OUT_W * OUT_H * 4))()
    gl.glPixelStorei(GL_PACK_ALIGNMENT, 1)
    gl.glReadPixels(0, 0, OUT_W, OUT_H, GL_BGRA, GL_UNSIGNED_BYTE, buf)
    raw = bytes(buf)
    return b"".join(raw[y * OUT_W * 4:(y + 1) * OUT_W * 4] for y in range(OUT_H - 1, -1, -1))


def should_be(pose, u, v, far, eye_x):
    """Where the point u, v of the screen is in one eye's picture when drawn far times as far: x, y in pixels of that
    eye's half, the top left 0, 0. Worked out as the eye sees it, with no OpenGL."""
    x, f = S.column(pose, u)
    p = (x * far, (0.5 - v) * pose.height_m() * far, -f * far)
    a = math.radians(pose.pitch)  # glRotatef(pitch, 1, 0, 0), then glRotatef(yaw, 0, 1, 0)
    p = (p[0], p[1] * math.cos(a) - p[2] * math.sin(a), p[1] * math.sin(a) + p[2] * math.cos(a))
    a = math.radians(pose.yaw)
    p = (p[0] * math.cos(a) + p[2] * math.sin(a), p[1], -p[0] * math.sin(a) + p[2] * math.cos(a))
    p = (p[0] - eye_x, p[1], p[2])
    t = math.tan(math.radians(FOV_V_DEG) / 2)
    vw = OUT_W // 2
    return (p[0] / -p[2] / (t * vw / OUT_H) + 1) / 2 * vw, (1 - p[1] / -p[2] / t) / 2 * OUT_H


def found(name, picture, pose, layers, amount):
    """For each bar: where it should be for each eye and where it was drawn (the middle of the pixels of its colour on
    that row, each counted by how near it is to that colour). Prints a line for each. How many were found in both
    eyes, and how many of those were more than a pixel from their place."""
    vw = OUT_W // 2
    seen = wrong = 0
    for what, wid, bx, by, bh, r, g, b in BARS:
        level = WD.desktop_level(layers) if wid == 0 else next(l.level for l in layers if l.id == wid)
        far = WD.scale(level, amount, pose.distance)
        u, v = (bx + 3) / SW, (by + bh / 2) / SH
        should, flat, drawn = [], [], []
        for eye, eye_x in enumerate((-EYE_M, EYE_M)):
            x, y = should_be(pose, u, v, far, eye_x)
            should.append(x)
            flat.append(should_be(pose, u, v, 1.0, eye_x)[0])
            if not (0 <= x < vw and 0 <= y < OUT_H):
                break
            row, total, weight, full = int(y), 0.0, 0.0, False
            for ix in range(max(int(x) - 12, 0), min(int(x) + 12, vw)):
                o = (row * OUT_W + eye * vw + ix) * 4
                off = max(abs(picture[o + 2] - r), abs(picture[o + 1] - g), abs(picture[o] - b))
                if off >= 128:
                    continue
                full = full or off < 40
                total += (ix + 0.5) * (1 - off / 128)
                weight += 1 - off / 128
            drawn.append(total / weight if full else None)
        line = f"    {name}, {what}, level {level} ({far:.3f} times further): "
        if len(drawn) < 2:
            print(line + "outside the picture")
            continue
        if drawn[0] is None or drawn[1] is None:
            print(line + "its bar was not found in both eyes' pictures")
            continue
        seen += 1
        apart = (drawn[1] - drawn[0]) - (flat[1] - flat[0])
        apart_should = (should[1] - should[0]) - (flat[1] - flat[0])
        ok = abs(drawn[0] - should[0]) <= 1 and abs(drawn[1] - should[1]) <= 1 and abs(apart - apart_should) <= 0.75
        wrong += 0 if ok else 1
        print(line + f"left eye should be at {should[0]:.1f}, drawn at {drawn[0]:.1f}; right eye should be at {should[1]:.1f}, "
              f"drawn at {drawn[1]:.1f}; {apart:.1f} px further apart between the eyes than at the screen's own distance "
              f"(should be {apart_should:.1f})" + ("" if ok else "  WRONG"))
    return seen, wrong


def save_png(path, bgra, w, h):
    rows = bytearray()
    for y in range(h):
        row = bgra[y * w * 4:(y + 1) * w * 4]
        rgb = bytearray(w * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = row[2::4], row[1::4], row[0::4]
        rows.append(0)
        rows += rgb

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else None
    if sdl.SDL_Init(SDL_INIT_VIDEO) != 0:
        print("No screen: SDL could not start (" + sdl.SDL_GetError().decode() + ").")
        return 1
    win = sdl.SDL_CreateWindow(b"Pocket XR depth check", 0, 0, 64, 64, SDL_WINDOW_OPENGL | SDL_WINDOW_HIDDEN)
    ctx = sdl.SDL_GL_CreateContext(win) if win else None
    if not ctx:
        print("No OpenGL: " + sdl.SDL_GetError().decode())
        return 1
    gl.glGetString.restype = ctypes.c_char_p
    gl.glScalef.argtypes = [ctypes.c_float] * 3
    _array_calls()
    gl.glReadPixels.argtypes = [ctypes.c_int] * 4 + [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
    # A picture to draw into that is the glasses' size whatever this screen's is.
    fbo, target = ctypes.c_uint(0), ctypes.c_uint(0)
    gl.glGenTextures(1, ctypes.byref(target))
    gl.glBindTexture(GL_TEXTURE_2D, target)
    gl.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
    gl.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, OUT_W, OUT_H, 0, GL_BGRA, GL_UNSIGNED_BYTE, None)
    gl.glGenFramebuffers(1, ctypes.byref(fbo))
    gl.glBindFramebuffer(GL_FRAMEBUFFER, fbo)
    gl.glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, target, 0)
    if gl.glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
        print("This OpenGL cannot draw off screen.")
        return 1
    print(f"Drawing {OUT_W}x{OUT_H} off screen with {(gl.glGetString(0x1F01) or b'?').decode()}.")  # GL_RENDERER

    view = SpaceView.__new__(SpaceView)  # its drawing alone: no app, no settings
    view._depth_cut = (None, None, None)
    amount = 1.0
    tex = texture(pattern(WINDOWS, BARS))
    layers = WD.layers(WINDOWS, 0, 0, SW, SH)
    depth = (layers, [float(l.level) for l in layers], float(WD.desktop_level(layers)), amount, EYE_M)
    # The Deck's screen as app.py sizes it at 2 m: 1.28 m wide.
    wdeg = math.degrees(2 * math.atan(1.28 / 2 / 2.0))
    hdeg = math.degrees(2 * math.atan(0.8 / 2 / 2.0))
    seen = wrong = 0
    first = None
    for name, pose in (("flat", S.Pose(0.0, 0.0, 2.0, wdeg, hdeg, 0.0)), ("curved", S.Pose(0.0, 0.0, 2.0, wdeg, hdeg, 0.6)),
                       ("to the left and up", S.Pose(9.0, 4.0, 2.0, wdeg, hdeg, 0.0)), ("near", S.Pose(-5.0, 0.0, 1.0, wdeg, hdeg, 0.3))):
        picture = draw(view, pose, tex, depth)
        first = first or picture
        s, w = found(name, picture, pose, layers, amount)
        seen, wrong = seen + s, wrong + w
    if out:
        save_png(out, first, OUT_W, OUT_H)
        print(f"{out}: the first picture.")

    # A maximised window and the panel: one level, so the picture as it is without the depth.
    full = [WINDOWS[0], WD.DeskWindow(2, 2, 0, 0, 1280, 756, False)]
    tex2 = texture(pattern(full, BARS[:2]))
    layers2 = WD.layers(full, 0, 0, SW, SH)
    depth2 = (layers2, [float(l.level) for l in layers2], float(WD.desktop_level(layers2)), amount, EYE_M)
    differ = worst = 0
    for pose in (S.Pose(0.0, 0.0, 2.0, wdeg, hdeg, 0.0), S.Pose(6.0, -3.0, 2.0, wdeg, hdeg, 0.6)):
        a, b = draw(view, pose, tex2, depth2), draw(view, pose, tex2, None)
        for i in range(0, len(a), 4):
            d = max(abs(a[i] - b[i]), abs(a[i + 1] - b[i + 1]), abs(a[i + 2] - b[i + 2]))
            if d > 8:
                differ += 1
            worst = max(worst, d)
    print(f"A maximised window and the panel, with the depth and without: {differ} pixels more than 8 of 255 apart "
          f"(the most {worst}), of {2 * OUT_W * OUT_H}.")
    # A pixel or two on the screen's own slanted edge can fall the other way, where the two pieces meet it.
    right = wrong == 0 and seen > 0 and differ <= 8
    print("Right." if right else "NOT right.")
    return 0 if right else 1


if __name__ == "__main__":
    sys.exit(main())
