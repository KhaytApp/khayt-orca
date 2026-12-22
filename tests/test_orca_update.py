"""After an update OrcaSlicer has forgotten what it allowed: it must ask once, not for every try.

Dec 22 2026: updating 0.2.3 while paired queued a box for each of the worker's requests (5 in
10 seconds in the real log of Dec 20, 10 in 30 seconds counted with 0.2.4's first build)."""

import json
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).parent.parent


def run(mode):
    out = subprocess.run([sys.executable, "-m", "tests.orca_update_run", mode], cwd=ROOT,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


@unittest.skipIf(sys.version_info < (3, 10), "http.client.connect is audited from Python 3.10 (Orca bundles 3.12)")
class AfterAnUpdate(unittest.TestCase):
    def test_the_open_tab_asks_once(self):
        got = run("tab")
        self.assertEqual(got["boxes"], ["load"])
        self.assertTrue(got["paired"], "the pairing lies beside the plugin's folder, and Delete leaves it")

    def test_an_export_without_the_tab_asks_once_and_is_sent_once(self):
        got = run("export")
        self.assertEqual(got["boxes"], ["load"])
        self.assertEqual(got["sent"], ["a.gcode"])
        self.assertEqual(got["rows"], [["a.gcode", "done", None]])

    def test_a_file_that_waited_goes_by_itself_after_the_yes(self):
        got = run("waiting")
        self.assertEqual(got["boxes"], ["load"])
        self.assertEqual(got["sent"], ["w.gcode"])
        self.assertEqual(got["rows"], [["w.gcode", "done", None]])

    def test_a_no_is_asked_again_only_when_the_person_activates_it_again(self):
        got = run("no")
        self.assertFalse(got["loaded"])
        self.assertEqual(got["boxesAfterNo"], 1)
        self.assertTrue(got["loadedAgain"])
        self.assertEqual(got["boxes"], ["load", "load"])
        self.assertEqual(got["sent"], ["a.gcode"])

    def test_a_permission_taken_back_costs_one_box_and_then_a_click(self):
        got = run("revoked")
        self.assertEqual(got["whileRefused"], 1)
        self.assertEqual(got["problem"], "permission")
        self.assertEqual(got["rowsHeld"], [["a.gcode", "new", "permission"]])
        self.assertEqual(got["afterNo"], 2)
        self.assertEqual(got["afterYes"], 3)
        self.assertIsNone(got["problemAfter"])
        self.assertEqual(got["sent"], ["a.gcode"])

    def test_an_address_from_another_window_is_asked_about_on_a_click_only(self):
        got = run("other-window")
        self.assertEqual(got["whileUnasked"], 0)
        self.assertEqual(got["problem"], "permission")
        self.assertEqual(got["afterClick"], 1)
        self.assertEqual(got["boxes"], ["load", "click"])
        self.assertEqual(got["sent"], ["a.gcode"])

    def test_switched_off_its_thread_stops(self):
        got = run("unloaded")
        self.assertFalse(got["workerRuns"])

    def test_switched_off_while_the_shop_answers_nothing_starts_again(self):
        got = run("in-flight")
        self.assertEqual(got["more"], 0, "a request after OrcaSlicer switched the plugin off")
        self.assertEqual(got["threads"], [])
        self.assertFalse(got["built"])
        self.assertTrue(got["loadedAgain"] and got["builtAgain"])
        self.assertEqual(got["sent"], ["a.gcode"], "sent once, after it was switched on again")
        self.assertEqual(got["boxes"], ["load"])

    def test_switched_off_while_pair_waits_it_stops_asking(self):
        got = run("pairing")
        self.assertEqual(got["more"], 0)
        self.assertEqual(got["boxes"], ["load"])


if __name__ == "__main__":
    unittest.main()
