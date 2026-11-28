"""0.7.22, from Pierre Zammit's 0.7.21 log (28 Nov 2026, XBX A01+ on a Deck): quick presses of the glasses' buttons
each count, a press is not taken for taps on the glasses, and an updated effect is loaded by gamescope."""
import math
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from pocketxr import gaming, hidimu  # noqa: E402
from pocketxr import taps as T  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
HZ = 1000.0


def frame(msg, data):
    return bytes(bytearray(hidimu.mcu_command(msg, bytes(data))))


class QuickPresses(unittest.TestCase):
    def reader(self):
        self.now = [100.0]
        self.pressed = []
        self.reports = []
        r = hidimu.AirReader(lambda *a: None, 0x0442, log=lambda line: None, nodes=lambda: [],
                             on_button=self.pressed.append, clock=lambda: self.now[0],
                             on_button_report=lambda: self.reports.append(self.now[0]))
        return r

    def report(self, r, phys, action):
        r._mcu_frame(frame(hidimu.MCU_P_BUTTON, [phys, 0, 0, 0, action, 0, 0, 0, 0]))

    def press(self, r, phys):
        for action in (16, 17, 1):  # his log: every press is these three, in this order
            self.report(r, phys, action)
            self.now[0] += 0.004

    def test_three_presses_250_ms_apart_are_three(self):
        # His 22:13:07: three presses of button 3 about 250 ms apart; 0.7.21 acted on the first only
        r = self.reader()
        for _ in range(3):
            self.press(r, 3)
            self.now[0] += 0.24
        self.assertEqual(self.pressed, [3, 3, 3])

    def test_one_press_is_still_one(self):
        r = self.reader()
        self.press(r, 2)
        self.assertEqual(self.pressed, [2])

    def test_other_actions_keep_the_gap(self):
        # Glasses that never send 16: their burst counts once, as in 0.7.21
        r = self.reader()
        for action in (5, 6, 5):
            self.report(r, 1, action)
            self.now[0] += 0.004
        self.assertEqual(self.pressed, [1])
        self.now[0] += 0.5
        self.report(r, 1, 5)
        self.assertEqual(self.pressed, [1, 1])

    def test_every_report_reaches_the_taps(self):
        r = self.reader()
        self.press(r, 1)
        self.assertEqual(len(self.reports), 3)

    def test_the_taps_failing_does_not_stop_the_heartbeat(self):
        lines = []

        def boom():
            raise RuntimeError("no")
        r = hidimu.AirReader(lambda *a: None, 0x0442, log=lines.append, nodes=lambda: [], on_button_report=boom)
        self.report(r, 1, 16)
        self.assertTrue(any("telling the taps failed" in x for x in lines))


def run(seconds, taps_at=(), buttons_at=(), tap_g=2.0, tap_s=0.004, t0=100.0, lines=None):
    """Taps fed a head at rest with a tap at each time in taps_at, and the glasses' buttons reporting at each time in
    buttons_at (told from another thread in the service; here between reports). Returns the runs reported."""
    got = []
    tp = T.Taps(got.append, None if lines is None else lines.append)
    pending = sorted(buttons_at)
    for i in range(int(seconds * HZ)):
        t = i / HZ
        az = 0.0
        for at in taps_at:
            if at <= t < at + tap_s:
                az += tap_g
            elif at + tap_s <= t < at + 0.04:
                az += 0.1 * math.sin((t - at) * 2 * math.pi * 150)
        tp.feed(t0 + t, (0.0, 0.0, 0.0), (0.0, T.G, az * T.G))
        while pending and pending[0] <= t:
            pending.pop(0)
            tp.button()
    return got


class PressesAreNotTaps(unittest.TestCase):
    def test_taps_alone_still_work(self):
        self.assertEqual(run(2.5, taps_at=(1.0, 1.3, 1.6)), [3])
        self.assertEqual(run(2.5, taps_at=(1.0, 1.25)), [2])

    def test_three_quick_presses_do_not_switch_the_view(self):
        # His 22:13:07-08: jolts at three presses of button 3 made "glasses tapped three times" and the view went off.
        # Each press: a jolt, the button's reports a few ms later, a second jolt as it comes back up.
        lines = []
        got = run(3.0, taps_at=(1.0, 1.27, 1.51), buttons_at=(1.006, 1.276, 1.516), lines=lines)
        self.assertEqual(got, [])
        self.assertTrue(any("next to a press of the glasses' buttons" in x for x in lines), lines)

    def test_a_report_after_the_jolt_still_counts(self):
        # The button's report can come after its jolt; the run is only judged once it has ended
        self.assertEqual(run(2.5, taps_at=(1.0, 1.25), buttons_at=(1.6,)), [])

    def test_a_press_well_apart_leaves_taps_alone(self):
        self.assertEqual(run(3.5, taps_at=(2.0, 2.3, 2.6), buttons_at=(1.0,)), [3])

    def test_the_service_tells_the_taps(self):
        with open(os.path.join(ROOT, "pocketxr", "gaming.py"), encoding="utf-8") as f:
            self.assertIn("on_button_report=self.taps.button", f.read())


class EffectReload(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.old = gaming.EFFECT_DIR
        gaming.EFFECT_DIR = self.dir
        self.lines = []

    def tearDown(self):
        gaming.EFFECT_DIR = self.old
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_a_new_effect_gets_a_new_path(self):
        self.assertNotEqual(gaming.effect_name(b"0.7.20"), gaming.effect_name(b"0.7.21"))
        self.assertEqual(gaming.effect_name(b"same"), gaming.effect_name(b"same"))
        self.assertTrue(gaming.effect_name(b"x").startswith("PocketXR-"))

    def test_installed_under_its_name_and_old_copies_go(self):
        for old in ("PocketXR.fx", "PocketXR-0123456789ab.fx"):
            open(os.path.join(self.dir, old), "w").close()
        open(os.path.join(self.dir, "Other.fx"), "w").close()  # someone else's effect stays
        name = gaming.install_effect(self.lines.append)
        with open(os.path.join(ROOT, "pocketxr", "reshade", "PocketXR.fx"), "rb") as f:
            self.assertEqual(name, gaming.effect_name(f.read()))
        self.assertEqual(sorted(os.listdir(self.dir)), sorted([name, "Other.fx"]))
        self.assertEqual(gaming.install_effect(self.lines.append), name)  # again: nothing copied
        self.assertEqual(sum("effect installed" in x for x in self.lines), 1)

    def test_connect_sets_that_path_and_turns_the_old_effect_off(self):
        sent = []

        class Fake:
            def __init__(self, path, log=None):
                pass

            def set_effect(self, p):
                sent.append(("set_effect", p))

            def disable(self):
                sent.append(("disable",))

            def set_floats(self, key, values):
                pass

        svc = gaming.Gaming.__new__(gaming.Gaming)
        svc.log = self.lines.append
        svc.settings = {}
        svc._send_view = lambda: None
        old_sock, old_r = gaming.wlreshade.socket_path, gaming.wlreshade.Reshade
        gaming.wlreshade.socket_path, gaming.wlreshade.Reshade = (lambda: "/run/x"), Fake
        try:
            svc._connect_gamescope()
        finally:
            gaming.wlreshade.socket_path, gaming.wlreshade.Reshade = old_sock, old_r
        self.assertEqual(sent[0][0], "set_effect")
        self.assertTrue(sent[0][1].startswith("PocketXR-"))
        self.assertEqual(sent[1], ("disable",))
        self.assertFalse(svc.effect_on)

    def test_uninstall_removes_every_copy(self):
        with open(os.path.join(ROOT, "uninstall.sh"), encoding="utf-8") as f:
            self.assertIn("PocketXR-*.fx", f.read())


class ButtonNames(unittest.TestCase):
    def test_named_as_on_his_glasses(self):
        # His A01+: 1 is the Menu button, 2 the + button, 3 the - one
        with open(os.path.join(ROOT, "pocketxr", "gaming.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn('"1": i18n.tr("Menu button"), "2": i18n.tr("+ button"), "3": i18n.tr("− button")', src)
        self.assertNotIn("Press one and see", src)
        self.assertEqual(gaming.BUTTON_JOBS_DEFAULT, {"1": "recentre", "2": "brighter", "3": "dimmer"})


if __name__ == "__main__":
    unittest.main()
