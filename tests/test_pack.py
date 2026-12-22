"""The release's zip, and the one file name in it that must never change."""

import hashlib
import importlib.util
import json
import os
import pathlib
import tempfile
import unittest
import zipfile

from khayt_orca import compat
from tests.test_compat import slicer_record_problems

ROOT = pathlib.Path(__file__).parent.parent
_spec = importlib.util.spec_from_file_location("khayt_release_pack", ROOT / "release" / "pack.py")
packer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(packer)

EPOCH = 1797940800


class Pack(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def wheel(self, version=compat.VERSION, name="khayt-orca"):
        path = os.path.join(self.dir, f"khayt_orca-{version}-py3-none-any.whl")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(f"khayt_orca-{version}.dist-info/METADATA",
                       f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n\nVersion: 9.9.9\n")
        return path

    def test_the_file_people_install_is_called_khayt_orca_whl_in_every_version(self):
        # OrcaSlicer 2.5.1 and 2.5.4 take the plugin's key from this name, and presets store it
        # with the Khayt step. With another name every preset refuses to slice after an update.
        self.assertEqual(packer.WHEEL_NAME, "khayt_orca.whl")
        path = packer.pack(self.wheel(), self.dir, EPOCH)
        with zipfile.ZipFile(path) as z:
            self.assertEqual(z.namelist(), [f"khayt-orca-{compat.VERSION}/khayt_orca.whl"])

    def test_the_same_wheel_gives_the_same_bytes(self):
        wheel = self.wheel()
        a = packer.pack(wheel, os.path.join(self.dir, "a"), EPOCH)
        os.utime(wheel, (1, 1))
        b = packer.pack(wheel, os.path.join(self.dir, "b"), EPOCH)
        self.assertEqual(pathlib.Path(a).read_bytes(), pathlib.Path(b).read_bytes())

    def test_the_manifest_names_the_zip_and_the_sums_name_both(self):
        wheel = self.wheel()
        path = packer.pack(wheel, self.dir, EPOCH)
        zip_sha, wheel_sha = (hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest() for p in (path, wheel))
        record = json.loads(pathlib.Path(self.dir, packer.MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(slicer_record_problems(record), [])
        self.assertEqual(record["package"], {"name": "khayt-orca", "file": f"khayt-orca-{compat.VERSION}.zip",
                                             "sha256": zip_sha, "size": os.path.getsize(path)})
        self.assertEqual(pathlib.Path(self.dir, packer.SHA256SUMS).read_text(encoding="utf-8"),
                         f"{zip_sha}  khayt-orca-{compat.VERSION}.zip\n{wheel_sha}  khayt_orca.whl\n")

    def test_a_wheel_of_another_version_or_another_plugin_is_refused(self):
        for wheel in (self.wheel(version="9.9.9"), self.wheel(name="other")):
            with self.assertRaises(ValueError):
                packer.pack(wheel, os.path.join(self.dir, "out"), EPOCH)

    def test_check_refuses_any_other_zip(self):
        wheel = pathlib.Path(self.wheel()).read_bytes()
        folder = f"khayt-orca-{compat.VERSION}/"
        good = folder + "khayt_orca.whl"
        for name, files in ((f"khayt-orca-{compat.VERSION}.zip", [good, folder + "README.txt"]),
                            (f"khayt-orca-{compat.VERSION}.zip", [folder + f"khayt_orca-{compat.VERSION}.whl"]),
                            (f"khayt-orca-{compat.VERSION}.zip", ["khayt_orca.whl"]),
                            (f"khayt-orca-{compat.VERSION}.zip", []),
                            ("khayt-orca-9.9.9.zip", [good]),
                            ("khayt-orca-9.9.9.zip", ["khayt-orca-9.9.9/khayt_orca.whl"])):
            path = os.path.join(self.dir, name)
            with zipfile.ZipFile(path, "w") as z:
                for f in files:
                    z.writestr(f, wheel)
            with self.assertRaises(ValueError, msg=(name, files)):
                packer.check(path)


if __name__ == "__main__":
    unittest.main()
