"""Timing problems in live play: taps during a refresh, teacher buttons while votes are being counted, a connection that drops
between meetings. A full class of 30 simulated iPads hits the real relay code. Usage: python3 tests/live_races.py"""
import sys, os, threading, http.server, functools, subprocess, json, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); fails = []; errors = []
def ok(c, m):
    print(('PASS ' if c else 'FAIL ') + m)
    if not c: fails.append(m)
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):   # same page plus a test-only hook into the app's private variables
        if not self.path.startswith('/index.html'): return super().do_GET()
        t = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read().replace('window.SUS = {', 'window.ev = function(s){ return eval(s); }; window.SUS = {', 1).encode()
        self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.send_header('Content-Length', str(len(t))); self.end_headers(); self.wfile.write(t)
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=ROOT)); threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f'http://127.0.0.1:{srv.server_address[1]}/index.html'
relay = subprocess.Popen(['node', os.path.join(ROOT, 'tests', 'relay-server.js'), '0', '150'], stdout=subprocess.PIPE, text=True)
PORT = int(relay.stdout.readline().split()[1]); RELAY = f'http://127.0.0.1:{PORT}/exec'
def down(v): urllib.request.urlopen(f'http://127.0.0.1:{PORT}/__down?v={1 if v else 0}').read()
def call(**k): return json.loads(urllib.request.urlopen(RELAY + '?' + urllib.parse.urlencode(k), timeout=20).read())
N = 30
try:
  with sync_playwright() as p:
    E = lambda pg, js: pg.evaluate('(s)=>window.ev(s)', js)
    W = lambda pg, js, t=30000: pg.wait_for_function('(s)=>window.ev(s)', arg=js, timeout=t)
    b = p.chromium.launch(channel='chromium'); c = b.new_context(viewport={'width': 1600, 'height': 900})
    c.add_init_script(f"localStorage.setItem('sus.relay', JSON.stringify('{RELAY}'))")
    bd = c.new_page(); bd.on('pageerror', lambda e: errors.append('board: ' + str(e))); bd.goto(URL + '?teacher'); bd.wait_for_selector('#setup.active')
    bd.fill('#roster', '\n'.join('Student %02d' % i for i in range(1, N + 1)))
    for k, v in (('#sK', 4), ('#sThr', 8), ('#sSus', 3), ('#sNom', 60), ('#sVote', 60), ('#sDef', 60)): bd.fill(k, str(v))
    bd.click('#startGame'); bd.wait_for_selector('#lobby.active'); code = bd.evaluate('SUS.state().code')
    with ThreadPoolExecutor(30) as ex: r = list(ex.map(lambda i: call(a='join', r=code, p=i, dv='dev%08d' % i), range(1, N)))
    ok(all(x.get('ok') for x in r), '29 iPads join at the same moment')
    pc = b.new_context(viewport={'width': 820, 'height': 1180}, has_touch=True); pad = pc.new_page(); pad.on('pageerror', lambda e: errors.append('pad: ' + str(e)))
    pad.goto(URL + '?role=' + code + '&x=' + urllib.parse.quote(RELAY, safe='')); pad.fill('#rNum', str(N)); pad.click('#joinBtn')
    pad.wait_for_function("document.getElementById('rConn').textContent.indexOf('Connected')>=0")
    bd.click('#skipRules'); W(bd, 'LV.ok && LV.seen.length>0')
    def meet():
        bd.click('#emergBtn'); bd.click('#alarm'); W(bd, "MT && MT.step==='nominate'"); return E(bd, 'MT.mid')
    mid = meet(); pad.wait_for_selector('[data-nom="5"]', timeout=10000)
    # a finger that is down while the screen refreshes must still count as a tap
    pad.evaluate("window.__b = document.querySelector('[data-nom=\"5\"]')"); pad.wait_for_timeout(5500)
    ok(pad.evaluate("document.body.contains(window.__b)"), "the iPad's buttons aren't rebuilt under a student's finger")
    ok(pad.inner_text('#spTimer') != '1:00', 'the countdown still moves'); pad.tap('[data-nom="5"]'); W(pad, 'SP.mine.nom===5')
    
    with ThreadPoolExecutor(30) as ex: r = list(ex.map(lambda i: call(a='nom', r=code, p=i, dv='dev%08d' % i, m=mid, v=7 if i != 7 else 9), range(1, N)))
    ok(all(x.get('ok') for x in r), '29 nominations at once all arrive'); W(bd, 'Object.keys(LV.noms).length===30', 10000)
    # teacher taps "Skip: I'll pick" while the count is still coming in
    E(bd, "window.__rc = relayCall; relayCall = function(a,b){ return a.a==='poll' ? new Promise(function(y){ setTimeout(function(){ y(window.__rc(a,b)); }, 900); }) : window.__rc(a,b); }")
    bd.wait_for_timeout(1200); bd.click('#mNomClose'); bd.click('#mNomSkip'); bd.click('.pbtn[data-no="20"]'); bd.wait_for_timeout(2600)
    ok(E(bd, 'JSON.stringify(MT.picks)') == '[20]', "the teacher's own picks aren't replaced by the late count " + E(bd, 'JSON.stringify(MT.picks)'))
    bd.click('#mCancel'); bd.wait_for_timeout(1500)
    # cancel during the count
    meet(); bd.click('#mNomClose'); bd.click('#mCancel'); bd.wait_for_timeout(2600); ok(not errors, 'canceling during the count is safe ' + str(errors[:2])); errors.clear()
    # nominations from an earlier meeting must not leak into a new one when the connection drops
    mid = meet()
    for _ in range(40):   # wait until the relay knows about this meeting
        if call(a='nom', r=code, p=1, dv='dev%08d' % 1, m=mid, v=12).get('ok'): break
        bd.wait_for_timeout(200)
    W(bd, 'LV.noms && LV.noms[1]===12', 12000); bd.click('#mCancel'); bd.wait_for_timeout(1200)
    E(bd, 'window.__keep = JSON.stringify(LV.noms)'); E(bd, "LV.ok=true; LV.seen=[1]")
    down(True); E(bd, "LV.noms = JSON.parse(window.__keep); LV.ok=true; LV.seen=[1]"); meet(); bd.click('#mNomClose'); W(bd, "MT.step==='pick'", 15000)
    ok(E(bd, 'MT.picks.length') == 0, 'old nominations are never counted in a new meeting ' + E(bd, 'JSON.stringify(MT.picks)')); down(False)
    ok(not errors, 'no page errors ' + str(errors[:3])); b.close()
finally: relay.kill(); srv.shutdown()
print('\n%d failure(s)' % len(fails)); sys.exit(1 if fails else 0)
