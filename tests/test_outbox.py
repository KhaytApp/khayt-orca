"""The outbox delivers once, waits when the Mac says wait, and never loses an export."""

import os
import pathlib
import tempfile
import unittest

from khayt_orca.outbox import Outbox
from khayt_orca.transport import ShopError


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


class FakeShop:
    """Answers from a script: each call pops the next reply (or raises it)."""

    def __init__(self, announce=(), upload=(), state=()):
        self.announces, self.uploads, self.states = list(announce), list(upload), list(state)
        self.calls = []

    def _next(self, q, what):
        self.calls.append(what)
        r = q.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r

    def announce(self, capture):
        return self._next(self.announces, "announce")

    def upload(self, slice_id, path, sha256):
        assert os.path.exists(path)
        return self._next(self.uploads, "upload " + slice_id)

    def slice_state(self, slice_id):
        return self._next(self.states, "state " + slice_id)


class OutboxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = Clock()
        self.box = Outbox(os.path.join(self.tmp.name, "outbox"), clock=self.clock)
        self.export = os.path.join(self.tmp.name, "Bracket_PLA.gcode")
        pathlib.Path(self.export).write_text("; total layers count = 3\nG28\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_announce_then_upload_then_done_and_the_export_can_go(self):
        item = self.box.add(self.export, intent="quote")
        os.remove(self.export)  # Orca cleans up its export; the outbox kept a copy
        shop = FakeShop(announce=[{"sliceId": "S" * 16, "state": "awaiting-file"}],
                        upload=[{"sliceId": "S" * 16, "state": "in-inbox"}])
        moved = self.box.drain(shop)
        self.assertEqual([m["state"] for m in moved], ["announced", "done"])
        self.assertEqual(shop.calls, ["announce", "upload " + "S" * 16])
        self.assertEqual(self.box.items()[0]["capture"]["layers"], 3)
        self.assertIsNone(self.box.step(shop), "nothing more is due")
        self.assertEqual(item["capture"]["intent"], "quote")

    def test_already_in_the_inbox_is_done_without_an_upload(self):
        self.box.add(self.export)
        shop = FakeShop(announce=[{"sliceId": "S" * 16, "state": "in-inbox", "duplicate": True}])
        self.assertEqual(self.box.drain(shop)[0]["state"], "done")
        self.assertEqual(shop.calls, ["announce"])

    def test_busy_and_rate_limited_wait_then_deliver(self):
        self.box.add(self.export)
        shop = FakeShop(announce=[ShopError(429, "rate", retry_after=120), {"sliceId": "S" * 16}],
                        upload=[ShopError(503, "busy"), {"state": "in-inbox"}])
        self.assertEqual(self.box.drain(shop)[0]["reason"], "rate")
        self.assertIsNone(self.box.step(shop), "waits the Retry-After")
        self.clock.t += 121
        self.assertEqual(self.box.step(shop)["state"], "announced")
        self.assertEqual(self.box.step(shop)["reason"], "busy")
        self.clock.t += 10
        self.assertEqual(self.box.step(shop)["state"], "done")

    def test_an_expired_slice_is_announced_again(self):
        self.box.add(self.export)
        shop = FakeShop(announce=[{"sliceId": "A" * 16}, {"sliceId": "B" * 16}],
                        upload=[ShopError(404, "unknown-slice", body={}), {"state": "in-inbox"}], state=["expired"])
        self.box.drain(shop)
        self.assertEqual(shop.calls, ["announce", "upload " + "A" * 16, "state " + "A" * 16,
                                      "announce", "upload " + "B" * 16])
        self.assertEqual(self.box.items()[0]["state"], "done")

    def test_hash_mismatch_retried_once_then_failed(self):
        self.box.add(self.export)
        shop = FakeShop(announce=[{"sliceId": "S" * 16}],
                        upload=[ShopError(422, "hash-mismatch", body={}), ShopError(422, "hash-mismatch", body={})])
        self.box.drain(shop)
        item = self.box.items()[0]
        self.assertEqual((item["state"], item["reason"]), ("failed", "hash-mismatch"))

    # -- "Send again" and the answers that got lost

    def failed(self, **fields):
        item = self.box.add(self.export)
        self.box.mark(item["id"], state="failed", **fields)
        return item["id"]

    def test_an_upload_whose_answer_was_lost_is_not_sent_twice(self):
        # Khayt filed it, the answer never came: the next try gets 409 not-awaiting-file.
        self.box.add(self.export)
        shop = FakeShop(announce=[{"sliceId": "S" * 16}],
                        upload=[ConnectionResetError(), ShopError(409, "not-awaiting-file", body={})], state=["left-inbox"])
        self.box.drain(shop)
        self.clock.t += 10
        self.assertEqual(self.box.step(shop)["state"], "asking")
        self.assertIsNone(self.box.step(shop), "it may still be taking the file in: not asked at once")
        self.clock.t += 60
        item = self.box.step(shop)
        self.assertEqual((item["state"], item["macState"]), ("done", "left-inbox"))
        self.assertEqual(shop.calls.count("announce"), 1)

    def test_send_again_asks_about_the_same_id_first(self):
        for state, then in (("in-inbox", []), ("left-inbox", []), ("awaiting-file", ["upload " + "S" * 16]),
                            ("expired", ["announce", "upload " + "N" * 16])):
            with self.subTest(state):
                item_id = self.failed(reason="gave-up", sliceId="S" * 16, lostAt=self.clock.t)
                self.assertTrue(self.box.again(item_id))
                shop = FakeShop(announce=[{"sliceId": "N" * 16}], upload=[{"state": "in-inbox"}], state=[state])
                self.box.drain(shop)
                self.assertEqual(shop.calls, ["state " + "S" * 16] + then)
                self.assertEqual({i["state"] for i in self.box.items()}, {"done"})

    def test_khayt_never_gave_it_an_id_so_it_is_simply_announced(self):
        item_id = self.failed(reason="inbox-full")
        self.assertTrue(self.box.again(item_id))
        shop = FakeShop(announce=[ShopError(409, "inbox-full"), {"sliceId": "S" * 16}], upload=[{"state": "in-inbox"}])
        self.box.drain(shop)
        self.assertEqual(self.box.items()[0]["reason"], "inbox-full", "still full: it says so again")
        self.assertTrue(self.box.again(item_id))
        self.box.drain(shop)
        self.assertEqual(self.box.items()[0]["state"], "done")

    def test_when_khayt_has_forgotten_the_id_the_row_says_so_before_it_is_sent(self):
        day = 24 * 3600
        item_id = self.failed(reason="gave-up", sliceId="S" * 16, lostAt=self.clock.t - 8 * day)
        self.box.again(item_id)
        shop = FakeShop(state=[ShopError(404, "unknown-slice", body={})])
        self.box.drain(shop)
        item = self.box.items()[0]
        self.assertEqual((item["state"], item["reason"]), ("failed", "maybe-there"))
        self.assertEqual(shop.calls, ["state " + "S" * 16], "nothing sent yet")
        self.assertTrue(self.box.again(item_id), "pressed again, knowing it")
        shop = FakeShop(announce=[{"sliceId": "N" * 16}], upload=[{"state": "in-inbox"}])
        self.box.drain(shop)
        self.assertEqual(shop.calls, ["announce", "upload " + "N" * 16])
        # Given up on by 0.2.3, which kept no note of a lost answer: the same warning.
        old = self.failed(reason="gave-up", sliceId="S" * 16, queuedAt=self.clock.t - 9 * day)
        self.box.again(old)
        self.box.drain(FakeShop(state=[ShopError(404, "unknown-slice", body={})]))
        self.assertEqual([i["reason"] for i in self.box.items() if i["id"] == old], ["maybe-there"])
        self.box.forget(old, "Bracket_PLA.gcode")
        # Refused outright: Khayt does not have it, however old, so there is no warning.
        self.box.forget(item_id, "Bracket_PLA.gcode")
        item_id = self.box.add(self.export)["id"]
        self.box.drain(FakeShop(announce=[{"sliceId": "S" * 16}], upload=[ShopError(422, "hash-mismatch", body={})] * 2))
        self.clock.t += 9 * day
        self.assertTrue(self.box.again(item_id))
        shop = FakeShop(announce=[{"sliceId": "N" * 16}], upload=[{"state": "in-inbox"}])
        self.box.drain(shop)
        self.assertEqual(shop.calls, ["announce", "upload " + "N" * 16])
        # Lost less than a week ago, Khayt would still know the file had it arrived.
        item_id = self.failed(reason="gave-up", sliceId="S" * 16, lostAt=self.clock.t - 2 * day)
        self.box.again(item_id)
        shop = FakeShop(announce=[{"sliceId": "N" * 16}], upload=[{"state": "in-inbox"}],
                        state=[ShopError(404, "unknown-slice", body={})])
        self.box.drain(shop)
        self.assertEqual(shop.calls, ["state " + "S" * 16, "announce", "upload " + "N" * 16])

    def test_send_again_starts_a_new_week_and_only_where_it_can_help(self):
        item_id = self.failed(reason="gave-up")
        self.clock.t += 30 * 24 * 3600
        self.box.again(item_id)
        self.assertEqual(self.box.step(FakeShop(announce=[OSError()]))["state"], "new")
        for reason in ("wrong-kind", "too-large", "file-gone", "device-revoked"):
            self.assertFalse(self.box.again(self.failed(reason=reason)), reason)
        item_id = self.failed(reason="gave-up")
        os.remove(os.path.join(self.box.root, item_id, "Bracket_PLA.gcode"))
        self.assertFalse(self.box.again(item_id), "its copy is gone")
        self.assertFalse(self.box.again("no-such-item"))

    def test_a_refusal_it_cannot_fix_fails_with_the_reason(self):
        self.box.add(self.export)
        shop = FakeShop(announce=[ShopError(422, "wrong-kind")])
        self.box.drain(shop)
        self.assertEqual(self.box.items()[0]["reason"], "wrong-kind")
        self.assertEqual(self.box.items()[0]["state"], "failed")

    def test_offline_backs_off_and_survives_a_restart(self):
        self.box.add(self.export)
        shop = FakeShop(announce=[ConnectionRefusedError()])
        self.box.drain(shop)
        again = Outbox(self.box.root, clock=self.clock)  # Orca restarted
        item = again.items()[0]
        self.assertEqual((item["state"], item["reason"]), ("new", "offline"))
        self.assertIsNone(again.due())
        self.clock.t += 10
        self.assertIsNotNone(again.due())

    def test_switched_off_holds_the_file_until_it_is_on_again(self):
        self.box.add(self.export)
        shop = FakeShop(announce=[ShopError(403, "connectors-off")] * 5 + [{"sliceId": "S" * 16}],
                        upload=[ShopError(403, "connectors-off"), {"state": "in-inbox"}])
        for _ in range(5):
            self.assertEqual(self.box.step(shop)["state"], "new")
            self.clock.t += 901
        self.assertEqual(self.box.step(shop)["state"], "announced")
        self.assertEqual(self.box.step(shop)["state"], "announced", "held half way too")
        self.assertIsNone(self.box.due())
        self.box.hurry("offline")
        self.assertIsNone(self.box.due(), "another reason: still waiting")
        self.box.hurry("connectors-off")
        self.assertEqual(self.box.step(shop)["state"], "done")

    def test_the_seven_days_stand_still_while_the_shop_has_it_switched_off(self):
        day = 24 * 3600
        self.box.add(self.export)
        off = ShopError(403, "connectors-off")
        self.box.step(FakeShop(announce=[OSError()]))
        self.clock.t += 6 * day                                  # six days without an answer count
        self.box.step(FakeShop(announce=[off]))
        for _ in range(30):                                      # a month switched off does not
            self.clock.t += day
            self.assertEqual(self.box.step(FakeShop(announce=[off]))["state"], "new")
        self.box.hurry("connectors-off")
        self.assertEqual(self.box.step(FakeShop(announce=[OSError()]))["state"], "new")
        self.clock.t += day - 60
        self.assertEqual(self.box.step(FakeShop(announce=[OSError()]))["state"], "new", "not seven days yet")
        self.clock.t += 3600
        gone = self.box.step(FakeShop(announce=[OSError()]))
        self.assertEqual((gone["state"], gone["reason"]), ("failed", "gave-up"))

    def test_an_unsigned_refusal_waits_and_a_signed_one_fails(self):
        self.box.add(self.export)
        for status, reason in ((404, "refused"), (403, "connector-only"), (404, "unknown-slice")):
            self.assertEqual(self.box.step(FakeShop(announce=[ShopError(status, reason)]))["state"], "new")
            self.clock.t += 3600
        signed = ShopError(403, "connector-only", body={"reason": "connector-only"})
        self.assertEqual(self.box.step(FakeShop(announce=[signed]))["state"], "failed")

    def test_an_unsigned_no_such_file_is_not_believed(self):
        # Review of 0.2.4, M1: anyone on the Wi-Fi could answer 404 unknown-slice, and the file
        # was announced and sent a second time.
        self.box.add(self.export)
        forged = ShopError(404, "unknown-slice")
        shop = FakeShop(announce=[{"sliceId": "S" * 16, "state": "awaiting-file"}], upload=[forged])
        self.box.drain(shop)
        item = self.box.items()[0]
        self.assertEqual((item["state"], item["sliceId"], item["reason"]), ("announced", "S" * 16, "unsigned-answer"))
        self.box.mark(item["id"], state="asking", nextAt=0)
        self.box.drain(FakeShop(state=[forged]))
        item = self.box.items()[0]
        self.assertEqual((item["state"], item["sliceId"], item["reason"]), ("asking", "S" * 16, "unsigned-answer"))
        self.box.mark(item["id"], state="announced", nextAt=0)
        self.box.drain(FakeShop(upload=[ShopError(404, "not-awaiting-file")]))
        self.assertEqual(self.box.items()[0]["state"], "announced")
        self.clock.t += 900
        self.box.drain(FakeShop(upload=[{"state": "in-inbox"}]))
        self.assertEqual(self.box.items()[0]["state"], "done", "one announcement, one file")

    def test_a_server_error_waits(self):
        self.box.add(self.export)
        self.box.drain(FakeShop(announce=[ShopError(500, "error")]))
        self.assertEqual(self.box.items()[0]["state"], "new")

    def _copy(self, item):
        return os.path.join(self.box.root, item["id"], item["file"])

    def test_a_copy_goes_three_days_after_khayt_has_the_file_and_never_before(self):
        sent = self.box.add(self.export)
        self.box.drain(FakeShop(announce=[{"sliceId": "S" * 16}], upload=[{}]))
        refused = self.box.add(self.export)
        self.box.drain(FakeShop(announce=[ShopError(422, "wrong-kind")]))
        waiting = self.box.add(self.export)
        self.clock.t += 3 * 24 * 3600
        self.box.tidy()
        self.assertTrue(os.path.exists(self._copy(sent)), "kept for three days")
        self.clock.t += 60 * 24 * 3600
        self.box.tidy()
        self.assertFalse(os.path.exists(self._copy(sent)))
        self.assertTrue(os.path.exists(self._copy(refused)), "Khayt never confirmed it")
        self.assertTrue(os.path.exists(self._copy(waiting)))
        self.assertEqual(len(self.box.items()), 3, "the rows stay")
        self.assertTrue(os.path.exists(self.export), "the person's own file is not ours to delete")

    def test_tidy_drops_the_oldest_sent_rows_and_touches_nothing_it_did_not_make(self):
        first = self.box.add(self.export)
        self.box.drain(FakeShop(announce=[{"state": "in-inbox"}]))
        for _ in range(51):
            self.clock.t += 1
            self.box.add(self.export)
            self.box.drain(FakeShop(announce=[{"state": "in-inbox"}]))
        second = self.box.items()[1]
        note = os.path.join(self.box.root, second["id"], "note.txt")
        loose = os.path.join(self.box.root, "loose.gcode")
        for p in (note, loose):
            pathlib.Path(p).write_text("mine", encoding="utf-8")
        # A folder whose item.json names another place is not one of ours.
        odd = os.path.join(self.box.root, "odd")
        os.makedirs(odd)
        pathlib.Path(odd, "item.json").write_text(
            '{"id": "..", "file": "Bracket_PLA.gcode", "state": "done", "doneAt": 1, "queuedAt": 1}', encoding="utf-8")
        self.clock.t += 4 * 24 * 3600
        self.box.tidy()
        self.assertEqual(len(self.box.items()), 50)
        self.assertFalse(os.path.exists(os.path.join(self.box.root, first["id"])))
        for p in (note, loose, self.export, os.path.join(odd, "item.json")):
            self.assertTrue(os.path.exists(p), p)

    def test_one_file_that_breaks_the_step_does_not_hold_up_the_others(self):
        bad, good = self.box.add(self.export), self.box.add(self.export, name="b.gcode")

        class Shop(FakeShop):
            def announce(shop, capture):
                if capture["id"] == bad["capture"]["id"]:
                    raise TypeError("not expected")
                return FakeShop.announce(shop, capture)
        shop = Shop(announce=[{"sliceId": "S2", "state": "awaiting-file"}], upload=[{"state": "in-inbox"}])
        with self.assertRaises(TypeError):
            self.box.drain(shop)
        self.box.drain(shop)
        states = {i["id"]: i["state"] for i in self.box.items()}
        self.assertEqual((states[bad["id"]], states[good["id"]]), ("new", "done"))
        self.assertIsNone(self.box.due(), "the broken one waits")
        self.clock.t += 11
        self.assertEqual(self.box.due()["id"], bad["id"], "and is tried again")

    def test_a_full_disk_is_not_tried_every_few_seconds(self):
        self.box.add(self.export)
        save, asked = self.box._save, []

        def full(item):
            raise OSError(28, "No space left on device")
        self.box._save = full
        for _ in range(60):                 # five minutes of the worker's rounds
            try:
                if self.box.step(FakeShop(announce=[{"sliceId": "S1", "state": "awaiting-file"}])) is not None:
                    self.fail("nothing was saved")
            except OSError:
                asked.append(self.clock.t)
            self.clock.t += 5
        self.assertLessEqual(len(asked), 4, asked)
        self.box._save = save
        self.clock.t += 900
        self.box.drain(FakeShop(announce=[{"sliceId": "S1", "state": "awaiting-file"}], upload=[{"state": "in-inbox"}]))
        self.assertEqual(self.box.items()[0]["state"], "done", "sent once there is room")

    def test_removed_while_being_sent_goes_when_that_ends_unless_khayt_has_it(self):
        for ends, left in ((ConnectionResetError(), 0), (ShopError(503, "busy"), 0), ({"state": "in-inbox"}, 1)):
            item = self.box.add(self.export)
            shop = FakeShop(announce=[{"sliceId": "S" * 16, "state": "awaiting-file"}])

            def upload(slice_id, path, sha, ends=ends):
                self.assertEqual(self.box.sending, item["id"])
                self.assertFalse(self.box.remove(item["id"]))
                self.assertTrue(os.path.exists(path), "never taken away under an upload")
                if isinstance(ends, BaseException):
                    raise ends
                return ends
            shop.upload = upload
            self.box.drain(shop)
            self.assertIsNone(self.box.sending)
            self.assertEqual([i["state"] for i in self.box.items()], ["done"] * left)
        self.assertEqual(len(os.listdir(self.box.root)), 1, "and no copies left behind")

    def test_removed_in_another_window_while_this_one_sends(self):
        first, second = self.box.add(self.export), self.box.add(self.export, name="b.gcode")
        other = Outbox(self.box.root, clock=self.clock)
        shop = FakeShop(announce=[{"sliceId": "S" * 16, "state": "awaiting-file"}] * 2, upload=[{"state": "in-inbox"}])
        real, seen = shop.upload, []

        def upload(slice_id, path, sha):
            seen.append(path)
            if len(seen) == 1:
                gone = first if first["id"] in path else second
                self.assertTrue(other.remove(gone["id"]))
                raise ConnectionResetError()
            return real(slice_id, path, sha)
        shop.upload = upload
        self.box.drain(shop)
        self.assertEqual([i["state"] for i in self.box.items()], ["done"], "the other file still goes, and nothing comes back")

    def test_a_slow_window_never_takes_back_done(self):
        item = self.box.add(self.export)
        other = Outbox(self.box.root, clock=self.clock)
        shop = FakeShop()

        def announce(capture):
            other.drain(FakeShop(announce=[{"sliceId": "S" * 16, "state": "awaiting-file"}], upload=[{"state": "in-inbox"}]))
            raise ConnectionResetError()
        shop.announce = announce
        self.box.drain(shop)
        self.assertEqual([(i["state"], i["sliceId"]) for i in self.box.items()], [("done", "S" * 16)])
        self.assertIsNone(self.box.due())
        self.assertEqual(item["id"], self.box.items()[0]["id"])

    def test_a_copy_that_cannot_be_deleted_keeps_its_row(self):
        item = self.box.add(self.export)
        self.box._remove = lambda path: None        # Windows, while another program reads it
        self.assertFalse(self.box.remove(item["id"]))
        self.assertEqual(len(self.box.items()), 1)

    def test_storage_names_avoid_what_orcas_audit_hook_refuses(self):
        self.box.add(self.export)
        for dirpath, dirs, files in os.walk(self.box.root):
            for name in dirs + files:
                for word in ("secret", "cert", "conf"):
                    self.assertNotIn(word, name.lower(), name)
