// Serves a built site folder on 127.0.0.1:<port> like nginx does: /path/ -> /path/index.html, 404.html otherwise.
const http = require('http'), fs = require('fs'), path = require('path');
const root = path.resolve(process.argv[2]);
const port = Number(process.argv[3] || 8091);
const types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png',
  '.webp': 'image/webp', '.json': 'application/json', '.xml': 'application/xml', '.svg': 'image/svg+xml', '.txt': 'text/plain' };
// nosemgrep: problem-based-packs.insecure-transport.js-node.using-http-server.using-http-server -- a local preview on 127.0.0.1 only; TLS is the edge's job in every environment.
http.createServer((q, r) => {
  let p = decodeURIComponent(new URL(q.url, 'http://x').pathname);
  if (p.endsWith('/')) p += 'index.html';
  let f = path.join(root, p); // nosemgrep: javascript.lang.security.audit.path-traversal.path-join-resolve-traversal.path-join-resolve-traversal -- checked against the root just below
  let status = 200;
  // Inside the root only: the separator keeps a sibling folder such as dist-evil out.
  if (!f.startsWith(root + path.sep) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { f = path.join(root, '404.html'); status = 404; }
  r.writeHead(status, { 'Content-Type': types[path.extname(f)] || 'application/octet-stream',
    'Content-Security-Policy': "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'" });
  fs.createReadStream(f).pipe(r);
}).listen(port, '127.0.0.1');
