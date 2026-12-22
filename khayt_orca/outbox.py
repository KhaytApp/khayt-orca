"""A send queue that survives OrcaSlicer quitting: export, then deliver when the Mac can take it.

Each item is a folder under the plugin's storage: `item.json` and a copy of the
file (Orca may delete its own export). `step()` moves one item one step on:

    new ──announce──► announced ──upload──► done
      ▲                   │
      └── slice expired ──┘   (the Mac forgot it: announce again)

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
from .transport import ShopError

BACKOFF = (10, 30, 60, 300, 900)
MAX_HASH_RETRIES = 1
GIVE_UP_AFTER = 7 * 24 * 3600
KEEP_COPY = 3 * 24 * 3600   # the local copy, after Khayt confirmed it has the file
KEEP_SENT = 50              # sent rows kept (the tab shows the last 20 items)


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
        tmp = path + ".tmp"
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
        self._save(item)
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
        for name in (os.path.basename(file), "item.json.tmp", "item.json"):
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
            if item["state"] in ("new", "announced") and item["reason"] == reason:
                self._held(item, False)
                item["nextAt"], item["tries"] = 0, 0
                self._save(item)

    # -- delivery -------------------------------------------------------------

    def due(self) -> Optional[dict]:
        now = self.clock()
        for item in self.items():
            if item["state"] in ("new", "announced") and max(item["nextAt"], self._broken.get(item["id"], (0, 0))[1]) <= now:
                return item
        return None

    def _held(self, item: dict, held: bool) -> None:
        """The shop switched "Accept files" off: its choice, so the 7 days stand still from
        the first answer that says so until the first one that does not."""
        if held:
            item.setdefault("heldAt", self.clock())
        elif "heldAt" in item:
            item["waitsFrom"] = item.get("waitsFrom", item["queuedAt"]) + self.clock() - item.pop("heldAt")

    def _wait(self, item: dict, seconds: Optional[int], reason: str) -> dict:
        self._held(item, reason == "connectors-off")
        item["tries"] += 1
        delay = seconds if seconds else BACKOFF[min(item["tries"] - 1, len(BACKOFF) - 1)]
        item["nextAt"] = self.clock() + delay
        item["reason"] = reason
        if "heldAt" not in item and self.clock() - item.get("waitsFrom", item["queuedAt"]) > GIVE_UP_AFTER:
            item["state"] = "failed"
            item["reason"] = "gave-up"
        return item

    def step(self, shop) -> Optional[dict]:
        """Move the next due item one step on. Returns it, or None when nothing is due.
        A step that ends in something unforeseen, or cannot be saved (a full disk), raises; that
        item then waits as well (in memory), so it is not repeated at once or in the others' way."""
        item = self.due()
        if item is None:
            return None
        try:
            self._step(item, shop)
        except Exception:
            times = self._broken.get(item["id"], (0, 0))[0]
            self._broken[item["id"]] = (times + 1, self.clock() + BACKOFF[min(times, len(BACKOFF) - 1)])
            raise
        self._broken.pop(item["id"], None)
        return item

    def _step(self, item: dict, shop) -> None:
        path = os.path.join(self._dir(item["id"]), item["file"])
        try:
            if item["state"] == "new":
                got = shop.announce(item["capture"])
                item["sliceId"] = got.get("sliceId")
                if got.get("duplicate") or got.get("state") == "in-inbox":
                    item["state"] = "done"
                else:
                    item["state"] = "announced"
                item["reason"], item["tries"] = None, 0   # progress: the next wait starts short
                self._held(item, False)
            else:
                shop.upload(item["sliceId"], path, item["capture"]["file"]["sha256"])
                item["state"] = "done"
                item["reason"] = None
        except ShopError as e:
            if e.status == 404 and e.reason == "unknown-slice":
                item["state"], item["sliceId"] = "new", None     # expired on the Mac: announce again
            elif e.status == 422 and e.reason == "hash-mismatch" and item["hashRetries"] < MAX_HASH_RETRIES:
                item["hashRetries"] += 1                           # the bytes changed in flight: once more
            elif e.status == 429 or e.status >= 500 or e.reason in ("unsigned-answer", "connectors-off"):
                self._wait(item, e.retry_after, e.reason)
            elif e.status == 401 and e.reason in ("device-clock",):
                self._wait(item, 5, e.reason)
            else:
                item["state"], item["reason"] = "failed", e.reason
        except OSError as e:
            self._wait(item, None, "offline" if not isinstance(e, FileNotFoundError) else "file-gone")
            if isinstance(e, FileNotFoundError) and not os.path.exists(path):
                item["state"] = "failed"
        if item["state"] == "done":
            item["doneAt"] = self.clock()
        self._save(item)

    def drain(self, shop, limit: int = 20) -> List[dict]:
        """Steps until nothing is due (or `limit` steps): what the worker thread runs."""
        moved = []
        for _ in range(limit):
            item = self.step(shop)
            if item is None:
                break
            moved.append(item)
        return moved
