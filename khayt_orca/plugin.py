"""Khayt for OrcaSlicer, as OrcaSlicer loads it (needs Orca's `orca` module; 2.5 or later).

Two capabilities (Orca plugin docs: plugin_development.html, api_reference/pages.html):
- "Khayt: send to inbox", a slicing-pipeline step at G-code post-process: the
  exported file goes into the outbox, and the worker thread delivers it. It never
  blocks slicing on the network and never asks the Mac to print.
- "Khayt", a tab: pairing, the shop's queue (numbers, stages, machines — never
  customer data, which the Mac does not send), and what this plugin sent.

All the logic is `app.Controller`; this file only binds it to Orca.
"""

from __future__ import annotations

import sys
import threading

import orca  # provided by OrcaSlicer

from . import app, capture, tab
from .compat import VERSION
from .paths import storage_root
from . import pairing
from .pairing import PairingError
from .warm import warm

# Everything the plugin's threads use, imported now, at load (see warm.py).
warm()

_controller = None
_off = False            # OrcaSlicer has switched the plugin off: nothing starts until it loads again
_declared = None        # the shop's address OrcaSlicer asked about when it loaded this plugin


def controller() -> "app.Controller | None":
    """The one controller, started when first needed. None once OrcaSlicer has unloaded the
    plugin: an answer still on its way must not start another."""
    global _controller
    if _off:
        return None
    if _controller is None:
        _controller = app.Controller(storage_root(), version=VERSION)
        # This runs, so the person said Yes to what was declared; any other address waits for a click.
        _controller.allowed = {pairing.host_of(_declared)} if _declared else set()
        _controller.start(visible=lambda: _Tab.visible)
    return _controller


# The status a refused export reports. OrcaSlicer v2.5.1 binds the enum in
# src/slic3r/plugin/PythonPluginBridge.cpp:387-391 (Success, Skipped,
# RecoverableError, FatalError); resolved once, here, so a renamed member can
# never raise inside the export handler.
_PluginResult = getattr(orca, "PluginResult", None)
FAILED = getattr(_PluginResult, "RecoverableError", None) or getattr(_PluginResult, "FatalError", None)


def _failed(message: str):
    """A failure result Orca accepts. If even that cannot be built (a status Orca does
    not know, a changed signature), report it as skipped: the export never sees an
    exception from this plugin."""
    try:
        if FAILED is None:
            raise TypeError("no PluginResult status")
        return orca.ExecutionResult.failure(FAILED, message)
    except Exception:  # noqa: BLE001
        return orca.ExecutionResult.skipped(message=message)


STEP = "Khayt: send to inbox"


def _step_missing():
    """Whether the process preset in use lacks this plugin's step: True or False, or None when
    OrcaSlicer cannot say (then the tab says nothing). Reads one value, changes nothing. Call
    it on Orca's main thread. `slicing_pipeline_plugin` holds the steps' names
    (PluginHostPresets.cpp and PluginHooks.cpp, v2.5.1 to v2.5.4)."""
    try:
        value = orca.host.preset_bundle().current_process_preset().config_value("slicing_pipeline_plugin")
    except Exception:  # noqa: BLE001 - an OrcaSlicer without it, or with nothing open yet
        return None
    return STEP not in value if isinstance(value, str) else None


def _may_reach(c) -> None:
    """After a click that needs the shop, on Orca's main thread: only there can Orca ask, and it
    does so only about an address it has not allowed yet. No: the tab goes on saying why."""
    paired = c.paired
    if not paired:
        return
    try:
        pairing.ask(paired.base)
        c.allow(paired.base)
    except PermissionError:
        c.refuse(paired.base)


def _loaded() -> None:
    global _off
    _off = False


def _unloaded() -> None:
    """Deleted, updated or switched off while OrcaSlicer runs: this version's thread must not go
    on sending, or asking beside the new version's. Both capabilities call it: either may be
    the only one enabled."""
    global _controller, _off
    _off = True
    c, _controller = _controller, None
    if c:
        c.stop()


class _Capture(orca.slicing.SlicingPipelineCapabilityBase):
    def get_name(self):
        return STEP

    def on_load(self):
        _loaded()
        # Files still waiting (from before an update, say) go now, without the tab or an export.
        try:
            root = storage_root()
            if app.read_paired(root) and app.files_wait(root):
                controller()
        except Exception as e:  # noqa: BLE001 - never a reason not to load
            print(f"Khayt: {type(e).__name__} at load", file=sys.stderr)

    def on_unload(self):
        _unloaded()

    def execute(self, ctx):
        try:
            path = getattr(ctx, "gcode_path", None)
            if not path:
                return orca.ExecutionResult.skipped(message="no G-code")
            c = controller()
            if c and not c.paired:
                c.not_paired(capture.export_name(path, getattr(ctx, "output_name", None)))
            if not c or not c.paired:
                return orca.ExecutionResult.skipped(message="Not paired with a Khayt shop")

            def cfg(key):
                try:
                    return ctx.config_value(key)
                except Exception:  # noqa: BLE001 - a missing key is just not said
                    return None
            # `path` is Orca's working copy (".<pid>.<n>.gcode.pp"); the shop sees the
            # final name, `ctx.output_name` (capture.export_name).
            name = capture.export_name(path, getattr(ctx, "output_name", None))
            c.send(path, name=name, slicer={"name": "OrcaSlicer", "plugin": VERSION},
                   printer={"preset": cfg("printer_settings_id")},
                   process={"preset": cfg("print_settings_id")})
        except Exception as e:  # noqa: BLE001 - never raise into Orca's export: say why instead
            return _failed(f"Khayt: {e}")
        return orca.ExecutionResult.success(message="Queued for the Khayt inbox")


def _why(e: Exception) -> str:
    """Why an address could not be used, as the tab names it."""
    # A firewall's or the system's own refusal is a PermissionError too: allowing it in OrcaSlicer cannot help.
    return "permission" if pairing.refused(e) else "offline" if isinstance(e, OSError) else "address"


class _Tab(orca.pages.PagesPluginCapabilityBase):
    visible = False

    def get_name(self):
        return "Khayt"

    def get_ui(self):
        # Opens in the saved language choice (read here, without starting the worker).
        return tab.page(app.read_lang(storage_root()))

    def on_load(self):
        _loaded()

    def on_unload(self):
        _unloaded()

    def _push(self):
        c = controller()
        if c:
            self.post_message({"type": "view", "view": c.view()})

    def on_message(self, data):
        # Orca passes the page's message parsed as JSON, or the raw string when it
        # is not JSON (PagesPluginCapabilityTrampoline.hpp). Only our objects count.
        if not isinstance(data, dict) or not isinstance(data.get("type"), str):
            return
        c = controller()
        if not c:
            return                              # a page still closing
        c.on_change = self._push
        kind = data["type"]
        if kind == "ready":
            _Tab.visible = True
            c.step_missing = _step_missing()
            self._push()
        elif kind == "step":
            # Every few seconds while the tab is in view: the preset may have changed.
            missing = _step_missing()
            if missing != c.step_missing:
                c.step_missing = missing
                self._push()
        elif kind == "hidden":
            _Tab.visible = False
        elif kind == "refresh":
            c.step_missing = _step_missing()
            _may_reach(c)
            threading.Thread(target=c.refresh_now, daemon=True).start()
        elif kind == "pair":
            # Here, on Orca's main thread, Orca asks about this host once and remembers it;
            # everything that waits for the network runs on a thread.
            try:
                base = pairing.shop_address(data.get("address"))
                pairing.ask(base)
                c.allow(base)
            except (OSError, ValueError) as e:
                self.post_message({"type": "pair-failed", "reason": _why(e)})
                return

            def run():
                try:
                    pairing.reach(base)
                    c.pair(base, data.get("name") or "OrcaSlicer",
                           lambda check: self.post_message({"type": "check", "check": check}))
                    self.post_message({"type": "paired"})
                except PairingError as e:
                    self.post_message({"type": "pair-failed", "reason": e.reason})
                except OSError as e:
                    self.post_message({"type": "pair-failed", "reason": _why(e)})
                except Exception:  # noqa: BLE001 - the Pair button must come back
                    self.post_message({"type": "pair-failed", "reason": "bad-answer"})
            threading.Thread(target=run, daemon=True).start()
        elif kind == "again":
            _may_reach(c)
            c.send_again(data.get("id"))
        elif kind == "remove":
            # Files in Orca's data folder only: no question, no thread.
            if not c.remove(data.get("id"), warned=data.get("warned") is True):
                self.post_message({"type": "remove-asks", "id": data.get("id")})
        elif kind == "all":
            c.show_all = data.get("on") is True
            self._push()
        elif kind == "move":
            # As for pairing: Orca's question about the new address belongs on this thread.
            try:
                base = pairing.shop_address(data.get("address"))
                pairing.ask(base)
                c.allow(base)
            except (OSError, ValueError) as e:
                self.post_message({"type": "move-failed", "reason": _why(e)})
                return

            def move():
                try:
                    pairing.reach(base)
                    why = c.move(base)
                except OSError as e:
                    why = _why(e)
                except Exception:  # noqa: BLE001 - the Save button must come back
                    why = "unsure"
                self.post_message({"type": "move-failed", "reason": why} if why else {"type": "moved"})
                if not why:
                    c.refresh_now()
            threading.Thread(target=move, daemon=True).start()
        elif kind == "qty":
            # The page waits 600 ms after the last click before it says so.
            threading.Thread(target=c.ask_price, args=(data.get("qty"),), daemon=True).start()
        elif kind == "price-retry":
            _may_reach(c)
            threading.Thread(target=c.ask_price, daemon=True).start()
        elif kind == "lang":
            # Main thread, a small file in Orca's data folder: no question, no thread.
            c.set_lang(data.get("lang"))
            self._push()
        elif kind == "unpair":
            threading.Thread(target=c.forget_pairing, daemon=True).start()


@orca.plugin
class KhaytPlugin(orca.base):
    def register_capabilities(self):
        # One box, at load, for what OrcaSlicer has not allowed yet: the worker thread and,
        # already paired, the shop's host. An update makes Orca forget both, while the pairing
        # stays (paths.py); asked here, the worker never has to try an address nobody allowed.
        # No: Orca does not load the plugin, and asks again when it is activated again.
        # Not paired yet: the first Pair asks. Files live in Orca's data folder, without a question.
        global _declared
        try:
            paired = app.read_paired(storage_root())
            hosts = [pairing.host_of(paired.base)] if paired else []
        except Exception:  # noqa: BLE001 - an unreadable address is no reason not to load: the tab asks
            hosts = []
        _declared = paired.base if hosts else None
        orca.request_permissions(threading=True, **({"network_http": hosts} if hosts else {}))
        orca.register_capability(_Capture)
        orca.register_capability(_Tab)
