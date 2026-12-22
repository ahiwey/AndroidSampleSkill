"""ADB access pinned to one Samsung transport. No UI dumps persist on the host."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import subprocess as sp
import time
import uuid
import xml.etree.ElementTree as ET

import catalog


class Stop(RuntimeError):
    """An unexpected device or irreversible action requires human review."""


class Mismatch(RuntimeError):
    """A view changed. Re-discover it before using any location."""


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def select(devices, transport=None):
    items = []
    for line in devices.splitlines():
        fields = line.split()
        if len(fields) < 3 or fields[1] != "device":
            continue
        props = dict(x.split(":", 1) for x in fields[2:] if ":" in x)
        ident = props.get("transport_id")
        if ident and (str(transport) == ident if transport else True):
            items.append((ident, hashlib.sha256(fields[0].encode()).hexdigest()[:16]))
    if len(items) != 1:
        raise Stop("Select exactly one authorized transport. Never guess between devices.")
    return items[0]


def one(items, description):
    if len(items) != 1:
        raise Mismatch(f"Expected one {description}, got {len(items)}")
    return items[0]


def find(tree, rid="", text="", desc="", package=""):
    return [n for n in tree.iter("node")
            if (not rid or n.get("resource-id", "").split("/")[-1] == rid)
            and (not text or n.get("text") == text)
            and (not desc or desc in n.get("content-desc", ""))
            and (not package or n.get("package") == package)]


def center(node):
    if node.get("enabled") != "true":
        raise Mismatch("Disabled control")
    left, top, right, bottom = map(int, re.findall(r"-?\d+", node.get("bounds")))
    if right <= left or bottom <= top:
        raise Mismatch("Empty button")
    return ((left+right)//2, (top+bottom)//2)


class Phone:
    def __init__(self, transport=None):
        listing = sp.check_output(["adb", "devices", "-l"], timeout=12).decode()
        ident, self.key = select(listing, transport)
        self.adb = ["adb", "-t", ident]
        self.tracked = None
        keys = ("ro.product.manufacturer", "ro.product.model", "ro.build.version.release",
                "ro.build.version.sdk", "ro.build.version.oneui", "persist.sys.locale")
        values = self.shell("; ".join("getprop "+k for k in keys)).splitlines()
        if len(values) < 5 or values[0].lower() != "samsung":
            raise Stop("Expected Samsung")
        self.info = dict(zip(("brand", "model", "android", "sdk", "oneui", "locale"), values))
        size = re.findall(r"(\d+)x(\d+)", self.shell("wm size"))
        self.w, self.h = map(int, size[-1])
        self.info.update(width=self.w, height=self.h, package=catalog.PACKAGE,
                         navigation=self.setting("secure navigation_mode"))
        package = self.shell(f"dumpsys package {catalog.PACKAGE} | grep versionName | head -1")
        if "versionName=" not in package or not self.shell(f"pm path {catalog.PACKAGE}").startswith("package:"):
            raise Stop("Target app not installed for the current user")
        self.info["version"] = package.split("=", 1)[1].strip()

    def require_profile(self):
        if (not self.info.get("locale", "").startswith("zh") or self.info["oneui"] != "80000"
                or self.w >= self.h or self.info["navigation"] != "0"):
            raise Stop("Unverified profile. Inspect the Samsung UI and teach a new route before recording.")
        if "Awake" not in self.shell("dumpsys power | grep mWakefulness= | head -1"):
            raise Stop("Wake and unlock the target phone")
        if "showing=false" not in self.shell("dumpsys window policy | grep -w showing=false | head -1"):
            raise Stop("Unlock the target phone")

    def run(self, *args, timeout=20):
        result = sp.run([*self.adb, *args], capture_output=True, timeout=timeout)
        if result.returncode:
            raise Stop("ADB command failed: "+result.stderr.decode("utf-8", "replace")[:160])
        return result.stdout

    def shell(self, cmd):
        return self.run("shell", cmd).decode("utf-8", "replace").strip()

    def track(self, state, flush):
        self.tracked = state.setdefault("remote", []), flush

    def allocate(self, suffix):
        path = "/data/local/tmp/guide_"+uuid.uuid4().hex+suffix
        if self.tracked:
            items, flush = self.tracked
            items.append(path)
            flush()
        return path

    def release(self, path):
        if not re.fullmatch(r"/data/local/tmp/guide_[a-f0-9]{32}\.(xml|mp4)", path):
            raise Stop("Invalid temporary path")
        if path.endswith(".mp4") and self.shell(f"ps -A -o ARGS | grep -F {path} | grep '^screenrecord ' | head -1"):
            raise Stop("Wait for this task's screenrecord timeout before recovery")
        self.shell(f"rm -f {path} && test ! -e {path}")
        if self.tracked:
            items, flush = self.tracked
            items.remove(path)
            flush()

    def tree(self):
        path = self.allocate(".xml")
        try:
            data = self.run("exec-out", f"uiautomator dump --compressed {path} >/dev/null && cat {path}")
            return ET.fromstring(data)
        except ET.ParseError as exc:
            raise Mismatch("Missing or invalid UI hierarchy") from exc
        finally:
            self.release(path)

    def setting(self, name):
        return self.shell("settings get "+name)

    def tap(self, xy):
        x, y = xy
        if not (0 <= x < self.w and 0 <= y < self.h):
            raise Mismatch("Off-screen input")
        self.shell(f"input tap {x} {y}")

    def home(self):
        self.shell("input keyevent HOME")
        time.sleep(.85)

    def notification_button(self):
        phone_ui = "com.android.systemui"
        self.shell("cmd statusbar expand-notifications")
        time.sleep(.8)
        panel = self.tree()
        if not find(panel, rid="noti_setting", package=phone_ui):
            raise Mismatch("Unrecognized notification panel")
        clear = find(panel, rid="clear_all", package=phone_ui)
        if not clear:
            if any(find(panel, text=s, package=phone_ui) for s in ("没有通知", "无通知")):
                return None
            raise Mismatch("Could not confirm notification controls")
        button = one(clear, "notification clear button")
        if button.get("text") not in ("清除", "全部清除"):
            raise Stop("Unexpected notification control")
        return center(button) if button.get("enabled") == "true" else None

    def clear_notifications(self):
        try:
            for attempt in range(3):
                button = self.notification_button()
                if button is None:
                    return attempt > 0
                if attempt == 2:
                    raise Mismatch("Notification panel still has dismissible items")
                self.tap(button)
                time.sleep(.7)
                self.shell("cmd statusbar collapse")
                time.sleep(.55)
        finally:
            self.shell("cmd statusbar collapse")
            time.sleep(.65)


# Only exact keys touched by this task may be written or restored.
# One UI 8 CN "Notifications > Status bar > None": the value 3 still shows new icons.
TEMP = {"system simple_status_bar": "2", "secure notification_badging": "0",
        "secure edge_enable": "0", "global zen_mode": "1"}


def write_setting(phone, name, value):
    if name not in TEMP or not re.fullmatch(r"[\d,]+", value):
        raise Stop("Unexpected setting value")
    if name == "global zen_mode":
        if value not in ("0", "1"):
            raise Stop("Do not replace an existing DND schedule")
        phone.shell("cmd notification set_dnd "+("priority" if value == "1" else "off"))
    else:
        phone.shell("settings put "+name+" "+value)
    time.sleep(.25)
    if phone.setting(name) != value:
        raise Stop("Setting verification failed: "+name)


@contextmanager
def environment(phone, state, flush):
    try:
        for name, new in TEMP.items():
            old = phone.setting(name)
            if old == new or (name == "global zen_mode" and old in ("2", "3")):
                continue
            if not old.isdigit():
                raise Stop("Cannot read baseline for "+name)
            state["pending"][name] = old
            flush()
            write_setting(phone, name, new)
        state["clear_selected"] = phone.clear_notifications()
        flush()
        yield
    finally:
        restore_environment(phone, state, flush)


def restore_environment(phone, state, flush):
    issues = []
    for name, old in reversed(list(state["pending"].items())):
        try:
            current = phone.setting(name)
            if current != old:
                if current != TEMP[name]:
                    raise Stop("Concurrent change")
                write_setting(phone, name, old)
            state.setdefault("restored", {})[name] = old
            del state["pending"][name]
            flush()
        except Exception as exc:
            issues.append(name+" "+str(exc))
    if issues:
        raise Stop("Restore pending: "+", ".join(issues))


@contextmanager
def capture(phone, dest):
    """Use our own PID, signal only this recorder and let Android finalize the MP4."""
    name = phone.allocate(".mp4")
    cmd = f"echo $$; exec screenrecord --time-limit 42 --bit-rate 12000000 {name}"
    proc = sp.Popen([*phone.adb, "shell", cmd], stdout=sp.PIPE, stderr=sp.PIPE)
    try:
        pid = proc.stdout.readline().strip().decode()
        if not pid.isdecimal():
            raise Stop("Recorder did not return its PID")
        zero = time.monotonic()+.18
        time.sleep(1.25)
        if proc.poll() is not None:
            raise Stop("Samsung could not start screenrecord")
        yield zero
    finally:
        if proc.poll() is None and 'pid' in locals() and pid.isdecimal():
            phone.shell(f"grep -aFq {name} /proc/{pid}/cmdline && kill -2 {pid} || true")
        try:
            out, err = proc.communicate(timeout=8)
        except sp.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise Stop("Capture stop failed. Check the device after timeout: "+name)
        try:
            if proc.returncode:
                raise Stop("Recording failed: "+(err+out).decode("utf-8", "replace")[:160])
            if dest.exists():
                raise FileExistsError(dest)
            # Let Python open the Unicode host path; some Windows adb builds mangle it.
            count = int(phone.shell("stat -c %s "+name))
            with dest.open("xb") as fp:
                sp.run([*phone.adb, "exec-out", "cat", name], stdout=fp, timeout=55, check=True)
            if count <= 0 or dest.stat().st_size != count:
                raise Mismatch("Incomplete MP4 transfer")
        finally:
            phone.release(name)
