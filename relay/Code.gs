/**
 * Sus Rhythms — live relay (Google Apps Script web app)
 *
 * Passes game phases from the ViewBoard to students' iPads, and nominations / votes /
 * Emergency Meeting requests from the iPads back to the board.
 *
 * Storage: CacheService only (in memory, gone within 6 hours). No spreadsheet, no Drive,
 * no email. Nothing about roles is ever sent here: each iPad works out its own role from
 * the game code, so the relay never knows who the imposters are.
 *
 * Student page: opening the /exec link with no action (e.g. /exec?role=CODE, from the QR code)
 * serves the app from GitHub Pages through HtmlService, and the iPad talks to the relay through
 * google.script.run.rpc(). Needs UrlFetchApp: run authorize() once after pasting.
 *
 * Deploy: Deploy > New deployment > Web app > Execute as: Me > Who has access: Anyone.
 * Later updates: Deploy > Manage deployments > pencil > Version: New version > Deploy
 * (keeps the same /exec URL).
 */

var TTL = 21600;          // 6 hours, the CacheService maximum
var SEEN_MS = 20000;      // an iPad counts as connected if it checked in within 20 s
var MAX_PLAYERS = 63;

var APP_URL = 'https://artificialfear.github.io/sus-rhythms/';

// No action → serve the student page from here, the same way the Band Ninja Dojo is served.
// Student iPads on the school network reach Apps Script pages fine but not background requests
// from the GitHub site, so the iPad talks to the relay through google.script.run instead.
function doGet(e) {
  var q = (e && e.parameter) || {};
  if (!q.a) return page_(q);
  return out_(handle_(q));
}

// Called by the relay-served student page (google.script.run.rpc).
function rpc(p) { return handle_(p || {}); }

// Run this once from the editor (select "authorize" → Run) after pasting a new version, so
// Google asks for the permission to load the app page from GitHub.
function authorize() {
  UrlFetchApp.fetch(APP_URL, { muteHttpExceptions: true });
  SpreadsheetApp.openById(ROSTER_SHEET).getName();
}

/* ---------- class rosters from Band Ninja (teacher PIN) ---------- */
// The Band Ninja Tracker (per-block tabs, column A = "Last, First"). This script runs as Mat,
// who owns the sheet, so the board needs no Google sign-in. Locked behind a teacher PIN kept
// in Script Properties (never in the code): the first PIN used is the one that's saved.
// To change it: Project Settings → Script Properties → edit or delete PIN.
var ROSTER_SHEET = '1SMjkABPZx4e1wHdsZ3aRcmyw17SfEYueodGK_UQICIw';
var ROSTER_TABS = { b1: '1st Block', b3: '3rd Block', b4: '4th Block', b6: '6th Block', b7: '7th Block' };
function roster_(p) {
  var C = CacheService.getScriptCache();
  var bad = Number(C.get('pinbad') || 0);
  if (bad >= 5) return { err: 'locked' };
  var pin = String(p.k || '').replace(/[^0-9]/g, '');
  if (pin.length < 4) return { err: 'pin' };
  var props = PropertiesService.getScriptProperties(), saved = props.getProperty('PIN');
  if (!saved) props.setProperty('PIN', pin);
  else if (saved !== pin) { C.put('pinbad', String(bad + 1), 600); return { err: 'pin' }; }
  var ss = SpreadsheetApp.openById(ROSTER_SHEET), data = {}, missing = [];
  for (var id in ROSTER_TABS) {
    var sh = ss.getSheetByName(ROSTER_TABS[id]);
    if (!sh) { missing.push(ROSTER_TABS[id]); continue; }
    data[id] = sh.getRange('A2:A200').getDisplayValues()
      .map(function (r) { return String(r[0] || '').trim(); })
      .filter(function (x) { return !!x; });
  }
  return { ok: true, data: data, missing: missing };
}

function page_(q) {
  var html = appHtml_();
  var role = String(q.role || '').toUpperCase().replace(/[^0-9A-Z]/g, '').slice(0, 6);
  var n = parseInt(q.n, 10); n = (n >= 1 && n <= MAX_PLAYERS) ? n : 0;
  var boot = '<script>window.SUS_GAS=' + JSON.stringify({ role: role, n: n }) + ';</script>';
  html = html.replace(/src="lib\//g, 'src="' + APP_URL + 'lib/');
  var at = html.indexOf('<script');
  html = at >= 0 ? html.slice(0, at) + boot + html.slice(at) : html + boot;
  return HtmlService.createHtmlOutput(html)
    .setTitle('Sus Rhythms')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

// The app page from GitHub Pages, cached for 10 minutes in 90 KB pieces (cache values max out at 100 KB).
function appHtml_() {
  var C = CacheService.getScriptCache();
  var meta = C.get('app:n');
  if (meta) {
    var keys = [];
    for (var i = 0; i < Number(meta); i++) keys.push('app:' + i);
    var got = C.getAll(keys), parts = [];
    for (var j = 0; j < keys.length; j++) { if (got[keys[j]] == null) { parts = null; break; } parts.push(got[keys[j]]); }
    if (parts) return parts.join('');
  }
  var res = UrlFetchApp.fetch(APP_URL + 'index.html?t=' + Date.now(), { muteHttpExceptions: true });
  if (res.getResponseCode() !== 200) throw new Error('Could not load the app page (' + res.getResponseCode() + ')');
  var html = res.getContentText();
  var put = {}, count = 0;
  for (var k = 0; k < html.length; k += 90000) put['app:' + (count++)] = html.slice(k, k + 90000);
  put['app:n'] = String(count);
  try { C.putAll(put, 600); } catch (err) {}
  return html;
}

function doPost(e) {
  var p = {};
  var q = (e && e.parameter) || {};
  for (var k in q) p[k] = q[k];
  if (e && e.postData && e.postData.contents) {
    try {
      var b = JSON.parse(e.postData.contents);
      for (var k2 in b) p[k2] = b[k2];
    } catch (err) {}
  }
  return out_(handle_(p));
}

function out_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function handle_(p) {
  try {
    var a = String(p.a || 'ping');
    if (a === 'ping') return { ok: true, t: Date.now() };
    if (a === 'roster') return roster_(p);
    var r = String(p.r || '').toUpperCase().replace(/[^0-9A-Z]/g, '');
    if (r.length !== 6) return { err: 'code' };
    var C = CacheService.getScriptCache();
    switch (a) {
      case 'host':  return host_(C, r, p);
      case 'poll':  return poll_(C, r, p);
      case 'reset': return reset_(C, r, p);
      case 'join':  return join_(C, r, p);
      case 'state': return state_(C, r, p);
      case 'vote':  return vote_(C, r, p);
      case 'nom':   return nom_(C, r, p);
      case 'sos':   return sos_(C, r, p);
    }
    return { err: 'action' };
  } catch (err) {
    return { err: 'server', msg: String(err && err.message || err) };
  }
}

/* ---------- helpers ---------- */
function num_(x) { var n = parseInt(x, 10); return (n >= 1 && n <= MAX_PLAYERS) ? n : 0; }
function hostOk_(C, r, s) {
  s = String(s || '');
  if (s.length < 8) return false;
  var h = C.get('h:' + r);
  if (!h) { C.put('h:' + r, s, TTL); return true; }   // first board to talk owns this game code
  return h === s;
}
function room_(C, r) {
  var s = C.get('s:' + r);
  if (!s) return null;
  try { return JSON.parse(s); } catch (e) { return null; }
}
function claimOk_(C, r, no, dv) {
  return !!dv && C.get('c:' + r + ':' + no) === String(dv);
}
function alive_(st, no) { return !!st && st.alive && st.alive.indexOf(no) >= 0; }

/* ---------- board ---------- */
// Board publishes the whole (small) public game state.
function host_(C, r, p) {
  if (!hostOk_(C, r, p.s)) return { err: 'host' };
  var obj;
  try { obj = typeof p.d === 'string' ? JSON.parse(p.d) : (p.d || {}); } catch (e) { return { err: 'json' }; }
  obj._t = Date.now();   // relay clock, so iPads can run countdowns without trusting the board's clock
  var d = JSON.stringify(obj);
  if (d.length > 90000) return { err: 'big' };
  C.put('s:' + r, d, TTL);
  return { ok: true };
}

// Board reads who's connected, nominations, votes and Emergency requests.
function poll_(C, r, p) {
  if (!hostOk_(C, r, p.s)) return { err: 'host' };
  var n = Math.min(MAX_PLAYERS, parseInt(p.n, 10) || 0), m = String(p.m || '');
  var keys = [], i;
  for (i = 1; i <= n; i++) {
    keys.push('seen:' + r + ':' + i, 'sos:' + r + ':' + i, 'c:' + r + ':' + i);
    if (m) keys.push('v:' + r + ':' + m + ':' + i, 'nm:' + r + ':' + m + ':' + i);
  }
  var got = keys.length ? C.getAll(keys) : {}, now = Date.now();
  var res = { ok: true, t: now, seen: [], joined: [], sos: {}, votes: {}, noms: {} };
  for (i = 1; i <= n; i++) {
    var sn = got['seen:' + r + ':' + i];
    if (sn && now - Number(sn) < SEEN_MS) res.seen.push(i);
    if (got['c:' + r + ':' + i]) res.joined.push(i);
    var so = got['sos:' + r + ':' + i];
    if (so) res.sos[i] = Number(so);
    if (m) {
      var v = got['v:' + r + ':' + m + ':' + i];
      if (v) res.votes[i] = v;
      var nm = got['nm:' + r + ':' + m + ':' + i];
      if (nm) res.noms[i] = Number(nm);
    }
  }
  return res;
}

// Let a number join again from a different iPad.
function reset_(C, r, p) {
  if (!hostOk_(C, r, p.s)) return { err: 'host' };
  var no = num_(p.p);
  if (!no) return { err: 'num' };
  C.remove('c:' + r + ':' + no);
  return { ok: true };
}

/* ---------- iPads ---------- */
function join_(C, r, p) {
  var no = num_(p.p), dv = String(p.dv || '');
  if (!no || dv.length < 8) return { err: 'num' };
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return { err: 'busy' };
  try {
    var key = 'c:' + r + ':' + no, cur = C.get(key);
    if (cur && cur !== dv) return { err: 'taken' };
    C.put(key, dv, TTL);
  } finally {
    lock.releaseLock();
  }
  return state_(C, r, p);
}

function state_(C, r, p) {
  var no = num_(p.p);
  if (!no) return { err: 'num' };
  if (!claimOk_(C, r, no, p.dv)) return { err: 'claim' };
  C.put('seen:' + r + ':' + no, String(Date.now()), TTL);
  var st = room_(C, r);
  if (!st) return { ok: true, wait: true };
  var mine = { sos: !!C.get('sos:' + r + ':' + no) };
  if (st.mid) {
    mine.vote = C.get('v:' + r + ':' + st.mid + ':' + no) || '';
    var nm = C.get('nm:' + r + ':' + st.mid + ':' + no);
    mine.nom = nm ? Number(nm) : 0;
  }
  return { ok: true, st: st, mine: mine, t: Date.now() };
}

function vote_(C, r, p) {
  var no = num_(p.p);
  if (!no || !claimOk_(C, r, no, p.dv)) return { err: 'claim' };
  var st = room_(C, r);
  if (!st || st.phase !== 'vote' || String(p.m) !== String(st.mid)) return { err: 'closed' };
  if (!alive_(st, no)) return { err: 'out' };
  var v = String(p.v || '');
  if (v !== 'skip' && (st.sus || []).indexOf(num_(v)) < 0) return { err: 'choice' };
  var key = 'v:' + r + ':' + st.mid + ':' + no, cur = C.get(key);
  if (cur) return { ok: true, locked: true, vote: cur };   // no changing your vote
  C.put(key, v, TTL);
  return { ok: true, vote: v };
}

function nom_(C, r, p) {
  var no = num_(p.p);
  if (!no || !claimOk_(C, r, no, p.dv)) return { err: 'claim' };
  var st = room_(C, r);
  if (!st || st.phase !== 'nominate' || String(p.m) !== String(st.mid)) return { err: 'closed' };
  if (!alive_(st, no)) return { err: 'out' };
  var t = num_(p.v);
  if (!t || t === no || !alive_(st, t)) return { err: 'choice' };
  C.put('nm:' + r + ':' + st.mid + ':' + no, String(t), TTL);   // can change until nominations close
  return { ok: true, nom: t };
}

function sos_(C, r, p) {
  var no = num_(p.p);
  if (!no || !claimOk_(C, r, no, p.dv)) return { err: 'claim' };
  var st = room_(C, r);
  if (!st || st.phase !== 'rhythm') return { err: 'closed' };
  if (!alive_(st, no)) return { err: 'out' };
  var key = 'sos:' + r + ':' + no;
  if (C.get(key)) return { err: 'used' };   // one per student per game
  C.put(key, String(Date.now()), TTL);
  return { ok: true };
}
