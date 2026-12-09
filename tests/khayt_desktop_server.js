/*
 * Khayt's own Windows/Linux LAN server (lib/lan-server.js registerLanServer, with
 * lib/main/connector-routes.js and lib/connector-price.js), for tests/test_khayt_lan.py.
 *
 *   node tests/khayt_desktop_server.js <KHAYT_DIR> <scratch dir>
 *
 * It is the setup of Khayt's test/lan-connectors-desktop.test.js: a sample shop
 * (test/fixtures/connector-price-vectors.json), keys in the scratch dir, loopback only.
 * It prints {"port":N} once listening, then answers one JSON line per command line:
 *
 *   {"cmd":"open"}                    "Accept files from slicers" on, then "Pair a slicer"
 *   {"cmd":"approve"}                 the owner approves the waiting pairing → {"check":"123456"}
 *   {"cmd":"prices","on":true}        "Show prices in OrcaSlicer"
 *   {"cmd":"grant","grant":"price"}   this device's grant: null | "price" | "cost"
 *   {"cmd":"shop","ctx":{...}}        the vector case's ctx over the sample shop (settings key by key)
 *   {"cmd":"rule","facts":{...}}      Khayt's rule on the current shop, not through the route
 *   {"cmd":"quit"}
 *
 * Prices are not shipped in Khayt yet (connector-local.js pricesShipped); this process
 * sets KHAYT_CONNECTOR_PRICES=1 for itself only, as Khayt's own test does.
 */
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const readline = require('node:readline');
const net = require('node:net');

const [ROOT, TMP] = process.argv.slice(2);
if (!ROOT || !TMP) { console.error('usage: khayt_desktop_server.js <KHAYT_DIR> <scratch dir>'); process.exit(2); }
process.env.KHAYT_CONNECTOR_PRICES = '1';
const need = (m) => require(path.join(ROOT, m));
const { registerLanServer } = need('lib/lan-server.js');
const { createLanIdentity } = need('lib/lan-identity.js');
const Devices = need('lib/lan-devices.js');
const PP = need('lib/main/phone-pairing.js');
const CP = need('lib/main/connector-pairing.js');
const Inbox = need('lib/main/slicer-inbox.js');
const Slices = need('lib/main/connector-slices.js');
const Local = need('lib/main/connector-local.js');
const ConnectorPrice = need('lib/connector-price.js');

const SHOP = JSON.parse(fs.readFileSync(path.join(ROOT, 'test/fixtures/connector-price-vectors.json'), 'utf8')).shop;
const clone = (o) => JSON.parse(JSON.stringify(o));
const noop = () => {};
// A test seal (Khayt's test uses the same): the scratch keys are thrown away.
const seal = (s) => Buffer.from(Buffer.from(s, 'utf8').map((b) => b ^ 0x5a));
const unseal = (b) => Buffer.from(b.map((x) => x ^ 0x5a)).toString('utf8');

function shopStore(ctx) {
  const c = ctx || {};
  const settings = Object.assign({}, clone(SHOP.settings), clone(c.settings || {}),
    { shopName: 'Sample', operatorLockEnabled: false, lanApi: Object.assign({ intakeToken: 'tok' }, clone((c.settings && c.settings.lanApi) || SHOP.settings.lanApi || {})) });
  return {
    printLog: [], machines: [], clients: [],
    inventory: clone(c.inventory || SHOP.inventory), printers: clone(c.printers || SHOP.printers),
    settings,
  };
}

let store = shopStore();
const handlers = new Map();
const ipc = (name, arg) => handlers.get(name)(null, arg);
const lanDevices = Devices.createLanDevices({ fs, keyPath: path.join(TMP, 'devices.key'), seal, unseal });
const connectorPairing = CP.createConnectorPairing({ clock: () => process.uptime(), enabled: () => true });
const connectorLocal = Local.createConnectorLocal({ fs, settingsPath: path.join(TMP, 'slicer.json'), keyPath: path.join(TMP, 'slicer.key'), seal, unseal });
const slicerInbox = Inbox.createSlicerInbox({ fs, root: path.join(TMP, 'From slicer') });
const connectorSlices = Slices.createConnectorSlices({ fs, dir: slicerInbox.slices });

registerLanServer({
  fs,
  ipcMain: { handle: (n, f) => handlers.set(n, f) },
  BrowserWindow: class { static getAllWindows() { return []; } },
  safeJsonParse: (s, f) => { try { return JSON.parse(s); } catch { return f; } },
  syncLanServerStoreFromDisk: noop,
  resolveStoreSecret: (v) => v,
  isStoreSecretMasked: () => false,
  migrateLanApiSecrets: noop,
  ensureLanIntakeToken: () => ({ token: 'tok', generated: false }),
  ensureLanIntakePin: () => ({ pin: '1234', generated: false }),
  ensureLanCalendarToken: () => ({ token: 'cal', generated: false }),
  writeStoreToDisk: async () => {},
  persistLanStoreUpdate: async (s) => { store = s; },
  updateStoreOnDisk: async (fn) => { store = fn(store); return store; },
  getLanServerStore: () => store,
  setLanServerStore: (s) => { store = s; },
  getMainWindow: () => null,
  statusPagesDir: path.join(ROOT, 'status-pages'),
  appRoot: ROOT,
  getPrinterStatusCache: () => ({}),
  lanIdentity: createLanIdentity({ fs, keyPath: path.join(TMP, 'id.key'), seal, unseal }),
  lanDevices,
  phonePairing: PP.createPhonePairing({ clock: () => process.uptime(), enabled: () => true }),
  connectorPairing, connectorLocal, slicerInbox, connectorSlices,
  lanAdvertiser: { start: () => false, stop: noop },
});

const freePort = () => new Promise((resolve, reject) => {
  const s = net.createServer();
  s.on('error', reject);
  s.listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => resolve(port)); });
});
const say = (o) => process.stdout.write(JSON.stringify(o) + '\n');

async function command(c) {
  switch (c.cmd) {
    case 'open':
      // The shop's "Accept files from slicers", then "Pair a slicer".
      connectorLocal.setAcceptingUploads(true);
      return ipc('hub:connector-pair-open');
    case 'approve': {
      // The owner sees the number once the plugin has revealed its half.
      let shown = await ipc('hub:connector-pair-state');
      for (let i = 0; i < 100 && !(shown.pending && shown.pending.revealed); i++) {
        await new Promise((r) => setTimeout(r, 50));
        shown = await ipc('hub:connector-pair-state');
      }
      if (!shown.pending || !shown.pending.revealed) return { error: 'nothing-waiting' };
      const r = await ipc('hub:connector-pair-approve', { pairId: shown.pending.pairId, check: shown.pending.check });
      return { check: shown.pending.check, ok: !!(r && r.ok !== false) };
    }
    case 'prices': return ipc('hub:connector-prices-set', { on: c.on === true });
    case 'grant': {
      const st = await ipc('hub:connector-prices-state');
      const dev = (st.connectors || [])[0];
      if (!dev) return { error: 'no-device' };
      return ipc('hub:connector-grant-set', { deviceId: dev.deviceId, grant: c.grant == null ? null : c.grant });
    }
    case 'shop': store = shopStore(c.ctx); return { ok: true };
    case 'rule': {
      const ctx = { settings: store.settings, inventory: store.inventory, printers: store.printers };
      return { priced: ConnectorPrice.priceSlice(clone(c.facts), clone(ctx)) };
    }
    case 'quit': await ipc('hub:stop-lan-server', {}); process.exit(0); break;
    default: return { error: 'unknown-command' };
  }
}

(async () => {
  const port = await freePort();
  const started = await ipc('hub:start-lan-server', { port, pin: '43218765', bindLan: 'loopback' });
  if (!started || !started.ok) { say({ error: 'start', detail: started }); process.exit(1); }
  say({ port });
  const rl = readline.createInterface({ input: process.stdin });
  rl.on('line', async (line) => {
    let c;
    try { c = JSON.parse(line); } catch (_) { say({ error: 'not-json' }); return; }
    try { say(await command(c)); } catch (e) { say({ error: String((e && e.message) || e) }); }
  });
  rl.on('close', () => process.exit(0));
})();
