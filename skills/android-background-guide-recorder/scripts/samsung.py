"""One UI 8, simplified Chinese, three-button navigation, stock Samsung launcher."""
import subprocess as sp
import time
from typing import NamedTuple

import catalog
import media
from phone import Mismatch, Stop, capture, center, find, one

LAUNCHER = "com.sec.android.app.launcher"
SETTINGS = "com.android.settings"
LABEL = catalog.LABEL
OPTIONS = ("不受限制", "优化", "受限制", "深度休眠")


POWER = "com.samsung.android.sm_cn"
TARGET = {"start": OPTIONS[0], "lock": True}


class Step(NamedTuple):
    name: str
    xy: tuple
    to: tuple | None
    duration: float
    command: str
    delay: float
    pixels: bytes


def confirmation(tree):
    message = "要允许应用程序在后台无限制地运行吗？这可能会导致耗电量增加。"
    one(find(tree, rid="message", text=message, package=POWER), "Samsung battery confirmation")
    one(find(tree, rid="button2", text="取消", package=POWER), "Samsung cancel button")
    return center(one(find(tree, rid="button1", text="允许", package=POWER), "Samsung allow button"))


def require_target(dump):
    lines = [s.strip() for s in dump.splitlines() if s.strip()]
    if (len(lines) != 2 or " u0 com.android.settings/" not in lines[0]
            or "InstalledAppDetails" not in lines[0]
            or f"dat=package:{catalog.PACKAGE} " not in lines[1]):
        raise Stop("App details do not identify the owner profile's QRing Pro package")


def choice(tree):
    one(find(tree, rid="app_name", text=LABEL, package=POWER), "target app on battery page")
    radios = sorted(find(tree, rid="radio_button", package=POWER), key=lambda n: center(n)[1])
    if len(radios) != len(OPTIONS):
        raise Mismatch("Unknown battery options")
    locations = {}
    for name, radio in zip(OPTIONS, radios):
        title = one(find(tree, rid="title", text=name, package=POWER), name)
        if abs(center(title)[1] - center(radio)[1]) > 130:
            raise Mismatch("Battery options reordered")
        locations[name] = center(radio)
    current = one([k for k, n in zip(OPTIONS, radios) if n.get("checked") == "true"], "selection")
    return current, locations


def recent(tree):
    icon = one(find(tree, rid="task_icon", desc=", "+LABEL+",", package=LAUNCHER), "recent app")
    locked = find(tree, rid="task_lock_button", desc="解锁"+LABEL, package=LAUNCHER)
    return bool(locked), center(icon), center(locked[0]) if locked else None


def difference(a, b, w, x, y, radius):
    h = len(a)//w
    indices = [r*w+c for r in range(max(0, y-radius), min(h, y+radius))
               for c in range(max(0, x-radius), min(w, x+radius))]
    return sum(abs(a[i]-b[i]) for i in indices)/len(indices)


class Samsung:
    def __init__(self, phone, state, flush):
        self.p, self.state, self.flush = phone, state, flush
        self.plan = []
        self.w = 180
        self.h = round(self.p.h*self.w/self.p.w/2)*2

    def frame(self):
        png = self.p.run("exec-out", "screencap", "-p")
        data = sp.run([media.ffmpeg(), "-loglevel", "error", "-i", "pipe:0", "-vf",
                       f"scale={self.w}:{self.h}:flags=area", "-pix_fmt", "gray",
                       "-f", "rawvideo", "pipe:1"], input=png, capture_output=True,
                      check=True, timeout=8).stdout
        if len(data) != self.w*self.h:
            raise Mismatch("Unexpected screen dimensions")
        return data

    def action(self, name, xy, delay=.78, to=None, duration=0):
        x, y = xy
        if to:
            cmd = f"input swipe {x} {y} {to[0]} {to[1]} {round(duration*1000)}"
        elif name == "recents":
            cmd = "input keyevent APP_SWITCH"
        else:
            cmd = f"input tap {x} {y}"
        if self.learning:
            self.plan.append(Step(name, xy, to, duration, cmd, delay, self.frame()))
        if self.learning and name in ("unrestricted", "lock"):
            self.writing(TARGET[self.state["feature"]])
        self.p.shell(cmd)
        time.sleep(delay)

    def desktop(self):
        self.p.home()
        try:
            return self.icon()
        except Mismatch:
            raise Stop("Place the QRing Pro shortcut on the current Samsung home page")

    def icon(self):
        return center(one(find(self.p.tree(), rid="icon", text=LABEL, package=LAUNCHER), "app shortcut"))

    def recent_start(self):
        self.p.tap(self.desktop())
        time.sleep(1.65)
        focus = self.p.shell("dumpsys window | grep mCurrentFocus | head -4")
        if catalog.PACKAGE+"/" not in focus:
            raise Stop("Target app not foreground. Inspect any consent prompt manually.")
        self.p.home()
        self.icon()

    def open_recent(self):
        self.action("recents", (round(.222*self.p.w), round(.97*self.p.h)), 1.1)
        return recent(self.p.tree())

    def lock(self, icon):
        self.action("task_icon", icon)
        button = one(find(self.p.tree(), rid="title", text="锁定此应用程序", package=LAUNCHER),
                     "Lock this app")
        self.action("lock", center(button), 1)

    def verify_app(self):
        require_target(self.p.shell("dumpsys activity activities | grep -e topResumedActivity= "
                                    "-e act=android.settings.APPLICATION_DETAILS_SETTINGS | head -2"))

    def battery_page(self):
        xy = self.desktop()
        self.action("long_press", xy, .65, xy, .65)
        sheet = self.p.tree()
        one(find(sheet, text=LABEL, package=LAUNCHER), "shortcut title")
        info = one(find(sheet, desc="应用程序信息", rid="quickoption_side_button",
                        package=LAUNCHER), "App info")
        self.action("app_info", center(info), 1)
        self.verify_app()
        ui = self.p.tree()
        one(find(ui, text=LABEL, package=SETTINGS), "App info title")
        battery = find(ui, text="电池", package=SETTINGS)
        if not battery or center(battery[0])[1] > .80*self.p.h:
            x = self.p.w//2
            self.action("scroll", (x, round(.79*self.p.h)), .9, (x, round(.44*self.p.h)), .52)
            ui = self.p.tree()
        self.row = center(one(find(ui, text="电池", package=SETTINGS), "Battery row"))
        self.action("battery", self.row)
        return choice(self.p.tree())

    def change(self, xy):
        self.action("unrestricted", xy, .75)
        page = self.p.tree()
        if find(page, rid="button1"):
            self.action("allow", confirmation(page))
            page = self.p.tree()
        if choice(page)[0] != OPTIONS[0]:
            raise Mismatch("Unrestricted selection failed")

    def remember(self, original):
        if "original" in self.state and self.state["original"] != original:
            raise Stop("Original state changed during workflow")
        self.state["original"] = original
        self.flush()

    def writing(self, value):
        self.state["expected"] = value
        self.state["undo_target"] = True
        self.state.pop("restored_target", None)
        self.flush()

    def check_baseline(self, current):
        old = self.state["original"]
        expected = self.state.get("expected", old)
        if current != expected or current == "深度休眠":
            raise Stop("Baseline changed before input; preserve externally modified state")

    def check(self, feature, target):
        if feature == "start":
            before = choice(self.p.tree())[0]
            self.p.shell("input keyevent BACK")
            time.sleep(.7)
            ui = self.p.tree()
            self.verify_app()
            self.p.tap(center(one(find(ui, text="电池", package=SETTINGS), "Battery row")))
            time.sleep(.75)
            after = choice(self.p.tree())[0]
        else:
            before = recent(self.p.tree())[0]
            self.p.home()
            after = self.open_recent()[0]
        if before != target or after != target:
            raise Mismatch(f"{feature}: state did not persist on re-entry")

    def restore(self, feature):
        self.learning = False
        if not self.state.get("undo_target"):
            return
        old = self.state["original"]
        if feature == "start":
            # Rebuild the route on recovery. A same-label app may be onscreen after reconnect.
            if self.state.get("recovering"):
                now, loc = self.battery_page()
            else:
                try:
                    now, loc = choice(self.p.tree())
                except Mismatch:
                    now, loc = self.battery_page()
            if now != old:
                temporary = "优化" if old == OPTIONS[0] else OPTIONS[0]
                if now != self.state.get("expected") or now != temporary or old not in OPTIONS[:3]:
                    raise Stop("Battery setting changed externally; preserve it for review")
                if old == OPTIONS[0]:
                    self.change(loc[old])
                else:
                    self.p.tap(loc[old])
                    time.sleep(.8)
        else:
            try:
                if self.state.get("recovering"):
                    raise Mismatch("Refresh the target card")
                now, icon, unlock = recent(self.p.tree())
            except Mismatch:
                self.recent_start()
                now, icon, unlock = self.open_recent()
            if now != old:
                if now != self.state.get("expected"):
                    raise Stop("Task lock state changed externally")
                if old:
                    self.lock(icon)
                else:
                    self.p.tap(unlock)
                    time.sleep(.8)
        self.check(feature, old)
        self.state.pop("expected", None)
        self.state["undo_target"] = False
        self.state["restored_target"] = old
        self.flush()

    def prepare(self, feature):
        """If the intended end state already exists, set a reversible demo baseline."""
        self.learning = False
        if feature == "lock":
            self.recent_start()
            locked, _, unlock = self.open_recent()
            self.remember(locked)
            if locked:
                self.writing(False)
                self.p.tap(unlock)
                time.sleep(.8)
                if recent(self.p.tree())[0]:
                    raise Mismatch("Could not prepare unlocked card")
            self.p.home()
        else:
            value, locations = self.battery_page()
            if value == "深度休眠":
                raise Stop("Do not reset deep sleep or auto-managed app state")
            self.remember(value)
            if value == OPTIONS[0]:
                self.writing("优化")
                self.p.tap(locations["优化"])
                time.sleep(.8)
                if choice(self.p.tree())[0] != "优化":
                    raise Mismatch("Unable to set demonstration baseline")
            self.p.home()

    def rehearse(self, feature):
        self.plan.clear()
        self.learning = True
        if feature == "lock":
            locked, icon, _ = self.open_recent()
            self.check_baseline(locked)
            if locked:
                raise Mismatch("Expected unlocked target")
            self.lock(icon)
        else:
            baseline, loc = self.battery_page()
            self.check_baseline(baseline)
            if baseline == OPTIONS[0]:
                raise Mismatch("Expected a restricted baseline")
            self.change(loc[OPTIONS[0]])
        self.learning = False
        self.check(feature, TARGET[feature])
        self.state["rehearsal"] = [s.name for s in self.plan]
        self.flush()

    def match(self, view, xy, expected, name):
        x, y = round(xy[0]*self.w/self.p.w), round(xy[1]*self.h/self.p.h)
        # Ignore the ticking clock. Match both context and the target itself.
        screen = sum(abs(a-b) for a,b in zip(view[10*self.w:],expected[10*self.w:]))/(len(view)-10*self.w)
        local = difference(view, expected, self.w, x, y, 13)
        if screen > 7 or local > 12:
            raise Mismatch(f"{name}: view changed ({screen:.1f}, {local:.1f})")

    def record(self, feature, raw):
        if not self.plan or self.state.get("rehearsal") != [s.name for s in self.plan]:
            raise Stop("No verified rehearsal")
        self.match(self.frame(), self.plan[0].xy, self.plan[0].pixels, "initial")
        events = []
        with capture(self.p, raw) as zero:
            for name, xy, to, duration, cmd, delay, expected in self.plan:
                if name in ("scroll", "battery"):
                    self.verify_app()
                if name == "allow" and confirmation(self.p.tree()) != xy:
                    raise Mismatch("Confirmation moved")
                self.match(self.frame(), xy, expected, name)
                if name in ("unrestricted", "lock"):
                    self.writing(TARGET[feature])
                event = dict(name=name, x=xy[0], y=xy[1], t=round(time.monotonic()-zero+.06, 3))
                if to:
                    event.update(x2=to[0], y2=to[1], duration=duration)
                events.append(event)
                self.p.shell(cmd)
                time.sleep(delay)
            time.sleep(1.4)
        self.check(feature, TARGET[feature])
        return events
