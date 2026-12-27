"""The Khayt tab's page: self-contained HTML, inline CSS and JS, no network of its own.

Everything shown arrives from the plugin as plain data (`Controller.view`) and is
written with textContent, never as HTML: a file name typed by a person is text.

The price card (Figma Qqxg4imtKVgC3TfNGcRGOk, page 20, frames 186:237…186:371)
shows only figures the Mac sent; the page formats them and never computes one.
"""

HTML = r"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<style>
:root{color-scheme:light dark;--bg:#fff;--card:#f6f8f8;--line:#e3e6e8;--t1:#101417;--t2:#697079;--brand:#216dca;--warn:#9a5b00;
  /* The Mac's status tokens (Figma Qqxg4imtKVgC3TfNGcRGOk, page 20) */
  --live:#1bb55c;--live-w:#e3f6ea;--pend:#5e6c84;--pend-w:#edf0f4;--hold:#8a6fd1;--wash:#eef4fc}
@media (prefers-color-scheme:dark){:root{--bg:#16191c;--card:#1f2327;--line:#2c3136;--t1:#eef1f3;--t2:#9aa3ab;--brand:#4b8fe0;--warn:#e0a040;
  --live:#34d27a;--live-w:#0f3a27;--pend:#a9b8cf;--pend-w:#3a4658;--hold:#b49cff;--wash:#12345e}}
body{margin:0;padding:16px;background:var(--bg);color:var(--t1);font:13px/1.45 -apple-system,system-ui,Segoe UI,sans-serif}
h1{font-size:18px;margin:0 0 4px} .sub{color:var(--t2);margin:0 0 14px}
/* The language choice (Figma page 20, L1–L3): a native select at the header's end. */
.top{display:flex;align-items:flex-start;gap:12px} .top .grow{flex:1;min-width:0}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
select{font:inherit;font-size:12px;padding:4px 8px;border-radius:6px;border:1px solid var(--line);background:var(--bg);color:var(--t1);cursor:pointer}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:0 0 14px;overflow:hidden}
.card h2{font-size:13px;margin:0;padding:10px 14px;border-bottom:1px solid var(--line)}
.row{display:flex;gap:10px;padding:8px 14px;border-top:1px solid var(--line)} .row:first-of-type{border-top:0}
.row .grow{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
/* 0.2.4 (page 20, S1–S2, 474:277…474:546): the notice, "Send again", "Change address" */
.card h2.warn{color:var(--warn)} .two{flex:1;min-width:0} .row .wrap{white-space:normal} .two .mono{overflow-wrap:anywhere} .row.mid{align-items:center}
/* 0.2.5 (page 20, R1–R3, 481:325…481:597): "Remove", its question, the last row. The size stands beside
   the reason after a "·", or alone on the next line: there the dot falls outside the box and is cut off. */
.fit{overflow:hidden} .fit>div{display:flex;flex-wrap:wrap;margin-inline-start:-1em} .fit span{position:relative;padding-inline-start:1em;min-width:0}
.fit span+span::before{content:"·";position:absolute;inset-inline-start:0;width:1em;text-align:center}
.ask{display:block} .ask b{overflow-wrap:anywhere} .ask div{margin-top:6px} .ask .btns{display:flex;gap:10px;margin-top:8px}
#moveRow input{flex:1;min-width:0;width:auto} #actions{display:flex;flex-wrap:wrap;align-items:center;gap:8px} #version{margin-inline-start:auto;font-size:12px}
.muted{color:var(--t2)} .warn{color:var(--warn)} .mono{font-family:ui-monospace,Menlo,monospace}
.chip{display:inline-flex;align-items:center;gap:5px;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:500;white-space:nowrap;color:var(--brand);background:var(--wash)}
.chip::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor}
.chip.printing{color:var(--live);background:var(--live-w)} .chip.pending{color:var(--pend);background:var(--pend-w)} .chip.on_hold{color:var(--hold)}
#fresh{font-size:12px}
button{font:inherit;padding:5px 12px;border-radius:6px;border:1px solid var(--line);background:var(--bg);color:var(--t1);cursor:pointer}
button.primary{background:var(--brand);border-color:var(--brand);color:#fff}
input{font:inherit;padding:5px 8px;border-radius:6px;border:1px solid var(--line);background:var(--bg);color:var(--t1);width:220px}
.check{font:600 28px ui-monospace,Menlo,monospace;letter-spacing:4px;margin:8px 0}
[hidden]{display:none!important}  /* over .stepper's inline-flex too */
/* The price card (page 20, P1–P3) */
.phead{display:flex;align-items:center;gap:8px;padding:10px 14px;border-bottom:1px solid var(--line)}
.phead b{font-size:13px;flex:1}
.stepper{display:inline-flex;align-items:center;border:1px solid var(--line);border-radius:6px;overflow:hidden}
.stepper button{border:0;border-radius:0;padding:2px 10px;background:var(--bg)}
.stepper span{min-width:34px;text-align:center;font-family:ui-monospace,Menlo,monospace;font-weight:500}
/* An amount (page 20, M1): the riyal's symbol is as high as the digits; em where "cap" is unknown. */
.amt{white-space:nowrap;unicode-bidi:isolate} .riyal{fill:currentColor;height:.72em;width:.644em;height:1cap;width:.895cap}
.big{font-size:18px;font-weight:600;font-variant-numeric:tabular-nums} .num{font-family:ui-monospace,Menlo,monospace}
/* Arabic: a monospace font has no Arabic letters (they fall back unjoined); figures as drawn (186:338). */
[dir=rtl] .num,[dir=rtl] .stepper span{font-family:inherit;font-variant-numeric:tabular-nums}
.foot{font-size:11px;margin:0;padding:8px 14px;border-top:1px solid var(--line)}
</style></head><body>
<div class="top"><div class="grow"><h1 data-w="brand"></h1><p class="sub" id="shop" data-w="tagline"></p><p class="sub warn" id="fresh" hidden></p></div>
  <label class="vh" for="lang" data-w="language"></label><select id="lang"></select></div>
<p class="warn" id="problem" hidden></p>

<div class="card" id="strangerCard" hidden><h2 class="warn" data-w="stranger"></h2><div class="row"><div class="muted" data-w="strangerHow"></div></div>
  <div class="row"><button id="strangerMove" data-w="move"></button><button id="strangerUnpair" data-w="unpair"></button></div></div>

<div class="card" id="unpairCard" hidden><h2 class="warn" data-w="unpairTitle"></h2><div class="row"><div class="muted" id="unpairWhat"></div></div>
  <div class="row"><button id="unpairYes" data-w="unpair"></button><button id="unpairNo" data-w="keep"></button></div></div>

<div class="card" id="stepCard" hidden><h2 class="warn" data-w="noStep"></h2><div class="row"><div class="muted" data-w="noStepHow"></div></div></div>

<div class="card" id="moveCard" hidden><h2 data-w="moveTitle"></h2><div class="row"><div class="muted" data-w="moveHow"></div></div>
  <div class="row mid" id="moveRow"><label class="vh" for="newAddr" data-w="moveTitle"></label><input id="newAddr" dir="ltr" autocomplete="off" spellcheck="false">
    <button class="primary" id="moveSave" data-w="save"></button><button id="moveCancel" data-w="cancel"></button></div>
  <div class="row" id="moveWhyRow" hidden><div class="warn" id="moveWhy" role="alert"></div></div></div>

<div class="card" id="priceCard" hidden><div class="phead"><b data-w="plate"></b><span class="muted" id="qtyLabel" data-w="qtyLabel"></span>
  <span class="stepper" id="stepper" dir="ltr"><button id="qMinus" aria-label="−">−</button><span id="qty">1</span><button id="qPlus" aria-label="+">+</button></span></div>
  <div id="priceBody"></div><p class="foot muted" id="priceFoot" hidden></p></div>

<div class="card" id="pairCard" hidden><h2 data-w="pairTitle"></h2><div class="row" style="flex-wrap:wrap">
  <div class="grow muted" style="white-space:normal" data-w="pairHow"></div>
  <label class="vh" for="addr" data-w="moveTitle"></label><input id="addr" dir="ltr" placeholder="192.0.2.20:3219" autocomplete="off" spellcheck="false"><button class="primary" id="pairBtn" data-w="pair"></button>
</div><div class="row" id="checkRow" hidden><div class="grow"><span data-w="checkHow"></span>
  <div class="check" id="check" dir="ltr"></div></div></div></div>

<div class="card" id="queueCard" hidden><h2><span data-w="queue"></span> <span class="muted" id="inbox"></span></h2><div id="jobs"></div></div>
<div class="card" id="machinesCard" hidden><h2 data-w="machines"></h2><div id="machines"></div></div>
<div class="card" id="sentCard" hidden><h2 data-w="sent"></h2><div id="sent"></div></div>
<p id="actions" hidden><button id="refresh" data-w="refresh"></button><button id="move" data-w="move"></button><button id="unpair" data-w="unpair"></button>
  <span class="muted" id="version"></span></p>

<script>
const $ = (id) => document.getElementById(id);
const STEP_NAME = 'Khayt: send to inbox';
const WORDS = {
  en: {language: 'Language', auto: 'Auto', self: 'English', brand: 'Khayt', tagline: "Send sliced files to your shop's inbox.", pairTitle: 'Pair with your shop',
    pairHow: 'In Khayt, open Connected apps, turn on Accept files from slicers and click Pair a slicer, then enter the address it shows.', pair: 'Pair',
    checkHow: 'Check that Khayt shows the same number, then approve there:', queue: 'Shop queue',
    machines: 'Machines', sent: 'Files from this computer', refresh: 'Refresh', unpair: 'Unpair',
    refreshing: 'Refreshing…', updated: (t) => 'updated ' + t, stale: (t) => "Couldn't reach Khayt · showing " + t,
    why: {'wrong-kind': 'not a G-code file', 'too-large': "too large for the shop's inbox", 'inbox-full': "the shop's inbox is full",
      'hash-mismatch': 'arrived damaged', 'gave-up': "Khayt didn't answer",
      'maybe-there': 'the shop may already have had this file',
      'unknown-slice': 'the shop no longer expected this file', 'not-awaiting-file': 'the shop no longer expected this file',
      'device-revoked': 'this computer was unpaired', 'device-unknown': 'this computer was unpaired',
      'disk-full': "this computer's disk is full. Make room, then export again", 'not-kept': "couldn't make a copy to send. Export again",
      'not-paired-then': 'exported while not paired. Pair, then export it again',
      other: "couldn't be sent"},
    // Refused, but not provably by the shop, so the file waits: the row still says why.
    waitWhy: (r) => 'Waiting: ' + r, whyWait: {'device-clock': "this computer's clock and Khayt's don't match",
      'unsigned-answer': "couldn't check that the answer came from your shop", other: "Khayt didn't take it yet, trying again",
      permission: 'OrcaSlicer needs your OK to reach Khayt'},
    // A file only goes to the shop it was exported for (a whole sentence: it says what to do).
    'earlier-pairing-unsent': 'Not sent: exported while paired with another shop. Export again to send it here.',
    inInbox: (n) => '· ' + n + ' in the inbox, not yet ' + (n === 1 ? 'a job' : 'jobs'), noJobs: 'No jobs in production yet.',
    waiting: (n) => n === 1 ? 'No jobs yet. One file is in the inbox, waiting for the shop to make it a job.'
      : 'No jobs yet. ' + n + ' files are in the inbox, waiting for the shop to make them jobs.', more: (n) => 'and ' + n + ' more',
    // What is wrong with the connection, in words of our own: a code is never shown.
    problems: {offline: "Khayt didn't answer. Check that it is open on the shop's computer.",
      'unsigned-answer': "Couldn't check that the answer came from your shop. Nothing is sent until that can be checked.",
      'device-clock': "This computer's clock and Khayt's don't match. Set both to the right time.",
      'not-told': "Unpaired here, but Khayt couldn't be told. If this computer is still listed in its Connected apps, click Sign out… there.",
      unpaired: 'The shop unpaired this computer. Pair again to send files.', other: "Khayt couldn't answer just now, trying again.",
      permission: 'OrcaSlicer needs your OK to reach the computer running Khayt. Click Refresh, then allow it.'},
    pair_other: "Pairing didn't finish. Look at Khayt on the computer, then click Pair again.",
    'khayt-switched-off': 'Khayt is not taking files from slicers right now. On the computer, turn on Accept files from slicers in Connected apps.',
    'khayt-too-old': 'This Khayt cannot take files from OrcaSlicer. Update Khayt on the computer, then try again.',
    pair_permission: 'OrcaSlicer needs your OK to reach the computer running Khayt. Allow it, then click Pair again.',
    pair_offline: 'Khayt did not answer. Check the address and that Khayt is open, then click Pair again.',
    pair_address: 'Type the address Khayt shows, like 192.0.2.20:3219.',
    'pair_pairing-closed': "Khayt isn't waiting for a slicer. In Connected apps click Pair a slicer, then click Pair here within two minutes.",
    'pair_pairing-busy': 'Khayt is pairing another slicer. Try again in a minute.',
    pair_denied: 'The pairing was declined in Khayt. If that was a mistake, click Pair again.',
    pair_expired: 'Nobody approved this in Khayt in time. Click Pair a slicer there, then click Pair again.',
    // Keyed on the server's reason, never its English: each Khayt app names its own place for the switch.
    'pair_connectors-off': 'Khayt is not taking files from slicers right now. On the computer, turn on Accept files from slicers in Connected apps, then click Pair again.',
    'pair_http-404': "This address can't pair with OrcaSlicer. Check that it is the one Khayt shows. If it is, update Khayt there, then click Pair again.",
    held: 'Waiting: Khayt is not taking files from slicers', again: 'Send again',
    cutOff: 'Waiting: the upload was cut off, trying again',
    remove: 'Remove', removeTitle: (f) => 'Remove ' + f + '?', removeCut: 'Your shop may already have this file. Check in Khayt.',
    removeWaits: "It won't be sent. ", removeAgain: "It won't be sent again. ",
    removing: 'Will be removed once sending ends, unless Khayt has it by then',
    stuck: "Not removed: the copy kept here couldn't be deleted, so the file may still be sent. Try again in a moment",
    stuckFailed: "Not removed: the copy kept here couldn't be deleted, so the file stays in the list. Try again in a moment",
    removeWhat: (size) => 'This deletes only the copy kept here for sending (' + size + "). Files in your own folders are not touched. If you never exported it, you'd have to slice it again.",
    removeGone: "The copy kept here is already gone, so this only takes the row off the list. If you never exported it, you'd have to slice it again.",
    units: ['KB', 'MB', 'GB'], showAll: 'Show all', showFewer: 'Show fewer',
    files: (n) => n === 1 ? 'One file' : n + ' files', copies: (n, size) => (n === 1 ? 'its copy here takes ' : 'their copies here take ') + size,
    // Figma page 20, S4: Unpair asks first while files wait.
    unpairTitle: 'Unpair from this shop?', keep: 'Cancel',
    unpairWhat: (n) => n === 1 ? "One file is still waiting and won't be sent." : n + " files are still waiting and won't be sent.",
    staleStranger: (t) => 'Not connected to your shop · showing ' + t,
    // Figma page 20, S3 (476:309 / 476:388): another Khayt at the shop's address.
    stranger: "Khayt at this address doesn't know this computer", heldStranger: "Waiting: this Khayt doesn't know this computer",
    strangerHow: 'Nothing is sent there, and your files wait. If Khayt has a new address, change it here. If the shop removed this computer, click Unpair.',
    noStep: 'Not sending: this process preset has no Khayt step',
    noStepHow: 'In Process ▸ Others (Advanced on), under Slicing Pipeline Plugin, click Add plugin and pick “Khayt: send to inbox”. Save the preset to keep it.',
    move: 'Change address', moveTitle: "Khayt's address", save: 'Save', cancel: 'Cancel', saving: 'Checking…', version: (v) => 'Version ' + v,
    moveHow: 'If the computer running Khayt has a new address, enter the one Khayt shows in Connected apps. You stay paired.',
    moveWhy: {offline: 'No answer from Khayt at that address. The old address is kept.',
      other: "That isn't the Khayt this computer is paired with. The old address is kept.",
      address: 'Type the address Khayt shows, like 192.0.2.20:3219.',
      permission: 'OrcaSlicer needs your OK to reach that address. Allow it, then click Save again.',
      'switched-off': 'Khayt is not taking files from slicers right now, so the address could not be checked. The old address is kept.',
      unsure: 'The address could not be checked just now. The old address is kept. Try again.'},
    new: 'Waiting to send', asking: 'Waiting to send', announced: 'Sending…', done: 'In the Khayt inbox', failed: 'Not sent',
    sameAs: (f) => 'Same file as ' + f + ', already in the inbox',
    'in-inbox': 'In the Khayt inbox', 'left-inbox': 'Taken by the shop', expired: 'No longer in the inbox', gone: 'No longer in the inbox',
    'earlier-pairing': 'Sent under an earlier pairing',
    // The Mac's own words (Khayt queue.* and mac.life_badge_*): tests/test_app.py holds them equal.
    stage: {pending: 'Pending', printing: 'Printing', post: 'Post-Processing', qc: 'QC', on_hold: 'On Hold'},
    machine: {service: 'Under service', retired: 'Retired'},
    // The price card (Figma page 20, 186:237 / 186:261 / 186:294).
    plate: 'This plate', qtyLabel: 'Qty', priceL: 'Price', costL: 'Cost', markupL: 'Markup', marginL: 'Margin', belowCost: 'Below cost',
    riyal: 'Saudi riyal', each: (q, u) => [q + ' × ', u], about: (u) => ['about ', u, ' each'], rounded: 'rounded', roundedTo: (s) => 'rounded to ' + s,
    ofPrice: (p) => p + ' of price', pricing: 'Pricing…', priced: "Priced by Khayt on the shop's computer", assumed: 'some rates assumed',
    unreachable: "Couldn't reach Khayt · no price shown", retry: 'Retry',
    // Orca hands a plugin the G-code only when it is exported or sent (psGCodePostProcess), so
    // the price comes then, never at Slice (Figma page 20, P7 380:277 / 380:297).
    export: "Export or send this plate's G-code to see its price.",
    unpriced: {'no-material': (t) => t ? 'Add a ' + t + ' spool in Khayt to price this' : 'Add a spool of this material in Khayt to price this',
      'no-currency': "Set the shop's currency in Khayt to price this", 'bad-facts': "This plate can't be priced"}},
  ar: {language: 'اللغة', auto: 'تلقائي', self: 'العربية', brand: 'خيط', tagline: 'أرسل الملفات المقطّعة إلى صندوق ورشتك.', pairTitle: 'الإقران بورشتك',
    pairHow: 'في تطبيق خيط افتح «التطبيقات المتصلة» وفعّل «قبول الملفات من برامج التقطيع» واضغط «إقران برنامج تقطيع»، ثم أدخل العنوان الذي يظهر.', pair: 'إقران',
    checkHow: 'تأكد أن خيط يعرض الرقم نفسه، ثم وافق هناك:', queue: 'قائمة أعمال الورشة',
    machines: 'الآلات', sent: 'ملفات من هذا الجهاز', refresh: 'تحديث', unpair: 'إلغاء الإقران',
    refreshing: 'جارٍ التحديث…', updated: (t) => 'حُدّث ' + t, stale: (t) => 'تعذّر الوصول إلى خيط · المعروض من ' + t,
    why: {'wrong-kind': 'ليس ملف G-code', 'too-large': 'أكبر مما يقبله صندوق الورشة', 'inbox-full': 'صندوق الورشة ممتلئ',
      'hash-mismatch': 'وصل تالفًا', 'gave-up': 'لم يردّ خيط',
      'maybe-there': 'ربما وصل هذا الملف إلى الورشة من قبل',
      'unknown-slice': 'لم تعد الورشة تنتظر هذا الملف', 'not-awaiting-file': 'لم تعد الورشة تنتظر هذا الملف',
      'device-revoked': 'أُلغي إقران هذا الجهاز', 'device-unknown': 'أُلغي إقران هذا الجهاز',
      'disk-full': 'قرص هذا الجهاز ممتلئ. وفّر مساحة ثم صدِّره مرة أخرى', 'not-kept': 'تعذّر حفظ نسخة لإرسالها. صدِّره مرة أخرى',
      'not-paired-then': 'صُدِّر دون إقران. أقرن هذا الجهاز ثم صدِّره مرة أخرى',
      other: 'تعذّر الإرسال'},
    waitWhy: (r) => 'بانتظار الإرسال: ' + r, whyWait: {'device-clock': 'ساعة هذا الجهاز لا تطابق ساعة خيط',
      'unsigned-answer': 'تعذّر التحقق من أن الرد من ورشتك', other: 'لم يقبله خيط بعد، وستُعاد المحاولة',
      permission: 'يحتاج OrcaSlicer إلى موافقتك للوصول إلى خيط'},
    'earlier-pairing-unsent': 'لم يُرسَل: صُدِّر أثناء الإقران بورشة أخرى. صدِّره مرة أخرى لإرساله إلى هنا.',
    inInbox: (n) => '· في الصندوق ' + n + '، لم ' + (n === 1 ? 'يصبح عملًا' : 'تصبح أعمالًا') + ' بعد', noJobs: 'لا أعمال قيد الإنتاج بعد.',
    // Arabic counts: one, two (dual), 3–10 (plural), 11 and up (singular accusative).
    waiting: (n) => 'لا أعمال بعد. ' + (n === 1 ? 'في الصندوق ملف واحد ينتظر أن تجعله الورشة عملًا.'
      : n === 2 ? 'في الصندوق ملفان ينتظران أن تجعلهما الورشة عملين.'
      : 'في الصندوق ' + n + (n <= 10 ? ' ملفات' : ' ملفًا') + ' تنتظر أن تجعلها الورشة أعمالًا.'), more: (n) => 'و' + n + ' غيرها',
    problems: {offline: 'لم يردّ خيط. تحقّق من أنه مفتوح على حاسوب الورشة.',
      'unsigned-answer': 'تعذّر التحقق من أن الرد من ورشتك. لن يُرسَل شيء قبل التحقق من ذلك.',
      'device-clock': 'ساعة هذا الجهاز لا تطابق ساعة خيط. اضبط الساعتين على الوقت الصحيح.',
      'not-told': 'أُلغي الإقران هنا، لكن تعذّر إبلاغ خيط. إن كان هذا الجهاز ما زال مدرجًا في «التطبيقات المتصلة»، فاضغط «تسجيل الخروج…» هناك.',
      unpaired: 'ألغت الورشة إقران هذا الجهاز. أقرنه مرة أخرى لإرسال الملفات.', other: 'لم يتمكّن خيط من الرد الآن، وستُعاد المحاولة.',
      permission: 'يحتاج OrcaSlicer إلى موافقتك للوصول إلى الحاسوب الذي يعمل عليه خيط. اضغط «تحديث» ثم اسمح بذلك.'},
    pair_other: 'لم يكتمل الإقران. راجع خيط على الحاسوب ثم اضغط «إقران» مرة أخرى.',
    'khayt-switched-off': 'خيط لا يستقبل ملفات برامج التقطيع الآن. على الحاسوب فعّل «قبول الملفات من برامج التقطيع» في «التطبيقات المتصلة».',
    'khayt-too-old': 'نسخة خيط هذه لا تستقبل ملفات OrcaSlicer. حدّث خيط على الحاسوب ثم حاول مرة أخرى.',
    pair_permission: 'يحتاج OrcaSlicer إلى موافقتك للوصول إلى الحاسوب الذي يعمل عليه خيط. اسمح بذلك ثم اضغط «إقران» مرة أخرى.',
    pair_offline: 'لم يردّ خيط. تحقّق من العنوان ومن أن تطبيق خيط مفتوح، ثم اضغط «إقران» مرة أخرى.',
    pair_address: 'اكتب العنوان الذي يعرضه خيط، مثل 192.0.2.20:3219.',
    'pair_pairing-closed': 'خيط لا ينتظر برنامج تقطيع الآن. في «التطبيقات المتصلة» اضغط «إقران برنامج تقطيع»، ثم اضغط «إقران» هنا خلال دقيقتين.',
    'pair_pairing-busy': 'يُقرن خيط الآن برنامج تقطيع آخر. حاول مرة أخرى بعد دقيقة.',
    pair_denied: 'رُفض الإقران في خيط. إن كان ذلك عن طريق الخطأ، فاضغط «إقران» مرة أخرى.',
    pair_expired: 'لم يوافق أحد على الإقران في خيط في الوقت المحدد. اضغط «إقران برنامج تقطيع» هناك، ثم اضغط «إقران» مرة أخرى.',
    'pair_connectors-off': 'خيط لا يستقبل ملفات برامج التقطيع الآن. على الحاسوب فعّل «قبول الملفات من برامج التقطيع» في «التطبيقات المتصلة»، ثم اضغط «إقران» مرة أخرى.',
    'pair_http-404': 'لا يمكن الإقران مع OrcaSlicer على هذا العنوان. تأكّد من أنه العنوان الذي يعرضه خيط. إن كان كذلك، فحدّث خيط هناك ثم اضغط «إقران» مرة أخرى.',
    held: 'بانتظار الإرسال: خيط لا يستقبل ملفات برامج التقطيع الآن', again: 'أرسل مرة أخرى',
    cutOff: 'بانتظار الإرسال: انقطع الإرسال، وستُعاد المحاولة',
    remove: 'إزالة', removeTitle: (f) => 'إزالة ' + f + '؟', removeCut: 'ربما وصل هذا الملف إلى ورشتك. تحقّق من ذلك في خيط.',
    removeWaits: 'لن يُرسَل الملف. ', removeAgain: 'لن يُرسَل مرة أخرى. ',
    removing: 'سيُزال عند انتهاء الإرسال، ما لم يكن قد وصل إلى خيط',
    stuck: 'لم يُزَل الملف: تعذّر حذف النسخة المحفوظة هنا، لذلك قد يُرسَل. حاول مرة أخرى بعد قليل',
    stuckFailed: 'لم يُزَل الملف: تعذّر حذف النسخة المحفوظة هنا، لذلك يبقى في القائمة. حاول مرة أخرى بعد قليل',
    removeWhat: (size) => 'يحذف هذا النسخة المحفوظة هنا للإرسال فقط (' + size + '). لا تتأثر الملفات في مجلداتك. إن لم تصدِّره من قبل، فستحتاج إلى تقطيعه من جديد.',
    removeGone: 'لم تعد النسخة المحفوظة هنا موجودة، لذلك يُزال السطر من القائمة فقط. إن لم تصدِّره من قبل، فستحتاج إلى تقطيعه من جديد.',
    units: ['كيلوبايت', 'ميغابايت', 'غيغابايت'], showAll: 'عرض الكل', showFewer: 'عرض أقل',
    files: (n) => n === 1 ? 'ملف واحد' : n === 2 ? 'ملفان' : n + (n % 100 >= 3 && n % 100 <= 10 ? ' ملفات' : n % 100 >= 11 ? ' ملفًا' : ' ملف'),
    copies: (n, size) => (n === 1 ? 'تشغل نسخته هنا ' : n === 2 ? 'تشغل نسختاهما هنا ' : 'تشغل نسخها هنا ') + size,
    unpairTitle: 'إلغاء الإقران بهذه الورشة؟', keep: 'رجوع',   // «إلغاء» beside «إلغاء الإقران» would read as the same
    unpairWhat: (n) => n === 1 ? 'ما زال ملف واحد بانتظار الإرسال، ولن يُرسَل.' : n === 2 ? 'ما زال ملفان بانتظار الإرسال، ولن يُرسَلا.'
      : 'ما زال ' + n + (n <= 10 ? ' ملفات' : ' ملفًا') + ' بانتظار الإرسال، ولن تُرسَل.',
    staleStranger: (t) => 'غير متصل بورشتك · المعروض من ' + t,
    stranger: 'خيط على هذا العنوان لا يعرف هذا الجهاز', heldStranger: 'بانتظار الإرسال: خيط هذا لا يعرف هذا الجهاز',
    strangerHow: 'لا يُرسَل إليه شيء، وملفاتك تنتظر. إن تغيّر عنوان خيط فغيّره من هنا. وإن أزالت الورشة هذا الجهاز فاضغط «إلغاء الإقران».',
    // The step's own name is what OrcaSlicer lists, in English: STEP_NAME keeps it one piece.
    noStep: 'لا يُرسَل شيء: إعداد العملية هذا ليس فيه خطوة خيط',
    noStepHow: 'في \u2066Process ▸ Others\u2069 (مع تفعيل Advanced)، تحت Slicing Pipeline Plugin، اضغط Add plugin واختر \u2066' + STEP_NAME + '\u2069. احفظ الإعداد ليبقى.',
    move: 'تغيير العنوان', moveTitle: 'عنوان خيط', save: 'حفظ', cancel: 'إلغاء', saving: 'جارٍ التحقّق…', version: (v) => 'الإصدار ' + v,
    moveHow: 'إن تغيّر عنوان الحاسوب الذي يعمل عليه خيط، فأدخل العنوان الذي يعرضه خيط في «التطبيقات المتصلة». يبقى الإقران كما هو.',
    moveWhy: {offline: 'لم يردّ خيط على هذا العنوان. بقي العنوان السابق.',
      other: 'هذا ليس خيط الذي اقترن به هذا الجهاز. بقي العنوان السابق.',
      address: 'اكتب العنوان الذي يعرضه خيط، مثل 192.0.2.20:3219.',
      permission: 'يحتاج OrcaSlicer إلى موافقتك للوصول إلى هذا العنوان. اسمح بذلك ثم اضغط «حفظ» مرة أخرى.',
      'switched-off': 'خيط لا يستقبل ملفات برامج التقطيع الآن، فتعذّر التحقّق من العنوان. بقي العنوان السابق.',
      unsure: 'تعذّر التحقّق من العنوان الآن. بقي العنوان السابق. حاول مرة أخرى.'},
    new: 'بانتظار الإرسال', asking: 'بانتظار الإرسال', announced: 'جارٍ الإرسال…', done: 'في صندوق خيط', failed: 'لم يُرسَل',
    sameAs: (f) => 'مطابق لـ ' + ltr(f) + '، وهو في الصندوق بالفعل',
    'in-inbox': 'في صندوق خيط', 'left-inbox': 'أخذته الورشة', expired: 'لم يعد في الصندوق', gone: 'لم يعد في الصندوق',
    'earlier-pairing': 'أُرسل في إقران سابق',
    stage: {pending: 'بانتظار', printing: 'قيد الطباعة', post: 'ما بعد الطباعة', qc: 'مراقبة الجودة', on_hold: 'متوقف مؤقتاً'},
    machine: {service: 'تحت الصيانة', retired: 'خارج الخدمة'},
    // The price card (Figma page 20, 186:314 / 186:338 / 186:371). Western digits, as the Mac's.
    plate: 'هذه الصينية', qtyLabel: 'الكمية', priceL: 'السعر', costL: 'التكلفة', markupL: 'الإضافة على التكلفة', marginL: 'الهامش', belowCost: 'أقل من التكلفة',
    riyal: 'ريال سعودي', each: (q, u) => [q + ' × ', u], about: (u) => ['نحو ', u, ' للقطعة'], rounded: 'مقرَّب', roundedTo: (s) => 'مقرَّب إلى ' + s,
    ofPrice: (p) => p + ' من السعر', pricing: 'جارٍ التسعير…', priced: 'سعّره خيط على حاسوب الورشة', assumed: 'بعض المعدّلات مفترضة',
    unreachable: 'تعذّر الوصول إلى خيط · لا يُعرض سعر', retry: 'إعادة المحاولة',
    export: 'صدّر G-code هذه الصينية أو أرسله لترى سعرها.',
    unpriced: {'no-material': (t) => t ? 'أضف بكرة ' + t + ' في خيط لتسعير هذه الصينية' : 'أضف بكرة من هذه الخامة في خيط لتسعير هذه الصينية',
      'no-currency': 'حدّد عملة الورشة في خيط لتسعير هذه الصينية', 'bad-facts': 'تعذّر تسعير هذه الصينية'}},
};
// The tab's language: the person's choice in the header (kept by the plugin in Orca's data
// folder), or Auto: the system's, as OrcaSlicer's own list has no Arabic (Figma page 20, L1–L3).
// plugin.py writes the saved choice into SAVED before Orca loads the page, so it opens in it.
const SAVED = 'auto';
const system = () => (navigator.language || 'en').toLowerCase().startsWith('ar') ? 'ar' : 'en';
let W = WORDS.en, choice = 'auto', wanted = null, lastView = null;
const known = (c) => c === 'en' || c === 'ar' ? c : 'auto';
const options = ['auto', 'en', 'ar'].map((value) => {
  const o = document.createElement('option'); o.value = value; $('lang').appendChild(o); return o;
});
// Each language named in itself; Auto says, in the tab's language, which one it follows now.
options[1].textContent = WORDS.en.self; options[1].lang = 'en';
options[2].textContent = WORDS.ar.self; options[2].lang = 'ar';
function speak(c) {
  choice = known(c);
  const lang = choice === 'auto' ? system() : choice;
  W = WORDS[lang];
  document.documentElement.lang = lang; document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
  for (const el of document.querySelectorAll('[data-w]')) el.textContent = W[el.dataset.w];
  options[0].textContent = W.auto + ' · ' + WORDS[system()].self; options[0].lang = lang;
  $('lang').value = choice; sayMove();
  if (lastView) draw(lastView);
}

// "Change address": the card stays open until the new address is saved or it is cancelled.
let moveWhy = null, saving = false;
function sayMove() {
  $('moveWhyRow').hidden = !moveWhy; $('moveWhy').textContent = moveWhy ? (W.moveWhy[moveWhy] || W.moveWhy.unsure) : '';
  $('moveSave').disabled = saving; $('moveSave').textContent = saving ? W.saving : W.save;
}
function openMove(open) {
  $('moveCard').hidden = !open; moveWhy = null; saving = false; sayMove();
  if (open) { $('newAddr').value = (lastView && lastView.address) || ''; $('newAddr').focus(); }
}
function saveMove() {
  if (saving) return;
  saving = true; moveWhy = null; sayMove();
  orca.postMessage({type: 'move', address: $('newAddr').value});
}

function row(parent, cells, cls) {
  const r = document.createElement('div'); r.className = 'row' + (cls ? ' ' + cls : '');
  for (const cell of cells) {
    if (cell && cell.nodeType) { r.appendChild(cell); continue; }
    const [text, cls] = cell;
    const s = document.createElement('div'); s.className = cls || ''; if (Array.isArray(text)) s.append(...text); else s.textContent = text == null ? '' : String(text);
    r.appendChild(s);
  }
  parent.appendChild(r);
}
// Formatting only (the currency's places, grouped, Western digits); every figure is the shop's.
// In Arabic each figure is isolated left to right (U+2066…U+2069), so "−4.8%" keeps its
// minus in front instead of the bidi algorithm moving it to the end.
const ltr = (s) => W === WORDS.ar ? '\u2066' + s + '\u2069' : s;
// A currency's own places: the shop app's lib/currencies.js MINOR_DIGITS (tests hold them equal).
const MINOR_DIGITS = {KWD: 3, BHD: 3, OMR: 3, TND: 3, IQD: 3, JOD: 3, JPY: 0, KRW: 0};
const digitsOf = (cur) => Object.prototype.hasOwnProperty.call(MINOR_DIGITS, cur) ? MINOR_DIGITS[cur] : 2;
const places = (n, d) => Number(n).toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d});
// [minus, figure]: the real minus sign, and none in front of a figure shown as zero.
const signed = (n, d) => { const f = places(Math.abs(n), d); return [Number(n) < 0 && /[1-9]/.test(f) ? '\u2212' : '', f]; };
const amount = (n, cur) => ltr(places(n, digitsOf(cur)));
const pct = (n) => ltr(signed(n, 1).join('') + '%');
// Signs written before the number; every other currency is its code, after it: the shop app's
// lib/currencies.js CURRENCIES (tests hold them equal). The riyal is always its official symbol.
const BEFORE = {USD: '$', EUR: '€', GBP: '£', CAD: 'CA$', AUD: 'A$', CHF: 'CHF', TRY: '₺', INR: '₹', JPY: '¥', CNY: '¥', KRW: '₩', BRL: 'R$', MXN: '$', ZAR: 'R', NGN: '₦'};
// The Saudi Central Bank's shape, exactly as in the shop app's lib/invoice-document.js: never redrawn or mirrored.
const RIYAL = ['M699.62,1113.02h0c-20.06,44.48-33.32,92.75-38.4,143.37l424.51-90.24c20.06-44.47,33.31-92.75,38.4-143.37l-424.51,90.24Z',
  'M1085.73,895.8c20.06-44.47,33.32-92.75,38.4-143.37l-330.68,70.33v-135.2l292.27-62.11c20.06-44.47,33.32-92.75,38.4-143.37l-330.68,70.27V66.13c-50.67,28.45-95.67,66.32-132.25,110.99v403.35l-132.25,28.11V0c-50.67,28.44-95.67,66.32-132.25,110.99v525.69l-295.91,62.88c-20.06,44.47-33.33,92.75-38.42,143.37l334.33-71.05v170.26l-358.3,76.14c-20.06,44.47-33.32,92.75-38.4,143.37l375.04-79.7c30.53-6.35,56.77-24.4,73.83-49.24l68.78-101.97v-.02c7.14-10.55,11.3-23.27,11.3-36.97v-149.98l132.25-28.11v270.4l424.53-90.28Z'];
function riyal() {
  const at = (el, o) => { for (const k of Object.keys(o)) el.setAttribute(k, o[k]); return el; };
  const make = (name) => document.createElementNS('http://www.w3.org/2000/svg', name);
  const svg = at(make('svg'), {'class': 'riyal', viewBox: '0 0 1124.14 1256.39', role: 'img', 'aria-label': W.riyal, focusable: 'false'});
  for (const d of RIYAL) svg.appendChild(at(make('path'), {d}));
  return svg;
}
// An amount, the same in English and Arabic (Figma page 20, M1 534:325…534:1169): one piece, left to
// right, never broken over two lines. A loss: "−€ 8.60"; in riyals the symbol, the minus, the number.
function money(n, cur) {
  const [minus, figure] = signed(n, digitsOf(cur)), s = document.createElement('span');
  s.className = 'amt'; s.dir = 'ltr';
  if (cur === 'SAR') s.append(riyal(), '\u00a0' + minus + figure);
  else if (Object.prototype.hasOwnProperty.call(BEFORE, cur)) s.append(minus + BEFORE[cur] + '\u00a0' + figure);
  else s.append(minus + figure + '\u00a0' + cur);
  return s;
}
// Pieces of one line (words, or lists of words and amounts) with " · " between them.
const dots = (pieces) => pieces.flatMap((p, i) => (i ? [' · '] : []).concat(p));
// "3 × unit" only when it adds up to the total as shown. Khayt #3224 says so (unitExact); an older
// Khayt does not, so the shown figures are compared here too (a check, never a figure shown).
const minor = (n, cur) => Math.round(Number(n) * Math.pow(10, digitsOf(cur)));
const addsUp = (p) => p.unitExact !== false && minor(p.unit, p.currency) * p.qty === minor(p.total, p.currency);
let qty = 1, qtyTimer = null;
function pricing() {
  $('priceBody').replaceChildren(); $('priceFoot').hidden = true;
  row($('priceBody'), [[W.pricing, 'grow muted']]);
}
function drawPrice(v) {
  const p = v.paired ? v.price : null;
  $('priceCard').hidden = !p;
  if (!p || qtyTimer) return;          // a quantity being chosen: "Pricing…" until it is asked
  // Before the first export there is no plate to count: no stepper, just how to get a price.
  $('stepper').hidden = $('qtyLabel').hidden = p.state === 'export';
  if (p.state === 'export') {
    $('priceFoot').hidden = true; $('priceBody').replaceChildren();
    return row($('priceBody'), [[W.export, 'grow muted']]);
  }
  qty = p.qty || 1; $('qty').textContent = String(qty);
  $('qMinus').disabled = qty <= 1; $('qPlus').disabled = qty >= 999;
  const body = $('priceBody'); body.replaceChildren(); $('priceFoot').hidden = true;
  if (p.state === 'asking') return pricing();
  if (p.state === 'unreachable') {
    const retry = document.createElement('button'); retry.textContent = W.retry;
    retry.onclick = () => { pricing(); orca.postMessage({type: 'price-retry'}); };
    return row(body, [[W.unreachable, 'grow warn'], retry]);
  }
  if (p.state === 'unpriced') {
    const say = W.unpriced[p.reason];
    return row(body, [[typeof say === 'function' ? say(p.type) : (say || W.unpriced['bad-facts']), 'grow muted']]);
  }
  if (p.state !== 'on') return void ($('priceCard').hidden = true);
  row(body, [[W.priceL, 'grow'], [[money(p.total, p.currency)], 'big']]);
  const sub = [];
  if (p.qty > 1) sub.push(addsUp(p) ? W.each(p.qty, money(p.unit, p.currency)) : W.about(money(p.unit, p.currency)));
  if (p.rounded) sub.push(p.round ? W.roundedTo(amount(p.round.step, p.currency)) : W.rounded);
  if (sub.length) row(body, [[dots(sub), 'grow muted']]);
  if (p.cost) row(body, [[W.costL, 'grow'], [[money(p.cost.total, p.currency)], 'num']]);
  if (p.margin) {
    // Page 20, M2: a share of the cost is a markup, the Khayt apps' word; a share of the price is a margin.
    const markup = p.margin.pctOnCost != null, share = markup ? pct(p.margin.pctOnCost) : W.ofPrice(pct(p.margin.pct));
    const loss = p.margin.amount != null ? minor(p.margin.amount, p.currency) < 0 : Number(p.margin.pct) < 0;   // as shown: none at 0.00
    const label = [markup ? W.markupL : W.marginL];
    if (loss) { const below = document.createElement('div'); below.className = 'warn'; below.textContent = W.belowCost; label.push(below); }
    row(body, [[label, 'grow'], [dots(p.margin.amount != null ? [[money(p.margin.amount, p.currency)], share] : [share]), 'num' + (loss ? ' warn' : '')]], loss ? 'mid' : '');
  }
  $('priceFoot').hidden = false;
  $('priceFoot').textContent = W.priced + (p.basis === 'measured' ? '' : ' · ' + W.assumed);
}
// Clicks change the number at once; the Mac is asked 600 ms after the last one.
function step(by) {
  qty = Math.max(1, Math.min(999, qty + by)); $('qty').textContent = String(qty);
  $('qMinus').disabled = qty <= 1; $('qPlus').disabled = qty >= 999;
  pricing(); clearTimeout(qtyTimer);
  qtyTimer = setTimeout(() => { qtyTimer = null; orca.postMessage({type: 'qty', qty}); }, 600);
}
const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);   // a reason may be anyone's word
// Decimal, as Finder and Explorer's drives count: 18 MB, 1.2 GB, never "0 KB".
function bytes(n) {
  const [value, unit] = n < 999500 ? [Math.max(1, Math.round(n / 1e3)), 0] : n < 999.5e6 ? [Math.round(n / 1e6), 1] : [(n / 1e9).toFixed(1), 2];
  return ltr(String(value)) + '\u00a0' + W.units[unit];   // never broken over two lines
}
let asking = null;   // the row whose "Remove" asks now: one at a time
function drawSent(v, focus) {
  // Drawn anew each time, so the button the person is on keeps the focus.
  const on = document.activeElement; focus = focus || (on && on.dataset && on.dataset.f); let there = false;
  const buttons = {};
  const button = (key, text, cls, press) => {
    const b = document.createElement('button'); b.textContent = text; b.className = cls; b.dataset.f = key; b.onclick = press;
    buttons[key] = b; return b;
  };
  const div = (text, cls) => { const d = document.createElement('div'); d.className = cls; d.textContent = text; return d; };
  $('sent').replaceChildren();
  for (const s of v.sent.slice().reverse()) {
    const quiet = [null, undefined, 'offline', 'busy', 'rate', 'not-paired'];   // plain "waiting" says enough
    const held = s.state === 'failed' || s.state === 'done' ? null   // sent once the reason is gone
      : s.reason === 'connectors-off' ? W.held : s.reason === 'stranger' ? W.heldStranger
      : quiet.includes(s.reason) ? (s.cut && !s.sending ? W.cutOff : null)
      : W.waitWhy(s.reason === 'inbox-full' ? W.why[s.reason]
        : ['too-large', 'wrong-kind'].includes(s.reason) ? W.whyWait['unsigned-answer']   // had the shop said it, the file would not wait
        : own(W.whyWait, s.reason) ? W.whyWait[s.reason] : W.whyWait.other);
    const said = held ? held : s.sameAs && s.state !== 'failed' ? W.sameAs(s.sameAs)
      : s.state === 'done' ? (W[s.shop] || W.done) : (W[s.state] || s.state);
    const failed = s.state === 'failed';
    const why = failed ? (own(W.why, s.reason) ? W.why[s.reason] : W.why.other) : '';
    const line = failed && s.reason === 'earlier-pairing' ? W['earlier-pairing-unsent'] : failed ? said + ' · ' + why : said;
    const cls = failed ? 'warn' : 'muted';
    if (s.remove && asking === s.id) {
      there = true;
      const q = document.createElement('div'); q.className = 'row ask';
      const title = document.createElement('b'); title.textContent = W.removeTitle(ltr(s.file)); q.appendChild(title);
      if (s.maybe) q.appendChild(div(W.removeCut, 'warn'));
      const first = failed ? '' : s.maybe ? W.removeAgain : W.removeWaits;
      q.appendChild(div(first + (s.size == null ? W.removeGone : W.removeWhat(bytes(s.size))), 'muted'));
      const back = () => { asking = null; drawSent(v, 'remove:' + s.id); };
      const btns = div('', 'btns');
      btns.appendChild(button('yes:' + s.id, W.remove, '', () => { asking = null; orca.postMessage({type: 'remove', id: s.id, warned: !!s.maybe}); }));
      btns.appendChild(button('no:' + s.id, W.keep, '', back));
      q.appendChild(btns); q.onkeydown = (e) => { if (e.key === 'Escape') back(); };
      $('sent').appendChild(q); continue;
    }
    if (!s.again && !held && !s.remove) { row($('sent'), [[s.file, 'grow mono'], [line, cls]]); continue; }
    // Two lines: the file over why it waits and what its copy takes, and the buttons.
    const two = div('', 'two'); two.appendChild(div(s.file, 'mono'));
    if (s.size == null) two.appendChild(div(line, cls));
    else {
      const fit = div('', cls + ' fit'), inner = div('', '');
      for (const text of [line, bytes(s.size)]) { const t = document.createElement('span'); t.textContent = text; inner.appendChild(t); }
      fit.appendChild(inner); two.appendChild(fit);
    }
    // What became of a "Remove": waiting for the try under way to end, or the copy could not be deleted.
    if (s.removing || s.stuck) two.appendChild(div(s.removing ? W.removing : failed ? W.stuckFailed : W.stuck, s.removing ? 'muted' : 'warn'));
    const cells = [two];
    if (s.again) { const b = button('again:' + s.id, W.again, '', () => { b.disabled = true; orca.postMessage({type: 'again', id: s.id}); }); cells.push(b); }
    // None while the file is being sent: that may end with Khayt having it.
    if (s.remove && !s.sending) cells.push(button('remove:' + s.id, W.remove, '', () => { asking = s.id; drawSent(v, 'no:' + s.id); }));
    row($('sent'), cells, 'mid');
  }
  if (!there) asking = null;                             // Khayt has it, or the row is gone
  const all = v.listed;
  if (all && all.files) {
    const cells = [[W.files(all.files) + (all.bytes ? ' · ' + W.copies(all.files, bytes(all.bytes)) : ''), 'grow muted wrap']];
    if (all.more) cells.push(button('all', all.all ? W.showFewer : W.showAll, '', () => orca.postMessage({type: 'all', on: !all.all})));
    row($('sent'), cells, 'mid');
  }
  if (focus && buttons[focus]) buttons[focus].focus();
}
function draw(v) {
  lastView = v;
  // The plugin's saved choice, unless the person just chose another one that it has not saved yet.
  if (wanted) { if (v.lang === wanted) wanted = null; } else if (v.lang && known(v.lang) !== choice) return speak(v.lang);
  drawPrice(v);
  const stranger = v.paired && v.problem === 'stranger';
  $('strangerCard').hidden = !stranger; $('move').hidden = $('unpair').hidden = stranger;   // its buttons are in the notice
  $('stepCard').hidden = !(v.paired && v.noStep === true);
  if (!v.paired) openMove(false);
  if (!v.paired || !v.waiting) $('unpairCard').hidden = true;
  $('unpairWhat').textContent = v.waiting ? W.unpairWhat(v.waiting) : '';
  $('version').textContent = v.version ? W.version(ltr(v.version)) : '';
  $('pairCard').hidden = v.paired; $('actions').hidden = !v.paired;
  $('queueCard').hidden = !v.paired || !v.updatedAt;   // not asked yet, or no answer yet: "no jobs" would be a guess
  $('machinesCard').hidden = !v.paired || !v.machines.length;
  $('sentCard').hidden = !v.sent.length;
  // When the queue is current: "updated 14:02". When a refresh failed: amber, and the
  // last good queue stays on screen (Figma page 20, frame B). Latin digits in both languages.
  const at = v.updatedAt ? new Date(v.updatedAt).toLocaleTimeString('en-GB', {hour: '2-digit', minute: '2-digit'}) : null;
  const stale = !!(v.paired && v.problem && at);
  // Only "offline" is said whole by that line. Whatever else is wrong keeps its own sentence, which says what to do.
  const silent = v.problem === 'offline';
  // Current: one line, "Sample Print Shop · updated 14:02". Stale: the amber line
  // takes its place (frame B).
  $('shop').textContent = (v.shop ? v.shop : W.tagline) + (at && !stale ? ' · ' + W.updated(at) : '');
  $('shop').hidden = stale; $('fresh').hidden = !stale;
  $('fresh').textContent = !stale ? '' : silent || v.problem === 'permission' ? W.stale(at) : W.staleStranger(at);
  $('problem').hidden = !v.problem || (stale && silent) || stranger; $('problem').textContent = !v.problem ? ''
    : String(v.problem).startsWith('khayt-') && own(W, v.problem) ? W[v.problem] : own(W.problems, v.problem) ? W.problems[v.problem] : W.problems.other;
  $('refresh').disabled = false; $('refresh').textContent = W.refresh;
  // No jobs yet: one line says both (the Dec 12 run read "2 in the inbox" beside "no jobs" as a contradiction).
  const waiting = !v.jobs.length && v.inboxWaiting > 0;
  // And an empty inbox says nothing at all ("· 0 in the inbox" was noise).
  $('inbox').textContent = v.inboxWaiting > 0 && !waiting ? W.inInbox(v.inboxWaiting) : '';
  $('jobs').replaceChildren(); $('machines').replaceChildren();
  for (const j of v.jobs) {
    const chip = document.createElement('span'); chip.className = 'chip ' + (W.stage[j.stage] ? j.stage : '');
    chip.textContent = W.stage[j.stage] || j.stage;
    row($('jobs'), [[j.number, 'mono'], [j.file || '—', 'grow muted'], [j.machine || '—', 'muted'], chip]);
  }
  if (!v.jobs.length) row($('jobs'), [[waiting ? W.waiting(v.inboxWaiting) : W.noJobs, 'muted grow']]);
  if (v.more) row($('jobs'), [[W.more(v.more), 'muted grow']]);
  // Page 20, M3: "active" only means not under service or retired, so it is no word. "Printing" when the queue
  // above says so; jobs name their machine, so two machines of one name can't be told apart: no word either.
  const alone = (name) => v.machines.filter((m) => m.name === name).length === 1;
  const prints = (m) => !!m.name && alone(m.name) && v.jobs.some((j) => j.stage === 'printing' && j.machine === m.name);
  for (const m of v.machines) {
    const word = m.state === 'active' ? (prints(m) ? W.stage.printing : '') : own(W.machine, m.state) ? W.machine[m.state] : m.state;
    row($('machines'), [[m.name, 'grow'], ...(word ? [[word, m.state === 'service' ? 'warn' : 'muted']] : [])]);
  }
  drawSent(v);
}
orca.onMessage((m) => {
  if (m.type === 'view') draw(m.view);
  if (m.type === 'check') { $('checkRow').hidden = false; $('check').textContent = m.check; }
  if (m.type === 'paired' || m.type === 'pair-failed') { $('checkRow').hidden = true; $('pairBtn').disabled = false; }
  if (m.type === 'moved') openMove(false);
  if (m.type === 'remove-asks') { asking = m.id; if (lastView) drawSent(lastView, 'no:' + m.id); }   // Khayt may have it by now: said
  if (m.type === 'move-failed') { saving = false; moveWhy = m.reason; sayMove(); }
  if (m.type === 'pair-failed') { $('problem').hidden = false; $('problem').textContent = own(W, 'pair_' + m.reason) ? W['pair_' + m.reason] : W.pair_other; }
});
function pair() {
  if ($('pairBtn').disabled) return;
  $('pairBtn').disabled = true; $('problem').hidden = true;   // what the last try said is over
  orca.postMessage({type: 'pair', address: $('addr').value, name: 'OrcaSlicer'});
}
$('pairBtn').onclick = pair; $('addr').onkeydown = (e) => { if (e.key === 'Enter') pair(); };
$('refresh').onclick = () => { $('refresh').disabled = true; $('refresh').textContent = W.refreshing; orca.postMessage({type: 'refresh'}); };
$('unpair').onclick = $('strangerUnpair').onclick = () => {
  if (!lastView || !lastView.waiting) return orca.postMessage({type: 'unpair'});
  $('unpairCard').hidden = false; $('unpairNo').focus();
};
$('unpairYes').onclick = () => { $('unpairCard').hidden = true; orca.postMessage({type: 'unpair'}); };
$('unpairNo').onclick = () => { $('unpairCard').hidden = true; };
$('move').onclick = $('strangerMove').onclick = () => openMove(true); $('moveCancel').onclick = () => openMove(false);
$('moveSave').onclick = saveMove; $('newAddr').onkeydown = (e) => { if (e.key === 'Enter') saveMove(); };
$('lang').onchange = () => { wanted = $('lang').value; speak(wanted); orca.postMessage({type: 'lang', lang: wanted}); };
$('qMinus').onclick = () => step(-1); $('qPlus').onclick = () => step(1);
speak(SAVED);
document.addEventListener('visibilitychange', () => orca.postMessage({type: document.hidden ? 'hidden' : 'ready'}));
// The process preset can change while the tab is in view: the plugin looks again, and answers only if it did.
setInterval(() => { if (!document.hidden && lastView && lastView.paired) orca.postMessage({type: 'step'}); }, 5000);
orca.postMessage({type: 'ready'});
</script></body></html>
"""


LANGUAGES = ("auto", "en", "ar")


def page(lang: str = "auto") -> str:
    """The page, opening in the saved language choice (an unknown one is Auto)."""
    lang = lang if lang in LANGUAGES else "auto"
    return HTML.replace("const SAVED = 'auto';", "const SAVED = '" + lang + "';", 1)
