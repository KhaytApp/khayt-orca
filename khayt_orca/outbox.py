"""A send queue that survives OrcaSlicer quitting: export, then deliver when the Mac can take it.

Each item is a folder under the plugin's storage: `item.json` and a copy of the
file (Orca may delete its own export). `step()` moves one item one step on:

    new ──announce──► announced ──upload──► done
      ▲                   │                  ▲
      │        refused: Khayt expects no file for that id
      │                   ▼                  │
      └── it expired ── asking ── it has it ─┘

"Send again" on a failed file starts at `asking` too when Khayt gave it an id, so the
same file cannot land in the inbox twice.

The Mac answers `duplicate` when the same bytes are already in its inbox: that
is done too. A busy Mac (any 5xx), a rate limit (429), no network or a shop that has
switched "Accept files from slicers" off waits and tries again later (it gives up after
7 days, and the time the shop has it switched off does not count); a refusal the
plugin cannot fix (a file the Mac does not take,
unpaired) is `failed` with the Mac's reason, for the tab to show. Nothing here
ever asks the Mac to print.

`tidy()` deletes the plugin's own copy of a file three days after Khayt confirmed it has
it, and nothing else.

File names avoid "secret", "cert" and "conf": Orca's audit hook refuses them.
"""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from typing import Callable, List, Optional

from . import capture as capture_mod
from .transport import NotPaired, ShopError

BACKOFF = (10, 30, 60, 300, 900)
MAX_HASH_RETRIES = 1
GIVE_UP_AFTER = 7 * 24 * 3600
KEEP_COPY = 3 * 24 * 3600   # the local copy, after Khayt confirmed it has the file
KEEP_SENT = 50              # sent rows kept (the tab shows the last 20 items)
WAITING = ("new", "asking", "announced")
HELD = ("connectors-off", "stranger", "permission")   # nobody here can help it: the 7 days stand still
# Khayt remembers a file that left its inbox for a week, then forgets it.
KHAYT_REMEMBERS = 7 * 24 * 3600
# Not sent, and sending the same file again cannot change that.
# ("earlier-pairing" is the controller's to judge: it knows which pairing this is.)
NEVER_AGAIN = ("wrong-kind", "too-large", "file-gone", "device-revoked", "device-unknown")


class Outbox:
    def __init__(self, root: str, clock: Callable[[], float] = time.time):
        self.root = root
        self.clock = clock
        self._broken = {}                       # id → (times, not before): its step could not be finished
        os.makedirs(root, exist_ok=True)

    # -- items ----------------------------------------------------------------

    def _dir(self, item_id: str) -> str:
        return os.path.join(self.root, item_id)

    def _save(self, item: dict) -> None:
        path = os.path.join(self._dir(item["id"]), "item.json")
        tmp = "%s.%d.tmp" % (path, os.getpid())     # two OrcaSlicer windows share this folder
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(item, f)
        os.replace(tmp, path)

    def items(self) -> List[dict]:
        out = []
        for name in sorted(os.listdir(self.root)):
            p = os.path.join(self.root, name, "item.json")
            try:
                with open(p, encoding="utf-8") as f:
                    item = json.load(f)
                if item["id"] == name:          # only a folder this outbox made
                    out.append(item)
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return sorted(out, key=lambda i: i["queuedAt"])

    def add(self, file_path: str, name: Optional[str] = None, pairing: str = "", **capture_kw) -> dict:
        """Copy the file in under `name` (the name the shop sees; default: its own).
        `pairing` is the device id it was exported under ("" when not paired): a file
        only ever goes to the shop it was exported for."""
        item_id = uuid.uuid4().hex[:16]
        os.makedirs(self._dir(item_id))
        name = os.path.basename(name or file_path)
        copy = os.path.join(self._dir(item_id), name)
        try:
            shutil.copyfile(file_path, copy)
            cap = capture_mod.from_file(copy, **capture_kw)
        except BaseException:
            self.forget(item_id, name)          # no half-made item left behind
            raise
        item = {"id": item_id, "file": name, "capture": cap, "state": "new", "sliceId": None,
                "queuedAt": self.clock(), "nextAt": 0, "tries": 0, "hashRetries": 0, "reason": None,
                "pairing": pairing}
        try:
            self._save(item)
        except BaseException:
            self.forget(item_id, name)          # a full disk: a copy no row names would never go
            raise
        return item

    def mark(self, item_id: str, **fields) -> None:
        """Note something about an item (what the shop did with it), keeping the rest."""
        for item in self.items():
            if item["id"] == item_id:
                item.update(fields)
                self._save(item)
                return

    def forget(self, item_id: str, file: str) -> None:
        """Delete one item: its copy, its item.json and its folder, each by path
        (`shutil.rmtree` opens folders by file descriptor, which Orca asks about and
        refuses off the main thread). Anything else in the folder stays, and so does it."""
        folder = self._dir(item_id)
        try:
            left = [n for n in os.listdir(folder) if n.startswith("item.json.") and n.endswith(".tmp")]
        except OSError:
            left = []
        for name in (os.path.basename(file), *left, "item.json"):
            self._remove(os.path.join(folder, name))
        try:
            os.rmdir(folder)
        except OSError:
            pass

    @staticmethod
    def _remove(path: str) -> None:
        try:
            os.remove(path)
        except OSError:
            pass                                # gone, or in use (Windows): the next tidy takes it

    def tidy(self) -> None:
        """Delete the copies this plugin made of files Khayt has confirmed it has, KEEP_COPY
        after it did, and the oldest of those rows. A file that is waiting or was not sent
        keeps its copy: Khayt never confirmed it."""
        sent = [i for i in self.items() if i["state"] == "done" and i.get("doneAt")
                and self.clock() - i["doneAt"] > KEEP_COPY]
        for item in sent[:-KEEP_SENT]:
            self.forget(item["id"], item["file"])
        for item in sent[-KEEP_SENT:]:
            path = os.path.join(self._dir(item["id"]), os.path.basename(item["file"]))
            if os.path.exists(path):
                self._remove(path)

    def hurry(self, reason: str) -> None:
        """What was waiting for `reason` is due now: the reason is gone."""
        for item in self.items():
            if item["state"] in WAITING and item["reason"] == reason:
                self._held(item, False)
                item["nextAt"], item["tries"] = 0, 0
                self._save(item)

    def hold(self, reason: str) -> bool:
        """Everything waiting waits for `reason` now (until `hurry`), its 7 days standing still."""
        changed = False
        for item in self.items():
            if item["state"] in WAITING and item["reason"] != reason:
                self._held(item, True)
                item["reason"] = reason
                self._save(item)
                changed = True
        return changed

    # -- "Send again" -----------------------------------------------------------

    def can_send_again(self, item: dict) -> bool:
        return (item["state"] == "failed" and item.get("reason") not in NEVER_AGAIN
                and os.path.exists(os.path.join(self._dir(item["id"]), os.path.basename(item["file"]))))

    def again(self, item_id: str) -> bool:
        """The person asked to send a failed file again. If Khayt gave it an id, Khayt is asked
        about that id first (`asking`): it may have the file already, its answer lost."""
        for item in self.items():
            if item["id"] == item_id and self.can_send_again(item):
                if item["reason"] == "maybe-there":     # the row said so; they pressed again
                    item["sliceId"] = None
                    item.pop("lostAt", None)
                item.update(state="asking" if item.get("sliceId") else "new", reason=None, nextAt=0,
                            tries=0, hashRetries=0, waitsFrom=self.clock())
                item.pop("heldAt", None)
                self._save(item)
                return True
        return False

    def _ask(self, item: dict, shop) -> None:
        """What Khayt says about the id this file was given: it has it (done), it still waits
        for it (upload), or it does not know it."""
        try:
            state = shop.slice_state(item["sliceId"])
        except ShopError as e:
            if e.reason != "unknown-slice" or not e.signed:
                raise                           # only the shop itself can say it has no such file
            state = None
        if state in ("in-inbox", "left-inbox"):
            item.update(state="done", reason=None, macState=state)
        elif state == "awaiting-file":
            item.update(state="announced", reason=None)
        elif state is None and self.clock() - item.get("lostAt", item["queuedAt"]) > KHAYT_REMEMBERS:
            # (No `lostAt`: given up on by 0.2.3, which did not note it. Its age decides.)
            # The file may have arrived, been taken, and been forgotten since: say so first.
            item.update(state="failed", reason="maybe-there")
        else:
            item.update(state="new", sliceId=None, reason=None)     # expired: it never arrived
            item.pop("lostAt", None)

    # -- delivery -------------------------------------------------------------

    def due(self, mine: Callable[[dict], bool] = lambda item: True) -> Optional[dict]:
        now = self.clock()
        for item in self.items():
            if item["state"] in WAITING and mine(item) and max(item["nextAt"], self._broken.get(item["id"], (0, 0))[1]) <= now:
                return item
        return None

    def _held(self, item: dict, held: bool) -> None:
        """The shop switched "Accept files" off, or the Khayt at its address does not know this
        computer: the 7 days stand still from the first such answer until the first other one."""
        if held:
            item.setdefault("heldAt", self.clock())
        elif "heldAt" in item:
            item["waitsFrom"] = item.get("waitsFrom", item["queuedAt"]) + self.clock() - item.pop("heldAt")

    def _wait(self, item: dict, seconds: Optional[int], reason: str) -> dict:
        self._held(item, reason in HELD)
        item["tries"] += 1
        delay = seconds if seconds else BACKOFF[min(item["tries"] - 1, len(BACKOFF) - 1)]
        item["nextAt"] = self.clock() + delay
        item["reason"] = reason
        if "heldAt" not in item and self.clock() - item.get("waitsFrom", item["queuedAt"]) > GIVE_UP_AFTER:
            item["state"] = "failed"
            item["reason"] = "gave-up"
        return item

    def step(self, shop, prove: Callable[[], None] = lambda: None,
             heard: Callable[[Exception], None] = lambda e: None,
             mine: Callable[[dict], bool] = lambda item: True) -> Optional[dict]:
        """Move the next due item one step on. Returns it, or None when nothing is due.
        `prove` runs before anything about the file is sent, and raises unless the shop at
        this address has proved itself; `heard` is told of every failure; an item that is not
        `mine` is left alone. When the pairing or its address changed meanwhile (NotPaired),
        the item stays as it was and the round is over.
        A step that ends in something unforeseen, or cannot be saved (a full disk), raises; that
        item then waits as well (in memory), so it is not repeated at once or in the others' way."""
        item = self.due(mine)
        if item is None:
            return None
        try:
            self._step(item, shop, prove, heard)
        except NotPaired:
            return None
        except Exception:
            times = self._broken.get(item["id"], (0, 0))[0]
            self._broken[item["id"]] = (times + 1, self.clock() + BACKOFF[min(times, len(BACKOFF) - 1)])
            raise
        self._broken.pop(item["id"], None)
        return item

    def _step(self, item: dict, shop, prove, heard) -> None:
        path = os.path.join(self._dir(item["id"]), item["file"])
        try:
            prove()
            if item["state"] == "new":
                got = shop.announce(item["capture"])
                item["sliceId"] = got.get("sliceId")
                if got.get("duplicate") or got.get("state") == "in-inbox":
                    item["state"] = "done"
                else:
                    item["state"] = "announced"
                item["reason"], item["tries"] = None, 0   # progress: the next wait starts short
                self._held(item, False)
            elif item["state"] == "asking":
                self._ask(item, shop)
                self._held(item, False)
            else:
                shop.upload(item["sliceId"], path, item["capture"]["file"]["sha256"])
                item["state"] = "done"
                item["reason"] = None
        except NotPaired:
            raise
        except ShopError as e:
            heard(e)
            if item["state"] == "announced" and (e.status >= 500 or e.reason == "unsigned-answer" or (
                    not e.signed and not e.stranger and e.reason not in ("connectors-off", "device-clock"))):
                item.setdefault("lostAt", self.clock())           # it may have the file all the same
            if e.stranger:
                self._wait(item, None, "stranger")
            elif e.signed and e.reason == "unknown-slice" and item["state"] == "announced":
                item["state"] = "asking"                           # expired there, or forgotten: ask which
            elif e.signed and e.reason == "not-awaiting-file" and item["state"] == "announced":
                item["state"] = "asking"                           # it has the file, or is still taking it in
                self._wait(item, None, "busy")
            elif e.status == 422 and e.reason == "hash-mismatch" and item["hashRetries"] < MAX_HASH_RETRIES:
                item["hashRetries"] += 1                           # the bytes changed in flight: once more
            elif e.status == 429 or e.status >= 500 or e.reason in ("unsigned-answer", "connectors-off"):
                self._wait(item, e.retry_after, e.reason)
            elif e.status == 401 and e.reason in ("device-clock",):
                self._wait(item, 5, e.reason)
            elif not e.signed and e.status in (401, 403, 404, 421):
                # Not proved to be the shop's own answer, so its words are not kept either.
                self._wait(item, None, "unsigned-answer")
            else:
                item["state"], item["reason"] = "failed", e.reason
                if "lostAt" not in item:
                    item["sliceId"] = None                         # refused, so not there: nothing to ask about
        except OSError as e:
            heard(e)
            if item["state"] == "announced" and not isinstance(e, FileNotFoundError):
                item.setdefault("lostAt", self.clock())           # it may have arrived
            self._wait(item, None, "offline" if not isinstance(e, FileNotFoundError) else "file-gone")
            if isinstance(e, FileNotFoundError) and not os.path.exists(path):
                item["state"] = "failed"
        if item["state"] == "done":
            item["doneAt"] = self.clock()
        self._save(item)

    def drain(self, shop, limit: int = 20, **checks) -> List[dict]:
        """Steps until nothing is due (or `limit` steps): what the worker thread runs."""
        moved = []
        for _ in range(limit):
            item = self.step(shop, **checks)
            if item is None:
                break
            moved.append(item)
            if item["reason"] == "stranger":
                break                           # the others would go to the same stranger
        return moved
