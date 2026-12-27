# Khayt for OrcaSlicer

An OrcaSlicer plugin that sends what you slice to your Khayt shop's **From slicer** inbox, and
shows the shop's queue in a **Khayt** tab.

**Available** for OrcaSlicer 2.5.1 or later, with **Khayt for Mac 4.0.0-beta.44** or later or
**Khayt for Windows or Linux 4.13.0** or later, on the same network as the computer running
Khayt. Download it from [khaytapp.com/connectors](https://khaytapp.com/connectors/): the page
shows the zip's SHA-256, which is the same file as on this repository's release. The release's
`SHA256SUMS` also has the number of the `khayt_orca.whl` inside.

## Setting it up

1. In Khayt, open **Connected apps** (on Windows or Linux it is in the sidebar, under
   Production) and turn on **Accept files from slicers**. Khayt starts its network server and
   shows this computer's address.
2. Click **Pair a slicer…**.
3. Open the zip you downloaded (on Windows, extract it first). In OrcaSlicer, open **File ▸
   Plugins ▸ Install local plugin**, choose `khayt_orca.whl` from it and turn the plugin on
   (**Activate**). Don't rename the file.
   OrcaSlicer asks once whether the plugin may create threads: answer **Yes**. It sends files
   and asks Khayt in the background, so it can't run without them (answering No leaves it off,
   and OrcaSlicer asks again next time you turn it on).
   **This computer needs the internet for this step**: OrcaSlicer downloads the encryption
   library the plugin uses (`cryptography`). After that, your own network is enough.
4. Open the **Khayt** tab and pair with the computer running Khayt (type the address
   Khayt shows). OrcaSlicer asks once whether the plugin may reach that address:
   answer **Allow** (never *Full access*).
5. Both screens show the same 6-digit number. Check it, then approve in Khayt.
6. To send files: in Process ▸ Others (Advanced on), under *Slicing Pipeline Plugin*, click
   **Add plugin** and pick **Khayt: send to inbox**. Then export the G-code as usual.

**"Khayt did not answer"?** Check that Khayt is open and that both computers are on the same
network. On a Mac, also look in System Settings ▸ Privacy & Security ▸ Local Network: OrcaSlicer
must be on there. Without that, macOS lets it reach nothing on your network, and Khayt looks switched off.

**Updating:** in File ▸ Plugins delete the old version, install the new file and activate it.
You stay paired. OrcaSlicer forgets what it allowed the old version, so it asks once more, in
one question, for threads and your shop's address: answer **Yes**. Files that waited then go by
themselves. If you answer No, OrcaSlicer turns the plugin off, and won't slice with a preset
that has the Khayt step. Activate it again to get the question back.

**From 0.2.3 or older**, two more things, only this once:

- Before you delete the old version, clear the checkbox next to it, quit OrcaSlicer and open it
  again. Those versions go on working in the background until OrcaSlicer closes, and would
  bring up one question after another. If OrcaSlicer offers "Activate Now" after the restart,
  don't click it: that would start the old version again.
- After the update, in every process preset that has the Khayt step, open Process ▸ Others ▸
  *Slicing Pipeline Plugin*, remove **Khayt: send to inbox**, add it again and save the preset.
  OrcaSlicer remembers the step together with the plugin's file name, and that used to hold the
  version: until you do this, it says a plugin is missing and won't slice.

The tab is in English or Arabic, following your computer's language (macOS: System Settings ▸
General ▸ Language & Region; Windows: Settings ▸ Time & language). OrcaSlicer's own language
list has no Arabic, so the tab does not follow it.

Turning **Accept files from slicers** off stops every slicer sending. Files exported meanwhile
wait for as long as it is off and are sent when it is on again, with no new pairing.
**Sign out…** in Connected apps removes the slicer from the shop: the tab then says Khayt
doesn't know this computer. Click **Unpair**, then pair again. (In early Khayt versions a new
LAN PIN did the same; now it keeps slicers paired.) While no shop is paired, exports work as
usual, but nothing is kept to send later; the tab says which ones.

## What it does

- **Pairs with the Khayt app** (Mac, Windows or Linux) over your shop's network. In Khayt you
  click **Pair a slicer**; in the plugin you enter the address Khayt shows. Both screens show
  the same 6-digit number: check it, then approve in Khayt. The plugin never sees your LAN PIN.
- **Sends each exported file to the From slicer inbox.** Files wait in a local outbox until the
  shop's Khayt takes them, so one that is off or busy loses nothing; the plugin deletes its own
  copy three days after Khayt confirms it has the file. In Khayt, the shop decides what
  each file becomes. Nothing creates a job, a quote or a print on its own, and the plugin never
  starts a print. A file only goes to the shop it was exported for: one still waiting when
  you pair again is not sent (export it again to send it to the new shop), and files sent
  under an earlier pairing say so instead of asking the new one.
- **Says when nothing would be sent.** If the process preset in use has no *Khayt: send to
  inbox* step, the tab says so and where to add it. It reads the preset and never changes it.
- **Send again** on a file that was not sent, where trying again can help. If Khayt may already
  have the file, the plugin asks it first; if Khayt can no longer tell, the row says so before
  anything is sent.
- **Remove** on a file that is waiting or was not sent: it is not sent any more, and the plugin's
  copy goes. It asks first, and never touches a file in your own folders. The plugin never deletes
  a file on its own that Khayt has not confirmed. With two OrcaSlicer windows open, a file the
  other window is sending, or starts to send at that moment, can still arrive: check in Khayt.
- The list shows the last 20 files; **Show all** shows the rest, and the last row says how much
  room their copies take.
- **Change address** when the computer running Khayt gets a new one, without pairing again. The
  new address is kept only after Khayt there proves it holds this pairing's key. No file goes
  there before that, and the key is never sent.
- **Sends nothing to a Khayt that isn't yours.** If another Khayt gets your shop's old address,
  the tab says it doesn't know this computer. The pairing and the waiting files are kept, and
  sending starts again when your shop's Khayt answers there or you change the address.
- **Shows the shop's queue**: each open job's number, stage and machine, and the name of a file
  you sent for it. Never a job title, customer or note: Khayt does not send them.
- **Shows the shop's price for the plate you just exported, only if the shop allows it.** Prices
  appear only if the shop turns on *Show prices in OrcaSlicer* in Khayt and grants this device.
  Khayt prices the plate with the shop's own rates; the plugin only shows the figure Khayt sends,
  and never stores it. Cost and margin appear only with the second grant, *Price and cost*.
  Choose a quantity and Khayt prices it again. If Khayt can't be reached, the tab says so and
  shows no number. Prices need a Khayt release that has them switched on.

Its key opens only the plugin's own routes in Khayt, never your book or customers. On your
network, what you sliced and the price are encrypted, and every answer from Khayt is signed. The
G-code file itself is checked against the hash it was announced with.

## Code

| File | What |
|---|---|
| `khayt_orca/pairing.py` | pairing (commit, then reveal; the check number) |
| `khayt_orca/transport.py` | signed requests, signed answers, sealed bodies; the client |
| `khayt_orca/capture.py`, `gcode.py` | what is announced about a file, and the slicer's own figures |
| `khayt_orca/outbox.py` | the send queue that survives a restart |
| `khayt_orca/price.py` | the shop's price: the facts asked about, what of the answer is believed |
| `khayt_orca/app.py` | the plugin's state and the tab's view, without Orca |
| `khayt_orca/plugin.py`, `tab.py` | the OrcaSlicer entry point (2.5 or later) and the tab page |

## Tests

```
python3 -m unittest discover -s tests -t .
```

`tests/vectors/` are copies of Khayt's shared test vectors (`docs/connector-pair.vectors.json`,
`lan-device-keys`, `connector` (G-code figures), `connector-capture`, `connector-routes`), so the
plugin and the Mac are checked against the same numbers. The tests that need `cryptography` are
skipped without it; CI installs it and runs everything on macOS, Windows and Linux.

## Making a release

`release/pack.py` puts the wheel into `khayt-orca-<version>.zip` as **`khayt_orca.whl`. That
name must never change, and must never hold the version.** OrcaSlicer takes a local plugin's
identity from its file name, and each preset stores it with the Khayt step. Under a new name
every preset says a plugin is missing and won't slice until the step is added again. The version
is in the zip's name and inside the wheel. The zip is there for the name too: a browser adds
" (1)" to a second download of the same file. `tests/test_pack.py` and the release workflow
fail if the name changes.

MIT licence.
