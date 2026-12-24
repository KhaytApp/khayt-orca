"""What this plugin needs, in one place: read by the plugin, its tests and the release workflow.

- `VERSION`: the plugin's own version. pyproject.toml must say the same, and
  a release tag is `v` + this (the workflow checks both).
- `MIN_ORCA`: the oldest OrcaSlicer it is built and tested for. Orca's plugin
  system arrived in 2.5; the bundled CPython 3.12 of 2.5.1 is the floor in
  pyproject.toml.
- `MIN_KHAYT_MAC`, `MIN_KHAYT_DESKTOP`: the oldest Khayt for Mac, and the
  oldest Khayt for Windows/Linux, whose LAN server has the connector routes
  this plugin calls (`/api/connectors/self`, `slices`, `queue`) switched on by
  default (the launch, Nov 30: Mac 4.0.0-beta.44, Windows/Linux 4.13.0). The
  release workflow refuses to build a release while either is None, so a
  plugin can never be published that a shop's Khayt cannot talk to. The fourth
  route, `/api/connectors/price`, prices only in a Khayt that ships prices (not
  these versions); until then it answers "off" and the tab shows no price.
- `PROTOCOL`: the connector protocol version (pairing v2, routes v1). A Mac that
  does not answer the routes is told apart at run time (`app.Controller`).
"""

VERSION = "0.2.4"
MIN_ORCA = "2.5.1"
# The launch (Nov 30): the first releases with the routes on by default.
MIN_KHAYT_MAC = "4.0.0-beta.44"
MIN_KHAYT_DESKTOP = "4.13.0"
PROTOCOL = {"pairing": 2, "routes": 1}


# Reverse-DNS of the domain the plugin is published from (khaytapp.com): the
# same id as its row in https://khaytapp.com/connectors/index.json, which the
# directory checks this record against.
ID = "com.khaytapp.orca"
# What the plugin may use on the Mac, in the Mac's own words. Printing is not a
# scope (v1 never prints). The Mac grants these at pairing; the record says them.
SCOPES = ["slices:send", "queue:read"]


def manifest(sha256: str, wheel: str, size: int) -> dict:
    """The `kind: "slicer"` record the plugin directory signs into its index, in the
    shape Khayt's lib/plugin-directory.js `checkSlicerRecord` accepts: which file,
    its hash and size (Orca checks no signature, so the hash is the only proof of
    a download), and what it needs. Data only. The record's `version` is the
    package's; `requires` names each Khayt (Mac, desktop) whose release carries the routes."""
    record = {
        "kind": "slicer",
        "id": ID,
        "version": VERSION,
        "host": "orca",
        "hostVersion": ">=" + MIN_ORCA,
        "package": {"name": "khayt-orca", "file": wheel, "sha256": sha256, "size": size},
        "scopes": list(SCOPES),
        # OrcaSlicer's own names for what it asks about: the worker thread, and the one address
        # the person types (known only then, so no host here). Its files are in Orca's own
        # data folder (no question).
        "hostPermissions": ["threading", "network_http"],
        "source": "https://github.com/KhaytApp/khayt-orca",
        "licence": "MIT",
    }
    khayt = {}
    if MIN_KHAYT_MAC:
        khayt["mac"] = ">=" + MIN_KHAYT_MAC
    if MIN_KHAYT_DESKTOP:
        khayt["desktop"] = ">=" + MIN_KHAYT_DESKTOP
    if khayt:
        record["requires"] = {"khayt": khayt}
    return record
