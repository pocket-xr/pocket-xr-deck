"""PC VR from this computer: the phone's PC VR tile streams SteamVR from here, as from a Windows PC with the PC helper
(pocket-xr's pc-helper/PocketXrPcHelper.cs, ported from pc-helper/unix on 6 December 2026).

On start the phone gets, with nothing to do on this computer:
  - Pocket XR's own ALVR streamer, the version its client speaks (21.0.0-dev14, nightly 2026.11.04): downloaded once
    (about 80 MB), checked against its SHA-256 and unpacked to ~/.local/share/pocketxr/alvr;
  - it registered with SteamVR (openvrpaths.vrpath) in place of any other ALVR, and SteamVR's safe-mode block on it
    lifted;
  - the phone trusted in ALVR, and what the glasses need set: the view sized by the phone, 60 frames a second, ALVR's
    own hand gestures off (Pocket XR sends the pinch), constant bitrate with filler data (on Windows, AMD's encoder sent
    near-empty frames after a still picture and the glasses froze on the last one; 5 December 2026);
  - ALVR's dashboard (it restarts SteamVR when a setting needs it) and SteamVR started, outside Pocket XR's own service.

Native Steam only (the Steam Deck's, ~/.local/share/Steam); Flatpak Steam is not handled. A firewall is not opened:
SteamOS has none by default.
"""
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.request

VERSION = "21.0.0-dev14"
URL = ("https://github.com/alvr-org/ALVR-nightly/releases/download/v21.0.0-dev14%2Bnightly.2026.11.04/"
       "alvr_streamer_linux.tar.gz")
SHA256 = "a262c1dea4f75b29b004b9699e90898785cecc7b29ac03c521ab3e7023715c16"

# What the glasses need from ALVR, the same as the Windows helper sets.
VALUES = [
    (("video", "transcoding_view_resolution", "variant"), "Scale"),
    (("video", "transcoding_view_resolution", "Scale"), 1.0),
    (("video", "emulated_headset_view_resolution", "variant"), "Scale"),
    (("video", "emulated_headset_view_resolution", "Scale"), 1.0),
    (("video", "preferred_fps"), 60.0),
    (("video", "encoder_config", "rate_control_mode", "variant"), "Cbr"),
    (("video", "encoder_config", "filler_data"), True),
    (("headset", "controllers", "content", "hand_tracking_interaction", "enabled"), False),
]


def _read_json(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError, TypeError):
        return None


def _write_json(path, data):
    if os.path.isfile(path):
        shutil.copyfile(path, path + ".before-pocketxr")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def _same(a, b):
    if isinstance(b, float):
        return isinstance(a, (int, float)) and not isinstance(a, bool) and abs(a - b) < 1e-6
    return a == b


def settings_wrong(settings):
    """The (path, value) pairs ALVR's settings don't have yet."""
    wrong = []
    for path, value in VALUES:
        try:
            d = settings
            for k in path:
                d = d[k]
            if _same(d, value):
                continue
        except (KeyError, TypeError):
            pass
        wrong.append((path, value))
    return wrong


class PcVr:
    def __init__(self, log=print, home=None, url=URL, sha256=SHA256):
        home = home or os.path.expanduser("~")
        config = os.environ.get("XDG_CONFIG_HOME") if home == os.path.expanduser("~") else None
        config = config or os.path.join(home, ".config")
        self.home, self.log, self.url, self.sha256 = home, log, url, sha256
        self.alvr_home = os.path.join(home, ".local", "share", "pocketxr", "alvr")
        self.root = os.path.join(self.alvr_home, "alvr_streamer_linux")
        self.driver = os.path.join(self.root, "lib64", "alvr")  # what SteamVR loads
        self.dashboard = os.path.join(self.root, "bin", "alvr_dashboard")
        self.session = os.path.join(config, "alvr", "session.json")
        self.openvr_paths = os.path.join(config, "openvr", "openvrpaths.vrpath")
        self.lock = threading.Lock()
        self.installing = False
        self.install_error = None
        self.started_at = 0.0
        self.trusted = set()

    # ---- what is here ----

    def steam_root(self):
        """Steam's own folder (the native client, the Steam Deck's too). None without Steam."""
        for d in (".steam/steam", ".local/share/Steam", ".steam/debian-installation"):
            d = os.path.realpath(os.path.join(self.home, d))
            if os.path.isdir(os.path.join(d, "steamapps")):
                return d
        return None

    def installed(self):
        return os.path.isfile(os.path.join(self.driver, "driver.vrdrivermanifest"))

    def alvr_dirs(self):
        """Every SteamVR driver folder named alvr_server in openvrpaths.vrpath."""
        found = []
        for d in (_read_json(self.openvr_paths) or {}).get("external_drivers") or []:
            try:
                with open(os.path.join(d, "driver.vrdrivermanifest"), encoding="utf-8") as f:
                    if "alvr_server" in f.read():
                        found.append(d)
            except (OSError, TypeError):
                pass
        return found

    def matches(self):
        """The ALVR SteamVR would load is the version Pocket XR speaks: ours, or one whose settings say so."""
        dirs = self.alvr_dirs()
        if dirs and os.path.realpath(dirs[0]) == os.path.realpath(self.driver):
            return True
        return bool(dirs) and str((_read_json(self.session) or {}).get("server_version", "")).startswith(VERSION)

    def steamvr_running(self):
        try:
            return subprocess.run(["pgrep", "-x", "vrserver"], capture_output=True).returncode == 0
        except OSError:
            return False

    def api(self, method, path, body=None):
        """ALVR's own web API on this computer, while SteamVR runs. None if it doesn't answer."""
        req = urllib.request.Request("http://127.0.0.1:8082" + path, method=method,
                                     data=json.dumps(body).encode() if method == "POST" else None,  # null when empty
                                     headers={"X-ALVR": "true", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=1.5) as r:
                return r.read().decode()
        except Exception:
            return None

    def state(self):
        if self.installing:
            return "starting"
        if not self.steamvr_running():
            return "starting" if time.time() - self.started_at < 30 else "off"
        return "ready" if self.api("GET", "/api/version") is not None else "starting"

    # ---- getting it ready ----

    def install(self):
        """Downloads ALVR's Linux streamer, checks it, and unpacks it. On its own thread."""
        tmp = None
        try:
            os.makedirs(self.alvr_home, exist_ok=True)
            digest = hashlib.sha256()
            with tempfile.NamedTemporaryFile(dir=self.alvr_home, suffix=".tar.gz", delete=False) as f:
                tmp = f.name
                self.log("pcvr: downloading ALVR's %s streamer" % VERSION)
                with urllib.request.urlopen(self.url, timeout=60) as r:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        digest.update(chunk)
                        f.write(chunk)
            if digest.hexdigest() != self.sha256:
                raise ValueError("the download is not the ALVR it should be (SHA-256 %s)" % digest.hexdigest())
            staging = tempfile.mkdtemp(dir=self.alvr_home)
            try:
                with tarfile.open(tmp) as tar:
                    if hasattr(tarfile, "data_filter"):
                        tar.extractall(staging, filter="data")
                    else:
                        for m in tar.getmembers():
                            if m.name.startswith("/") or ".." in m.name.split("/") or m.issym() or m.islnk():
                                raise ValueError("unsafe entry in the archive: " + m.name)
                        tar.extractall(staging)
                if os.path.isdir(self.root):
                    shutil.rmtree(self.root)
                os.rename(os.path.join(staging, "alvr_streamer_linux"), self.root)
            finally:
                shutil.rmtree(staging, ignore_errors=True)
            self.install_error = None
            self.log("pcvr: ALVR %s installed to %s" % (VERSION, self.root))
        except Exception as e:
            self.install_error = str(e)
            self.log("pcvr: ALVR install: %s" % e)
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            self.installing = False

    def start_install(self):
        with self.lock:
            if self.installing or self.installed():
                return
            self.installing = True
        threading.Thread(target=self.install, daemon=True, name="pcvr-install").start()

    def use_ours(self):
        """With SteamVR closed: ours registered with SteamVR, any other ALVR taken out (two ALVRs clash on their
        ports). SteamVR writes openvrpaths.vrpath when it first runs. True when it changed."""
        if not self.installed():
            return False
        paths = _read_json(self.openvr_paths)
        if not isinstance(paths, dict):
            self.log("pcvr: SteamVR has not run on this computer yet (no openvrpaths.vrpath)")
            return False
        others = self.alvr_dirs()
        if others == [self.driver]:
            return False
        paths["external_drivers"] = [d for d in (paths.get("external_drivers") or []) if d not in others] + [self.driver]
        _write_json(self.openvr_paths, paths)
        self.log("pcvr: registered Pocket XR's ALVR %s with SteamVR%s" % (
            VERSION, " in place of " + ", ".join(others) if others else ""))
        return True

    def unblock(self):
        """SteamVR blocks a driver after it crashed a few times ("safe mode"), then finds no headset."""
        root = self.steam_root()
        path = root and os.path.join(root, "config", "steamvr.vrsettings")
        data = _read_json(path) if path else None
        driver = (data or {}).get("driver_alvr_server") if isinstance(data, dict) else None
        if not isinstance(driver, dict) or "blocked_by_safe_mode" not in driver:
            return
        del driver["blocked_by_safe_mode"]
        if not driver:
            del data["driver_alvr_server"]
        _write_json(path, data)
        self.log("pcvr: SteamVR had blocked ALVR (safe mode): unblocked")

    def launch(self, argv):
        """Starts a program outside Pocket XR's service, so it keeps running when Pocket XR restarts."""
        if shutil.which("systemd-run"):
            argv = ["systemd-run", "--user", "--collect", "--quiet"] + argv
        try:
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError as e:
            self.log("pcvr: launch %s: %s" % (argv[-1], e))

    def start_dashboard(self):
        """ALVR's dashboard restarts SteamVR when a setting needs it; it only has to be running."""
        if not os.path.isfile(self.dashboard):
            return
        try:
            if subprocess.run(["pgrep", "-f", self.dashboard], capture_output=True).returncode == 0:
                return
        except OSError:
            pass
        self.log("pcvr: starting ALVR's dashboard")
        self.launch([self.dashboard])

    def start_steamvr(self):
        if self.steamvr_running() or time.time() - self.started_at < 30:
            return
        self.started_at = time.time()
        self.use_ours()
        self.unblock()
        self.start_dashboard()
        self.log("pcvr: starting SteamVR for the phone")
        url = "steam://rungameid/250820"
        self.launch(["steam", url] if shutil.which("steam") else ["xdg-open", url])

    def prepare(self, phone):
        """Trusts the phone in ALVR and sets what the glasses need. True if SteamVR must restart for it."""
        if self.steamvr_running():
            # ALVR keeps its file up to date while it runs; changes go through its API.
            session = _read_json(self.session)
            if not isinstance(session, dict) or self.api("GET", "/api/version") is None:
                return False
            if phone and phone not in self.trusted:
                self.api("POST", "/api/session/client-connections",
                         [phone, {"AddIfMissing": {"trusted": True, "manual_ips": []}}])
                self.api("POST", "/api/session/client-connections", [phone, "Trust"])
                self.api("POST", "/api/session/client-connections", [phone, {"SetDisplayName": "Pocket XR"}])
                self.trusted.add(phone)
                self.log("pcvr: trusted %s over ALVR's API" % phone)
            wrong = settings_wrong(session.get("session_settings", {}))
            if not wrong:
                return False
            self.log("pcvr: setting the glasses' view and frame rate over ALVR's API")
            self.api("POST", "/api/session/values", [
                {"path": [{"Name": "session_settings"}] + [{"Name": k} for k in path], "value": value}
                for path, value in wrong])
            return True
        session = _read_json(self.session)
        if not isinstance(session, dict):
            return False  # ALVR makes its settings when it first runs; they are set over its API then
        changed = False
        try:
            for path, value in settings_wrong(session["session_settings"]):
                d = session["session_settings"]
                for k in path[:-1]:
                    d = d[k]
                d[path[-1]] = value
                changed = True
        except (KeyError, TypeError) as e:
            self.log("pcvr: ALVR settings: %s" % e)
        if phone:
            conns = session.get("client_connections") or {}
            entry = conns.get(phone)
            if not (isinstance(entry, dict) and entry.get("trusted") is True):
                conns[phone] = {"display_name": "Pocket XR", "current_ip": None, "manual_ips": [],
                                "trusted": True, "connection_state": "Disconnected"}
                session["client_connections"] = conns
                changed = True
        if changed:
            _write_json(self.session, session)
            self.log("pcvr: trusted the phone and set the glasses' view in ALVR's settings file")
        return False

    # ---- the phone's requests ----

    def answer(self, op, phone=None):
        """status and start: {"steam","alvr","steamvr"} for the phone's PC VR tile; start gets everything ready.
        idr: a fresh full frame (the phone's freeze guard)."""
        if op == "idr":
            self.api("POST", "/api/insert-idr")
            return {"ok": True}
        steam = self.steam_root() is not None
        if op == "start" and steam and not self.installed() and not self.matches():
            self.start_install()  # the phone shows "starting" until it is in and SteamVR runs
        alvr = self.installed() or self.matches() or self.installing
        if steam and alvr and not self.installing:
            if op == "start":
                if not self.steamvr_running():
                    self.use_ours()
                if self.prepare(phone):
                    self.log("pcvr: ALVR's view changed: its dashboard restarts SteamVR")
                    self.started_at = time.time()
                    self.start_dashboard()
                    self.api("POST", "/api/steamvr/restart")
                self.start_steamvr()
            elif self.steamvr_running():
                self.start_dashboard()
                self.prepare(phone)
        elif op == "start" and steam and self.install_error:
            self.log("pcvr: ALVR is not installed (%s)" % self.install_error)
        return {"steam": steam, "alvr": alvr, "steamvr": self.state() if steam and alvr else "off"}
