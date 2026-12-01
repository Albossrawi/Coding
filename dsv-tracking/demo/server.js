// Demo server: serves the app page and /api/tracking (the flow stand-in).
// Run:  NODE_USE_ENV_PROXY=1 node server.js   (env var only needed behind a proxy)
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const { extractId, getTracking } = require('./flow');

const PORT = Number(process.env.PORT) || 3000;
const page = path.join(__dirname, 'index.html');

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`);
  if (url.pathname === '/api/tracking') {
    try {
      const id = extractId(url.searchParams.get('link'));
      const { statusCode, body } = await getTracking(id);
      res.writeHead(statusCode, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ id, ...body }));
    } catch (err) {
      res.writeHead(502, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'FETCH_FAILED', detail: String(err.message), milestones: [] }));
    }
    return;
  }
  if (url.pathname === '/') {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    fs.createReadStream(page).pipe(res);
    return;
  }
  res.writeHead(404).end();
});

if (require.main === module) {
  server.listen(PORT, () => console.log(`DSV tracking demo on http://localhost:${PORT}`));
}
module.exports = server;
