"""An update while already paired: what OrcaSlicer asks, and what is sent.

`python -m tests.orca_update_run <mode>` prints one JSON line; `tests/test_orca_update.py`
runs it in a process of its own (an audit hook cannot be taken out again).

Orca 2.5.1 to 2.5.4, copied here (PluginAuditManager.cpp, PythonPluginBridge.cpp):
- What it allowed a plugin is kept inside the plugin's folder, so an update forgets it.
- What `register_capabilities` declares is asked in ONE box, only for what is not allowed
  yet, before any capability exists. No: the plugin is not loaded, and is switched off.
- A connection to a host not allowed: on the main thread one box, answered there. On any
  other thread it is refused at once and one box is queued, for EVERY try.
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import time

MODE = sys.argv[1] if len(sys.argv) > 1 else "tab"
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST = "127.0.0.1"
KEY = "S2tra2tra2tra2tra2tra2tra2tra2tra2tra2tra2s="

tmp = tempfile.mkdtemp()
data = os.path.join(tmp, "OrcaSlicer")
plugins = os.path.join(data, "orca_plugins")
kept = os.path.join(data, "khayt-orca")


def install(version):
    """The package as Orca unpacks it; returns the folder its Delete removes."""
    root = os.path.join(plugins, f"khayt_orca-{version}-py3-none-any.whl")
    shutil.copytree(os.path.join(REPO, "khayt_orca"), os.path.join(root, "__whl_extracted__", "khayt_orca"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    return root


old = install("old")
os.makedirs(kept)
with open(os.path.join(kept, "pairing.json"), "w", encoding="utf-8") as f:
    json.dump({"v": 1, "base": f"http://{HOST}:3219", "deviceId": "dev_1", "key": KEY, "macIdentity": "m"}, f)
shutil.rmtree(old)                       # Orca's Delete: the plugin's own folder, all of it
new = install("new")
sys.path.insert(0, os.path.join(new, "__whl_extracted__"))
sys.path.append(REPO)

boxes, allowed, answers = [], set(), []  # `answers`: what the person clicks, Yes when it runs out


def box(where):
    boxes.append(where)
    return answers.pop(0) if answers else True


def hook(event, args):
    if event != "http.client.connect" or args[1] in allowed:
        return
    if threading.current_thread() is threading.main_thread():
        if box("click"):
            allowed.add(args[1])
            return
    else:
        boxes.append("background")
    raise PermissionError("audit permission required")


from tests.fake_orca_module import deliver, fake_orca  # noqa: E402

sys.modules["orca"] = orca = fake_orca()
from khayt_orca import app, pairing  # noqa: E402
import khayt_orca.plugin as plugin  # noqa: E402

assert plugin.__file__.startswith(new), plugin.__file__
sent, ticks = [], [0]
asked, hold, inside = [], [None], threading.Event()  # `hold`: the queue's answer waits for this event


class Shop:
    """The shop's Khayt. Every request raises the event a real connection raises."""
    def __init__(self, base, paired):
        self.base = base

    def _ask(self):
        asked.append(threading.current_thread().name)
        pairing.ask(self.base)

    def announce(self, capture):
        self._ask()
        sent.append(capture["file"]["name"])
        return {"sliceId": "S" * 16, "state": "awaiting-file"}

    def upload(self, slice_id, path, sha):
        self._ask()
        return {"state": "in-inbox"}

    def queue(self, etag=None):
        self._ask()
        if hold[0]:
            inside.set()
            hold[0].wait(10)
        return {"v": 1, "jobs": []}, "e"

    def whoami(self):
        self._ask()
        return {"scopes": ["slices:send", "queue:read", "price:read"]}

    def price(self, facts):
        self._ask()
        return {"prices": "on", "currency": "SAR", "qty": 1, "unit": 1, "total": 1, "rounded": False, "basis": "assumed"}

    def slice_state(self, slice_id):
        self._ask()
        return "in-inbox"

    def unpair(self):
        self._ask()


class Wake(threading.Event):
    """The worker's 5 seconds between rounds, without waiting for them."""
    def wait(self, timeout=None):
        ticks[0] += 1
        time.sleep(0.002)


started = app.Controller.start


def start(self, *a, **kw):
    if not isinstance(self._wake, Wake):
        self._wake = Wake()
        self.clock = self.outbox.clock = lambda: 1_800_000_000 + 5 * ticks[0]
        self.shop_factory = Shop
    started(self, *a, **kw)


app.Controller.start = start


def seconds(n):
    """Let the worker do `n` seconds' rounds."""
    until, end = ticks[0] + n // 5 + 1, time.time() + 20
    while ticks[0] < until and time.time() < end:
        time.sleep(0.005)


def activate():
    """Orca loads the plugin. False: the person said No, and there is no plugin."""
    orca.registered.clear()
    orca.permissions.clear()
    plugin.KhaytPlugin().register_capabilities()
    hosts = set(orca.permissions.get("network_http", []))    # bare, as `ask` has them saved
    assert not any("/" in h for h in hosts) and "network" not in orca.permissions, "asked again at the next start"
    if (orca.permissions.get("threading") and "threads" not in allowed) or hosts - allowed:
        if not box("load"):
            return False
        allowed.update(hosts | {"threads"})
    for cls in orca.registered:
        getattr(cls(), "on_load", lambda: None)()
    return True


def export(name):
    path = os.path.join(tmp, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("G28\n; filament used [g] = 1.00\n; " + name + "\n")
    plugin.controller().send(path)


def rows():
    return [[r["file"], r["state"], r["reason"]] for r in plugin.controller().view()["sent"]]


sys.addaudithook(hook)
out = {}
tab = plugin._Tab()
if MODE == "tab":                        # the tab is open for 30 seconds
    activate()
    deliver(tab, {"type": "ready"})
    seconds(30)
elif MODE == "export":                   # the tab is never opened; one file is exported
    activate()
    export("a.gcode")
    seconds(30)
elif MODE == "waiting":                  # a file waited before the update; no tab, no export
    from khayt_orca.outbox import Outbox
    path = os.path.join(tmp, "w.gcode")
    with open(path, "w", encoding="utf-8") as f:
        f.write("G28\n")
    Outbox(os.path.join(kept, "outbox")).add(path, pairing="dev_1")
    activate()
    seconds(30)
elif MODE == "no":                       # No at activation, then activated again with Yes
    answers[:] = [False]
    out["loaded"] = activate()
    out["boxesAfterNo"] = len(boxes)
    out["loadedAgain"] = activate()
    export("a.gcode")
    seconds(30)
elif MODE == "revoked":                  # taken back in Orca's Plugins window while it runs
    activate()
    deliver(tab, {"type": "ready"})
    seconds(30)
    allowed.discard(HOST)
    before = len(boxes)
    export("a.gcode")
    seconds(600)
    out["whileRefused"] = len(boxes) - before
    out["problem"], out["rowsHeld"] = plugin.controller().view()["problem"], rows()
    answers[:] = [False]
    deliver(tab, {"type": "refresh"})    # Refresh, and No
    seconds(60)
    out["afterNo"] = len(boxes) - before
    deliver(tab, {"type": "refresh"})    # Refresh, and Yes
    seconds(60)
    out["afterYes"], out["problemAfter"] = len(boxes) - before, plugin.controller().view()["problem"]
elif MODE == "other-window":             # another OrcaSlicer window moves the shop to a new address
    activate()
    deliver(tab, {"type": "ready"})
    seconds(30)
    before = len(boxes)
    with open(os.path.join(kept, "pairing.json"), "w", encoding="utf-8") as f:
        json.dump({"v": 1, "base": "http://localhost:3219", "deviceId": "dev_1", "key": KEY, "macIdentity": "m"}, f)
    export("a.gcode")
    seconds(600)
    out["whileUnasked"], out["problem"] = len(boxes) - before, plugin.controller().view()["problem"]
    deliver(tab, {"type": "refresh"})
    seconds(60)
    out["afterClick"] = len(boxes) - before
elif MODE == "unloaded":                 # switched off: its thread stops, and asks nothing more
    activate()
    deliver(tab, {"type": "ready"})
    seconds(30)
    worker = plugin.controller()._worker
    for cls in list(orca.registered):
        getattr(cls(), "on_unload", lambda: None)()
    worker.join(5)
    out["workerRuns"] = worker.is_alive()
elif MODE == "in-flight":                # switched off while the shop is still answering
    hold[0] = threading.Event()
    activate()
    deliver(tab, {"type": "ready"})
    assert inside.wait(10)
    worker, before = plugin.controller()._worker, len(asked)
    export("a.gcode")
    for cls in list(orca.registered):
        getattr(cls(), "on_unload", lambda: None)()
    hold[0].set()                        # the answer arrives, and is told to the tab
    worker.join(5)
    time.sleep(0.3)
    out["more"] = len(asked) - before
    out["threads"] = [t.name for t in threading.enumerate() if t.name == "khayt-outbox"]
    deliver(tab, {"type": "ready"})      # a page that is still closing
    out["built"] = plugin._controller is not None
    out["loadedAgain"] = activate()      # switched on again: it works as before
    out["builtAgain"] = plugin.controller() is not None
    seconds(30)
elif MODE == "pairing":                  # switched off while Pair waits for the owner
    polls, real = [], pairing._http

    def http(method, url, *a, **kw):
        polls.append(url)
        pairing.ask(f"http://{HOST}:3219")
        return 200, b"{}"

    def pair_on_lan(base, name, version, show, http=None, **kw):
        while True:
            (http or pairing._http)("GET", base + "/api/connectors/pair")
            time.sleep(0.01)

    pairing._http, pairing.pair_on_lan, pairing.reach = http, pair_on_lan, lambda base, timeout=3.0: None
    activate()
    deliver(tab, {"type": "pair", "address": HOST + ":3219"})
    while len(polls) < 3:
        time.sleep(0.01)
    for cls in list(orca.registered):
        getattr(cls(), "on_unload", lambda: None)()
    time.sleep(0.1)
    after = len(polls)
    time.sleep(0.3)
    out["more"] = len(polls) - after
if MODE not in ("unloaded", "pairing"):
    out["rows"], out["paired"] = rows(), plugin.controller().view()["paired"]
print(json.dumps({"boxes": boxes, "sent": sent, **out}))
sys.stdout.flush()
shutil.rmtree(tmp, ignore_errors=True)
os._exit(0)
