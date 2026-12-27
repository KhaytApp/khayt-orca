// Runs the Khayt tab's script against a stub DOM: no browser needed.
const fs = require('fs');
// The page's script, from tab.py (passed on stdin by tests/test_app.py).
const src = fs.readFileSync(0, 'utf8');
function run(lang, saved) {
  const els = {};
  const mk = (id) => ({ id, nodeType: 1, hidden: false, textContent: '', className: '', dataset: {}, disabled: false, children: [],
    appendChild(c) { this.children.push(c); }, append(...c) { this.children.push(...c); }, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, replaceChildren() { this.children = []; }, focus() { ctx.document.activeElement = this; }, onclick: null });
  const ids = ['shop','fresh','problem','pairCard','addr','pairBtn','checkRow','check','queueCard','inbox','jobs','machinesCard','machines','sentCard','sent','actions','refresh','unpair','priceCard','qty','qMinus','qPlus','priceBody','priceFoot','lang','stepper','qtyLabel','stepCard','moveCard','moveRow','newAddr','moveSave','moveCancel','moveWhyRow','moveWhy','move','version','strangerCard','strangerMove','strangerUnpair','unpairCard','unpairWhat','unpairYes','unpairNo'];
  for (const id of ids) els[id] = mk(id);
  const wkeys = { language: 'lang', tagline: 'shop', pairTitle: 'pairCard', pairHow: 'addr', pair: 'pairBtn', checkHow: 'check', queue: 'inbox', machines: 'machines', sent: 'sent', refresh: 'refresh', unpair: 'unpair' };
  const wEls = Object.keys(wkeys).map((k) => ({ dataset: { w: k }, textContent: '' }));
  let handler; const posted = [];
  const ctx = {
    document: { getElementById: (id) => els[id], createElement: () => mk('x'), createElementNS: (ns, name) => mk(name), querySelectorAll: () => wEls,
      documentElement: {}, addEventListener() {}, hidden: false },
    navigator: { language: lang },
    orca: { onMessage: (cb) => { handler = cb; }, postMessage: (m) => posted.push(m) },
  };
  const timers = [];
  const fakeSetTimeout = (fn) => { timers.push(fn); return timers.length; };
  const fakeClearTimeout = (i) => { if (i) timers[i - 1] = null; };
  let every;
  const page = saved ? src.replace("const SAVED = 'auto';", "const SAVED = '" + saved + "';") : src;
  new Function('document', 'navigator', 'orca', 'setTimeout', 'clearTimeout', 'setInterval', page)(ctx.document, ctx.navigator, ctx.orca, fakeSetTimeout, fakeClearTimeout, (fn) => { every = fn; });
  const firstPosted = posted[0];
  // The price card, one state at a time (sample figures only).
  const base = { paired: true, shop: 'Sample Print Shop', jobs: [], more: 0, machines: [], inboxWaiting: 0, sent: [], problem: null, updatedAt: null };
  // What a cell reads as: its words, or its pieces in order; a drawing is its name in brackets.
  const read = (c) => typeof c === 'string' ? c : c.id === 'svg' ? '[' + c.attrs['aria-label'] + ']' : c.children.length ? c.children.map(read).join('') : c.textContent;
  const text = (el) => el.children.map((r) => r.children.map(read).join(' | '));
  const card = (price) => {
    handler({ type: 'view', view: { ...base, price } });
    return { hidden: els.priceCard.hidden, rows: text(els.priceBody), foot: els.priceFoot.hidden ? null : els.priceFoot.textContent, qty: els.qty.textContent };
  };
  const on = { state: 'on', qty: 3, currency: 'SAR', unit: 41.5, total: 124.5, rounded: true, basis: 'assumed' };
  const price = {
    off: card(null),
    export: { ...card({ state: 'export' }), stepper: els.stepper.hidden, qtyLabel: els.qtyLabel.hidden },
    afterExport: (() => { const c = card({ state: 'on', qty: 3, currency: 'SAR', unit: 41.5, total: 124.5, rounded: true, basis: 'assumed' });
      return { ...c, stepper: els.stepper.hidden }; })(),
    unpaired: (() => { handler({ type: 'view', view: { ...base, paired: false, price: on } }); return els.priceCard.hidden; })(),
    on: card(on),
    cost: card({ ...on, cost: { unit: 28.1, total: 84.3 }, margin: { pct: 32.29 } }),
    costAmount: card({ ...on, cost: { unit: 28.1, total: 84.3 }, margin: { pct: 32.29, amount: 40.2 } }),
    // The frames as drawn, once the Mac sends amount, pctOnCost and round.step.
    asDrawn: card({ ...on, round: { step: 0.5 }, cost: { unit: 28.1, total: 84.3 }, margin: { pct: 32.29, pctOnCost: 47.69, amount: 40.2 } }),
    // A loss: the minus stays in front of the figure in Arabic too.
    negative: card({ ...on, rounded: false, cost: { unit: 43.6, total: 130.8 }, margin: { pct: -5.06, pctOnCost: -4.82, amount: -6.3 } }),
    one: card({ ...on, qty: 1, unit: 1240.5, total: 1240.5, rounded: false, basis: 'measured' }),
    // Khayt #3224: a step-rounded total that does not split into equal units, and the places rule.
    notExact: card({ ...on, unit: 58.33, total: 175, unitExact: false, round: { step: 5 } }),
    // The Dec 12 run: a Khayt older than #3224 sends no unitExact, and 2 × 86.83 is not 173.65.
    oldKhayt: card({ ...on, qty: 2, unit: 86.83, total: 173.65, rounded: false }),
    oldKhaytEven: card({ ...on, qty: 2, unit: 86.83, total: 173.66, rounded: false }),
    oldKhaytKwd: card({ ...on, qty: 3, currency: 'KWD', unit: 0.1, total: 0.3, rounded: false }),
    kwd: card({ ...on, currency: 'KWD', unit: 58.019, total: 174.057, rounded: false }),
    jpy: card({ ...on, currency: 'JPY', unit: 58, total: 174, rounded: false }),
    // Page 20, M1: the shop's own sign, on the side Khayt writes it; a loss with its minus first.
    eur: card({ ...on, currency: 'EUR', qty: 1, unit: 45, total: 45, rounded: false, cost: { unit: 28.6, total: 28.6 }, margin: { pct: 36.4, pctOnCost: 57.34, amount: 16.4 } }),
    eurLoss: card({ ...on, currency: 'EUR', qty: 1, unit: 20, total: 20, rounded: false, cost: { unit: 28.6, total: 28.6 }, margin: { pct: -43, pctOnCost: -30.07, amount: -8.6 } }),
    kwdLoss: card({ ...on, currency: 'KWD', qty: 1, unit: 1, total: 1, rounded: false, cost: { unit: 5.05, total: 5.05 }, margin: { pct: -405, pctOnCost: -80.2, amount: -4.05 } }),
    noLoss: card({ ...on, currency: 'USD', qty: 1, unit: 1, total: 1, rounded: false, cost: { unit: 1, total: 1 }, margin: { pct: -0.01, pctOnCost: -0.01, amount: -0.001 } }),
    chf: card({ ...on, currency: 'CHF', unit: 15, total: 45, rounded: false }),
    unknown: card({ ...on, currency: 'SEK', qty: 1, unit: 1240, total: 1240, rounded: false }),
    lossCls: Object.fromEntries([['profit', 5], ['loss', -5], ['zero', -0.001], ['noAmount', undefined]].map(([k, amount]) => {
      card({ ...on, currency: 'EUR', qty: 1, unit: 20, total: 20, rounded: false, margin: { pct: k === 'profit' ? 25 : -25, amount } });
      const r = els.priceBody.children[els.priceBody.children.length - 1], below = r.children[0].children[1];
      return [k, [r.children[1].className, below ? below.className + ': ' + below.textContent : null]]; })),
    piece: (() => { card(on); const a = els.priceBody.children[0].children[1].children[0], g = a.children[0];
      return { cls: a.className, dir: a.dir, svg: g.attrs, paths: g.children.map((c) => c.attrs.d) }; })(),
    asking: card({ state: 'asking', qty: 4 }),
    unreachable: card({ state: 'unreachable', qty: 3 }),
    noMaterial: card({ state: 'unpriced', reason: 'no-material', qty: 3, type: 'PETG' }),
    noCurrency: card({ state: 'unpriced', reason: 'no-currency', qty: 3 }),
  };
  // Page 20, M3: what each machine row says.
  const job = (stage, machine) => ({ number: 'J-1', stage, machine, file: null });
  handler({ type: 'view', view: { ...base, jobs: [job('printing', 'U1-01'), job('pending', 'U1-02'), job('printing', 'X1C'), job('printing', 'Twin'), job('printing', null)],
    machines: [['U1-01', 'active'], ['U1-02', 'active'], ['X1C', 'service'], ['Old', 'retired'], ['Twin', 'active'], ['Twin', 'active'], [null, 'active'], ['New', 'later-state']].map(([name, state]) => ({ name, state })) } });
  price.machines = text(els.machines);
  // An empty production queue with files still in the inbox (the Dec 10 real run).
  handler({ type: 'view', view: { ...base, inboxWaiting: 1 } });
  const emptyQueue = { inbox: els.inbox.textContent, jobs: text(els.jobs) };
  handler({ type: 'view', view: { ...base, inboxWaiting: 2 } });
  emptyQueue.two = els.inbox.textContent; emptyQueue.twoJobs = text(els.jobs);
  handler({ type: 'view', view: { ...base, inboxWaiting: 12 } }); emptyQueue.twelve = text(els.jobs);
  handler({ type: 'view', view: { ...base, inboxWaiting: 0 } }); emptyQueue.none = [els.inbox.textContent, ...text(els.jobs)];
  handler({ type: 'view', view: { ...base, jobs: [{ number: 'J-1', stage: 'qc', machine: null, file: null }], inboxWaiting: 2 } });
  emptyQueue.withJobs = els.inbox.textContent;
  card({ state: 'unreachable', qty: 3 }); posted.length = 0;
  els.priceBody.children[0].children[1].onclick();            // Retry
  price.retry = { posted: posted.slice(), rows: text(els.priceBody) };
  card(on); posted.length = 0;
  els.qPlus.onclick(); els.qPlus.onclick();
  price.stepping = { qty: els.qty.textContent, rows: text(els.priceBody), posted: posted.length };
  card(on);                                                    // a view while choosing keeps "Pricing…"
  price.stepping.kept = text(els.priceBody);
  for (const t of timers) if (t) t();
  price.stepping.after = posted.slice();
  handler({ type: 'view', view: { paired: true, shop: 'Sample Print Shop', jobs: [{ number: 'J-1001', stage: 'printing', machine: 'U1-01', file: 'Bracket_PLA.gcode' }],
    more: 3, machines: [{ name: 'U1-01', state: 'active' }], inboxWaiting: 2,
    sent: [{ file: 'h.gcode', state: 'new', reason: 'connectors-off', shop: null }, { file: 'x.gcode', state: 'failed', reason: 'earlier-pairing', shop: null }, { file: 'y.gcode', state: 'done', reason: null, shop: 'earlier-pairing' }, { file: 'z.gcode', state: 'done', reason: null, shop: 'in-inbox', sameAs: 'a.gcode' }, { file: 'a.gcode', state: 'done', reason: null, shop: 'left-inbox' }, { file: 'b.gcode', state: 'failed', reason: 'wrong-kind', shop: null }, { file: 'c.gcode', state: 'failed', reason: 'weird-new-code', shop: null }], problem: null, updatedAt: Date.UTC(2026, 10, 19, 11, 2) } });
  const fresh = els.shop.textContent;
  handler({ type: 'view', view: { paired: true, shop: 'Sample Print Shop', jobs: [], more: 0, machines: [], inboxWaiting: 0, sent: [], problem: 'offline', updatedAt: Date.UTC(2026, 10, 19, 11, 2) } });
  const stale = { text: els.fresh.textContent, freshShown: !els.fresh.hidden, shopHidden: els.shop.hidden, problemHidden: els.problem.hidden };
  handler({ type: 'view', view: { paired: true, shop: 'Sample Print Shop', jobs: [{ number: 'J-1001', stage: 'printing', machine: 'U1-01', file: 'Bracket_PLA.gcode' }, { number: 'J-1003', stage: 'on_hold', machine: null, file: null }],
    more: 3, machines: [{ name: 'U1-01', state: 'active' }], inboxWaiting: 2,
    sent: [{ file: 'h.gcode', state: 'new', reason: 'connectors-off', shop: null }, { file: 'x.gcode', state: 'failed', reason: 'earlier-pairing', shop: null }, { file: 'y.gcode', state: 'done', reason: null, shop: 'earlier-pairing' }, { file: 'z.gcode', state: 'done', reason: null, shop: 'in-inbox', sameAs: 'a.gcode' }, { file: 'a.gcode', state: 'done', reason: null, shop: 'left-inbox' }, { file: 'b.gcode', state: 'failed', reason: 'wrong-kind', shop: null }, { file: 'c.gcode', state: 'failed', reason: 'weird-new-code', shop: null }], problem: null, updatedAt: Date.UTC(2026, 10, 19, 11, 2) } });
  handler({ type: 'check', check: '418 207' });
  const cell = (c) => c.children.length ? c.children.map((d) => d.textContent).join(' / ') : c.textContent;
  const rows = () => els.sent.children.map((r) => r.children.map(cell).join(' | '));
  const sentBefore = els.sent.children.map((r) => r.children.map((c) => c.children.length ? c.children.map((d) => d.textContent).join(' | ') : c.textContent).join(' | '));
  // 0.2.4: the missing step, "Send again", the version, "Change address".
  const chip0 = els.jobs.children[0].children[3].className, inbox0 = els.jobs.children.map((r) => r.children.map((c) => c.textContent).join(' | '));
  const new024 = (() => {
    const v = { ...base, address: '192.0.2.20:3219', version: '0.2.4', noStep: false,
      sent: [{ id: 'i2', file: 'b.gcode', state: 'failed', reason: 'maybe-there', shop: null, again: true },
        { id: 'i1', file: 'a.gcode', state: 'failed', reason: 'inbox-full', shop: null, again: true }] };
    const view = (more) => handler({ type: 'view', view: { ...v, ...more } });
    const out = { step: {} };
    view({ noStep: undefined }); out.step.unread = els.stepCard.hidden;
    view(); out.step.there = els.stepCard.hidden;
    view({ noStep: true }); out.step.missing = els.stepCard.hidden;
    view({ noStep: true, paired: false }); out.step.unpaired = els.stepCard.hidden;
    posted.length = 0; every();                       // not paired: not asked
    view(); every(); out.polled = posted.slice(); posted.length = 0;
    out.sent = rows(); out.version = els.version.textContent;
    els.sent.children[0].children[1].onclick(); out.pressed = posted.slice(); posted.length = 0;
    const now = () => ({ shown: !els.moveCard.hidden, value: els.newAddr.value, save: els.moveSave.textContent, busy: els.moveSave.disabled,
      why: els.moveWhyRow.hidden ? null : els.moveWhy.textContent });
    view({ problem: 'stranger', updatedAt: Date.UTC(2026, 10, 19, 11, 2), sent: [{ id: 'i3', file: 'c.gcode', state: 'new', reason: 'stranger', shop: null, again: false, sameAs: 'z' }] });
    out.stranger = { card: !els.strangerCard.hidden, below: !els.move.hidden || !els.unpair.hidden, problem: !els.problem.hidden, fresh: els.fresh.textContent, rows: rows() };
    els.strangerUnpair.onclick(); out.stranger.unpair = posted.slice(); posted.length = 0;
    out.waits = ['too-large', 'inbox-full', 'wrong-kind', 'device-clock', 'unsigned-answer', 'constructor', 'offline', null].map((reason) => {
      view({ sent: [{ id: 'i4', file: 'd.gcode', state: 'new', reason, shop: null, again: false, sameAs: null }] }); return rows()[0]; });
    // Never a code, nor anyone else's words (a reason may name anything, a key of ours too).
    view({ problem: 'permission', updatedAt: Date.UTC(2026, 10, 19, 11, 2), sent: [{ id: 'p', file: 'p.gcode', state: 'new', reason: 'permission', shop: null, again: false }] });
    out.permission = { shown: !els.problem.hidden, text: els.problem.textContent, refresh: !els.actions.hidden, rows: rows() };
    // Refresh: asks once, says so, and comes back with the next view, whatever that one says.
    const again = () => ({ text: els.refresh.textContent, off: els.refresh.disabled });
    view(); posted.length = 0; els.refresh.onclick();
    out.refresh = { posted: posted.slice(), pressed: again() }; posted.length = 0;
    view({ updatedAt: Date.UTC(2026, 10, 19, 11, 2) }); out.refresh.answered = again();
    els.refresh.onclick(); view({ problem: 'offline', updatedAt: Date.UTC(2026, 10, 19, 11, 2) }); out.refresh.offline = again();
    posted.length = 0;
    out.problems = ['offline', 'unsigned-answer', 'khayt-too-old', 'call 555', 'constructor'].map((problem) => { view({ problem, updatedAt: null }); return els.problem.textContent; })
      .concat(['call 555', 'offline'].map((reason) => { handler({ type: 'pair-failed', reason }); return els.problem.textContent; }));
    view({ problem: 'khayt-switched-off', updatedAt: Date.UTC(2026, 10, 19, 11, 2) });
    out.offNow = { fresh: els.fresh.textContent, shown: !els.problem.hidden, text: els.problem.textContent };
    view({ problem: 'offline', updatedAt: null }); out.queueCard = { neverAnswered: !els.queueCard.hidden };
    view({ updatedAt: Date.UTC(2026, 10, 19, 11, 2) }); out.queueCard.answered = !els.queueCard.hidden;
    view({ sent: ['not-kept', 'disk-full'].map((reason, n) => ({ id: '', file: 'ba'[n] + '.gcode', state: 'failed', reason, shop: null, again: false, remove: true, size: null })) });
    out.notKept = rows();
    view({ paired: false, problem: 'not-told' }); out.notTold = { shown: !els.problem.hidden, text: els.problem.textContent };
    view({ paired: false }); posted.length = 0;
    handler({ type: 'pair-failed', reason: 'offline' });
    els.addr.value = '192.0.2.20'; els.addr.onkeydown({ key: 'Enter' }); els.pairBtn.onclick();
    out.pairing = { posted: posted.slice(), oldErrorGone: els.problem.hidden };
    out.pairing.why = ['pairing-closed', 'pairing-busy', 'denied', 'expired'].map((reason) => { handler({ type: 'pair-failed', reason }); return els.problem.textContent; });
    view(); posted.length = 0;
    const ask = out.unpair = { words: [1, 2, 5, 12].map((n) => { view({ waiting: n }); return els.unpairWhat.textContent; }) };
    els.unpair.onclick(); ask.shown = !els.unpairCard.hidden; ask.before = posted.slice();
    els.unpairNo.onclick(); ask.cancelled = [els.unpairCard.hidden, posted.length];
    els.strangerUnpair.onclick(); els.unpairYes.onclick(); ask.yes = [els.unpairCard.hidden, posted.slice()]; posted.length = 0;
    els.strangerMove.onclick(); out.stranger.moveOpen = !els.moveCard.hidden;
    view(); out.stranger.after = [els.strangerCard.hidden, els.move.hidden, els.unpair.hidden];
    const m = out.move = {};
    els.move.onclick(); m.opened = now();
    els.newAddr.value = '192.0.2.35:3219'; els.moveSave.onclick(); els.newAddr.onkeydown({ key: 'Enter' });
    m.asking = now(); m.posted = posted.slice();
    handler({ type: 'move-failed', reason: 'other' }); m.refused = now();
    view(); m.redrawn = now();
    els.moveSave.onclick(); handler({ type: 'moved' }); m.moved = now();
    return out;
  })();
  // 0.2.5: "Remove" and "Show all" (R1–R3).
  const remove025 = (() => {
    const leaves = (e) => e.children.length ? e.children.flatMap(leaves) : e.textContent ? [e.textContent.replace(/\u00a0/g, ' ')] : [];
    const all = () => els.sent.children.map((r) => leaves(r).join('|'));
    const find = (key, at = els.sent) => at.dataset.f === key ? at : at.children.reduce((got, c) => got || find(key, c), null);
    const asks = () => els.sent.children.filter((r) => r.className === 'row ask');
    const r = (id, file, state, reason, size, more) => ({ id, file, state, reason, size, shop: null, again: false, remove: state !== 'done', sending: false, cut: false, maybe: !!(more && more.cut), ...more });
    const sent = [r('r5', 'Clip.gcode', 'done', null, 7e6), r('r4', 'Going.gcode', 'announced', null, 2e6, { sending: true }),
      r('r3', 'Vase_tall.gcode', 'announced', 'offline', 64e6, { cut: true }), r('r2', 'Bracket_PLA.gcode', 'new', 'device-clock', 9e6),
      r('r1', 'test_cube.gcode', 'failed', 'inbox-full', 18e6, { again: true })];
    const listed = { files: 34, bytes: 412e6, all: false, more: true };
    const view = (more) => handler({ type: 'view', view: { ...base, sent, listed, ...more } });
    const first = (more) => view({ sent: [...sent.slice(0, 4), { ...sent[4], ...more }] });
    posted.length = 0; view();
    const out = { rows: all(), asks: [], open: [], focus: [] };
    for (const id of ['r1', 'r2', 'r3']) {
      find('remove:' + id).onclick(); view();                 // drawn again meanwhile: still open
      out.asks.push(leaves(asks()[0]).join('|')); out.open.push(asks().length); out.focus.push(ctx.document.activeElement.dataset.f);
    }
    find('no:r3').onclick(); out.cancelled = { open: asks().length, focus: ctx.document.activeElement.dataset.f, posted: posted.slice() };
    find('remove:r1').onclick(); asks()[0].onkeydown({ key: 'Escape' }); out.escaped = asks().length;
    find('remove:r1').onclick(); first({ sending: true }); out.whileSending = asks().length;
    first({ state: 'done', remove: false, again: false }); out.delivered = { open: asks().length, row: all()[0] };
    view(); find('remove:r1').onclick(); find('yes:r1').onclick(); out.yes = posted.slice(); posted.length = 0;
    first({ maybe: true }); handler({ type: 'remove-asks', id: 'r1' }); out.asksAgain = leaves(asks()[0]).join('|'); find('no:r1').onclick();
    first({ size: null }); find('remove:r1').onclick(); out.gone = leaves(asks()[0]).join('|');
    find('no:r1').onclick();                                  // the question from the line above
    view({ sent: [{ ...sent[3], stuck: true }, { ...sent[1], removing: true }, { ...sent[4], stuck: true }] }); out.after = all().slice(0, 3);
    view(); find('all').onclick(); view({ listed: { ...listed, all: true } }); find('all').onclick(); out.all = posted.slice();
    const last = () => all().slice(-1)[0];
    out.foot = [last(), ...[[1, 900], [2, 1.2e9], [3, 0]].map(([files, b]) => { view({ sent: [], listed: { files, bytes: b, all: false, more: false } }); return last(); })];
    view({ sent: [], listed: { files: 0, bytes: 0, all: false, more: false } }); out.foot.push(all()[0] || null);
    return out;
  })();
  return { fresh, stale, remove025, chipClass: chip0, dir: ctx.document.documentElement.dir || 'ltr', first: firstPosted, tagline: wEls[0].textContent,
    sent: sentBefore, new024,
    price, emptyQueue, jobs: inbox0, check: els.check.textContent };
}
// The language choice (Figma page 20, L1–L3), on a system in English.
function choose() {
  const doc = {}; const els = {};
  const mk = (id) => ({ id, nodeType: 1, hidden: false, textContent: '', className: '', dataset: {}, disabled: false, children: [], value: '',
    appendChild(c) { this.children.push(c); }, replaceChildren() { this.children = []; }, focus() {}, onclick: null });
  const ids = ['shop','fresh','problem','pairCard','addr','pairBtn','checkRow','check','queueCard','inbox','jobs','machinesCard','machines','sentCard','sent','actions','refresh','unpair','priceCard','qty','qMinus','qPlus','priceBody','priceFoot','lang','stepper','qtyLabel','stepCard','moveCard','moveRow','newAddr','moveSave','moveCancel','moveWhyRow','moveWhy','move','version','strangerCard','strangerMove','strangerUnpair','unpairCard','unpairWhat','unpairYes','unpairNo'];
  for (const id of ids) els[id] = mk(id);
  const wEls = ['language', 'tagline', 'queue'].map((k) => ({ dataset: { w: k }, textContent: '' }));
  let handler; const posted = [];
  new Function('document', 'navigator', 'orca', 'setTimeout', 'clearTimeout', 'setInterval', src)(
    { getElementById: (id) => els[id], createElement: () => mk('x'), querySelectorAll: () => wEls, documentElement: doc, addEventListener() {}, hidden: false },
    { language: 'en-US' }, { onMessage: (cb) => { handler = cb; }, postMessage: (m) => posted.push(m) }, () => 0, () => {}, () => {});
  const view = (lang) => ({ paired: true, shop: 'Sample Print Shop', jobs: [{ number: 'J-1001', stage: 'printing', machine: 'U1-01', file: 'a.gcode' }],
    more: 0, machines: [], inboxWaiting: 0, sent: [], problem: null, updatedAt: null, price: null, lang });
  const snap = () => ({ dir: doc.dir, lang: doc.lang, value: els.lang.value, words: wEls.map((e) => e.textContent),
    options: els.lang.children.map((o) => o.value + '=' + o.textContent + '@' + o.lang), chip: els.jobs.children[0] && els.jobs.children[0].children[3].textContent });
  const out = {};
  handler({ type: 'view', view: view('auto') }); out.auto = snap();
  posted.length = 0; els.lang.value = 'ar'; els.lang.onchange(); out.chosen = { ...snap(), posted: posted.slice() };
  handler({ type: 'view', view: view('auto') }); out.oldView = snap();   // an older view, sent before it was kept
  handler({ type: 'view', view: view('ar') }); out.kept = snap();
  handler({ type: 'view', view: view('en') }); out.fromPlugin = snap();
  handler({ type: 'view', view: view('weird') }); out.unknown = snap();
  return out;
}
process.stdout.write(JSON.stringify({ en: run('en-GB'), ar: run('ar-SA'), savedAr: run('en-GB', 'ar'), savedEn: run('ar-SA', 'en'), choose: choose() }));
