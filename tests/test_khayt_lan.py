"""End to end against Khayt's own code: the plugin pairs with Khayt's Windows/Linux LAN
server and the tab's price block is the figure Khayt's shared rule
(lib/connector-price.js) gives, through POST /api/connectors/price. Nothing is computed
here, so nothing here can agree with itself by mistake.

Opt-in: KHAYT_DIR=<a Khayt checkout> (with node on PATH). tests/khayt_desktop_server.js
starts the server on loopback with a sample shop from Khayt's
test/fixtures/connector-price-vectors.json; every case there that the route can be
given goes through the plugin's real client (pairing, signing, sealing) and
app.Controller, as the price grant and as the cost grant.
"""

import dataclasses
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

from khayt_orca import app, pairing, price, transport

HERE = os.path.dirname(os.path.abspath(__file__))
KHAYT_DIR = os.environ.get("KHAYT_DIR")
VECTORS = os.path.join(KHAYT_DIR or "", "test", "fixtures", "connector-price-vectors.json")


def _ready():
    if not KHAYT_DIR:
        return "set KHAYT_DIR to a Khayt checkout to run Khayt's own LAN server"
    if not os.path.isfile(os.path.join(KHAYT_DIR, "lib", "lan-server.js")) or not os.path.isfile(VECTORS):
        return "KHAYT_DIR has no lib/lan-server.js or connector-price-vectors.json"
    if not shutil.which("node"):
        return "node is not on PATH"
    return None


def _skipped(case) -> str:
    """Why a vector case cannot go through the route, or ''."""
    if not 1 <= case["facts"].get("qty", 1) <= 999:
        return "the plugin never asks for this quantity (the stepper is 1-999)"
    extra = set(case.get("ctx") or {}) - {"settings", "inventory", "printers"}
    if extra:
        # The route builds its own context from the book (lan-server.js priceContext);
        # these keys are the rule's inputs, not the book's, and the reader tests cover them.
        return "ctx sets %s, which the route takes from the book, not the request" % sorted(extra)
    return ""


@unittest.skipIf(_ready(), _ready() or "")
class KhaytLanServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Every cleanup is registered as soon as there is something to clean, so a
        # setUpClass that fails part way leaks neither the scratch dir nor node.
        cls.tmp = tempfile.mkdtemp(prefix="khayt-orca-lan-")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        os.makedirs(os.path.join(cls.tmp, "khayt"))
        cls.proc = subprocess.Popen(
            ["node", os.path.join(HERE, "khayt_desktop_server.js"), KHAYT_DIR, os.path.join(cls.tmp, "khayt")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        cls.addClassCleanup(cls._stop_server)
        first = json.loads(cls.proc.stdout.readline() or "{}")
        if "port" not in first:
            raise RuntimeError("Khayt's server did not start: %r" % first)
        cls.base = "http://127.0.0.1:%d" % first["port"]
        with open(VECTORS, encoding="utf-8") as f:
            cls.cases = json.load(f)["cases"]

        # Pairing, as the person does it: "Pair a slicer", the plugin asks, the numbers match.
        opened = cls.cmd(cmd="open")
        if opened.get("ok") is not True:
            raise RuntimeError("Khayt did not open pairing: %r" % opened)
        shown, got = [], {}

        def plugin():
            try:
                got["paired"] = pairing.pair_on_lan(cls.base, "Orca test", "2.5.1", shown.append,
                                                    sleep=lambda s: time.sleep(0.05))
            except Exception as e:  # reported below
                got["error"] = e
        t = threading.Thread(target=plugin, daemon=True)
        t.start()
        cls.approved = cls.cmd(cmd="approve")
        t.join(20)
        if "paired" not in got:
            raise RuntimeError("pairing failed: %r" % got.get("error"))
        cls.shown = shown
        cls.root = os.path.join(cls.tmp, "plugin")
        cls.controller = app.Controller(cls.root, shop_factory=transport.Shop)
        cls.controller._save_paired(got["paired"])
        cls.controller.paired = got["paired"]

    @classmethod
    def _stop_server(cls):
        try:
            cls.cmd(cmd="quit")
        except Exception:
            pass
        try:
            cls.proc.wait(5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
            cls.proc.wait(5)
        for pipe in (cls.proc.stdin, cls.proc.stdout):
            try:
                pipe.close()
            except OSError:
                pass                            # node already gone: nothing to flush to

    @classmethod
    def cmd(cls, **c) -> dict:
        cls.proc.stdin.write(json.dumps(c) + "\n")
        cls.proc.stdin.flush()
        return json.loads(cls.proc.stdout.readline())

    def ask(self, facts) -> dict:
        """The tab's block for these facts, through app.Controller as the tab asks."""
        c = self.controller
        with c._lock:
            c._plate = price.facts(facts)
        c.refresh_scopes()
        return c.ask_price(facts.get("qty", 1))

    def setUp(self):
        self.cmd(cmd="shop", ctx={})
        self.cmd(cmd="grant", grant=None)
        self.cmd(cmd="prices", on=False)

    # -- pairing ----------------------------------------------------------------

    def test_the_plugin_shows_the_number_khayt_shows(self):
        self.assertEqual(len(self.shown), 1)
        self.assertEqual(self.shown[0], self.approved["check"])
        self.assertTrue(self.approved["ok"])

    # -- dark until the shop says so --------------------------------------------

    def test_no_block_while_the_switch_or_the_grant_is_missing(self):
        facts = self.cases[0]["facts"]
        self.assertIsNone(self.ask(facts), "switch off, no grant")
        self.cmd(cmd="grant", grant="price")
        self.assertIsNone(self.ask(facts), "a grant, but the switch is off")
        self.assertNotIn("price:read", self.controller.scopes)
        self.cmd(cmd="grant", grant=None)
        self.cmd(cmd="prices", on=True)
        self.assertIsNone(self.ask(facts), "the switch on, but no grant for this device")
        self.assertNotIn("price:read", self.controller.scopes)

    # -- every vector the route can be given, both grants ------------------------

    def test_every_case_reads_as_khayts_rule_priced_it(self):
        self.cmd(cmd="prices", on=True)
        ran = 0
        for grant in ("price", "cost"):
            self.assertTrue(self.cmd(cmd="grant", grant=grant).get("ok"), grant)
            for i, case in enumerate(self.cases):
                if _skipped(case):
                    continue
                with self.subTest(grant=grant, case=i + 1, why=case["why"][:60]):
                    self.cmd(cmd="shop", ctx=case.get("ctx") or {})
                    # Khayt's rule on the shop the server holds gives the vector's answer:
                    self.assertEqual(self.cmd(cmd="rule", facts=case["facts"])["priced"], case["want"])
                    self.assertEqual(self.ask(case["facts"]), self.expected(case["want"], case["facts"], grant))
                    ran += 1
        self.assertGreaterEqual(ran, 2 * 10, "most of the shared cases go through the route")

    def test_cases_left_out_say_why(self):
        left = [(i + 1, _skipped(c)) for i, c in enumerate(self.cases) if _skipped(c)]
        self.assertLessEqual(len(left), len(self.cases) // 4, left)   # most cases go through the route

    def test_the_tab_formats_to_the_same_places_as_khayt(self):
        # tab.py's MINOR_DIGITS is lib/currencies.js's, so a KWD price shows its fils.
        import re
        from khayt_orca import tab
        with open(os.path.join(KHAYT_DIR, "lib", "currencies.js"), encoding="utf-8") as f:
            theirs = re.search(r"const MINOR_DIGITS = (\{[^}]*\});", f.read()).group(1)
        ours = re.search(r"const MINOR_DIGITS = (\{[^}]*\});", tab.HTML).group(1)
        norm = lambda t: dict(re.findall(r"([A-Z]{3}): *(\d)", t))
        self.assertEqual(norm(ours), norm(theirs))

    def test_the_tab_writes_currencies_as_khayt_does(self):
        # The sign and its side are lib/currencies.js's; the riyal's shape is lib/invoice-document.js's.
        import re
        from khayt_orca import tab
        with open(os.path.join(KHAYT_DIR, "lib", "currencies.js"), encoding="utf-8") as f:
            rows = re.findall(r"([A-Z]{3}): \{ symbol: '([^']+)', label: [^}]*pos: '(before|after)'", f.read())
        self.assertGreater(len(rows), 20)
        ours = dict(re.findall(r"([A-Z]{3}): '([^']+)'", re.search(r"const BEFORE = (\{[^}]*\});", tab.HTML).group(1)))
        self.assertEqual(ours, {code: sign for code, sign, side in rows if side == "before"})
        self.assertEqual([code for code, sign, side in rows if side == "after" and sign != code], [])
        with open(os.path.join(KHAYT_DIR, "lib", "invoice-document.js"), encoding="utf-8") as f:
            svg = re.search(r"const RIYAL_SVG =(.*?);\n", f.read(), re.S).group(1)
        shape = re.findall(r'<path d="([^"]+)"', svg)
        self.assertEqual(re.findall(r"'([^']+)'", re.search(r"const RIYAL = \[(.*?)\];", tab.HTML, re.S).group(1)), shape)
        self.assertIn("viewBox: '" + re.search(r'viewBox="([^"]+)"', svg).group(1) + "'", tab.HTML)

    def test_losing_the_grant_takes_the_block_away(self):
        self.cmd(cmd="prices", on=True)
        self.cmd(cmd="grant", grant="cost")
        facts = self.cases[0]["facts"]
        self.assertEqual(self.ask(facts)["state"], "on")
        self.cmd(cmd="grant", grant=None)
        self.controller.refresh_scopes()
        self.assertIsNone(self.controller.price)

    def test_a_grant_changed_in_khayt_reaches_the_shown_plate(self):
        # GUI check of 0.2.1 (Dec 17): cost granted, or price granted back after None,
        # showed nothing until a new export. Now the change asks the held plate again.
        c = self.controller
        self.cmd(cmd="prices", on=True)
        self.cmd(cmd="grant", grant="price")
        facts = self.cases[0]["facts"]
        q = facts.get("qty", 1)
        self.assertNotIn("cost", self.ask(facts))
        with c._lock:
            c._exported = True
        try:
            self.cmd(cmd="grant", grant="cost")
            c.refresh_scopes()
            self.assertTrue(c._price_wanted)
            self.assertIn("cost", c.ask_price(q))
            self.cmd(cmd="grant", grant=None)
            c.refresh_scopes()
            self.assertIsNone(c.price)
            self.cmd(cmd="grant", grant="price")
            c.refresh_scopes()
            self.assertTrue(c._price_wanted)
            self.assertEqual(c.ask_price(q)["state"], "on")
        finally:
            with c._lock:
                c._exported, c._price_wanted = False, False

    def test_nothing_of_the_price_is_written_to_disk(self):
        self.cmd(cmd="prices", on=True)
        self.cmd(cmd="grant", grant="cost")
        block = self.ask(self.cases[0]["facts"])
        figures = {"%s" % block["total"], "%s" % block["cost"]["total"]}
        for d, _, files in os.walk(self.root):
            for name in files:
                with open(os.path.join(d, name), "rb") as f:
                    text = f.read().decode("utf-8", "replace")
                for fig in figures:
                    self.assertNotIn(fig, text, name)

    # -- what the tab should get, from the vector's answer and the grant ----------

    @staticmethod
    def expected(want, facts, grant):
        qty = facts.get("qty", 1)
        if price.facts(facts) is None:
            # Facts the plugin cannot read a plate from (0 g, 0 s, no filament): it
            # never asks, so the tab has no block. Khayt would answer bad-facts.
            return None
        if "unpriced" in want:
            if want["unpriced"] not in price.UNPRICED:
                return None
            out = {"state": "unpriced", "reason": want["unpriced"], "qty": qty}
            if want["unpriced"] == "no-material" and price.first_type(price.facts(facts)):
                out["type"] = price.first_type(price.facts(facts))
            return out
        out = {"state": "on", "qty": qty, "currency": want["currency"], "unit": want["unit"],
               "total": want["total"], "rounded": want["rounded"] is True,
               "basis": want["basis"] if want["basis"] in price.BASIS else "assumed"}
        if grant == "cost":
            out["cost"] = {"unit": want["cost"]["unit"], "total": want["cost"]["total"]}
            out["margin"] = {k: want["margin"][k] for k in ("pct", "pctOnCost", "amount") if k in want["margin"]}
        if want.get("unitExact") is False:
            out["unitExact"] = False
        if want.get("rounded") is True and isinstance(want.get("round"), dict):
            out["round"] = {"step": want["round"]["step"]}
        return out


@unittest.skipIf(_ready(), _ready() or "")
class KhaytLanRepair(unittest.TestCase):
    """0.2.3: a file belongs to the pairing it was exported under. Its own Khayt server:
    pairing again moves the test server's grant to the new device, which the price
    tests above must not see."""
    setUpClass = classmethod(KhaytLanServer.setUpClass.__func__)
    _stop_server = classmethod(KhaytLanServer._stop_server.__func__)
    cmd = classmethod(KhaytLanServer.cmd.__func__)

    @classmethod
    def pair_again(cls):
        """Pair once more with the same Khayt: a new device, as after Unpair and Pair."""
        assert cls.cmd(cmd="open").get("ok") is True
        got = {}

        def plugin():
            try:
                got["paired"] = pairing.pair_on_lan(cls.base, "Orca test", "2.5.1", lambda n: None,
                                                    sleep=lambda s: time.sleep(0.05))
            except Exception as e:
                got["error"] = e
        t = threading.Thread(target=plugin, daemon=True)
        t.start()
        cls.cmd(cmd="approve")
        t.join(20)
        if "paired" not in got:
            raise AssertionError("pairing failed: %r" % got.get("error"))
        return got["paired"]

    def test_after_pairing_again_older_files_say_earlier_pairing(self):
        # 0.2.2 GUI re-check (Dec 17): Khayt keeps a sent file under the pairing that sent
        # it, so a new pairing asking about it gets 404, and the row read "No longer in the inbox".
        root = os.path.join(self.tmp, "plugin-repair")
        c = app.Controller(root, shop_factory=transport.Shop)
        self.addCleanup(c.stop)
        first = self.pair_again()
        c._save_paired(first)
        c.paired = first
        sent = os.path.join(self.tmp, "Sent_first.gcode")
        with open(sent, "w", encoding="utf-8") as f:
            f.write("; khayt-orca 0.2.3 re-pair test\nG28\nG1 X10 Y10\n")
        c.send(sent)
        c.deliver()
        item = c.outbox.items()[0]
        self.assertEqual(item["state"], "done", item)
        self.assertEqual(c.refresh_sent(), 1)
        self.assertEqual(c.view()["sent"][0]["shop"], "in-inbox")

        waiting = os.path.join(self.tmp, "Waiting_first.gcode")
        with open(waiting, "w", encoding="utf-8") as f:
            f.write("; khayt-orca 0.2.3 waiting file\nG28\nG1 X20 Y20\n")
        c.send(waiting)                       # exported under the first pairing, not yet sent

        second = self.pair_again()
        # The premise, from Khayt itself: the new pairing cannot see the first one's slice.
        with self.assertRaises(transport.ShopError) as e:
            transport.Shop(self.base, second).slice_state(item["sliceId"])
        self.assertEqual(e.exception.status, 404)

        c._save_paired(second)
        c.paired = second
        c.outbox.mark(item["id"], checkedAt=0)
        self.assertEqual(c.refresh_sent(), 0, "the new pairing is not asked")
        c.deliver()
        rows = c.view()["sent"]
        self.assertEqual(rows[0]["shop"], "earlier-pairing")
        self.assertEqual((rows[1]["state"], rows[1]["reason"]), ("failed", "earlier-pairing"))
        self.assertIsNone(c.outbox.items()[1]["sliceId"], "nothing reserved at the new pairing")


@unittest.skipIf(_ready(), _ready() or "")
class KhaytLan024(unittest.TestCase):
    """0.2.4 against Khayt's own server: "Change address" and "Send again"."""
    setUpClass = classmethod(KhaytLanServer.setUpClass.__func__)
    _stop_server = classmethod(KhaytLanServer._stop_server.__func__)
    cmd = classmethod(KhaytLanServer.cmd.__func__)

    def test_only_the_paired_khayt_is_accepted_at_a_new_address(self):
        c = self.controller
        old = c.paired

        class Another(unittest.TestCase):           # a second Khayt, paired with another computer
            setUpClass = classmethod(KhaytLanServer.setUpClass.__func__)
            _stop_server = classmethod(KhaytLanServer._stop_server.__func__)
            cmd = classmethod(KhaytLanServer.cmd.__func__)
        Another.setUpClass()
        self.addCleanup(Another.doClassCleanups)
        self.assertEqual(c.move(Another.base), "other")
        self.assertIs(c.paired, old)
        same = self.base.replace("127.0.0.1", "localhost")      # the paired one, by another address
        self.assertIsNone(c.move(same))
        self.assertEqual(c._load_paired().base, same)
        self.assertIn("scopes", c.shop().whoami())

    def test_another_khayt_at_the_old_address_gets_nothing_and_deletes_nothing(self):
        class Another(unittest.TestCase):
            setUpClass = classmethod(KhaytLanServer.setUpClass.__func__)
            _stop_server = classmethod(KhaytLanServer._stop_server.__func__)
            cmd = classmethod(KhaytLanServer.cmd.__func__)
        Another.setUpClass()
        self.addCleanup(Another.doClassCleanups)
        c = app.Controller(os.path.join(self.tmp, "plugin-stranger"), shop_factory=transport.Shop)
        self.addCleanup(c.stop)
        c.paired = dataclasses.replace(self.controller.paired, base=Another.base)
        c._save_paired(c.paired)
        path = os.path.join(self.tmp, "Stranger.gcode")
        with open(path, "w", encoding="utf-8") as f:
            f.write("; khayt-orca 0.2.4 another khayt\nG28\nG1 X40 Y40\n")
        c.send(path)
        c.deliver()
        c.refresh_queue()
        self.assertTrue(c.stranger)
        self.assertIsNotNone(c._load_paired())
        self.assertFalse([n for _, _, names in os.walk(os.path.join(Another.tmp, "khayt")) for n in names
                          if n.startswith("Stranger")])
        self.assertIsNone(c.move(self.base))
        c.deliver()
        self.assertEqual(c.view()["sent"][0]["state"], "done")

    def test_a_file_whose_answer_was_lost_is_in_the_inbox_once(self):
        c = self.controller
        path = os.path.join(self.tmp, "Lost_answer.gcode")
        with open(path, "w", encoding="utf-8") as f:
            f.write("; khayt-orca 0.2.4 lost answer\nG28\nG1 X30 Y30\n")

        def in_khayt():                             # the files on Khayt's side, by name
            return [n for _, _, names in os.walk(os.path.join(self.tmp, "khayt")) for n in names
                    if n.startswith("Lost_answer") and n.endswith(".gcode")]

        class Loses(transport.Shop):
            def upload(self, *a):
                super().upload(*a)                  # Khayt has it now
                raise ConnectionResetError()        # and its answer never comes
        c.shop_factory = Loses
        self.addCleanup(setattr, c, "shop_factory", transport.Shop)
        item_id = c.send(path)["id"]
        c.deliver()
        item = [i for i in c.outbox.items() if i["id"] == item_id][0]
        self.assertEqual((item["state"], item["reason"]), ("announced", "offline"))
        self.assertEqual(len(in_khayt()), 1, "the premise: Khayt filed it")
        c.shop_factory = transport.Shop
        c.outbox.mark(item_id, state="failed", reason="gave-up")
        c.send_again(item_id)
        c.deliver()
        item = [i for i in c.outbox.items() if i["id"] == item_id][0]
        self.assertEqual((item["state"], item.get("macState")), ("done", "in-inbox"))
        self.assertEqual(len(in_khayt()), 1)


if __name__ == "__main__":
    unittest.main()
