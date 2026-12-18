"""Student iPads on a filtered network: background requests to the relay are blocked (as on the
school's student iPads), so students play through the page the relay serves itself (HtmlService +
google.script.run), like the Band Ninja Dojo. Runs the REAL relay/Code.gs via tests/relay-server.js.
Fictional students only. Usage: python3 tests/gas.py [--shots DIR]"""
import sys, os, threading, http.server, functools, subprocess
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = sys.argv[sys.argv.index('--shots') + 1] if '--shots' in sys.argv else None
if SHOTS: os.makedirs(SHOTS, exist_ok=True)
fails = []
def ok(c, m):
    print(('PASS ' if c else 'FAIL ') + m)
    if not c: fails.append(m)

class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=ROOT))
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f'http://127.0.0.1:{srv.server_address[1]}/'
URL = BASE + 'index.html'

relay = subprocess.Popen(['node', os.path.join(ROOT, 'tests', 'relay-server.js'), '0', '150', BASE], stdout=subprocess.PIPE, text=True)
RPORT = int(relay.stdout.readline().split()[1]); RELAY = f'http://127.0.0.1:{RPORT}/exec'

def filtered(ctx):
    # the student filter: background requests to the relay's actions never get through
    ctx.route(lambda u: ('/exec?' in u and 'a=' in u.split('?', 1)[1]) or u.endswith('/exec'), lambda r: r.abort() if 'a=' in r.request.url or r.request.method == 'POST' else r.continue_())

NAMES = ['Avery Q.', 'Blake R.', 'Casey S.', 'Devon T.', 'Emery U.', 'Finley V.']
errors = []
try:
  with sync_playwright() as p:
    b = p.chromium.launch(channel='chromium')
    bctx = b.new_context(viewport={'width': 1600, 'height': 900})
    bctx.add_init_script(f"localStorage.setItem('sus.relay', JSON.stringify('{RELAY}'))")
    bd = bctx.new_page(); bd.on('pageerror', lambda e: errors.append('board: ' + str(e)))
    bd.goto(URL + '?teacher'); bd.wait_for_selector('#setup.active')
    # rosters through the relay with the teacher PIN (no Google sign-in on the board)
    ok(bd.is_visible('#bnPin'), 'PIN box shows when there is no Google client ID')
    bd.click('#bnLoad'); bd.wait_for_function("document.getElementById('bnMsg').textContent.indexOf('PIN')>=0")
    ok(True, 'asks for the PIN first')
    bd.fill('#bnPin', '246810'); bd.click('#bnLoad')
    bd.wait_for_function("document.getElementById('bnMsg').textContent.indexOf('Loaded')===0", timeout=10000)
    cls = bd.evaluate("JSON.parse(localStorage.getItem('sus.classes'))")
    ok(cls['b1']['roster'].split('\n') == ['Avery Quil.', 'Avery Quin.', 'Blake R.'] and cls['b4']['roster'] == 'Devon T.\nEmery U.', f"blocks filled from Band Ninja: {cls['b1']['roster']!r}")
    ok(not bd.is_visible('#bnPin'), 'PIN remembered on the board')
    bd.click('#bnLoad'); bd.wait_for_function("document.getElementById('bnMsg').textContent.indexOf('Loaded')===0 && !document.getElementById('bnLoad').disabled", timeout=10000)
    ok(True, 'second load needs no PIN')
    bd.select_option('#clsSel', 'b3'); ok(bd.input_value('#roster') == 'Casey S.', 'picking a class fills its names')
    if SHOTS: bd.screenshot(path=f'{SHOTS}/G00-board-rosters.png')
    bd.fill('#roster', '\n'.join(NAMES))
    bd.fill('#sK', '1'); bd.fill('#sThr', '2'); bd.fill('#sSus', '2'); bd.fill('#sNom', '30'); bd.fill('#sVote', '30'); bd.fill('#sDef', '30')
    bd.click('#startGame'); bd.wait_for_selector('#lobby.active')
    g = bd.evaluate('SUS.state()')
    qr = bd.get_attribute('#qr', 'data-url')
    ok(qr == RELAY + '?role=' + g['code'], f'QR sends students to the relay page: {qr}')
    imp = bd.evaluate('(c)=>{const d=SUS.decodeCode(c);return SUS.imposters(d.seed,d.n,d.k)}', g['code'])[0]
    crew = [n for n in range(1, 7) if n != imp]
    A, B = crew[0], crew[1]

    pads = {}
    # two iPads scan the QR code (relay page)
    for no in (imp, A):
        c = b.new_context(viewport={'width': 820, 'height': 1180}, has_touch=True); filtered(c)
        pg = c.new_page(); pg.on('pageerror', lambda e, no=no: errors.append(f'pad{no}: ' + str(e)))
        pg.goto(qr); pg.wait_for_selector('#role.active')
        ok(pg.input_value('#rCode').replace('-', '') == g['code'], f'pad {no}: code filled in from the QR link')
        pg.fill('#rNum', str(no)); pg.click('#joinBtn'); pads[no] = pg
    # a third iPad opens the GitHub site, can't connect, and taps "Tap to reconnect"
    c = b.new_context(viewport={'width': 820, 'height': 1180}, has_touch=True); filtered(c)
    gh = c.new_page(); gh.on('pageerror', lambda e: errors.append('padB: ' + str(e)))
    gh.add_init_script(f"localStorage.setItem('sus.relay', JSON.stringify('{RELAY}'))")
    gh.goto(URL + '?role=' + g['code']); gh.fill('#rNum', str(B)); gh.click('#joinBtn')
    gh.wait_for_selector('#rConn a', timeout=30000)
    ok('reach the game' in gh.inner_text('#rConn'), 'GitHub page: blocked iPad is told it can\'t reach the game')
    if SHOTS: gh.screenshot(path=f'{SHOTS}/G01-github-blocked.png')
    gh.click('#rConn a'); gh.wait_for_url(RELAY + '*')
    ok(gh.url.startswith(RELAY + '?role=') and f'&n={B}' in gh.url, 'reconnect button opens the relay page with code and number')
    pads[B] = gh
    for no, pg in pads.items():
        pg.wait_for_function("document.getElementById('rConn').textContent.indexOf('Connected')>=0", timeout=15000)
    ok(True, 'all three iPads connected through the relay page')
    ok(NAMES[B-1] in pads[B].inner_text('#rWho'), 'reconnected iPad joined as its own number')
    bd.wait_for_function("document.querySelectorAll('#lobbyRoster .j').length===3", timeout=15000)
    ok(True, 'board sees 3 joined')
    if SHOTS: pads[A].screenshot(path=f'{SHOTS}/G02-pad-relay-page.png')

    # rhythm → meeting with nominations and votes from iPads
    bd.click('#skipRules'); bd.wait_for_selector('#rhythm.active')
    pads[A].wait_for_selector('#spSos', timeout=15000)
    bd.click('#emergBtn'); bd.wait_for_selector('#mNomClose', timeout=10000)
    for no, t in ((A, imp), (B, imp), (imp, A)):
        pads[no].wait_for_selector(f'[data-nom="{t}"]', timeout=15000); pads[no].click(f'[data-nom="{t}"]')
    bd.wait_for_function("document.getElementById('liveCount').textContent.indexOf('3 of')===0", timeout=15000)
    ok(True, 'board counts nominations from relay-page iPads')
    bd.click('#mNomClose'); bd.wait_for_selector('#mDefend', timeout=10000); bd.click('#mDefend'); bd.click('#mToVote')
    for no, v in ((A, str(imp)), (B, str(imp)), (imp, 'skip')):
        pads[no].wait_for_selector(f'[data-vote="{v}"]', timeout=15000); pads[no].click(f'[data-vote="{v}"]'); pads[no].click('#spLock')
    bd.wait_for_function("document.getElementById('liveCount').textContent.indexOf('3 of')===0", timeout=15000)
    bd.click('#mToTally'); bd.wait_for_selector('#mNoEject', timeout=10000)
    v = bd.evaluate('SUS.meeting().votes')
    ok(v.get(str(imp)) == 2 and v.get('skip') == 1, f'votes counted: {v}')
    bd.click(f'button.danger.big[data-ej="{imp}"]'); bd.wait_for_selector('#ejectGo', state='visible', timeout=10000)
    bd.click('#ejectGo'); bd.wait_for_selector('#end.active')
    for no, pg in pads.items():
        pg.wait_for_function("document.getElementById('rStatus').textContent.indexOf('WIN')>=0", timeout=25000)
    ok(True, 'every iPad sees the end')
    if SHOTS: pads[imp].screenshot(path=f'{SHOTS}/G03-pad-end.png')

    pads[A].reload(); pads[A].wait_for_function("document.getElementById('rConn').textContent.indexOf('Connected')>=0", timeout=15000)
    ok(True, 'relay-page iPad rejoins after a refresh')
    import urllib.request
    n = int(urllib.request.urlopen(f'http://127.0.0.1:{RPORT}/__rpcCount').read())
    ok(n > 10, f'iPads talked through google.script.run ({n} calls)')
    ok(not errors, f'no page errors {errors[:3]}')
    b.close()
finally:
    relay.terminate()
print('\n' + ('ALL PASSED' if not fails else f'{len(fails)} FAILED'))
sys.exit(1 if fails else 0)
