"""PC VR from this computer (pocketxr/host/pcvr.py), in a made-up home: Steam, SteamVR's driver list with another
ALVR, ALVR's settings, and a small stand-in for ALVR's download (the real one is about 80 MB)."""
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from pocketxr.host import helper, pcvr  # noqa: E402


def settings():
    """The parts of ALVR's settings that are set, as ALVR 21 has them, with what the glasses need not yet set."""
    return {
        "video": {
            "transcoding_view_resolution": {"variant": "RefreshRate", "Scale": 0.75},
            "emulated_headset_view_resolution": {"variant": "Scale", "Scale": 1.0},
            "preferred_fps": 72.0,
            "encoder_config": {"rate_control_mode": {"variant": "Vbr"}, "filler_data": False},
        },
        "headset": {"controllers": {"content": {"hand_tracking_interaction": {"enabled": True}}}},
    }


def make_tarball(path):
    with tarfile.open(path, "w:gz") as tar:
        for name, text in (("alvr_streamer_linux/lib64/alvr/driver.vrdrivermanifest", '{"name": "alvr_server"}'),
                           ("alvr_streamer_linux/bin/alvr_dashboard", "#!/bin/sh\n")):
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def home_with_steam(home, server_version="20.11.1"):
    steam = os.path.join(home, ".local", "share", "Steam")
    os.makedirs(os.path.join(steam, "steamapps"))
    os.makedirs(os.path.join(steam, "config"))
    with open(os.path.join(steam, "config", "steamvr.vrsettings"), "w") as f:
        json.dump({"driver_alvr_server": {"blocked_by_safe_mode": True}}, f)
    other = os.path.join(home, "old-alvr", "lib64", "alvr")
    os.makedirs(other)
    with open(os.path.join(other, "driver.vrdrivermanifest"), "w") as f:
        f.write('{"name": "alvr_server"}')
    os.makedirs(os.path.join(home, ".config", "openvr"))
    with open(os.path.join(home, ".config", "openvr", "openvrpaths.vrpath"), "w") as f:
        json.dump({"external_drivers": ["/somewhere/else", other], "runtime": ["/rt"]}, f)
    os.makedirs(os.path.join(home, ".config", "alvr"))
    with open(os.path.join(home, ".config", "alvr", "session.json"), "w") as f:
        json.dump({"server_version": server_version, "session_settings": settings(), "client_connections": {}}, f)
    return other


def stand_in(home, tarball, sha):
    vr = pcvr.PcVr(log=lambda t: None, home=home, url="file://" + tarball, sha256=sha)
    vr.launched = []
    vr.launch = lambda argv: vr.launched.append(argv)
    vr.steamvr_running = lambda: False
    return vr


def wait_installed(vr):
    for _ in range(100):
        if not vr.installing:
            return
        time.sleep(0.05)


def test_no_steam_says_so():
    with tempfile.TemporaryDirectory() as home:
        vr = stand_in(home, "/nowhere", "0")
        assert vr.answer("status") == {"steam": False, "alvr": False, "steamvr": "off"}
        assert vr.answer("start") == {"steam": False, "alvr": False, "steamvr": "off"}
        assert not vr.installing


def test_start_installs_registers_sets_up_and_starts_steamvr():
    with tempfile.TemporaryDirectory() as home:
        tarball = os.path.join(home, "alvr.tar.gz")
        sha = make_tarball(tarball)
        home_with_steam(home)
        vr = stand_in(home, tarball, sha)
        # another ALVR version is set up: not one Pocket XR speaks
        assert vr.answer("status") == {"steam": True, "alvr": False, "steamvr": "off"}
        assert vr.answer("start", "phone1") == {"steam": True, "alvr": True, "steamvr": "starting"}
        wait_installed(vr)
        assert vr.installed() and vr.install_error is None
        assert [f for f in os.listdir(vr.alvr_home) if f.endswith(".tar.gz")] == []
        r = vr.answer("start", "phone1")
        assert r["steamvr"] == "starting"
        with open(vr.openvr_paths) as f:
            paths = json.load(f)
        assert paths["external_drivers"] == ["/somewhere/else", vr.driver] and paths["runtime"] == ["/rt"]
        with open(os.path.join(home, ".local", "share", "Steam", "config", "steamvr.vrsettings")) as f:
            assert "driver_alvr_server" not in json.load(f)
        with open(vr.session) as f:
            s = json.load(f)
        assert pcvr.settings_wrong(s["session_settings"]) == []
        assert s["session_settings"]["video"]["encoder_config"]["filler_data"] is True
        assert s["client_connections"]["phone1"]["trusted"] is True
        assert os.path.isfile(vr.session + ".before-pocketxr")
        assert [vr.dashboard] in vr.launched and any("steam://rungameid/250820" in a for a in vr.launched)


def test_an_alvr_of_the_right_version_is_used_as_it_is():
    with tempfile.TemporaryDirectory() as home:
        home_with_steam(home, server_version="21.0.0-dev14+nightly.2026.11.10")
        vr = stand_in(home, "/nowhere", "0")
        assert vr.answer("start", "phone1")["alvr"] is True
        assert not vr.installing and not vr.installed()


def test_running_steamvr_gets_changes_over_alvrs_api():
    with tempfile.TemporaryDirectory() as home:
        home_with_steam(home)
        vr = stand_in(home, "/nowhere", "0")
        vr.steamvr_running = lambda: True
        calls = []
        vr.api = lambda method, path, body=None: (calls.append((method, path, body)), "{}")[1]
        assert vr.prepare("phone2") is True
        values = [c[2] for c in calls if c[1] == "/api/session/values"][0]
        names = [[p["Name"] for p in v["path"]] for v in values]
        assert ["session_settings", "video", "encoder_config", "filler_data"] in names
        assert all(n[0] == "session_settings" for n in names) and len(values) == 6  # all but the emulated view, already right
        assert any(c[2] == ["phone2", "Trust"] for c in calls)
        assert vr.state() == "ready"
        assert vr.answer("idr") == {"ok": True} and calls[-1][1] == "/api/insert-idr"


def test_a_wrong_download_is_refused():
    with tempfile.TemporaryDirectory() as home:
        tarball = os.path.join(home, "alvr.tar.gz")
        make_tarball(tarball)
        vr = stand_in(home, tarball, "0" * 64)
        vr.installing = True
        vr.install()
        assert not vr.installed() and "SHA-256" in vr.install_error and not vr.installing
        assert [f for f in os.listdir(vr.alvr_home) if f.endswith(".tar.gz")] == []


def test_the_helper_answers_with_pc_vr():
    class Host:
        name, ports = "steamdeck", [47989]

    class Vr:
        def answer(self, op, phone=None):
            if op == "idr":
                return {"ok": True}
            if phone == "boom":
                raise RuntimeError("boom")
            return {"steam": True, "alvr": True, "steamvr": "ready"}

    with tempfile.TemporaryDirectory() as tmp:
        h = helper.Helper(Host(), tokens=os.path.join(tmp, "t.json"), log=lambda t: None, ask=lambda q: True, pcvr=Vr())
        token = h.answer({"op": "pair", "phone": "Flip 7"})["token"]
        st = h.answer({"op": "start", "token": token, "alvr": "phone"})
        assert st == {"ok": True, "pc": "steamdeck", "os": "linux-virtual", "virtual": True,
                      "steam": True, "alvr": True, "steamvr": "ready"}
        # PC screens go on whatever happens to PC VR
        st = h.answer({"op": "status", "token": token, "alvr": "boom"})
        assert st["ok"] is True and st["steam"] is False and st["os"] == "linux-virtual"
        assert h.answer({"op": "idr", "token": token}) == {"ok": True}
        assert h.answer({"op": "idr", "token": "nope"})["ok"] is False


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
