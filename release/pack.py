"""Pack the built wheel for a release.

    python release/pack.py WHEEL OUTDIR        (SOURCE_DATE_EPOCH dates the zip)

writes OUTDIR/khayt-orca-<version>.zip (one folder, and in it WHEEL as khayt_orca.whl),
SHA256SUMS for both files, and the manifest of the zip.

The name khayt_orca.whl must never change, and must never hold the version. OrcaSlicer knows a
local plugin by its file's name, and a preset stores that name with the Khayt step. A new name
is a new plugin to it: every preset then says a plugin is missing and won't slice until the
step is added again. The version is in the zip's name, and OrcaSlicer reads it from the wheel's
METADATA. The zip keeps the name: a second download of the same file gets " (1)" in its name,
and the folder inside takes that instead of the wheel.
"""

import email
import hashlib
import json
import os
import re
import sys
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from khayt_orca import compat

WHEEL_NAME = "khayt_orca.whl"
SHA256SUMS = "SHA256SUMS"
MANIFEST = "khayt-orca.manifest.json"


def zip_name(version: str) -> str:
    return f"khayt-orca-{version}.zip"


def wheel_version(wheel) -> str:
    """The version in the METADATA of `wheel` (a path or an open file)."""
    with zipfile.ZipFile(wheel) as z:
        found = [n for n in z.namelist() if re.fullmatch(r"[^/]+\.dist-info/METADATA", n)]
        if len(found) != 1:
            raise ValueError(f"one METADATA wanted, found {found}")
        meta = email.message_from_bytes(z.read(found[0]))
    if meta["Name"] != "khayt-orca":
        raise ValueError(f"not Khayt's wheel: {meta['Name']}")
    return meta["Version"]


def _sha256(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def check(path: str) -> str:
    """The version of a packed zip. ValueError when it is not exactly as described above."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        m = re.fullmatch(r"(khayt-orca-(\d+\.\d+\.\d+))/khayt_orca\.whl", names[0]) if len(names) == 1 else None
        if not m or os.path.basename(path) != m.group(1) + ".zip":
            raise ValueError(f"{os.path.basename(path)} holds {names}")
        with z.open(names[0]) as wheel:
            inside = wheel_version(wheel)
    if inside != m.group(2):
        raise ValueError(f"the wheel says {inside}, the zip {m.group(2)}")
    return inside


def pack(wheel: str, out: str, epoch: int) -> str:
    version = wheel_version(wheel)
    if version != compat.VERSION:
        raise ValueError(f"the wheel says {version}, compat.VERSION {compat.VERSION}")
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, zip_name(version))
    # Everything that could differ between two builds is set here. Stored, not
    # compressed: a wheel is a zip already, and the bytes then depend on no zlib.
    entry = zipfile.ZipInfo(f"khayt-orca-{version}/{WHEEL_NAME}", time.gmtime(epoch)[:6])
    entry.create_system, entry.external_attr = 3, 0o100644 << 16
    with open(wheel, "rb") as f, zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        z.writestr(entry, f.read())
    check(path)
    with open(os.path.join(out, SHA256SUMS), "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{_sha256(path)}  {zip_name(version)}\n{_sha256(wheel)}  {WHEEL_NAME}\n")
    with open(os.path.join(out, MANIFEST), "w", encoding="utf-8", newline="\n") as f:
        json.dump(compat.manifest(_sha256(path), zip_name(version), os.path.getsize(path)), f, indent=2)
        f.write("\n")
    return path


if __name__ == "__main__":
    print(pack(sys.argv[1], sys.argv[2], int(os.environ["SOURCE_DATE_EPOCH"])))
