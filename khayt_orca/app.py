"""The plugin's state, without OrcaSlicer: pairing, the outbox and its worker, the tab's view.

`plugin.py` is the thin part that only runs inside Orca (`import orca`); everything
it does goes through a `Controller`, which the tests drive directly.

What the tab may show is what the Mac sends (`lib/connector-queue.js`: job number,
stage, machine, the file THIS plugin sent; machines; how many files wait) plus this
plugin's own outbox. There is no customer data to show: the Mac never sends any.
"""

from __future__ import annotations

import dataclasses
import errno
import json
import os
import sys
import threading
import time
from typing import Callable, Optional

from . import compat, pairing, price, transport
from .outbox import WAITING, Outbox

PAIRED_FILE = "pairing.json"     # never "secret"/"cert"/"conf": Orca's audit hook refuses those
STATE_FILE = "state.json"
SETTINGS_FILE = "settings.json"  # the tab's language choice; never the pairing
LANGUAGES = ("auto", "en", "ar")
QUEUE_EVERY_VISIBLE = 15
QUEUE_EVERY_HIDDEN = 60
SLICE_CHECK_EVERY = 60
# Another Khayt is at the shop's address: ask this often whether the shop's own is back.
STRANGER_EVERY = 300
# While a price is on screen: ask /self this often whether this device may still see it.
SCOPES_EVERY = 60
# /self failing this many times in a row: the shown price may no longer be this device's
# to see, and it carries no age, so it goes (a later ask brings it back).
SCOPE_FAILS_DROP = 3
# What the shop did with a file once it was in the inbox. Settled ones are not asked about again.
SETTLED = ("left-inbox", "expired", "gone", "earlier-pairing")


def read_lang(root: str) -> str:
    """The tab's saved language choice; Auto when there is none or it cannot be read."""
    try:
        with open(os.path.join(root, SETTINGS_FILE), encoding="utf-8") as f:
            lang = json.load(f).get("lang")
    except (OSError, ValueError, AttributeError):
        return "auto"
    return lang if lang in LANGUAGES else "auto"


def read_paired(root: str) -> Optional[pairing.Paired]:
    """The saved pairing; None when there is none or it cannot be read."""
    try:
        with open(os.path.join(root, PAIRED_FILE), encoding="utf-8") as f:
            return pairing.Paired.from_json(json.load(f))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def files_wait(root: str) -> bool:
    return any(i["state"] in WAITING for i in Outbox(os.path.join(root, "outbox")).items())


PROOF_LASTS = 60        # seconds: an address can change hands between two requests
SHOWN = 20              # rows in the tab before "Show all"


class Controller:
    def __init__(self, root: str, *, version: str = compat.VERSION, slicer_version: str = "",
                 shop_factory: Callable[[str, "pairing.Paired"], object] = transport.Shop,
                 clock: Callable[[], float] = time.time):
        self.root = root
        self.version = version
        self.slicer_version = slicer_version
        self.shop_factory = shop_factory
        self.clock = clock
        os.makedirs(root, exist_ok=True)
        self.outbox = Outbox(os.path.join(root, "outbox"), clock=clock)
        self.paired: Optional[pairing.Paired] = self._load_paired()
        # Which pairing.json `paired` was read from. None when nothing was read: a file that is
        # there but could not be read just now (or is being written) is looked at again.
        self._paired_stamp = self._stamp() if self.paired else None
        self.lang = read_lang(root)
        self.queue: Optional[dict] = None
        self.etag: Optional[str] = None
        self.problem: Optional[str] = None
        self._not_kept: list = []               # exports no copy could be made of (memory only)
        self.queue_at: Optional[float] = None   # when the Mac last answered the queue (epoch s)
        # The price block. MEMORY ONLY: never written to disk, the outbox or a log.
        # `price` is what the tab draws (None: no block); `_plate` the last export's facts.
        self.scopes: Optional[list] = None      # from GET /api/connectors/self
        self.scopes_at = 0.0
        self._scope_fails = 0                   # /self failures in a row
        self.qty = 1
        self.price: Optional[dict] = None
        self._plate: Optional[dict] = None
        self._price_seq = 0                     # an answer to an older question is dropped
        self._price_wanted = False
        self._exported = False                  # a plate was exported since this pairing
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._worker: Optional[threading.Thread] = None
        # Both also at the start: a file held for either before the last quit is tried at once.
        self._switched_on = True                # the shop takes files again: send what waited
        self._moved = False                     # Khayt answered at a new address: likewise
        # Whether whoever is at the shop's address proved it is the shop (a signed answer), or
        # said it does not know this computer. Each holds the pairing it was said about, so a
        # new address or a new pairing starts with neither. Nothing about a file, a plate or
        # the queue is sent before the proof; an unreachable or unsigned answer ends it.
        self._proved_for: Optional[pairing.Paired] = None
        self._proved_at = float("inf")          # when (epoch s): good for PROOF_LASTS
        self._stranger_for: Optional[pairing.Paired] = None
        self._stranger_at = 0.0
        self._recovered = True                  # the shop is back at its address: send what waited
        self.show_all = False                   # the tab's list: every file, or the last SHOWN
        self._again: set = set()                # "Send again" pressed; the worker does it
        # The process preset in use has no Khayt step (True), has it (False), or could not be
        # read (None: say nothing). plugin.py reads it from Orca, on Orca's main thread.
        self.step_missing: Optional[bool] = None
        self.on_change: Callable[[], None] = lambda: None
        # The hosts OrcaSlicer lets this plugin reach, as far as it is known; None: nobody asks
        # (the tests, without OrcaSlicer). Every request to another host is refused HERE: tried
        # off the main thread, OrcaSlicer would refuse it and queue one more box, for every try.
        self.allowed: Optional[set] = None
        self._permitted = True                  # just allowed (or just started): send what waited

    def _changed(self) -> None:
        """Tell the tab. A tab that cannot be told never stops an export or the worker."""
        self._safely(self.on_change)

    @staticmethod
    def _safely(step: Callable[[], object]) -> None:
        """Run one step; whatever it raises is named in Orca's Python log (its kind only,
        never its text) and goes no further."""
        try:
            step()
        except Exception as e:  # noqa: BLE001 - a dead worker sends nothing until Orca restarts
            print(f"Khayt: {type(e).__name__} in the background", file=sys.stderr)

    # -- may OrcaSlicer reach it? ---------------------------------------------------

    def _blocked(self, p) -> bool:
        return self.allowed is not None and p is not None and pairing.host_of(p.base) not in self.allowed

    @property
    def blocked(self) -> bool:
        """OrcaSlicer has not allowed the shop's address. Only a click asks again (plugin.py)."""
        return self._blocked(self.paired)

    def allow(self, base: str) -> None:
        """The person allowed this address: what waited goes, once."""
        with self._lock:
            if self.allowed is None or pairing.host_of(base) in self.allowed:
                return
            waited = self.blocked
            self.allowed = self.allowed | {pairing.host_of(base)}
            if not waited or self.blocked:
                return                          # not the shop's own, but one about to be tried
            self._permitted = True              # the worker sends (only it writes the outbox)
        self._wake.set()
        self._changed()

    def refuse(self, base: str) -> None:
        """OrcaSlicer refused this address: nothing goes there until `allow`."""
        with self._lock:
            if self.allowed is None or pairing.host_of(base) not in self.allowed:
                return
            self.allowed = self.allowed - {pairing.host_of(base)}
        self._changed()

    # -- is this the shop? --------------------------------------------------------

    @property
    def stranger(self) -> bool:
        """Khayt at this address does not know this computer. The pairing stays: an unsigned
        answer must not be able to delete it."""
        return self.paired is not None and self._stranger_for is self.paired

    def _prove(self, p) -> None:
        """One signed question with nothing in it to the address of pairing `p`, unless the
        shop has already proved itself there. Raises what went wrong; NotPaired when `p` is no
        longer this computer's pairing or address: what was meant for it goes nowhere."""
        if p is None or self.paired is not p:
            raise transport.NotPaired()
        if self._proved_for is p and self.clock() - self._proved_at < PROOF_LASTS:
            return
        try:
            self._shop_of(p).whoami()
        except (transport.ShopError, OSError) as e:
            self._heard(p, e)
            raise
        if self.paired is not p:
            raise transport.NotPaired()
        self._proved(p)

    def _proved(self, p) -> None:
        self._proved_for, self._proved_at = p, self.clock()
        if self._stranger_for is p:
            self._stranger_for = None
            self._recovered = True              # the worker sends (only it writes the outbox)
            self._wake.set()
            self._changed()

    def _heard(self, p, e: Exception) -> None:
        """A failure from the address of pairing `p`."""
        if p is not None and pairing.refused(e):
            self.refuse(p.base)
        if p is None or self.paired is not p:
            return                              # from before the address or pairing changed
        if not getattr(e, "signed", False):
            self._proved_for = None
        if getattr(e, "stranger", False):
            new = not self.stranger
            self._stranger_for, self._stranger_at = p, self.clock()
            with self._lock:
                self.price = None
                self._price_seq += 1
            if new:
                self._changed()
        elif self.stranger and isinstance(e, OSError):
            self._stranger_for = None           # nobody is there now: "offline" says it
            self._changed()

    # -- pairing ----------------------------------------------------------------

    def _load_paired(self) -> Optional[pairing.Paired]:
        return read_paired(self.root)

    def _stamp(self):
        """Tells one saved pairing.json from the next (None: there is none)."""
        try:
            st = os.stat(os.path.join(self.root, PAIRED_FILE))
        except FileNotFoundError:
            return None
        return st.st_mtime_ns, st.st_size, st.st_ino

    def _reload(self) -> None:
        """Another OrcaSlicer window paired again, moved or unpaired: follow it. Each window
        reads the pairing at its start, and all of them share the one file."""
        with self._lock:
            try:
                stamp = self._stamp()
                if stamp == self._paired_stamp:
                    return
                p = None
                if stamp is not None:
                    with open(os.path.join(self.root, PAIRED_FILE), encoding="utf-8") as f:
                        p = pairing.Paired.from_json(json.load(f))
            except (OSError, ValueError, KeyError, TypeError):
                return                          # not readable now: keep this one, look again later
            self._paired_stamp = stamp
            if p == self.paired:
                return
            self.paired = p
            self.queue, self.etag, self.queue_at, self.problem = None, None, None, None
            self._forget_price()
            self._moved = p is not None
        self._wake.set()
        self._changed()

    def _save_paired(self, p: Optional[pairing.Paired]) -> None:
        path = os.path.join(self.root, PAIRED_FILE)
        if p is None:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            self._paired_stamp = None
            return
        tmp = path + ".tmp"
        # open() by PATH (owner-only via the opener): Orca asks about an open of a
        # bare file descriptor, and refuses it outright on a background thread.
        with open(tmp, "w", encoding="utf-8",
                  opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
            json.dump(p.to_json(), f)
        os.replace(tmp, path)
        self._paired_stamp = self._stamp()

    def pair(self, base: str, name: str, show_check: Callable[[str], None]) -> None:
        """Runs the whole v2 pairing (blocking: call from a thread). Raises PairingError."""
        def http(*args, **kw):
            if self._stop.is_set():
                raise pairing.PairingError("switched-off")
            return pairing._http(*args, **kw)
        p = pairing.pair_on_lan(base, name, self.version, show_check, http=http)
        with self._lock:
            self.paired = p
            self._save_paired(p)
            self.queue, self.etag, self.queue_at, self.problem = None, None, None, None
            self._forget_price()
        self._wake.set()
        self._changed()

    def move(self, base: str) -> Optional[str]:
        """Khayt has a new address (blocking: call from a thread). One signed question goes
        there, with no file and never the key; the address is kept only when the answer is
        signed with this pairing's key. Returns None, or why the old address stays."""
        old = self.paired
        if not old:
            return "unsure"
        new = dataclasses.replace(old, base=base)
        try:
            self.shop_factory(base, new).whoami()
        except transport.ShopError as e:
            if e.reason == "connectors-off":
                return "switched-off"
            if e.reason == "device-clock" or (e.reason != "unsigned-answer" and (e.status == 429 or e.status >= 500)):
                return "unsure"
            return "other"                      # unsigned, or it does not know this computer
        except OSError:
            return "offline"
        with self._lock:
            if self.paired is not old:
                return "unsure"                 # unpaired or paired again meanwhile
            try:
                self._save_paired(new)
            except OSError:
                return "unsure"
            self.paired = self._proved_for = new
            self._proved_at = self.clock()
            self.problem = None
        self._moved = True
        self._wake.set()
        return None

    def forget_pairing(self, tell_the_mac: bool = True) -> None:
        """Forget it here first, so the tab says so at once: with Khayt off, telling it can take
        half a minute to fail."""
        self._reload()
        was, tell = self.paired, tell_the_mac and not self.stranger
        with self._lock:
            self.paired = None
            self._save_paired(None)
            self.queue, self.etag, self.queue_at, self.problem = None, None, None, None
            self._not_kept = []
            self._forget_price()
        self._changed()
        if not was or not tell_the_mac:
            return
        try:
            if not tell:
                raise transport.NotPaired()     # whoever is there now is told nothing
            self._shop_of(was).unpair()
        except (transport.ShopError, OSError) as e:
            if getattr(e, "signed", False) and e.reason in transport.UNKNOWN_DEVICE:
                return                          # the shop had removed it already
            # The key is gone from this computer, but Khayt goes on listing it until someone
            # signs it out there: the tab says so.
            with self._lock:
                if self.paired:
                    return
                self.problem = "not-told"
            self._changed()

    def shop(self):
        if not self.paired:
            raise transport.ShopError(0, "not-paired")
        return self._shop_of(self.paired)

    def _shop_of(self, p):
        """The shop at the address of pairing `p`, whatever `paired` is by now. Every request
        starts here, so this is where an address OrcaSlicer has not allowed ends, and where
        everything ends once OrcaSlicer has switched the plugin off."""
        if self._stop.is_set():
            raise transport.NotPaired()
        if self._blocked(p):
            raise PermissionError("OrcaSlicer has not allowed this address")
        return self.shop_factory(p.base, p)

    # -- the tab's language -----------------------------------------------------------

    def set_lang(self, lang) -> bool:
        """Keep the tab's language choice (Auto, English or Arabic) beside the pairing,
        inside Orca's data folder: Orca asks nothing there. False: not a choice, or not saved
        (the tab keeps showing it until OrcaSlicer quits)."""
        if lang not in LANGUAGES:
            return False
        self.lang = lang
        path = os.path.join(self.root, SETTINGS_FILE)
        tmp = path + ".tmp"
        try:
            # By path, never a bare file descriptor (Orca asks about those).
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"lang": lang}, f)
            os.replace(tmp, path)
        except OSError:
            return False
        return True

    # -- sending ----------------------------------------------------------------

    def send(self, gcode_path: str, name: Optional[str] = None, **capture_kw) -> dict:
        """After an export: queue the file (copied, under `name` if given) and wake the worker.
        Never blocks on the network."""
        self._reload()
        with self._lock:
            under = self.paired.device_id if self.paired else ""
        try:
            item = self.outbox.add(gcode_path, name=name, pairing=under, **capture_kw)
        except Exception as e:                  # OrcaSlicer only logs it, so the tab says it
            full = isinstance(e, OSError) and e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", None))
            self._note_not_kept(os.path.basename(name or gcode_path),
                                "disk-full" if full else "wrong-kind" if isinstance(e, ValueError) else "not-kept")
            self._changed()
            raise
        self._note_not_kept(item["file"], None)
        # A new plate: the old price is not this plate's. Quantity starts at 1 again,
        # and the worker asks the Mac (never this thread: it is Orca's export).
        with self._lock:
            self._plate = price.facts(item.get("capture"))
            self._exported = True
            self.scopes_at = 0.0                # a new plate: check the grant afresh, not up to a minute late
            self.qty, self.price = 1, None
            self._price_seq += 1
            self._price_wanted = self._plate is not None
        self._wake.set()
        self._changed()
        return item

    def not_paired(self, file: str) -> None:
        """An export while no shop is paired: nothing is kept, and OrcaSlicer only logs that."""
        self._note_not_kept(file, "not-paired-then")
        self._changed()

    def _note_not_kept(self, file: str, why: Optional[str]) -> None:
        """One row for each file name, until the same name is exported and kept."""
        with self._lock:
            rest = [n for n in self._not_kept if n["file"] != file]
            self._not_kept = (rest + [{"file": file, "why": why, "at": self.clock()}])[-5:] if why else rest

    def _earlier(self, item: dict) -> bool:
        """Sent (or exported) under a pairing that is not this one. The shop keeps a
        sent file under the pairing that sent it, so this pairing cannot ask about it.
        Files from before 0.2.3 carry no pairing and keep the old behaviour."""
        under = item.get("pairing")
        return bool(under) and bool(self.paired) and under != self.paired.device_id

    def _hold_earlier(self, now: pairing.Paired) -> bool:
        """Files still waiting from an earlier pairing are never sent to this one: a file
        only goes to the shop it was exported for. A waiting file with no pairing (exported
        while unpaired, or before 0.2.3) is taken by this pairing."""
        held = False
        for item in self.outbox.items():
            if item["state"] not in WAITING:
                continue
            if not item.get("pairing"):
                self.outbox.mark(item["id"], pairing=now.device_id)
            elif item["pairing"] != now.device_id:
                self.outbox.mark(item["id"], state="failed", reason="earlier-pairing", sliceId=None)
                held = True
        return held

    def _can_send_again(self, item: dict) -> bool:
        return bool(self.paired) and not self.stranger and not self._earlier(item) and self.outbox.can_send_again(item)

    def send_again(self, item_id) -> None:
        """The row's button. The row says "Waiting to send" at once; the worker does the rest
        (only it writes the outbox)."""
        if any(i["id"] == item_id and self._can_send_again(i) for i in self.outbox.items()):
            with self._lock:
                self._again.add(item_id)
            self._wake.set()
        self._changed()

    def remove(self, item_id, warned: bool = True) -> bool:
        """The row's "Remove", confirmed. False, and nothing done, when Khayt may have the file by
        now and the question did not say so (`warned`): then it asks again, with that said. At once, not queued for the worker: OrcaSlicer may be
        closed before the worker gets to it, and the file would be sent after all."""
        if isinstance(item_id, str):
            if not warned and any(i["id"] == item_id and self.outbox.may_have_arrived(i) for i in self.outbox.items()):
                self._changed()
                return False
            with self._lock:
                self._again.discard(item_id)
                self._not_kept = [n for n in self._not_kept if "lost:" + n["file"] != item_id]
            self.outbox.remove(item_id)
        self._changed()
        return True

    def _take_again(self) -> None:
        with self._lock:
            asked = sorted(self._again)
        for item in self.outbox.items():
            if item["id"] in asked and self._can_send_again(item):
                self.outbox.again(item["id"])
        with self._lock:
            self._again.difference_update(asked)

    def deliver(self) -> list:
        """One round of the outbox (what the worker runs). All of it goes to the one address
        that was proved; a new address or pairing ends the round, and the next one goes there."""
        self._reload()
        asked = self.paired
        if not asked:
            return []
        self._take_again()
        if self.blocked:
            if self.outbox.hold("permission"):
                self._changed()
            return []
        # What ended, and which files it kept waiting. A new address ends all of them.
        for flag, reasons in (("_permitted", ("permission",)), ("_moved", ("offline", "stranger", "permission")),
                              ("_recovered", ("stranger",)), ("_switched_on", ("connectors-off",))):
            if getattr(self, flag):
                setattr(self, flag, False)
                try:
                    for reason in reasons:
                        self.outbox.hurry(reason)
                except OSError:
                    setattr(self, flag, True)   # not all saved (a full disk): the next round does it
                    raise
        if self.stranger:
            if self.outbox.hold("stranger"):
                self._changed()
            return []
        if self._hold_earlier(asked):
            self._changed()
        try:
            moved = self.outbox.drain(self._shop_of(asked), prove=lambda: (self._changed(), self._prove(asked)),   # the row: being sent
                                      heard=lambda e: self._heard(asked, e),
                                      mine=lambda i: i.get("pairing") == asked.device_id and not self._stop.is_set())
        except OSError:
            moved = []
        if self.stranger:
            self.outbox.hold("stranger")
        elif self.blocked:
            self.outbox.hold("permission")
        if moved:
            self._changed()
        return moved

    def refresh_queue(self, now: bool = False) -> Optional[dict]:
        """Ask for the queue (ETag: an unchanged queue costs the Mac nothing). With a stranger
        at the address, only ask whether the shop is back, and seldom (`now`: the person asked)."""
        self._reload()
        asked = self.paired
        if not asked:
            return None
        if self.stranger and not now and self.clock() - self._stranger_at < STRANGER_EVERY:
            return self.queue
        if self.blocked:
            self._changed()                     # the view says so
            return self.queue
        try:
            self._prove(asked)
            snap, etag = self._shop_of(asked).queue(self.etag)
            if self.paired is not asked:
                raise transport.NotPaired()     # another shop's queue by now
            if snap is not None:
                self.queue, self.etag = snap, etag
            if self.problem == "khayt-switched-off":
                self._switched_on = True        # the worker sends (only it writes the outbox)
                self._wake.set()
            self._proved(asked)                 # a signed answer
            self.queue_at = self.clock()        # a 304 is an answer too: the queue is current
            self.problem = None
        except transport.ShopError as e:
            self._heard(asked, e)
            if self.paired is not asked:
                pass                            # an answer from before the address or pairing changed
            elif self.stranger:
                self.problem = None             # the notice says it
            elif e.signed and e.reason in transport.UNKNOWN_DEVICE:
                self._reload()                  # not if another window has paired again since
                if self.paired is asked:
                    self.forget_pairing(tell_the_mac=False)
                    self.problem = "unpaired"
            elif e.status == 403 and e.reason == "connectors-off":
                # The shop's "Accept files from slicers" is off: both Khayt apps
                # answer 403 {"reason":"connectors-off"} on every connector route.
                # Said in the plugin's own words, never the server's English (each
                # app names its own place for the switch).
                self.problem = "khayt-switched-off"
            elif not e.signed and e.reason != "device-clock":
                self.problem = "unsigned-answer"    # anyone's words: never shown
            elif e.status == 404:
                # Paired, signed, and the route is not there at all: a Khayt
                # older than compat.MIN_KHAYT_MAC / MIN_KHAYT_DESKTOP (one that
                # is switched off says connectors-off, above).
                self.problem = "khayt-too-old"
            elif e.status != 429:
                self.problem = e.reason
        except OSError as e:
            self._heard(asked, e)
            if self.paired is asked and not self.blocked:
                self.problem = "offline"
        self._changed()
        return self.queue

    def refresh_sent(self) -> int:
        """Ask the Mac what became of delivered files (at most once a minute each, until settled):
        still in the inbox, taken by the shop, or gone. Only the state comes back, never a job."""
        paired = self.paired
        if not paired or self.stranger or self.blocked:
            return 0
        asked = 0
        now = self.clock()
        for item in self.outbox.items():
            if item["state"] != "done" or not item.get("sliceId") or item.get("macState") in SETTLED:
                continue
            if self._earlier(item):
                continue                        # the view says "Sent under an earlier pairing"
            if now - item.get("checkedAt", 0) < SLICE_CHECK_EVERY:
                continue
            try:
                self._prove(paired)
                state = self._shop_of(paired).slice_state(item["sliceId"])
            except transport.ShopError as e:
                self._heard(paired, e)
                if e.reason != "unknown-slice" or not e.signed:
                    if self._proved_for is not self.paired:
                        break                   # not the shop, for now: no more questions
                    continue
                state = "gone"
            except OSError as e:
                self._heard(paired, e)
                break
            self.outbox.mark(item["id"], macState=state, checkedAt=now)
            asked += 1
        if asked:
            self._changed()
        return asked

    # -- the shop's price for the last plate ------------------------------------------

    def _forget_price(self) -> None:
        self._plate, self.price, self.scopes, self.qty = None, None, None, 1
        self._exported = False
        self._price_seq += 1
        self._price_wanted = False

    def refresh_scopes(self, reask: bool = True) -> Optional[list]:
        """What this device may do now (`price:read`, `cost:read`), from the Mac.
        Losing `price:read` takes the block away at once. A change while an exported
        plate is held asks its price again (`reask`), so a grant of cost, or of the price
        back after None, shows without a new export (GUI check of 0.2.1, Dec 17)."""
        paired = self.paired
        if not paired:
            return None
        if self.stranger:
            return self.scopes                  # refresh_queue asks whether the shop is back
        try:
            got = self._shop_of(paired).whoami().get("scopes")
        except (transport.ShopError, OSError) as e:
            self._heard(paired, e)
            # Unknown now: keep what was known, but not a price on screen for long.
            self._scope_fails += 1
            if self._scope_fails >= SCOPE_FAILS_DROP and self.price is not None:
                with self._lock:
                    self.price = None
                    self._price_seq += 1
                self._changed()
            return self.scopes
        self._proved(paired)
        self._scope_fails = 0
        before = self.scopes
        self.scopes = [s for s in got if isinstance(s, str)] if isinstance(got, list) else []
        self.scopes_at = self.clock()
        if self.scopes != before and not self._exported:
            self._changed()                    # the "export to see its price" line comes or goes
        if "price:read" not in self.scopes and self.price is not None:
            with self._lock:
                self.price = None
                self._price_seq += 1
            self._changed()
        elif (reask and before is not None and self.scopes != before and self._exported
              and self._plate and "price:read" in self.scopes):
            self._price_wanted = True           # the worker asks (never the caller's thread)
            self._wake.set()
        return self.scopes

    def refresh_now(self) -> None:
        """The tab's Refresh: the queue, and what this device may see now, at once
        (not at the next minute's check)."""
        self._safely(lambda: self.refresh_queue(now=True))
        self._safely(self.refresh_scopes)
        self._changed()                         # the Refresh button comes back whatever happened

    def ask_price(self, qty=None) -> Optional[dict]:
        """Ask the Mac for the last plate's price (blocking: a thread or the worker).

        No block unless /self holds `price:read` and the Mac answers "on". A failure
        never leaves a number on screen: the block says the Mac could not be reached."""
        with self._lock:
            if qty is not None:
                self.qty = price.clamp_qty(qty)
            self._price_wanted = False
            plate, q = self._plate, self.qty
            self._price_seq += 1
            seq = self._price_seq
        paired = self.paired
        if not plate or not paired or self.stranger:
            self._set_price(seq, None)
            return None
        if self.scopes is None or self.clock() - self.scopes_at >= SCOPES_EVERY:
            self.refresh_scopes(reask=False)    # this IS the ask
        scopes = list(self.scopes or ())
        if "price:read" not in scopes:
            self._set_price(seq, None)
            return None
        # The old figure is for another quantity or another moment: never shown meanwhile.
        self._set_price(seq, {"state": "asking", "qty": q})
        try:
            self._prove(paired)
            answer = self._shop_of(paired).price(price.request(plate, q))
            block = price.read(answer, q, scopes, plate)
        except transport.ShopError as e:
            self._heard(paired, e)
            if e.status == 429 or e.status >= 500 or e.reason in ("unsigned-answer", "seal"):
                block = {"state": "unreachable", "qty": q}
            else:
                # 404: an older Mac, or pairing switched off. Not "khayt-too-old" here:
                # the queue says that when it is so. Any other refusal: no block.
                block = None
        except OSError as e:
            self._heard(paired, e)
            block = {"state": "unreachable", "qty": q}
        except ValueError:
            block = None                        # facts too large to ask about
        self._set_price(seq, block)
        return block

    def _before_export(self) -> Optional[dict]:
        """Paired, allowed to see prices, nothing exported yet: the tab says how to get a price
        (Orca gives a plugin the G-code only on export or send, never at Slice)."""
        if self.paired and not self.stranger and not self._exported and "price:read" in (self.scopes or ()):
            return {"state": "export"}
        return None

    def _set_price(self, seq: int, block: Optional[dict]) -> None:
        with self._lock:
            if seq != self._price_seq:
                return                          # a newer question is out
            self.price = block
        self._changed()

    # -- the worker ---------------------------------------------------------------

    def start(self, visible: Callable[[], bool] = lambda: True) -> None:
        if self._worker and self._worker.is_alive():
            return
        self._stop.clear()

        def safely(step):
            if not self._stop.is_set():         # switched off in the middle of a round
                self._safely(step)

        def run():
            last_queue = 0.0
            safely(self.outbox.tidy)      # what earlier versions left behind
            while not self._stop.is_set():
                if self._price_wanted:
                    safely(self.ask_price)
                # While a price is shown, or before the first export (to say how to get one).
                elif ((self.price is not None or (self.paired and not self._exported))
                      and self.clock() - self.scopes_at >= SCOPES_EVERY):
                    safely(self.refresh_scopes)
                safely(self.deliver)
                every = QUEUE_EVERY_VISIBLE if visible() else QUEUE_EVERY_HIDDEN
                if self.clock() - last_queue >= every:
                    safely(self.refresh_queue)
                    safely(self.refresh_sent)
                    safely(self.outbox.tidy)
                    last_queue = self.clock()
                self._wake.wait(timeout=5)
                self._wake.clear()

        self._worker = threading.Thread(target=run, name="khayt-outbox", daemon=True)
        self._worker.start()

    def stop(self) -> None:
        """For good: nothing more is sent, asked or told to the tab. What is under way ends
        with its answer."""
        self.on_change = lambda: None
        self._stop.set()
        self._wake.set()

    # -- what the tab shows -------------------------------------------------------

    @staticmethod
    def _mark_same(sent: list, items: list) -> None:
        """The same bytes exported again: Khayt keeps one inbox file (it dedupes on the
        SHA-256), so the later row says "Same file as …" instead of a second "In the inbox".
        Only while Khayt has the earlier one, still in the inbox: before that nothing is
        there yet, and once the shop has taken it, the same bytes again are a new file."""
        waiting = {}
        for row, item in zip(sent, items):
            sha = ((item.get("capture") or {}).get("file") or {}).get("sha256")
            if not sha or item["state"] == "failed":
                continue
            first = waiting.get(sha)
            if first is not None:
                row["sameAs"] = first["file"]
            elif row["state"] == "done" and row.get("shop") not in SETTLED:
                waiting[sha] = row

    def view(self) -> dict:
        """Everything the tab draws, as plain data. Only allowlisted keys pass."""
        q = self.queue or {}
        jobs = [{k: j.get(k) for k in ("number", "stage", "machine", "file")} for j in q.get("jobs", [])
                if isinstance(j, dict)]
        machines = [{k: m.get(k) for k in ("name", "state")} for m in q.get("machines", []) if isinstance(m, dict)]
        items = self.outbox.items()
        waiting = sum(i["state"] in WAITING for i in items) if self.paired else 0
        if not self.paired:
            # Unpaired: what was exported for that shop will not go to the next one.
            items = [dict(i, state="failed", reason="earlier-pairing") if i["state"] in WAITING and i.get("pairing")
                     else i for i in items]
        with self._lock:
            again = set(self._again)            # pressed, and the worker has not got to it yet
        items = [dict(i, state="new", reason=None) if i["id"] in again and i["state"] == "failed" else i
                 for i in items]
        sent = [{"id": i["id"], "file": i["file"], "state": i["state"], "reason": i.get("reason"),
                 "again": self._can_send_again(i),
                 # "Remove": never beside a file Khayt has. `cut`: an upload was cut off. `maybe`: Khayt may have it.
                 "remove": i["state"] != "done", "sending": i["id"] == self.outbox.sending,
                 "cut": i["state"] != "done" and ("lostAt" in i or i.get("reason") == "maybe-there"),
                 "maybe": self.outbox.may_have_arrived(i), "size": self.outbox.size(i),
                 "removing": self.outbox.removing(i), "stuck": i["state"] != "done" and i["id"] in self.outbox.stuck,
                 "shop": "earlier-pairing" if i["state"] == "done" and self._earlier(i) else i.get("macState")}
                for i in items]
        for row in sent:
            if row["again"] and row["reason"] == "earlier-pairing":
                row["reason"] = "other"         # put aside by a window still on an old pairing: it is this shop's
        self._mark_same(sent, items)
        with self._lock:
            lost = list(self._not_kept)
        for n in reversed(lost):                # in its place by time, among the rows of the outbox
            sent.insert(sum(i["queuedAt"] <= n["at"] for i in items),
                        {"id": "lost:" + n["file"], "file": n["file"], "state": "failed", "reason": n["why"], "again": False,
                         "remove": True, "sending": False, "cut": False, "maybe": False, "size": None,
                         "removing": False, "stuck": False, "shop": None})
        listed = {"files": len(sent), "bytes": sum(r["size"] or 0 for r in sent),
                  "all": self.show_all, "more": len(sent) > SHOWN}
        if not self.show_all:
            sent = sent[-SHOWN:]
        return {
            "paired": bool(self.paired),
            "shop": (q.get("shop") or {}).get("name") if isinstance(q.get("shop"), dict) else None,
            "jobs": jobs, "more": q.get("more"), "machines": machines,
            "inboxWaiting": (q.get("inbox") or {}).get("waiting") if isinstance(q.get("inbox"), dict) else None,
            "sent": sent, "listed": listed, "waiting": waiting,   # Unpair asks first while files wait
            "problem": "permission" if self.blocked else "stranger" if self.stranger else self.problem,
            # host:port as the person typed it, to start "Change address" from.
            "address": self.paired.base.split("://", 1)[-1] if self.paired else None,
            "noStep": bool(self.paired) and self.step_missing is True,
            "version": self.version,
            # The tab says when the queue was last current, and that it is stale
            # when a refresh fails (the last good queue stays on screen).
            "updatedAt": int(self.queue_at * 1000) if self.queue_at else None,
            # The price block (price.read allowlisted it), or None: no block at all.
            "price": dict(self.price) if self.price else self._before_export(),
            # The tab's language choice: "auto", "en" or "ar".
            "lang": self.lang,
        }
