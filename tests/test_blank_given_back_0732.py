"""0.7.32 (Pierre Zammit, 26 Dec 2026, on 0.7.31: the mouse in Nested Desktop "invisible up until I rotate it
clockwise"). A window blanked after its root window was stays blank when XIUndefineCursor alone gives it back, and the
next look read that as the app hiding its cursor. Found with a real KWin on Xvfb; here a plain window stands in for
KWin's. Needs Xvfb, else skipped."""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from pocketxr import xpointer as X  # noqa: E402


@unittest.skipUnless(shutil.which("Xvfb"), "needs Xvfb")
class GivenBack(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.object(X, "BLANKED", os.path.join(d.name, "blanked"))
        p.start()
        self.addCleanup(p.stop)
        r, w = os.pipe()
        self.server = subprocess.Popen(["Xvfb", "-displayfd", str(w), "-screen", "0", "640x480x24"], pass_fds=(w,),
                                       stderr=subprocess.DEVNULL)
        self.addCleanup(self.server.wait)
        self.addCleanup(self.server.terminate)
        os.close(w)
        with os.fdopen(r) as f:
            self.name = ":" + f.readline().strip()
        self.x11, self.xf = X._libs()
        self.app = X.Screen(self.x11, self.xf, self.name)
        self.other = X.Screen(self.x11, self.xf, self.name)
        self.x11.XSelectInput.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_long]
        if self.app.xi_dev is None or X._XCURSOR is None:
            self.skipTest("needs libXi and libXcursor")
        self.x11.XCreateSimpleWindow.restype = ctypes.c_ulong
        self.x11.XCreateSimpleWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong] + [ctypes.c_int] * 5 + \
            [ctypes.c_ulong] * 2
        self.x11.XMapWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]

    def window(self):
        win = self.x11.XCreateSimpleWindow(self.app.dpy, self.app.root, 0, 0, 640, 480, 0, 0, 0)
        self.x11.XSync(self.app.dpy, 0)
        # The X server drops a plain window's list of device cursors when nothing else needs its extra attributes.
        # KWin's window keeps them (it selects input per device); a second client's events do the same here.
        self.x11.XSelectInput(self.other.dpy, win, 1 << 17)  # StructureNotifyMask
        self.x11.XSync(self.other.dpy, 0)
        self.x11.XMapWindow(self.app.dpy, win)
        self.app_sets("left_ptr", win)
        return win

    def app_sets(self, name, win):
        cur = X._XCURSOR.XcursorLibraryLoadCursor(self.app.dpy, name.encode())
        self.xf.XFixesSetCursorName(self.app.dpy, cur, b"")  # KWin's have no name
        self.x11.XDefineCursor(self.app.dpy, win, cur)
        self.x11.XSync(self.app.dpy, 0)

    def test_the_apps_cursors_come_through_again(self):
        reader = X.Screen(self.x11, self.xf, self.name)
        self.assertTrue(reader.hide_step())  # nothing under the pointer: the root window
        win = self.window()
        self.assertTrue(reader.hide_step())
        self.assertFalse(self.app.cursor()[1], "blanked")
        reader.restore()
        self.assertTrue(self.app.cursor()[1], "given back")
        self.assertTrue(reader.hide_step(), "Pocket XR's pointer stays the next time")
        reader.restore()
        self.app_sets("xterm", win)
        self.assertTrue(self.app.cursor()[1])

    def test_a_blank_left_by_a_killed_reader_is_taken_over(self):
        killed = X.Screen(self.x11, self.xf, self.name)
        killed.hide_step()
        self.window()
        killed.hide_step()  # and never gives back
        reader = X.Screen(self.x11, self.xf, self.name)
        self.assertTrue(reader.hide_step())
        reader.restore()
        self.assertTrue(self.app.cursor()[1])

    def test_one_left_while_nothing_is_hidden_is_given_back(self):
        killed = X.Screen(self.x11, self.xf, self.name)
        killed.hide_step()
        reader = X.Screen(self.x11, self.xf, self.name)
        self.assertTrue(reader.shown())
        self.assertTrue(self.app.cursor()[1])


if __name__ == "__main__":
    unittest.main()
