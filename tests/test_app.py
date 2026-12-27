"""The plugin's controller: what the tab may show, sending, and losing the pairing."""

import dataclasses
import errno
import json
import os
import shutil
import subprocess
import pathlib
import stat
import sys
import tempfile
import time
import unittest

from khayt_orca import app, pairing, tab
from khayt_orca.transport import ShopError

PAIRED = pairing.Paired(base="http://192.0.2.20:3219", device_id="dev_FakePluginDevice01",
                        key=pairing.b64(bytes(32)), mac_identity="")


class FakeShop:
    def __init__(self, base, paired):
        self.calls = FakeShop.calls

    calls = []
    queue_answer = None

    def announce(self, capture):
        self.calls.append("announce")
        return {"sliceId": "S" * 16, "state": "awaiting-file"}

    def upload(self, slice_id, path, sha):
        self.calls.append("upload")
        return {"state": "in-inbox"}

    def queue(self, etag=None):
        self.calls.append("queue " + str(etag))
        if isinstance(FakeShop.queue_answer, BaseException):
            raise FakeShop.queue_answer
        return FakeShop.queue_answer

    def unpair(self):
        self.calls.append("unpair")

    self_answer = None

    def whoami(self):
        self.calls.append("self")
        if isinstance(FakeShop.self_answer, BaseException):
            raise FakeShop.self_answer
        return FakeShop.self_answer or {"scopes": []}

    slice_states = []

    def slice_state(self, slice_id):
        self.calls.append("state " + slice_id)
        r = FakeShop.slice_states.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        FakeShop.calls, FakeShop.queue_answer, FakeShop.slice_states = [], None, []
        FakeShop.self_answer = None
        self.c = app.Controller(os.path.join(self.tmp.name, "store"), shop_factory=FakeShop)
        self.c.paired = PAIRED
        self.c._save_paired(PAIRED)
        self.c._proved_for = PAIRED         # the shop has answered; Stranger, below, starts without
        # Windows' clock ticks every 15 ms: two exports in one tick would come in any order.
        last = [0.0]

        def later():
            last[0] = max(last[0] + 1e-4, time.time())
            return last[0]
        self.c.outbox.clock = later

    def tearDown(self):
        self.c.stop()
        self.tmp.cleanup()

    def test_the_language_choice_is_kept_beside_the_pairing(self):
        root = os.path.join(self.tmp.name, "store")
        self.assertEqual(self.c.view()["lang"], "auto", "nothing saved: Auto")
        self.assertTrue(self.c.set_lang("ar"))
        self.assertEqual(self.c.view()["lang"], "ar")
        self.assertEqual(app.read_lang(root), "ar")
        self.assertEqual(app.Controller(root, shop_factory=FakeShop).lang, "ar", "kept across a restart")
        self.assertIsNotNone(app.Controller(root, shop_factory=FakeShop).paired, "the pairing is untouched")
        for bad in ("fr", None, 3, "<b>", ["ar"]):
            self.assertFalse(self.c.set_lang(bad))
        self.assertEqual(app.read_lang(root), "ar", "a bad choice changes nothing")
        with open(os.path.join(root, app.SETTINGS_FILE), "w", encoding="utf-8") as f:
            f.write('{"lang": "klingon"}')
        self.assertEqual(app.read_lang(root), "auto")
        with open(os.path.join(root, app.SETTINGS_FILE), "w", encoding="utf-8") as f:
            f.write("[1, 2")
        self.assertEqual(app.read_lang(root), "auto", "unreadable: Auto")
        with open(os.path.join(root, app.SETTINGS_FILE), "w", encoding="utf-8") as f:
            f.write("[]")
        self.assertEqual(app.read_lang(root), "auto")
        self.assertEqual(app.read_lang(os.path.join(self.tmp.name, "nowhere")), "auto")

    def test_the_view_carries_only_allowlisted_fields(self):
        FakeShop.queue_answer = ({
            "v": 1, "shop": {"name": "Sample Print Shop"}, "inbox": {"waiting": 2},
            "jobs": [{"id": "J-1", "number": "J-1001", "stage": "printing", "machine": "U1-01", "file": None,
                      "title": "Keychains for Fatima", "clientName": "Fatima Alharbi"}],
            "machines": [{"id": "m_1", "name": "U1-01", "state": "active", "ip": "192.0.2.10"}],
        }, '"e1"')
        self.c.refresh_queue()
        v = self.c.view()
        self.assertEqual(v["shop"], "Sample Print Shop")
        self.assertEqual(v["jobs"], [{"number": "J-1001", "stage": "printing", "machine": "U1-01", "file": None}])
        self.assertEqual(v["machines"], [{"name": "U1-01", "state": "active"}])
        self.assertEqual(v["inboxWaiting"], 2)
        text = repr(v)
        for never in ("Fatima", "Keychains", "192.0.2.10", "clientName", "title"):
            self.assertNotIn(never, text)
        self.c.refresh_queue()
        self.assertEqual(FakeShop.calls[-1], 'queue "e1"', "asks with the ETag it has")

    def test_send_then_deliver(self):
        p = os.path.join(self.tmp.name, "Bracket_PLA.gcode")
        pathlib.Path(p).write_text("G28\n", encoding="utf-8", newline="\n")
        self.c.send(p, intent="quote")
        self.c.deliver()
        self.assertEqual(FakeShop.calls, ["announce", "upload"])
        row = self.c.view()["sent"][0]
        self.assertEqual(row.pop("id"), self.c.outbox.items()[0]["id"])
        self.assertEqual([row], [{"again": False, "remove": False, "sending": False, "cut": False, "maybe": False, "size": 4, "removing": False, "stuck": False, "file": "Bracket_PLA.gcode", "state": "done", "reason": None,
                                                  "shop": None}])

    def test_what_the_shop_did_with_a_sent_file_once_a_minute_until_settled(self):
        p = os.path.join(self.tmp.name, "Bracket_PLA.gcode")
        pathlib.Path(p).write_text("G28\n", encoding="utf-8", newline="\n")
        clock = [1_800_000_000.0]
        self.c.clock = lambda: clock[0]
        self.c.outbox.clock = self.c.clock
        self.c.send(p)
        self.c.deliver()
        FakeShop.slice_states = ["in-inbox", "left-inbox"]
        self.assertEqual(self.c.refresh_sent(), 1)
        self.assertEqual(self.c.view()["sent"][0]["shop"], "in-inbox")
        self.assertEqual(self.c.refresh_sent(), 0, "not again within the minute")
        clock[0] += 61
        self.assertEqual(self.c.refresh_sent(), 1)
        self.assertEqual(self.c.view()["sent"][0]["shop"], "left-inbox")
        clock[0] += 3600
        self.assertEqual(self.c.refresh_sent(), 0, "settled: never asked again")
        self.assertEqual([c for c in FakeShop.calls if c.startswith("state")], ["state " + "S" * 16] * 2)

    def test_the_same_bytes_twice_say_same_file_while_the_first_waits(self):
        # GUI check of 0.2.1 (Dec 17): two byte-identical exports, one inbox file in Khayt
        # (it dedupes on the SHA-256), yet the tab said "In the Khayt inbox" twice.
        clock = [1_800_000_000.0]
        self.c.clock = lambda: clock[0]
        self.c.outbox.clock = self.c.clock
        for name in ("Benchy_en.gcode", "Benchy_cost.gcode", "Other.gcode"):
            p = os.path.join(self.tmp.name, name)
            pathlib.Path(p).write_text("G28\n" if name != "Other.gcode" else "G28\nG1 X1\n", encoding="utf-8", newline="\n")
            self.c.send(p)
            clock[0] += 1
        self.c.deliver()
        sent = self.c.view()["sent"]
        self.assertNotIn("sameAs", sent[0])
        self.assertEqual(sent[1]["sameAs"], "Benchy_en.gcode")
        self.assertNotIn("sameAs", sent[2], "other bytes")
        # Once the shop took the first, the same bytes again are a new inbox file.
        self.c.outbox.mark(self.c.outbox.items()[0]["id"], macState="left-inbox")
        self.assertNotIn("sameAs", self.c.view()["sent"][1])

    # -- 0.2.3: a file belongs to the pairing it was exported under ----------------

    def _repair(self):
        """Pair again (a new device id): the same shop or another, the plugin can't tell."""
        other = pairing.Paired(base="http://192.0.2.21:3219", device_id="dev_FakePluginDevice02",
                               key=pairing.b64(bytes(32)), mac_identity="")
        self.c.paired = other
        self.c._save_paired(other)

    def _file(self, name, body="G28\n"):
        p = os.path.join(self.tmp.name, name)
        pathlib.Path(p).write_text(body, encoding="utf-8")
        return p

    def test_a_file_remembers_the_pairing_it_was_exported_under(self):
        self.c.send(self._file("A.gcode"))
        self.assertEqual(self.c.outbox.items()[0]["pairing"], PAIRED.device_id)

    def test_files_sent_under_an_earlier_pairing_are_not_asked_about(self):
        # 0.2.2 GUI re-check (Dec 17): after pairing again, older rows read "No longer in the
        # inbox", because the new pairing asked the shop and the shop answered 404.
        self.c.send(self._file("A.gcode"))
        self.c.deliver()
        self._repair()
        FakeShop.calls.clear()
        self.assertEqual(self.c.refresh_sent(), 0)
        self.assertEqual([c for c in FakeShop.calls if c.startswith("state")], [], "never asks the new pairing")
        self.assertEqual(self.c.view()["sent"][0]["shop"], "earlier-pairing")

    def test_files_from_before_023_keep_the_old_behaviour(self):
        self.c.send(self._file("A.gcode"))
        self.c.deliver()
        item = self.c.outbox.items()[0]
        item.pop("pairing")
        self.c.outbox._save(item)
        self._repair()
        FakeShop.slice_states = ["in-inbox"]
        self.assertEqual(self.c.refresh_sent(), 1, "no pairing on record: asked as before")
        self.assertEqual(self.c.view()["sent"][0]["shop"], "in-inbox")

    def test_a_waiting_file_never_goes_to_another_pairing(self):
        # Exported for shop A, still waiting when the user paired with shop B: never sent to B.
        self.c.send(self._file("ForShopA.gcode"))
        self._repair()
        FakeShop.calls.clear()
        self.c.deliver()
        self.assertEqual(FakeShop.calls, [], "nothing announced or uploaded")
        row = self.c.view()["sent"][0]
        self.assertEqual((row["state"], row["reason"]), ("failed", "earlier-pairing"))
        self.c.deliver()
        self.assertEqual(FakeShop.calls, [], "and not on a later round either")

    def test_a_half_sent_file_never_finishes_at_another_pairing(self):
        self.c.send(self._file("ForShopA.gcode"))
        item = self.c.outbox.items()[0]
        self.c.outbox.mark(item["id"], state="announced", sliceId="S" * 16)
        self._repair()
        FakeShop.calls.clear()
        self.c.deliver()
        self.assertEqual(FakeShop.calls, [])
        self.assertEqual(self.c.outbox.items()[0]["sliceId"], None)
        self.assertEqual(self.c.view()["sent"][0]["reason"], "earlier-pairing")

    def test_a_file_exported_while_unpaired_goes_to_the_first_pairing(self):
        self.c.paired = None
        self.c.send(self._file("A.gcode"))
        self.assertEqual(self.c.outbox.items()[0]["pairing"], "")
        self._repair()
        self.c.deliver()
        self.assertEqual(FakeShop.calls, ["self", "announce", "upload"])
        self.assertEqual(self.c.outbox.items()[0]["pairing"], "dev_FakePluginDevice02")

    def test_same_file_never_points_at_an_earlier_pairing(self):
        clock = [1_800_000_000.0]
        self.c.clock = lambda: clock[0]
        self.c.outbox.clock = self.c.clock
        self.c.send(self._file("Benchy_a.gcode"))
        self.c.deliver()
        clock[0] += 1
        self._repair()
        self.c.send(self._file("Benchy_b.gcode"))
        self.c.deliver()
        sent = self.c.view()["sent"]
        self.assertEqual(sent[0]["shop"], "earlier-pairing")
        self.assertNotIn("sameAs", sent[1], "not in this pairing's inbox")

    def test_a_slice_the_mac_forgot_is_gone_not_an_error(self):
        p = os.path.join(self.tmp.name, "Bracket_PLA.gcode")
        pathlib.Path(p).write_text("G28\n", encoding="utf-8", newline="\n")
        self.c.send(p)
        self.c.deliver()
        FakeShop.slice_states = [ShopError(404, "unknown-slice", body={})]
        self.c.refresh_sent()
        self.assertEqual(self.c.view()["sent"][0]["shop"], "gone")

    def test_a_signed_removal_forgets_the_key(self):
        FakeShop.queue_answer = ShopError(401, "device-revoked", body={"reason": "device-revoked"})
        self.c.refresh_queue()
        self.assertIsNone(self.c.paired)
        self.assertFalse(os.path.exists(os.path.join(self.c.root, app.PAIRED_FILE)))
        self.assertEqual(self.c.view()["problem"], "unpaired")
        self.assertEqual(app.Controller(self.c.root, shop_factory=FakeShop).paired, None, "and after a restart")

    def test_connectors_off_says_switched_off(self):
        # Both Khayt apps answer 403 {"reason":"connectors-off"} on every connector
        # route while the shop has "Accept files from slicers" off (Dev Hub, Dec 1).
        FakeShop.queue_answer = ShopError(403, "connectors-off")
        self.c.refresh_queue()
        self.assertEqual(self.c.view()["problem"], "khayt-switched-off")
        self.assertIsNotNone(self.c.paired, "still paired: switched off, not gone")

    def test_a_404_says_update_khayt(self):
        # A route that is not there at all is a Khayt too old for the plugin:
        # one that is merely switched off says connectors-off instead.
        FakeShop.queue_answer = ShopError(404, "error", body={})
        self.c.refresh_queue()
        self.assertEqual(self.c.view()["problem"], "khayt-too-old")
        self.assertIsNotNone(self.c.paired)

    def test_another_403_is_not_taken_for_switched_off(self):
        FakeShop.queue_answer = ShopError(403, "connector-only", body={})
        self.c.refresh_queue()
        self.assertEqual(self.c.view()["problem"], "connector-only")

    def test_the_tab_has_its_own_words_for_both_and_never_echoes_the_server(self):
        tab = open(os.path.join(os.path.dirname(app.__file__), "tab.py"), encoding="utf-8").read()
        for key in ("'khayt-switched-off'", "'khayt-too-old'", "'pair_connectors-off'", "'pair_http-404'"):
            self.assertEqual(tab.count(key), 2, "%s in English and Arabic" % key)
        self.assertNotIn("under Production", tab, "the server's English (each app's own place) is never shown")

    def test_updated_at_is_kept_when_a_refresh_fails(self):
        self.assertIsNone(self.c.view()["updatedAt"])
        FakeShop.queue_answer = ({"v": 1, "jobs": []}, "e1")
        self.c.refresh_queue()
        first = self.c.view()["updatedAt"]
        self.assertIsInstance(first, int)
        FakeShop.queue_answer = (None, "e1")          # 304: unchanged, still an answer
        self.c.refresh_queue()
        self.assertGreaterEqual(self.c.view()["updatedAt"], first)
        kept = self.c.view()["updatedAt"]
        FakeShop.queue_answer = OSError("no route")
        self.c.refresh_queue()
        v = self.c.view()
        self.assertEqual((v["problem"], v["updatedAt"]), ("offline", kept), "the tab shows the last good time, amber")

    def _exported(self):
        path = os.path.join(self.tmp.name, "a.gcode")
        pathlib.Path(path).write_text("G28\n", encoding="utf-8", newline="\n")
        return self.c.send(path)

    def test_files_held_while_switched_off_go_when_it_is_on_again(self):
        self._exported()
        off = ShopError(403, "connectors-off")
        shop = FakeShop("", PAIRED)
        shop.announce = lambda capture: (_ for _ in ()).throw(off)
        self.c.shop_factory = lambda base, paired: shop
        self.c.deliver()
        FakeShop.queue_answer = off
        self.c.refresh_queue()
        row = self.c.view()["sent"][0]
        self.assertEqual((row["state"], row["reason"]), ("new", "connectors-off"))
        self.assertEqual(self.c.deliver(), [], "waits")
        self.c.shop_factory = FakeShop
        FakeShop.queue_answer = ({}, None)
        self.c.refresh_queue()
        self.c.deliver()
        self.assertEqual(self.c.view()["sent"][0]["state"], "done")

    def test_the_worker_outlives_any_error(self):
        import contextlib
        import io
        import threading
        sent, said = threading.Event(), io.StringIO()
        self.c.refresh_queue = lambda: 1 / 0
        self.c.on_change = lambda: {}["the tab is gone"]
        deliver = self.c.deliver

        def once_broken():
            self.c.deliver = lambda: (deliver(), sent.set())
            self.c._wake.set()
            raise KeyError("odd answer from the shop")
        self.c.deliver = once_broken
        with contextlib.redirect_stderr(said):
            self._exported()                     # nor does a tab that is gone fail the export
            self.c.start()
            self.assertTrue(sent.wait(10))
            self.c.stop()
            self.c._worker.join(10)
        self.assertEqual(self.c.outbox.items()[0]["state"], "done")
        self.assertIn("KeyError", said.getvalue())
        self.assertNotIn("odd answer", said.getvalue(), "the kind only, never what it said")

    def test_refresh_always_answers_the_tab(self):
        import contextlib
        import io
        told = []
        self.c.on_change = lambda: told.append(1)
        self.c.refresh_queue = self.c.refresh_scopes = lambda: 1 / 0
        with contextlib.redirect_stderr(io.StringIO()):
            self.c.refresh_now()
        self.assertEqual(told, [1])

    # -- 0.2.4: change address, send again, the missing step

    def test_a_new_address_is_kept_only_once_khayt_proved_itself_there(self):
        old = self.c.paired
        for answer, why in ((ConnectionRefusedError(), "offline"),
                            (ShopError(200, "unsigned-answer"), "other"), (ShopError(500, "unsigned-answer"), "other"),
                            (ShopError(401, "device-unknown"), "other"), (ShopError(404, "refused"), "other"),
                            (ShopError(403, "connectors-off"), "switched-off"),
                            (ShopError(429, "rate"), "unsure"), (ShopError(401, "device-clock"), "unsure")):
            FakeShop.self_answer = answer
            self.assertEqual(self.c.move("http://192.0.2.35:3219"), why)
            self.assertIs(self.c.paired, old)
            self.assertEqual(self.c._load_paired(), old, "nothing saved")
        self.assertEqual(set(FakeShop.calls), {"self"}, "one question, never a file")
        FakeShop.self_answer = None
        self.assertIsNone(self.c.move("http://192.0.2.35:3219"))
        self.assertEqual(self.c.view()["address"], "192.0.2.35:3219")
        kept = self.c._load_paired()
        self.assertEqual((kept.base, kept.key, kept.device_id), ("http://192.0.2.35:3219", old.key, old.device_id))

    def test_files_waiting_for_the_old_address_go_at_once(self):
        p = os.path.join(self.tmp.name, "a.gcode")
        pathlib.Path(p).write_text("G28\n", encoding="utf-8", newline="\n")
        item = self.c.send(p)
        self.c.outbox.mark(item["id"], reason="offline", nextAt=time.time() + 900)
        self.assertEqual(self.c.deliver(), [])
        self.c.move("http://192.0.2.35:3219")
        self.c.deliver()
        self.assertEqual(self.c.outbox.items()[0]["state"], "done")

    def test_a_late_answer_from_the_old_address_does_not_unpair_the_new_one(self):
        class Slow(FakeShop):
            def queue(shop, etag=None):
                self.c.move("http://192.0.2.35:3219")        # saved while this one was on its way
                raise ShopError(401, "device-unknown")
        self.c.shop_factory = Slow
        self.c.refresh_queue()
        self.assertEqual(self.c.view()["address"], "192.0.2.35:3219")

    def test_send_again_shows_at_once_and_the_worker_sends(self):
        p = os.path.join(self.tmp.name, "a.gcode")
        pathlib.Path(p).write_text("G28\n", encoding="utf-8", newline="\n")
        item = self.c.send(p)
        self.c.outbox.mark(item["id"], state="failed", reason="inbox-full")
        row = self.c.view()["sent"][0]
        self.assertEqual((row["again"], row["state"]), (True, "failed"))
        self.c.send_again(item["id"])
        self.assertEqual(FakeShop.calls, [], "nothing on the tab's own thread")
        row = self.c.view()["sent"][0]
        self.assertEqual((row["again"], row["state"], row["reason"]), (False, "new", None))
        self.c.deliver()
        self.assertEqual(FakeShop.calls, ["announce", "upload"])
        self.assertEqual(self.c.view()["sent"][0]["state"], "done")
        self.c.outbox.mark(item["id"], state="failed", reason="inbox-full", pairing="dev_Another")
        self.assertFalse(self.c.view()["sent"][0]["again"], "exported for another shop")
        self.c.send_again(item["id"])
        self.c.send_again(["not", "an", "id"])
        self.c.deliver()
        self.assertEqual(FakeShop.calls, ["announce", "upload"])

    def test_the_missing_step_is_said_only_when_it_was_read(self):
        for read, said in ((None, False), (False, False), (True, True)):
            self.c.step_missing = read
            self.assertIs(self.c.view()["noStep"], said)
        self.c.paired = None
        self.assertIs(self.c.view()["noStep"], False)

    # -- review of 0.2.4 (Dec 22)

    def _export(self, name="a.gcode", text="G28\n"):
        p = os.path.join(self.tmp.name, name)
        pathlib.Path(p).write_text(text, encoding="utf-8", newline="\n")
        return self.c.send(p)

    def test_an_unsigned_no_such_file_does_not_settle_a_sent_one(self):
        self._export()
        self.c.deliver()
        FakeShop.slice_states = [ShopError(404, "unknown-slice")]
        self.c.refresh_sent()
        self.assertIsNone(self.c.view()["sent"][0]["shop"], "still in the inbox, as far as anyone knows")
        FakeShop.slice_states = ["left-inbox"]
        self.c.refresh_sent()
        self.assertEqual(self.c.view()["sent"][0]["shop"], "left-inbox", "and asked about again")

    def test_a_change_of_address_stops_the_round_and_nothing_more_goes_to_the_old_one(self):
        went, c = [], self.c

        class Shop(FakeShop):
            def __init__(shop, base, paired):
                shop.base, shop.calls = base, []

            def announce(shop, capture):
                went.append(shop.base)
                if len(went) == 1:
                    self.assertIsNone(c.move("http://192.0.2.35:3219"))     # saved while files go out
                return FakeShop.announce(shop, capture)

            def upload(shop, slice_id, path, sha):
                went.append(shop.base)
                return FakeShop.upload(shop, slice_id, path, sha)
        c.shop_factory = Shop
        for n in range(3):
            self._export("%d.gcode" % n, "G28\nG1 X%d\n" % n)
        c.deliver()
        self.assertEqual(went, [PAIRED.base], "what was under way, and no more")
        self.assertEqual({r["reason"] for r in c.view()["sent"]}, {None}, "the others were not touched")
        c.deliver()
        self.assertEqual(set(went[1:]), {"http://192.0.2.35:3219"})
        self.assertEqual({r["state"] for r in c.view()["sent"]}, {"done"})

    def test_an_answer_about_another_address_proves_nothing_here(self):
        old = self.c.paired
        self.c.move("http://192.0.2.35:3219")
        FakeShop.calls.clear()
        with self.assertRaises(ShopError):
            self.c._prove(old)
        self.assertEqual(FakeShop.calls, [])

    def test_a_second_orca_window_follows_a_new_pairing(self):
        import dataclasses
        other = app.Controller(self.c.root, shop_factory=FakeShop)
        fresh = dataclasses.replace(PAIRED, device_id="dev_PairedAgain000001")
        self.c._save_paired(fresh)                          # window 1 paired again
        self.c.paired = fresh
        p = os.path.join(self.tmp.name, "b.gcode")
        pathlib.Path(p).write_text("G28\n", encoding="utf-8", newline="\n")
        item = other.send(p)
        self.assertEqual(item["pairing"], fresh.device_id, "exported for the pairing there is now")
        other.deliver()
        self.assertEqual(self.c.view()["sent"][0]["state"], "done")
        self.c.forget_pairing()                             # and an unpairing
        other.refresh_queue()
        self.assertFalse(other.view()["paired"])

    def test_a_second_window_cannot_put_this_ones_files_aside_for_good(self):
        item = self._export()
        # A window still on the old pairing (0.2.4 before this fix) said so of a file of this one.
        self.c.outbox.mark(item["id"], state="failed", reason="earlier-pairing")
        row = self.c.view()["sent"][0]
        self.assertEqual((row["again"], row["reason"]), (True, "other"), "not another shop's")
        self.c.send_again(item["id"])
        self.c.deliver()
        self.assertEqual(self.c.view()["sent"][0]["state"], "done")

    def test_a_pairing_file_that_cannot_be_read_unpairs_nobody(self):
        path = os.path.join(self.c.root, app.PAIRED_FILE)
        pathlib.Path(path).write_text("{", encoding="utf-8")
        self.c.deliver()
        self.assertEqual(self.c.paired, PAIRED)

    def test_the_tab_never_shows_an_unsigned_reason(self):
        for e in (ShopError(404, "You have been hacked"), ShopError(403, "call 555"), ShopError(421, "refused")):
            FakeShop.queue_answer = e
            self.c.refresh_queue()
            self.assertEqual(self.c.view()["problem"], "unsigned-answer")
        self._export()
        shop = FakeShop("", PAIRED)
        shop.announce = lambda capture: (_ for _ in ()).throw(ShopError(403, "call 555"))
        self.c.shop_factory = lambda base, paired: shop
        self.c.deliver()
        self.assertEqual(self.c.view()["sent"][0]["reason"], "unsigned-answer")

    def test_same_file_is_said_only_beside_one_khayt_has(self):
        FakeShop.self_answer = ConnectionRefusedError()
        self.c._proved_for = None
        self._export("a.gcode")
        self._export("b.gcode")
        self.c.deliver()
        self.assertNotIn("sameAs", self.c.view()["sent"][1], "neither was sent")
        self.c.outbox.mark(self.c.outbox.items()[1]["id"], state="done")
        self.assertFalse(any("sameAs" in r for r in self.c.view()["sent"]))
        self.c.outbox.mark(self.c.outbox.items()[0]["id"], state="done")
        self.assertEqual(self.c.view()["sent"][1]["sameAs"], "a.gcode")

    def test_unpair_tells_the_mac_then_forgets(self):
        self.c.forget_pairing()
        self.assertEqual(FakeShop.calls, ["unpair"])
        self.assertIsNone(app.Controller(self.c.root, shop_factory=FakeShop).paired)

    def test_unpair_is_done_here_before_khayt_is_told(self):
        # With Khayt off, telling it can take half a minute to fail; the tab said nothing meanwhile.
        FakeShop.queue_answer = ConnectionRefusedError()
        self.c.refresh_queue()
        seen = []
        shop = FakeShop("", PAIRED)

        def unpair():
            seen.append((self.c.view()["paired"], os.path.exists(os.path.join(self.c.root, app.PAIRED_FILE))))
            raise ConnectionRefusedError()
        shop.unpair = unpair
        self.c.shop_factory = lambda base, paired: shop
        self.c.forget_pairing()
        self.assertEqual(seen, [(False, False)])
        self.assertEqual(self.c.view()["problem"], "not-told", "Khayt goes on listing this computer: said")

    def test_not_told_is_said_only_when_khayt_may_still_list_this_computer(self):
        shop = FakeShop("", PAIRED)
        self.c.shop_factory = lambda base, paired: shop
        for answer, said in ((None, None), (ShopError(401, "device-unknown", body={}), None),       # signed: gone already
                             (ShopError(401, "device-unknown"), "not-told"),                         # anyone could say that
                             (ShopError(403, "connectors-off", body={}), "not-told"),
                             (TimeoutError(), "not-told")):
            def unpair(a=answer):
                if a:
                    raise a
            shop.unpair = unpair
            self.c.paired = PAIRED
            self.c._save_paired(PAIRED)
            self.c.forget_pairing()
            self.assertEqual(self.c.view()["problem"], said, repr(answer))
        self.c.paired = PAIRED
        self.c._save_paired(PAIRED)
        self.c.forget_pairing(tell_the_mac=False)
        self.assertIsNone(self.c.view()["problem"], "the shop removed it itself")

    def test_remove_takes_a_file_off_at_once_and_it_is_never_sent(self):
        item = self._export("Bracket_PLA.gcode")
        self.assertTrue(self.c.view()["sent"][0]["remove"])
        self.c.remove(item["id"])
        self.assertEqual(os.listdir(self.c.outbox.root), [], "the copy and the row")
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, "Bracket_PLA.gcode")), "never the person's own file")
        self.c.deliver()
        self.assertEqual(FakeShop.calls, [])
        for junk in (None, 5, {}, "../..", "nobody"):
            self.c.remove(junk)

    def test_remove_works_while_unpaired_and_for_an_export_that_was_not_kept(self):
        item = self._export("Bracket_PLA.gcode")
        self.c.forget_pairing()
        with self.assertRaises(ValueError):
            self.c.send(os.path.join(self.tmp.name, "Bracket_PLA.gcode"), name="c.stl")
        self.assertEqual([(r["file"], r["remove"]) for r in self.c.view()["sent"]], [("Bracket_PLA.gcode", True), ("c.stl", True)])
        self.c.remove("lost:c.stl")
        self.c.remove(item["id"])
        self.assertEqual(self.c.view()["sent"], [])

    def test_a_file_another_window_is_uploading_asks_again_and_says_so(self):
        item = self._export("Bracket_PLA.gcode")
        other = app.Controller(self.c.root, shop_factory=FakeShop)
        other._proved_for = PAIRED
        shop, seen = FakeShop("", PAIRED), []

        def upload(*a):
            row = self.c.view()["sent"][0]
            seen.append((row["maybe"], row["cut"], row["sending"]))
            seen.append(self.c.remove(item["id"], warned=False))
            seen.append(len(self.c.view()["sent"]))
            seen.append(self.c.remove(item["id"], warned=True))
            return {"state": "in-inbox"}
        shop.upload = upload
        other.shop_factory = lambda base, paired: shop
        other.deliver()
        self.assertEqual(seen, [(True, False, False), False, 1, True])
        self.assertEqual(os.listdir(self.c.outbox.root), [], "nothing comes back, no mark is left")

    def test_the_uploading_mark_goes_when_the_end_is_known_and_stays_after_a_crash(self):
        item = self._export("Bracket_PLA.gcode")
        folder = os.path.join(self.c.outbox.root, item["id"])
        shop = FakeShop("", PAIRED)

        def dies(*a):
            raise KeyboardInterrupt()           # OrcaSlicer gone in the middle of it
        shop.upload = dies
        self.c.shop_factory = lambda base, paired: shop
        with self.assertRaises(KeyboardInterrupt):
            self.c.deliver()
        again = app.Controller(self.c.root, shop_factory=FakeShop)
        self.assertTrue(again.view()["sent"][0]["maybe"])
        again._proved_for = PAIRED
        again.deliver()
        self.assertEqual(again.view()["sent"][0]["state"], "done")
        self.assertEqual(sorted(os.listdir(folder)), ["Bracket_PLA.gcode", "item.json"])

    def test_an_export_while_not_paired_is_said(self):
        self.c.paired = None
        self.c.not_paired("a.gcode")
        row = self.c.view()["sent"][0]
        self.assertEqual((row["file"], row["state"], row["reason"], row["remove"]), ("a.gcode", "failed", "not-paired-then", True))
        self.c.remove(row["id"])
        self.assertEqual(self.c.view()["sent"], [])

    def test_a_pairing_that_cannot_be_read_at_the_start_is_read_later(self):
        real = app.read_paired
        app.read_paired = lambda root: None     # in use by another program, just now
        try:
            c = app.Controller(self.c.root, shop_factory=FakeShop)
        finally:
            app.read_paired = real
        self.assertFalse(c.view()["paired"])
        c.deliver()                             # the worker's next round
        self.assertEqual(c.paired, PAIRED)

    def test_the_proof_lasts_a_minute(self):
        now = [1000.0]
        self.c.clock = lambda: now[0]
        self.c._proved_for = None
        self._export()
        self.c.deliver()
        self.assertEqual(FakeShop.calls, ["self", "announce", "upload"])
        now[0] += app.PROOF_LASTS + 1
        self._export("b.gcode", "G29\n")
        FakeShop.calls.clear()
        self.c.deliver()
        self.assertEqual(FakeShop.calls, ["self", "announce", "upload"], "asked again before anything about the file")

    def test_what_was_held_goes_soon_after_a_restart(self):
        for reason in ("connectors-off", "stranger"):
            item = self._export(reason + ".gcode", reason)
            self.c.outbox.mark(item["id"], reason=reason, nextAt=time.time() + 900, heldAt=time.time())
        again = app.Controller(self.c.root, shop_factory=FakeShop)
        again.deliver()
        self.assertEqual([r["state"] for r in again.view()["sent"]], ["done", "done"])

    def test_a_full_disk_does_not_lose_that_the_reason_ended(self):
        self._export()
        self.c.outbox.hold("stranger")
        real, self.c._recovered = self.c.outbox._save, True

        def full(item):
            raise OSError(errno.ENOSPC, "No space left on device")
        self.c.outbox._save = full
        with self.assertRaises(OSError):
            self.c.deliver()
        self.c.outbox._save = real
        self.c.deliver()
        self.assertEqual(self.c.view()["sent"][0]["state"], "done")


    def test_a_copy_that_cannot_be_deleted_is_said_until_it_can(self):
        item, real = self._export(), self.c.outbox._remove
        self.c.outbox._remove = lambda path: None   # Windows, while another program reads it
        self.c.remove(item["id"])
        self.assertEqual([(r["stuck"], r["remove"]) for r in self.c.view()["sent"]], [(True, True)])
        self.c.outbox._remove = real
        self.c.remove(item["id"])
        self.assertEqual((self.c.view()["sent"], self.c.outbox.stuck), ([], set()))

    def test_a_removal_that_waits_for_the_upload_is_said(self):
        item, seen = self._export(), []

        def cut(shop, *a, **k):
            seen.append([r["removing"] for r in self.c.view()["sent"]])
            self.c.remove(item["id"])
            seen.append([r["removing"] for r in self.c.view()["sent"]])
            raise ConnectionResetError()
        real, FakeShop.upload = FakeShop.upload, cut
        try:
            self.c.deliver()
        finally:
            FakeShop.upload = real
        self.assertEqual(seen, [[False], [True]])
        self.assertEqual(self.c.view()["sent"], [])

    def test_a_file_khayt_has_cannot_be_removed(self):
        item = self._export("Bracket_PLA.gcode")
        self.c.deliver()
        self.assertFalse(self.c.view()["sent"][0]["remove"])
        self.c.remove(item["id"])
        self.assertEqual(self.c.view()["sent"][0]["state"], "done")

    def test_the_row_being_sent_says_so_and_a_cut_off_upload_is_known(self):
        self._export("Bracket_PLA.gcode")
        seen = []
        shop = FakeShop("", PAIRED)

        def upload(*a):
            seen.append([(r["sending"], r["cut"]) for r in self.c.view()["sent"]])
            raise ConnectionResetError()
        shop.upload = upload
        self.c.shop_factory = lambda base, paired: shop
        self.c.deliver()
        self.assertEqual(seen, [[(True, False)]])
        self.assertEqual([(r["sending"], r["cut"], r["reason"]) for r in self.c.view()["sent"]], [(False, True, "offline")])

    def test_twenty_rows_or_all_of_them(self):
        f = os.path.join(self.tmp.name, "p.gcode")
        pathlib.Path(f).write_text("G28\n", encoding="utf-8", newline="\n")
        for n in range(23):
            self.c.send(f, name=f"p{n}.gcode")
        v = self.c.view()
        self.assertEqual((len(v["sent"]), v["sent"][-1]["file"]), (20, "p22.gcode"))
        self.assertEqual(v["listed"], {"files": 23, "bytes": 23 * 4, "all": False, "more": True})
        self.c.show_all = True
        self.assertEqual((len(self.c.view()["sent"]), self.c.view()["listed"]["all"]), (23, True))

    def test_an_export_that_could_not_be_kept_is_said_in_the_tab(self):
        self.c.clock = self.c.outbox.clock
        f = os.path.join(self.tmp.name, "plate.gcode")
        pathlib.Path(f).write_text("G28\n", encoding="utf-8", newline="\n")
        self.c.send(f, name="before.gcode")
        real = self.c.outbox._save

        def full(item):
            raise OSError(errno.ENOSPC, "No space left on device")
        self.c.outbox._save = full
        with self.assertRaises(OSError):
            self.c.send(f, name="a.gcode")
        self.assertEqual(len(os.listdir(self.c.outbox.root)), 1, "no copy left behind without a row")
        self.c.outbox._save = real
        with self.assertRaises(OSError):
            self.c.send(f + ".gone", name="b.gcode")
        with self.assertRaises(ValueError):
            self.c.send(f, name="c.stl")
        self.c.send(f, name="after.gcode")
        rows = [(r["file"], r["state"], r["reason"], r["again"]) for r in self.c.view()["sent"]]
        self.assertEqual(rows, [("before.gcode", "new", None, False), ("a.gcode", "failed", "disk-full", False),
                                ("b.gcode", "failed", "not-kept", False), ("c.stl", "failed", "wrong-kind", False),
                                ("after.gcode", "new", None, False)])
        self.assertEqual(self.c.view()["waiting"], 2)
        self.c.send(f, name="a.gcode")
        self.assertEqual([r["state"] for r in self.c.view()["sent"] if r["file"] == "a.gcode"], ["new"], "exported again")

    def test_a_new_pairing_starts_without_the_last_shops_time(self):
        FakeShop.queue_answer = ({"jobs": []}, "e")
        self.c.refresh_queue()
        self.assertIsNotNone(self.c.view()["updatedAt"])
        self.c.forget_pairing()
        self.c.paired = dataclasses.replace(PAIRED, device_id="dev_AnotherShop")
        FakeShop.self_answer = ConnectionRefusedError()
        self.c.refresh_queue()
        v = self.c.view()
        self.assertEqual((v["problem"], v["updatedAt"]), ("offline", None), "this shop never answered")

    def test_a_late_failure_says_nothing_once_unpaired(self):
        def gone(etag=None):
            self.c.paired = None
            raise ConnectionRefusedError()
        shop = FakeShop("", PAIRED)
        shop.queue = gone
        self.c.shop_factory = lambda base, paired: shop
        self.c.refresh_queue()
        self.assertIsNone(self.c.view()["problem"])

    @unittest.skipIf(sys.platform == "win32", "POSIX file modes")
    def test_the_key_file_is_the_users_alone(self):
        mode = stat.S_IMODE(os.stat(os.path.join(self.c.root, app.PAIRED_FILE)).st_mode)
        self.assertEqual(mode, 0o600)

    def test_kept_across_a_restart(self):
        again = app.Controller(self.c.root, shop_factory=FakeShop)
        self.assertEqual(again.paired, PAIRED)


class DamagedPairing(unittest.TestCase):
    def test_a_damaged_pairing_is_no_pairing_and_the_tab_can_pair_again(self):
        good = PAIRED.to_json()
        for bad in ({"base": 5}, {"base": None}, {"base": ""}, {"base": "https://x"}, {"base": "http://h:port"},
                    {"key": 7}, {"deviceId": None}, []):
            with tempfile.TemporaryDirectory() as root:
                with open(os.path.join(root, app.PAIRED_FILE), "w", encoding="utf-8") as f:
                    json.dump({**good, **bad} if isinstance(bad, dict) else bad, f)
                c = app.Controller(root, shop_factory=FakeShop)
                c.allowed = set()
                view = c.view()
                self.assertEqual((view["paired"], view["problem"]), (False, None), bad)


class Stranger(unittest.TestCase):
    """The shop's address now belongs to another Khayt, which does not know this computer."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        FakeShop.calls, FakeShop.queue_answer, FakeShop.slice_states = [], ({}, None), []
        FakeShop.self_answer = ShopError(401, "device-unknown")
        self.addCleanup(setattr, FakeShop, "self_answer", None)
        self.now = 1_800_000_000.0
        self.c = self.start()
        self.c._save_paired(PAIRED)
        self.c.paired = self.c._load_paired()

    def start(self):
        return app.Controller(os.path.join(self.tmp.name, "store"), shop_factory=FakeShop, clock=lambda: self.now)

    def export(self):
        p = os.path.join(self.tmp.name, "a.gcode")
        pathlib.Path(p).write_text("G28\n", encoding="utf-8", newline="\n")
        return self.c.send(p)

    def test_nothing_but_the_empty_question_goes_there_and_nothing_is_lost(self):
        self.export()
        self.c.deliver()
        self.assertTrue(self.c.stranger)
        for _ in range(20):                                     # what the worker and the tab ask for
            self.now += 5
            self.c.deliver(), self.c.refresh_queue(), self.c.refresh_sent(), self.c.refresh_scopes(), self.c.ask_price(2)
        self.assertEqual(FakeShop.calls, ["self"], "asked once, not every few seconds")
        self.assertEqual(self.c._load_paired(), PAIRED, "an unsigned answer deletes no pairing")
        v = self.c.view()
        self.assertEqual((v["paired"], v["problem"], v["price"]), (True, "stranger", None))
        self.assertEqual([(r["state"], r["reason"], r["again"]) for r in v["sent"]], [("new", "stranger", False)])

    def test_the_shop_coming_back_is_noticed_and_the_file_goes(self):
        self.export()
        self.c.deliver()
        self.now += 30 * 24 * 3600                              # a month: the seven days stood still
        self.c.deliver()
        self.c.refresh_queue()
        self.assertEqual(FakeShop.calls, ["self", "self"])
        FakeShop.self_answer = None
        self.c.refresh_queue()
        self.assertTrue(self.c.stranger, "not asked again within five minutes")
        self.now += app.STRANGER_EVERY
        self.c.refresh_queue()
        self.assertFalse(self.c.stranger)
        self.assertIsNone(self.c.view()["problem"])
        self.c.deliver()
        self.assertEqual(self.c.view()["sent"][0]["state"], "done")

    def test_refresh_asks_at_once(self):
        self.c.refresh_queue()
        FakeShop.self_answer = None
        self.c.refresh_now()
        self.assertFalse(self.c.stranger)

    def test_change_address_sends_what_waited(self):
        self.export()
        self.c.deliver()
        FakeShop.self_answer = None
        self.assertIsNone(self.c.move("http://192.0.2.35:3219"))
        self.c.deliver()
        self.assertEqual(self.c.view()["sent"][0]["state"], "done")

    def test_unpair_forgets_the_key_and_tells_the_stranger_nothing(self):
        self.c.refresh_queue()
        self.c.forget_pairing()
        self.assertEqual(FakeShop.calls, ["self"])
        self.assertIsNone(self.c._load_paired())

    def test_files_that_waited_say_they_are_not_going_once_unpaired(self):
        self.export()
        self.export()
        self.assertEqual(self.c.view()["waiting"], 2)
        self.c.forget_pairing()
        v = self.c.view()
        self.assertEqual((v["waiting"], {r["reason"] for r in v["sent"]}), (0, {"earlier-pairing"}))

    def test_it_shows_up_in_the_middle_of_things(self):
        # The address changed hands while OrcaSlicer ran: the file's own request is refused.
        FakeShop.self_answer = None
        self.c.refresh_queue()
        shop = FakeShop("", PAIRED)
        shop.announce = lambda capture: (_ for _ in ()).throw(ShopError(401, "device-unknown"))
        self.c.shop_factory = lambda base, paired: shop
        self.export()
        self.export()
        self.c.deliver()
        self.assertTrue(self.c.stranger)
        self.assertEqual({(r["state"], r["reason"]) for r in self.c.view()["sent"]}, {("new", "stranger")})

    def test_the_notice_goes_when_the_address_goes_dark(self):
        self.export()
        self.c.deliver()
        self.now += app.STRANGER_EVERY
        FakeShop.self_answer = ConnectionRefusedError()
        self.c.refresh_queue()
        v = self.c.view()
        self.assertEqual(v["problem"], "offline", "nobody is there to not know us")
        self.c.deliver()
        self.assertEqual([(r["state"], r["reason"]) for r in self.c.view()["sent"]], [("new", "offline")])
        FakeShop.self_answer = None
        self.now += 900
        self.c.deliver()
        self.assertEqual(self.c.view()["sent"][0]["state"], "done")

    def test_the_proof_is_asked_again_after_the_shop_was_unreachable(self):
        FakeShop.self_answer, FakeShop.queue_answer = None, ConnectionRefusedError()
        self.c.refresh_queue()                                  # proved, then gone
        FakeShop.self_answer = ShopError(404, "refused")        # another program, or a Khayt with pairing off
        self.export()
        FakeShop.calls.clear()
        self.c.deliver()
        self.assertEqual(FakeShop.calls, ["self"])
        self.assertEqual(self.c.view()["sent"][0]["state"], "new", "waits, not failed")


class TabPage(unittest.TestCase):
    def test_the_page_writes_text_never_html(self):
        self.assertNotIn("innerHTML", tab.HTML)
        self.assertNotIn("insertAdjacentHTML", tab.HTML)
        self.assertNotIn("<script src", tab.HTML, "self-contained: no network of its own")
        self.assertIn("textContent", tab.HTML)
        self.assertNotIn("192.168.", tab.HTML)


@unittest.skipUnless(shutil.which("node"), "needs node")
class TabScript(unittest.TestCase):
    def test_the_page_runs_in_english_and_arabic(self):
        js = tab.HTML.split("<script>")[1].split("</script>")[0]
        out = subprocess.run(["node", str(pathlib.Path(__file__).parent / "tab_smoke.js")], input=js,
                             capture_output=True, text=True, encoding="utf-8", check=True,
                             env={**os.environ, "TZ": "UTC"}).stdout
        got = json.loads(out)
        self.assertEqual(got["en"]["first"], {"type": "ready"}, "the page asks for its data on load")
        self.assertEqual(got["en"]["dir"], "ltr")
        self.assertEqual(got["ar"]["dir"], "rtl")
        self.assertEqual(got["en"]["jobs"][0], "J-1001 | Bracket_PLA.gcode | U1-01 | Printing")
        # Figma page 20: a chip in the Mac's words, "—" for what is missing, a failed
        # send says why in words (never the code), and when the queue was last current.
        self.assertEqual(got["en"]["jobs"][1], "J-1003 | — | — | On Hold")
        self.assertEqual(got["en"]["chipClass"], "chip printing")
        self.assertEqual(got["en"]["sent"][1], "b.gcode | Not sent · not a G-code file")
        self.assertEqual(got["en"]["sent"][0], "c.gcode | Not sent · couldn't be sent")
        self.assertEqual(got["ar"]["sent"][1], "b.gcode | لم يُرسَل · ليس ملف G-code")
        self.assertEqual(got["ar"]["sent"][2], "a.gcode | أخذته الورشة")
        # The same bytes exported twice: Khayt keeps one inbox file, the row says so (Dec 17).
        self.assertEqual(got["en"]["sent"][3], "z.gcode | Same file as a.gcode, already in the inbox")
        self.assertEqual(got["ar"]["sent"][3], "z.gcode | مطابق لـ \u2066a.gcode\u2069، وهو في الصندوق بالفعل")
        # 0.2.3: a file belongs to the pairing it was exported under.
        self.assertEqual(got["en"]["sent"][4], "y.gcode | Sent under an earlier pairing")
        self.assertEqual(got["ar"]["sent"][4], "y.gcode | أُرسل في إقران سابق")
        self.assertEqual(got["en"]["sent"][5],
                         "x.gcode | Not sent: exported while paired with another shop. Export again to send it here.")
        self.assertEqual(got["ar"]["sent"][5],
                         "x.gcode | لم يُرسَل: صُدِّر أثناء الإقران بورشة أخرى. صدِّره مرة أخرى لإرساله إلى هنا.")
        # Exported while "Accept files from slicers" is off: held, and the row says so.
        self.assertEqual(got["en"]["sent"][6], "h.gcode | Waiting: Khayt is not taking files from slicers")
        self.assertEqual(got["ar"]["sent"][6], "h.gcode | بانتظار الإرسال: خيط لا يستقبل ملفات برامج التقطيع الآن")
        self.assertFalse(any("earlier-pairing" in r for lang in (got["en"], got["ar"]) for r in lang["sent"]))
        self.assertFalse(any("wrong-kind" in r or "weird-new-code" in r for lang in (got["en"], got["ar"]) for r in lang["sent"]))
        self.assertEqual(got["en"]["fresh"], "Sample Print Shop · updated 11:02")
        self.assertEqual(got["ar"]["fresh"], "Sample Print Shop · حُدّث 11:02")
        self.assertEqual(got["en"]["stale"]["text"], "Couldn't reach Khayt · showing 11:02")
        self.assertTrue(got["en"]["stale"]["freshShown"] and got["en"]["stale"]["shopHidden"],
                        "the amber line takes the shop line's place")
        self.assertIn('id="fresh" hidden', tab.HTML.replace('class="sub warn" ', ''))
        self.assertTrue(got["en"]["stale"]["problemHidden"], "the amber line says it; not twice")
        self.assertEqual(got["en"]["check"], "418 207")
        # Dec 10 and Dec 12 real runs: "N in the inbox" beside "no jobs" read as a contradiction.
        # With no jobs, one line says both; with jobs, the count stays in the heading.
        self.assertEqual(got["en"]["emptyQueue"], {
            "inbox": "", "jobs": ["No jobs yet. One file is in the inbox, waiting for the shop to make it a job."],
            "two": "", "twoJobs": ["No jobs yet. 2 files are in the inbox, waiting for the shop to make them jobs."],
            "twelve": ["No jobs yet. 12 files are in the inbox, waiting for the shop to make them jobs."],
            "none": ["", "No jobs in production yet."],
            "withJobs": "· 2 in the inbox, not yet jobs"})
        self.assertEqual(got["ar"]["emptyQueue"], {
            "inbox": "", "jobs": ["لا أعمال بعد. في الصندوق ملف واحد ينتظر أن تجعله الورشة عملًا."],
            "two": "", "twoJobs": ["لا أعمال بعد. في الصندوق ملفان ينتظران أن تجعلهما الورشة عملين."],
            "twelve": ["لا أعمال بعد. في الصندوق 12 ملفًا تنتظر أن تجعلها الورشة أعمالًا."],
            "none": ["", "لا أعمال قيد الإنتاج بعد."],
            "withJobs": "· في الصندوق 2، لم تصبح أعمالًا بعد"})
        self.assertEqual(got["ar"]["check"], "418 207")

    def test_the_check_number_reads_left_to_right_in_arabic(self):
        # Dec 1 2026 (the Mac's #2876): in an RTL page a spaced 6-digit check is a
        # paragraph whose groups swap, so "259 918" shows as "918 259" and a shop
        # comparing it with Khayt's sheet refuses a real pairing. The number's own
        # element is LTR whatever the page's direction, and nothing in the page's
        # script takes that away.
        import html.parser

        class Find(html.parser.HTMLParser):
            attrs = None

            def handle_starttag(self, tag, attrs):
                if dict(attrs).get("id") == "check":
                    Find.attrs = dict(attrs)
        Find().feed(tab.HTML)
        self.assertIsNotNone(Find.attrs, "the check element is in the panel")
        self.assertEqual(Find.attrs.get("dir"), "ltr")
        script = tab.HTML[tab.HTML.index("<script"):]
        self.assertNotRegex(script, r"\$\('check'\)\.(dir\b|setAttribute\(\s*'dir'|removeAttribute\(\s*'dir')")

    def test_the_price_card_in_arabic_as_drawn(self):
        # Figma 186:338 (AR): the stepper reads − 3 + as in English, and the figures are
        # in the page's font. A monospace font has no Arabic letters, so words like
        # «على التكلفة» in one came out unjoined (headless Chrome, Dec 9 2026).
        import html.parser

        class Find(html.parser.HTMLParser):
            stepper = None

            def handle_starttag(self, tag, attrs):
                if "stepper" in (dict(attrs).get("class") or "").split():
                    Find.stepper = dict(attrs)
        Find().feed(tab.HTML)
        self.assertEqual((Find.stepper or {}).get("dir"), "ltr")
        css = tab.HTML[:tab.HTML.index("</style>")]
        self.assertRegex(css, r"\[dir=rtl\] \.num,\[dir=rtl\] \.stepper span\{font-family:inherit")
        self.assertNotRegex(css, r"\.big\{[^}]*monospace", "the total is drawn in the page's font")

    def test_the_language_choice(self):
        # Figma page 20, L1–L3: Auto / English / العربية in the header, each named in itself.
        js = tab.HTML.split("<script>")[1].split("</script>")[0]
        got = json.loads(subprocess.run(["node", str(pathlib.Path(__file__).parent / "tab_smoke.js")], input=js,
                                        capture_output=True, text=True, encoding="utf-8", check=True,
                                        env={**os.environ, "TZ": "UTC"}).stdout)
        c = got["choose"]
        self.assertEqual(c["auto"]["options"], ["auto=Auto · English@en", "en=English@en", "ar=العربية@ar"])
        self.assertEqual((c["auto"]["dir"], c["auto"]["value"], c["auto"]["words"][0]), ("ltr", "auto", "Language"))
        # Choosing Arabic: the whole tab at once, and the plugin is told.
        self.assertEqual(c["chosen"]["posted"], [{"type": "lang", "lang": "ar"}])
        self.assertEqual((c["chosen"]["dir"], c["chosen"]["lang"], c["chosen"]["value"]), ("rtl", "ar", "ar"))
        self.assertEqual(c["chosen"]["words"], ["اللغة", "أرسل الملفات المقطّعة إلى صندوق ورشتك.", "قائمة أعمال الورشة"])
        self.assertEqual(c["chosen"]["chip"], "قيد الطباعة", "the queue redrawn in Arabic too")
        self.assertEqual(c["chosen"]["options"][0], "auto=تلقائي · English@ar", "Auto says what it follows")
        # A view sent before the plugin kept the choice does not flip it back.
        self.assertEqual(c["oldView"]["dir"], "rtl")
        self.assertEqual(c["kept"]["dir"], "rtl")
        # A choice from the plugin (another window, a restart) is followed; an unknown one is Auto.
        self.assertEqual((c["fromPlugin"]["dir"], c["fromPlugin"]["value"], c["fromPlugin"]["chip"]), ("ltr", "en", "Printing"))
        self.assertEqual((c["unknown"]["dir"], c["unknown"]["value"]), ("ltr", "auto"))
        # The page opens in the saved choice, whatever the system says.
        self.assertEqual(got["savedAr"]["dir"], "rtl")
        self.assertEqual(got["savedAr"]["jobs"][0], "J-1001 | Bracket_PLA.gcode | U1-01 | قيد الطباعة")
        self.assertEqual(got["savedEn"]["dir"], "ltr")
        self.assertEqual(got["savedEn"]["jobs"][0], "J-1001 | Bracket_PLA.gcode | U1-01 | Printing")

    def test_the_page_opens_in_the_saved_language(self):
        self.assertIn("const SAVED = 'ar';", tab.page("ar"))
        self.assertIn("const SAVED = 'auto';", tab.page("</script><script>alert(1)"), "only a known choice reaches the page")
        self.assertEqual(tab.page("auto"), tab.HTML)

    def test_the_price_card(self):
        # Figma page 20 (186:237 … 186:371), approved: only the Mac's figures, formatted.
        js = tab.HTML.split("<script>")[1].split("</script>")[0]
        out = subprocess.run(["node", str(pathlib.Path(__file__).parent / "tab_smoke.js")], input=js,
                             capture_output=True, text=True, encoding="utf-8", check=True,
                             env={**os.environ, "TZ": "UTC"}).stdout
        en, ar_raw = json.loads(out)["en"]["price"], json.loads(out)["ar"]["price"]
        # Arabic figures come wrapped in LTR isolates (U+2066…U+2069): checked below,
        # stripped here so the words read as drawn.
        # An amount never breaks over two lines (U+00A0 inside it); below it is read as a space.
        for words in (en, ar_raw):
            for state in ("on", "eur", "kwd"):
                self.assertNotIn(" ", words[state]["rows"][0].split(" | ")[1].split("]")[-1])
        spaces = lambda j: json.loads(json.dumps(j).replace("\\u00a0", " "))
        en, ar_raw = spaces(en), spaces(ar_raw)
        ar = json.loads(json.dumps(ar_raw).replace("\\u2066", "").replace("\\u2069", ""))
        # Khayt #3224: "3 × SAR 58.33" under SAR 175.00 would be a sum that is off; the
        # tab says "about … each" when Khayt says the unit is not exact.
        self.assertEqual(en["notExact"]["rows"][:2], ["Price | [Saudi riyal] 175.00", "about [Saudi riyal] 58.33 each · rounded to 5.00"])
        self.assertEqual(ar["notExact"]["rows"][1], "نحو [ريال سعودي] 58.33 للقطعة · مقرَّب إلى 5.00")
        # Dec 12 run: an older Khayt sends no unitExact; the tab still never shows a sum that is off.
        self.assertEqual(en["oldKhayt"]["rows"][:2], ["Price | [Saudi riyal] 173.65", "about [Saudi riyal] 86.83 each"])
        self.assertEqual(en["oldKhaytEven"]["rows"][:2], ["Price | [Saudi riyal] 173.66", "2 × [Saudi riyal] 86.83"])
        self.assertEqual(en["oldKhaytKwd"]["rows"][:2], ["Price | 0.300 KWD", "3 × 0.100 KWD"], "no float noise")
        # Every figure to the currency's own places (Khayt's places rule).
        self.assertEqual(en["kwd"]["rows"][:2], ["Price | 174.057 KWD", "3 × 58.019 KWD"])
        self.assertEqual(en["jpy"]["rows"][:2], ["Price | ¥ 174", "3 × ¥ 58"])
        self.assertEqual(ar_raw["asDrawn"]["rows"][3], "الإضافة على التكلفة | [ريال سعودي] 40.20 · \u206647.7%\u2069")
        self.assertEqual(ar_raw["negative"]["rows"][3], "الإضافة على التكلفةأقل من التكلفة | [ريال سعودي] \u22126.30 · \u2066\u22124.8%\u2069",
                         "a loss keeps its minus in front in Arabic")
        self.assertEqual(en["negative"]["rows"][3], "MarkupBelow cost | [Saudi riyal] \u22126.30 · \u22124.8%")
        # Figma page 20, M1 (534:325 … 534:1169): amounts read the same in both languages.
        for words, below in ((en, "Below cost"), (ar, "أقل من التكلفة")):
            got = {k: [r.split(" | ")[-1] for r in words[k]["rows"]] for k in ("eur", "eurLoss", "kwdLoss", "noLoss", "chf", "unknown")}
            self.assertEqual(got["eur"], ["€ 45.00", "€ 28.60", "€ 16.40 · 57.3%"])
            self.assertEqual(got["eurLoss"], ["€ 20.00", "€ 28.60", "\u2212€ 8.60 · \u221230.1%"])
            self.assertEqual(got["kwdLoss"][2], "\u22124.050 KWD · \u221280.2%")
            self.assertEqual(got["noLoss"][2], "$ 0.00 · 0.0%", "no minus before a zero")
            self.assertEqual(got["chf"], ["CHF 45.00", "3 × CHF 15.00"])
            self.assertEqual(got["unknown"], ["1,240.00 SEK"], "not in Khayt's list: the code, after the number")
            self.assertNotRegex(json.dumps(words, ensure_ascii=False), "SAR|ر\\.س|[\ufdfc\u20c0\u20c1]", "a riyal amount is always the drawn symbol")
            self.assertEqual(words["lossCls"], {"profit": ["num", None], "loss": ["num warn", "warn: " + below],
                                                "zero": ["num", None], "noAmount": ["num warn", "warn: " + below]},
                             "a loss is said in words and in the warning colour (M2)")
            piece = words["piece"]
            self.assertEqual((piece["cls"], piece["dir"], piece["svg"]["role"]), ("amt", "ltr", "img"))
            self.assertEqual((piece["svg"]["viewBox"], len(piece["paths"])), ("0 0 1124.14 1256.39", 2))
        # M3: "active" is no word, and never "Ready"; Khayt's own states win; two machines of one name say nothing.
        self.assertEqual(en["machines"], ["U1-01 | Printing", "U1-02", "X1C | Under service", "Old | Retired",
                                          "Twin", "Twin", "", "New | later-state"])
        self.assertEqual(ar["machines"][:4], ["U1-01 | قيد الطباعة", "U1-02", "X1C | تحت الصيانة", "Old | خارج الخدمة"])
        self.assertNotIn("\u2066", json.dumps(en, ensure_ascii=False), "English needs no isolates")
        self.assertTrue(en["off"]["hidden"], "off: no block at all, not a blank")
        # Before the first export (Figma page 20, P7): how to get a price; no figure, no stepper.
        self.assertEqual({k: en["export"][k] for k in ("hidden", "rows", "foot", "stepper", "qtyLabel")},
                         {"hidden": False, "rows": ["Export or send this plate's G-code to see its price."],
                          "foot": None, "stepper": True, "qtyLabel": True})
        self.assertEqual(ar["export"]["rows"], ["صدّر G-code هذه الصينية أو أرسله لترى سعرها."])
        self.assertFalse(en["afterExport"]["stepper"], "a price brings the stepper back")
        self.assertTrue(en["unpaired"])
        self.assertEqual(en["on"]["rows"], ["Price | [Saudi riyal] 124.50", "3 × [Saudi riyal] 41.50 · rounded"])
        self.assertEqual(en["on"]["foot"], "Priced by Khayt on the shop's computer · some rates assumed")
        self.assertEqual(en["on"]["qty"], "3")
        self.assertEqual(en["cost"]["rows"][2:], ["Cost | [Saudi riyal] 84.30", "Margin | 32.3% of price"])
        self.assertEqual(en["costAmount"]["rows"][3], "Margin | [Saudi riyal] 40.20 · 32.3% of price")
        self.assertNotIn("Markup", " ".join(en["costAmount"]["rows"]), "a share of the price is a margin")
        self.assertEqual(en["asDrawn"]["rows"], ["Price | [Saudi riyal] 124.50", "3 × [Saudi riyal] 41.50 · rounded to 0.50",
                                                 "Cost | [Saudi riyal] 84.30", "Markup | [Saudi riyal] 40.20 · 47.7%"],
                         "186:261 as drawn")
        self.assertEqual(ar["asDrawn"]["rows"], ["السعر | [ريال سعودي] 124.50", "3 × [ريال سعودي] 41.50 · مقرَّب إلى 0.50",
                                                 "التكلفة | [ريال سعودي] 84.30", "الإضافة على التكلفة | [ريال سعودي] 40.20 · 47.7%"],
                         "186:338 as drawn")
        self.assertEqual(en["one"]["rows"], ["Price | [Saudi riyal] 1,240.50"], "one piece, not rounded: no sub-line")
        self.assertEqual(en["one"]["foot"], "Priced by Khayt on the shop's computer")
        self.assertEqual(en["asking"]["rows"], ["Pricing…"])
        self.assertEqual(en["unreachable"]["rows"], ["Couldn't reach Khayt · no price shown | Retry"])
        # Khayt for Windows/Linux prices too (#10): the card never names the Mac.
        for lang in (en, ar):
            for state in lang.values():
                if isinstance(state, dict):
                    self.assertNotIn("Mac", json.dumps(state, ensure_ascii=False))
        self.assertIsNone(en["unreachable"]["foot"])
        self.assertEqual(en["noMaterial"]["rows"], ["Add a PETG spool in Khayt to price this"])
        self.assertEqual(en["retry"], {"posted": [{"type": "price-retry"}], "rows": ["Pricing…"]})
        # The stepper: the number moves at once, the Mac is asked once, 600 ms after the last click.
        self.assertEqual(en["stepping"], {"qty": "5", "rows": ["Pricing…"], "posted": 0, "kept": ["Pricing…"],
                                          "after": [{"type": "qty", "qty": 5}]})
        self.assertIn("600", tab.HTML)
        self.assertEqual(ar["on"]["rows"], ["السعر | [ريال سعودي] 124.50", "3 × [ريال سعودي] 41.50 · مقرَّب"])
        self.assertEqual(ar["on"]["foot"], "سعّره خيط على حاسوب الورشة · بعض المعدّلات مفترضة")
        self.assertEqual(ar["cost"]["rows"][2:], ["التكلفة | [ريال سعودي] 84.30", "الهامش | 32.3% من السعر"])
        self.assertEqual(ar["unreachable"]["rows"], ["تعذّر الوصول إلى خيط · لا يُعرض سعر | إعادة المحاولة"])
        for lang in (en, ar):
            self.assertFalse(any(c.isdigit() for r in lang["unreachable"]["rows"] for c in r),
                             "an unreachable Mac shows no number")

    def test_stage_and_machine_words_are_the_macs(self):
        # Copied from Khayt (renderer/locales/{en,ar}.js queue.*, Words.swift
        # mac.life_badge_*), so the queue reads the same in the tab as on the Mac.
        mac = {
            "en": {"pending": "Pending", "printing": "Printing", "post": "Post-Processing", "qc": "QC",
                   "on_hold": "On Hold", "service": "Under service", "retired": "Retired"},
            "ar": {"pending": "بانتظار", "printing": "قيد الطباعة", "post": "ما بعد الطباعة",
                   "qc": "مراقبة الجودة", "on_hold": "متوقف مؤقتاً", "service": "تحت الصيانة",
                   "retired": "خارج الخدمة"},
        }
        for lang, words in mac.items():
            block = tab.HTML.split("  " + lang + ": {")[1].split("\n  },")[0]
            for key, word in words.items():
                self.assertIn(key + ": '" + word + "'", block, lang + " " + key)

    def test_the_024_additions(self):
        # Figma page 20, S1 (474:277 / 474:363) and S2 (474:449 / 474:546).
        js = tab.HTML.split("<script>")[1].split("</script>")[0]
        out = json.loads(subprocess.run(["node", str(pathlib.Path(__file__).parent / "tab_smoke.js")], input=js,
                                        capture_output=True, text=True, encoding="utf-8", check=True,
                                        env={**os.environ, "TZ": "UTC"}).stdout)
        en, ar = out["en"]["new024"], out["ar"]["new024"]
        self.assertEqual(en["step"], {"unread": True, "there": True, "missing": False, "unpaired": True})
        self.assertEqual(en["sent"], ["a.gcode / Not sent · the shop's inbox is full | Send again",
                                      "b.gcode / Not sent · the shop may already have had this file | Send again"])
        self.assertEqual(ar["sent"][0], "a.gcode / لم يُرسَل · صندوق الورشة ممتلئ | أرسل مرة أخرى")
        self.assertEqual(en["pressed"], [{"type": "again", "id": "i1"}])
        self.assertEqual((en["version"], ar["version"]), ("Version 0.2.4", "الإصدار \u20660.2.4\u2069"))
        self.assertEqual(en["polled"], [{"type": "step"}], "looks at the preset only while paired and in view")
        for words, w, busy in ((en, "Refresh", "Refreshing…"), (ar, "تحديث", "جارٍ التحديث…")):
            back = {"text": w, "off": False}
            self.assertEqual(words["refresh"], {"posted": [{"type": "refresh"}], "pressed": {"text": busy, "off": True},
                                                "answered": back, "offline": back})
        s = en["stranger"]
        self.assertEqual((s["card"], s["below"], s["problem"]), (True, False, False), "said once, buttons once")
        self.assertEqual(s["rows"], ["c.gcode / Waiting: this Khayt doesn't know this computer"])
        self.assertEqual((s["unpair"], s["moveOpen"], s["after"]), ([{"type": "unpair"}], True, [True, False, False]))
        self.assertEqual((s["fresh"], ar["stranger"]["fresh"]),
                         ("Not connected to your shop · showing 11:02", "غير متصل بورشتك · المعروض من 11:02"))
        self.assertEqual(en["waits"][:6], ["d.gcode / Waiting: " + w for w in (
            "couldn't check that the answer came from your shop", "the shop's inbox is full",
            "couldn't check that the answer came from your shop", "this computer's clock and Khayt's don't match", "couldn't check that the answer came from your shop",
            "Khayt didn't take it yet, trying again")])
        for row in en["waits"][6:]:
            self.assertNotIn("Waiting:", row)
        self.assertEqual(ar["waits"][0], "d.gcode / بانتظار الإرسال: تعذّر التحقق من أن الرد من ورشتك")
        self.assertNotIn("متجر", js, "«متجر» is the online store in the Khayt apps; the shop is «ورشة»")
        # OrcaSlicer's own refusal is said even while the last good queue stays on screen.
        self.assertEqual(en["permission"], {"shown": True, "refresh": True,
            "text": "OrcaSlicer needs your OK to reach the computer running Khayt. Click Refresh, then allow it.",
            "rows": ["p.gcode / Waiting: OrcaSlicer needs your OK to reach Khayt"]})
        self.assertEqual(ar["permission"]["text"],
                         "يحتاج OrcaSlicer إلى موافقتك للوصول إلى الحاسوب الذي يعمل عليه خيط. اضغط «تحديث» ثم اسمح بذلك.")
        self.assertEqual(ar["permission"]["rows"], ["p.gcode / بانتظار الإرسال: يحتاج OrcaSlicer إلى موافقتك للوصول إلى خيط"])
        self.assertEqual(en["problems"], [
            "Khayt didn't answer. Check that it is open on the shop's computer.",
            "Couldn't check that the answer came from your shop. Nothing is sent until that can be checked.",
            "This Khayt cannot take files from OrcaSlicer. Update Khayt on the computer, then try again.",
            "Khayt couldn't answer just now, trying again.", "Khayt couldn't answer just now, trying again.",
            "Pairing didn't finish. Look at Khayt on the computer, then click Pair again.",
            "Khayt did not answer. Check the address and that Khayt is open, then click Pair again."])
        # Answered, but something is wrong: never "Couldn't reach Khayt", and what to do stays on screen.
        self.assertEqual(en["offNow"], {"fresh": "Not connected to your shop · showing 11:02", "shown": True, "text":
            "Khayt is not taking files from slicers right now. On the computer, turn on Accept files from slicers in Connected apps."})
        self.assertEqual(en["queueCard"], {"neverAnswered": False, "answered": True}, "no answer yet is not \"no jobs\"")
        self.assertEqual(en["notKept"], [
            "a.gcode / Not sent · this computer's disk is full. Make room, then export again | Remove",
            "b.gcode / Not sent · couldn't make a copy to send. Export again | Remove"])
        self.assertEqual(ar["notKept"][0], "a.gcode / لم يُرسَل · قرص هذا الجهاز ممتلئ. وفّر مساحة ثم صدِّره مرة أخرى | إزالة")
        self.assertEqual(en["notTold"], {"shown": True, "text": "Unpaired here, but Khayt couldn't be told. "
                                         "If this computer is still listed in its Connected apps, click Sign out… there."})
        self.assertIn("«تسجيل الخروج…»", ar["notTold"]["text"])
        p = en["pairing"]
        self.assertEqual(p["posted"], [{"type": "pair", "address": "192.0.2.20", "name": "OrcaSlicer"}], "Enter pairs, once")
        self.assertTrue(p["oldErrorGone"])
        self.assertEqual(p["why"], [
            "Khayt isn't waiting for a slicer. In Connected apps click Pair a slicer, then click Pair here within two minutes.",
            "Khayt is pairing another slicer. Try again in a minute.",
            "The pairing was declined in Khayt. If that was a mistake, click Pair again.",
            "Nobody approved this in Khayt in time. Click Pair a slicer there, then click Pair again."])
        self.assertEqual(ar["problems"][3], "لم يتمكّن خيط من الرد الآن، وستُعاد المحاولة.")
        u = en["unpair"]                    # asks first only while files wait (S4)
        self.assertEqual(u["words"][:2], ["One file is still waiting and won't be sent.", "2 files are still waiting and won't be sent."])
        self.assertEqual(ar["unpair"]["words"], ["ما زال ملف واحد بانتظار الإرسال، ولن يُرسَل.", "ما زال ملفان بانتظار الإرسال، ولن يُرسَلا.",
                                                 "ما زال 5 ملفات بانتظار الإرسال، ولن تُرسَل.", "ما زال 12 ملفًا بانتظار الإرسال، ولن تُرسَل."])
        self.assertEqual((u["shown"], u["before"], u["cancelled"], u["yes"]), (True, [], [True, 0], [True, [{"type": "unpair"}]]))
        self.assertEqual(ar["stranger"]["rows"], ["c.gcode / بانتظار الإرسال: خيط هذا لا يعرف هذا الجهاز"])
        m = en["move"]
        self.assertEqual(m["opened"], {"shown": True, "value": "192.0.2.20:3219", "why": None, "save": "Save", "busy": False})
        self.assertEqual(m["posted"], [{"type": "move", "address": "192.0.2.35:3219"}], "Save twice asks once")
        self.assertEqual(m["asking"]["save"], "Checking…")
        self.assertEqual(m["refused"], {"shown": True, "value": "192.0.2.35:3219", "save": "Save", "busy": False,
                                        "why": "That isn't the Khayt this computer is paired with. The old address is kept."})
        self.assertEqual(m["redrawn"], m["refused"], "a new view closes nothing and overwrites nothing")
        self.assertFalse(m["moved"]["shown"])
        self.assertEqual(ar["move"]["refused"]["why"], "هذا ليس خيط الذي اقترن به هذا الجهاز. بقي العنوان السابق.")

    def test_remove_and_show_all(self):
        # Figma page 20, R1–R3 (481:325, 481:481, 481:597) and their spec (481:733).
        js = tab.HTML.split("<script>")[1].split("</script>")[0]
        out = json.loads(subprocess.run(["node", str(pathlib.Path(__file__).parent / "tab_smoke.js")], input=js,
                                        capture_output=True, text=True, encoding="utf-8", check=True,
                                        env={**os.environ, "TZ": "UTC"}).stdout)
        en, ar = out["en"]["remove025"], out["ar"]["remove025"]
        self.assertEqual(en["rows"], [
            "test_cube.gcode|Not sent · the shop's inbox is full|18 MB|Send again|Remove",
            "Bracket_PLA.gcode|Waiting: this computer's clock and Khayt's don't match|9 MB|Remove",
            "Vase_tall.gcode|Waiting: the upload was cut off, trying again|64 MB|Remove",
            "Going.gcode|Sending…|2 MB",
            "Clip.gcode|In the Khayt inbox",
            "34 files · their copies here take 412 MB|Show all"])
        only = " Files in your own folders are not touched. If you never exported it, you'd have to slice it again."
        self.assertEqual(en["asks"], [
            "Remove test_cube.gcode?|This deletes only the copy kept here for sending (18 MB)." + only + "|Remove|Cancel",
            "Remove Bracket_PLA.gcode?|It won't be sent. This deletes only the copy kept here for sending (9 MB)." + only + "|Remove|Cancel",
            "Remove Vase_tall.gcode?|Your shop may already have this file. Check in Khayt.|"
            "It won't be sent again. This deletes only the copy kept here for sending (64 MB)." + only + "|Remove|Cancel"])
        self.assertIn("already gone, so this only takes the row off the list", en["gone"])
        self.assertEqual(en["open"], [1, 1, 1], "one question at a time")
        self.assertEqual(en["focus"], ["no:r1", "no:r2", "no:r3"], "Cancel has the focus")
        self.assertEqual(en["cancelled"], {"open": 0, "focus": "remove:r3", "posted": []})
        self.assertEqual(en["escaped"], 0)
        self.assertEqual(en["whileSending"], 1, "a question on screen stays while a try is under way")
        self.assertEqual(en["delivered"], {"open": 0, "row": "test_cube.gcode|In the Khayt inbox"})
        self.assertEqual(en["yes"], [{"type": "remove", "id": "r1", "warned": False}])
        self.assertIn("|Your shop may already have this file. Check in Khayt.|", en["asksAgain"])
        self.assertEqual(en["all"], [{"type": "all", "on": True}, {"type": "all", "on": False}])
        self.assertEqual(en["after"], [
            "test_cube.gcode|Not sent · the shop's inbox is full|18 MB|"
            "Not removed: the copy kept here couldn't be deleted, so the file stays in the list. Try again in a moment|Send again|Remove",
            "Going.gcode|Sending…|2 MB|Will be removed once sending ends, unless Khayt has it by then",
            "Bracket_PLA.gcode|Waiting: this computer's clock and Khayt's don't match|9 MB|"
            "Not removed: the copy kept here couldn't be deleted, so the file may still be sent. Try again in a moment|Remove"])
        self.assertIn("سيُزال عند انتهاء الإرسال، ما لم يكن قد وصل إلى خيط", ar["after"][1])
        self.assertIn("النسخة المحفوظة هنا، لذلك قد يُرسَل. حاول", ar["after"][2])
        self.assertIn("النسخة المحفوظة هنا، لذلك يبقى في القائمة. حاول", ar["after"][0])
        self.assertIn("|لن يُرسَل مرة أخرى. ", ar["asks"][2])
        self.assertEqual(en["foot"], ["34 files · their copies here take 412 MB|Show fewer", "One file · its copy here takes 1 KB",
                                      "2 files · their copies here take 1.2 GB", "3 files", None])
        self.assertEqual(ar["foot"][0], "34 ملفًا · تشغل نسخها هنا \u2066412\u2069 ميغابايت|عرض أقل")
        self.assertEqual(ar["foot"][1:4], ["ملف واحد · تشغل نسخته هنا \u20661\u2069 كيلوبايت",
                                           "ملفان · تشغل نسختاهما هنا \u20661.2\u2069 غيغابايت", "3 ملفات"])
        self.assertTrue(ar["asks"][0].startswith("إزالة \u2066test_cube.gcode\u2069؟|"))
        self.assertTrue(ar["asks"][0].endswith("|إزالة|رجوع"))

    def test_the_step_named_in_the_notice_is_the_one_orca_lists(self):
        with open(os.path.join(os.path.dirname(app.__file__), "plugin.py"), encoding="utf-8") as f:
            name = f.read().split('\nSTEP = "')[1].split('"')[0]
        self.assertIn("const STEP_NAME = '" + name + "';", tab.HTML)
        self.assertIn("“" + name + "”", tab.HTML)

    def test_every_english_word_has_an_arabic_one(self):
        # Dec 10 Arabic run: new strings (the queue's "not yet a job", "about … each") must
        # never fall back to nothing in Arabic. Same keys, nested, and the same kind (text or
        # a function), so a word added in English alone fails here.
        js = tab.HTML.split("<script>")[1].split("</script>")[0]
        words = js[js.index("const STEP_NAME = "):js.index("\n};\n", js.index("const WORDS = ")) + 3]
        probe = words + """
const shape = (o) => Object.fromEntries(Object.keys(o).sort().map((k) => [k, typeof o[k] === 'object' ? shape(o[k]) : typeof o[k]]));
process.stdout.write(JSON.stringify({en: shape(WORDS.en), ar: shape(WORDS.ar)}));"""
        got = json.loads(subprocess.run(["node", "-e", probe], capture_output=True, text=True,
                                        encoding="utf-8", check=True).stdout)
        self.assertEqual(got["ar"], got["en"])

    def test_the_example_address_is_the_one_khayt_shows(self):
        # Dec 12 run: the field's example said :8765, the hint :3219. Both Khayt apps listen on
        # 3219 by default (desktop lib/lan-server.js, Mac LanServer.swift / OnlinePane.swift).
        import re
        ports = set(re.findall(r"192\.0\.2\.20:(\d+)", tab.HTML))
        self.assertEqual(ports, {"3219"})

    def test_arabic_never_spells_khayt_in_latin(self):
        # Turki's ruling (Nov 10): in Arabic the name is خيط; the Mac's button is «إقران برنامج تقطيع».
        ar = tab.HTML.split("  ar: {")[1].split("\n};")[0]       # the Arabic words, to the end of WORDS
        self.assertNotIn("Khayt", ar)
        self.assertNotIn("اقتران", ar, "the Mac's word is إقران")
        self.assertIn("إقران برنامج تقطيع", ar)
