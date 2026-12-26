"""0.7.27 (Pierre Zammit, 6 Dec 2026, on 0.7.26: a second pointer that changes with what it hovers, never where it
should be). His log: "hide :1's cursor default still shown after blanking window 0x800004", then "pointer", "zoom-in".
A GTK 3 app (a browser) sets its cursor per device (XIDefineCursor), which the X server shows in place of the
window's cursor, so XDefineCursor and the blanking by name did not reach it. Against Xvfb (6 Dec 2026), with a stand-in
app setting "default" and "pointer" per device: 0.7.26 said "still shown" and the cursor stayed; 0.7.27 blanked it,
and gave it back. No X server here: X and libXi are stood in."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from pocketxr import xpointer as X  # noqa: E402


class FakeXi:
    """libXi stood in: the device cursors set on each window, per device."""

    def __init__(self, version=2, client_pointer=2):
        self.version, self.client_pointer = version, client_pointer
        self.device_cursor = {}
        self.calls = []

    def XIQueryVersion(self, dpy, major, minor):
        if self.version < 2:
            return 1  # BadRequest
        major._obj.value, minor._obj.value = self.version, 2
        return 0

    def XIGetClientPointer(self, dpy, win, dev):
        if not self.client_pointer:
            return 0
        dev._obj.value = self.client_pointer
        return 1

    def XIDefineCursor(self, dpy, dev, win, cur):
        self.calls.append(("xi define", dev, win, cur))
        self.device_cursor[(dev, win)] = cur

    def XIUndefineCursor(self, dpy, dev, win):
        self.calls.append(("xi undefine", dev, win))
        self.device_cursor.pop((dev, win), None)


class DeviceScreen(X.Screen):
    """One window (200) under the pointer; the app's cursor on it is set per device (GTK 3), so the X screen shows
    that one whatever the window's own cursor is, until it is blanked per device too."""

    def __init__(self, xi_dev=2):
        self.dpy, self.root, self.fixes, self.name = 1, 100, True, ":1"
        self.xi_dev = xi_dev
        self.defined = {}
        test = self

        class X11:
            def XDefineCursor(self, dpy, win, cur):
                test.defined[win] = cur

            def XUndefineCursor(self, dpy, win):
                test.defined.pop(win, None)

            def XSync(self, dpy, discard):
                pass

            def XFreeCursor(self, dpy, cur):
                pass

        self.x11 = X11()

    def cursor(self):
        dev = X._XI.device_cursor.get((2, 200)) if X._XI else None
        if dev is None:
            dev = 55  # the app's own, set per device
        if dev == 7:
            return 99, False  # our blank
        return 5, True

    def under_pointer(self):
        return 200

    def _blank(self):
        return 7

    def _empty_cursor(self):
        return 8  # 0.7.32: put on a window before its blank is taken away


class DeviceCursor(unittest.TestCase):
    def setUp(self):
        self.saved = X._XI
        X._XI = FakeXi()
        X._XI.device_cursor[(2, 200)] = 55

    def tearDown(self):
        X._XI = self.saved

    def test_the_pointer_device_is_this_clients_pointer(self):
        self.assertEqual(X.pointer_device(FakeXi(client_pointer=3), 1), 3)
        self.assertEqual(X.pointer_device(FakeXi(client_pointer=0), 1), 2)  # the Virtual core pointer
        self.assertIsNone(X.pointer_device(FakeXi(version=1), 1))  # no XInput 2
        self.assertIsNone(X.pointer_device(None, 1))  # no libXi

    def test_a_cursor_set_per_device_is_blanked_and_given_back(self):
        s = DeviceScreen()
        wants = s.hide_step()
        self.assertTrue(wants)  # the app shows a cursor: Pocket XR's pointer stays
        self.assertEqual(X._XI.device_cursor.get((2, 200)), 7)
        self.assertEqual(s.cursor(), (99, False))
        self.assertIsNone(getattr(s, "not_taken", None))  # no "still shown" line
        s.restore()
        self.assertNotIn((2, 200), X._XI.device_cursor)  # the app's comes back when it sets one again
        self.assertNotIn(200, s.defined)
        self.assertFalse(s.device_blanked)

    def test_without_xinput2_only_the_window_is_blanked(self):
        s = DeviceScreen(xi_dev=None)
        s.hide_step()
        self.assertEqual(s.defined.get(200), 7)
        self.assertEqual(X._XI.device_cursor.get((2, 200)), 55)  # untouched
        self.assertIn("still shown after blanking window 0xc8", s.not_taken)
        s.restore()
        self.assertEqual(X._XI.calls, [])

    def test_without_libxi_nothing_per_device(self):
        X._XI = None
        s = DeviceScreen()
        s.hide_step()
        s.restore()
        self.assertNotIn(200, s.defined)


if __name__ == "__main__":
    unittest.main()
