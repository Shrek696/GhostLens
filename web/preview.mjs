// Optional static preview. No upload handler and no connection to the Python service.
import { createServer } from 'node:http'
import { createReadStream, statSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { extname, resolve, sep } from 'node:path'
const root = fileURLToPath(new URL('../dist/GhostLens/', import.meta.url))
const types = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript',
  '.css': 'text/css',
  '.json': 'application/json',
  '.wasm': 'application/wasm',
  '.pem': 'text/plain',
  '.txt': 'text/plain; charset=utf-8',
  '.md': 'text/plain; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.zip': 'application/zip',
}
const port = Number(process.argv[2] || 4173)
const origin = 'http://127.0.0.1:' + port
const server = createServer((req, res) => {
  const fail = () => {
    res.writeHead(404)
    res.end()
  }
  if (req.headers.host !== origin.slice(7) || !['GET', 'HEAD'].includes(req.method)) return fail()
  try {
    const path = decodeURIComponent(new URL(req.url, origin).pathname)
    if (!path.startsWith('/GhostLens/')) return fail()
    const file = resolve(root, path.slice(11) || 'index.html')
    if (!file.startsWith(resolve(root) + sep) || !statSync(file).isFile()) return fail()
    const size = statSync(file).size
    res.writeHead(200, {
      'Content-Type': types[extname(file)] || 'application/octet-stream',
      'Content-Length': size,
      'Cache-Control': 'no-cache',
      'X-Content-Type-Options': 'nosniff',
    })
    if (req.method === 'HEAD') return res.end()
    createReadStream(file)
      .on('error', () => res.destroy())
      .pipe(res)
  } catch {
    fail()
  }
})
server.listen(port, '127.0.0.1', () => console.log(origin + '/GhostLens/'))
