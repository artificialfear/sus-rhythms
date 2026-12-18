// Local stand-in for the Apps Script /exec URL, running the real relay/Code.gs.
// Usage: node tests/relay-server.js [port] [delayMs] [appUrl]   (prints "READY <port>")
// GET with no action serves the student page (as HtmlService would) plus a google.script.run stand-in
// that POSTs to /__rpc, which calls rpc() in Code.gs.
const http = require('http');
const { makeContext } = require('./relay-harness');
const ctx = makeContext();
if (process.argv[4]) ctx.APP_URL = process.argv[4];
let rpcCalls = 0;
const SHIM = '<script>window.google={script:{run:(function mk(ok,fail){return {withSuccessHandler:function(f){return mk(f,fail)},withFailureHandler:function(f){return mk(ok,f)},rpc:function(p){fetch("/__rpc",{method:"POST",body:JSON.stringify(p)}).then(function(r){if(!r.ok)throw new Error("rpc "+r.status);return r.json()}).then(function(v){ok&&ok(v)},function(e){fail&&fail(e)})}}})()}};</script>';
const port = parseInt(process.argv[2] || '0', 10), delay = parseInt(process.argv[3] || '0', 10);
let down = false;
const srv = http.createServer((req, res) => {
  const u = new URL(req.url, 'http://x');
  const cors = { 'Access-Control-Allow-Origin': '*', 'Content-Type': 'application/json' };
  if (u.pathname === '/__down') { down = u.searchParams.get('v') === '1'; res.writeHead(200, cors); return res.end('{}'); }
  if (u.pathname === '/__rpcCount') { res.writeHead(200, cors); return res.end(String(rpcCalls)); }
  if (down) { res.writeHead(503, cors); return res.end('{}'); }
  let body = '';
  req.on('data', c => body += c);
  req.on('end', () => setTimeout(() => {
    const params = Object.fromEntries(u.searchParams.entries());
    if (u.pathname === '/__rpc') { rpcCalls++; res.writeHead(200, cors); return res.end(JSON.stringify(ctx.rpc(JSON.parse(body || '{}')))); }
    if (req.method === 'GET' && !params.a) {
      const pg = ctx.doGet({ parameter: params });
      res.writeHead(200, { 'Content-Type': 'text/html' }); return res.end(pg.getContent().replace('<script>window.SUS_GAS', SHIM + '<script>window.SUS_GAS'));
    }
    const out = req.method === 'POST' ? ctx.doPost({ parameter: params, postData: { contents: body } }) : ctx.doGet({ parameter: params });
    res.writeHead(200, cors); res.end(out.getContent());
  }, delay));
});
srv.listen(port, '127.0.0.1', () => console.log('READY ' + srv.address().port));
