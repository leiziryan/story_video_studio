import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { randomUUID } from 'node:crypto'
import { createServer } from 'node:http'
import { once } from 'node:events'
import { spawn, execFileSync } from 'node:child_process'
import { WebSocketServer } from 'ws'
import { build } from 'esbuild'
import { PNG } from 'pngjs'
import { prepare } from './job.mjs'
const chrome =
  process.env.CHROME ||
  process.env.HOME +
    '/Library/Caches/ms-playwright/chromium-1255/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'
export async function render(root, job, out, hook) {
  const sample = out.endsWith('.png')
  if (fs.existsSync(out) || (!sample && !out.endsWith('.mp4')))
    throw Error('expected new png/mp4')
  const { files, data } = prepare(root, job, sample)
  const {
      width: w,
      height: h,
      task: { fps, frames },
    } = data,
    n = sample ? 1 : frames
  const bundle = await build({
    entryPoints: [fileURLToPath(new URL('stage.ts', import.meta.url))],
    bundle: true,
    write: false,
    format: 'esm',
    plugins: [
      {
        name: 'local',
        setup(b) {
          b.onResolve({ filter: /^shot-hook$/ }, () =>
            hook
              ? { path: path.resolve(hook) }
              : { path: 'noop', namespace: 'empty' },
          )
          b.onLoad({ filter: /.*/, namespace: 'empty' }, () => ({
            contents: 'export default ()=>{}',
          }))
        },
      },
    ],
  })
  const dir = fs.mkdtempSync(
      path.join(path.dirname(path.resolve(out)), '.stage-'),
    ),
    tmp = path.join(dir, sample ? 'frame.png' : 'shot.mp4')
  const prefix = '/' + randomUUID() + '/',
    result = Promise.withResolvers(),
    start = performance.now()
  let browser,
    encoder,
    stream,
    count = 0,
    busy = false,
    timer,
    done
  const fail = result.reject
  result.promise.catch(() => {})
  const server = createServer(async (req, res) => {
    try {
      if (!req.url.startsWith(prefix)) return res.writeHead(404).end()
      const url = req.url.slice(prefix.length)
      if (!url) return res.end('<script type="module" src="stage.js"></script>')
      if (url === 'stage.js')
        return res
          .writeHead(200, { 'Content-Type': 'text/javascript' })
          .end(bundle.outputFiles[0].contents)
      if (url === 'job') return res.end(JSON.stringify(data))
      if (url === 'result') {
        let body = ''
        for await (const chunk of req) body += chunk
        const stats = JSON.parse(body)
        res.end()
        if (stats.error) fail(Error(stats.error))
        else result.resolve(stats)
        return
      }
      if (files.has(url))
        return res.end(
          Buffer.isBuffer(files.get(url))
            ? files.get(url)
            : fs.readFileSync(files.get(url)),
        )
      res.writeHead(404).end()
    } catch (e) {
      fail(e)
      res.end()
    }
  })
  const reset = () => {
    clearTimeout(timer)
    timer = setTimeout(() => fail(Error('timeout frame ' + count)), 45000)
  }
  const watch = (p) => {
    p.on('error', fail)
    return new Promise((ok) => p.once('close', ok))
  }
  let closed
  try {
    server.listen(0, '127.0.0.1')
    await once(server, 'listening')
    const address = 'http://127.0.0.1:' + server.address().port
    stream = new WebSocketServer({
      server,
      path: prefix,
      maxPayload: w * h * 4 + 4,
      perMessageDeflate: false,
      verifyClient: ({ origin }) => origin === address,
    })
    stream.on('error', fail)
    stream.on('connection', (ws) =>
      ws.on('error', fail).on('message', (buf) => {
        try {
          if (
            busy ||
            count >= n ||
            buf.length !== 4 + w * h * 4 ||
            buf.readUInt32BE() !== count
          )
            throw Error('frame sequence ' + count)
          busy = true
          const ack = (e) => {
            if (e) return fail(e)
            busy = false
            ws.send(String(count++))
            reset()
          }
          if (sample) {
            const png = new PNG({ width: w, height: h })
            for (let i = 0; i < h; i++)
              buf.copy(
                png.data,
                (h - i - 1) * w * 4,
                4 + i * w * 4,
                4 + (i + 1) * w * 4,
              )
            fs.writeFileSync(tmp, PNG.sync.write(png))
            ack()
          } else encoder.stdin.write(buf.subarray(4), ack)
        } catch (e) {
          fail(e)
        }
      }),
    )
    if (!sample) {
      encoder = spawn(
        'ffmpeg',
        [
          '-loglevel',
          'error',
          '-y',
          '-f',
          'rawvideo',
          '-pix_fmt',
          'rgba',
          '-s',
          w + 'x' + h,
          '-r',
          String(fps),
          '-i',
          'pipe:0',
          '-vf',
          'vflip,scale=out_color_matrix=bt709,format=yuv420p',
          '-colorspace',
          'bt709',
          '-color_primaries',
          'bt709',
          '-color_trc',
          'bt709',
          '-an',
          '-c:v',
          process.env.STAGE_CODEC ||
            (process.platform === 'darwin' ? 'h264_videotoolbox' : 'libx264'),
          '-b:v',
          '12M',
          '-movflags',
          '+faststart',
          tmp,
        ],
        { stdio: ['pipe', 'inherit', 'inherit'] },
      )
      encoder.stdin.on('error', fail)
      done = watch(encoder)
      done.then((code) => {
        if (code !== 0) fail(Error('encoder ' + code))
      })
    }
    browser = spawn(
      chrome,
      [
        '--headless',
        '--enable-gpu',
        '--no-first-run',
        '--no-default-browser-check',
        '--disable-background-networking',
        '--disable-extensions',
        '--user-data-dir=' + dir + '/profile',
        address + prefix,
      ],
      { stdio: 'ignore' },
    )
    closed = watch(browser)
    closed.then(() => fail(Error('Chrome exited')))
    reset()
    const stats = await result.promise
    if (count !== n) throw Error('incomplete frames')
    if (encoder) {
      encoder.stdin.end()
      if (
        (await Promise.race([
          done,
          new Promise((resolve) => {
            clearTimeout(timer)
            timer = setTimeout(() => resolve(-1), 30000)
          }),
        ])) !== 0
      )
        throw Error('encode')
      const { streams } = JSON.parse(
        execFileSync('ffprobe', [
          '-v',
          'error',
          '-show_streams',
          '-of',
          'json',
          tmp,
        ]),
      )
      const [v] = streams,
        [a, b] = v.avg_frame_rate.split('/')
      if (
        streams.length !== 1 ||
        v.codec_name !== 'h264' ||
        v.pix_fmt !== 'yuv420p' ||
        v.width !== w ||
        v.height !== h ||
        +v.nb_frames !== n ||
        a / b !== fps ||
        Math.abs(v.duration - n / fps) > 0.001
      )
        throw Error('media mismatch')
    }
    fs.linkSync(tmp, out)
    return { ...stats, count, ms: performance.now() - start }
  } finally {
    clearTimeout(timer)
    for (const ws of stream?.clients ?? []) ws.terminate()
    stream?.close()
    server.close()
    server.closeAllConnections()
    const stop = () => {
      for (const p of [browser, encoder])
        if (p && p.exitCode === null) p.kill('SIGTERM')
    }
    stop()
    const forced = setTimeout(() => {
      for (const p of [browser, encoder])
        if (p && p.exitCode === null) p.kill('SIGKILL')
    }, 2000)
    await Promise.all([closed, done])
    clearTimeout(forced)
    clearTimeout(timer)
    fs.rmSync(dir, { recursive: true, force: true, maxRetries: 4 })
  }
}
if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const [, , root, input, out, hook] = process.argv
  console.log(
    JSON.stringify(
      await render(root, JSON.parse(fs.readFileSync(input)), out, hook),
    ),
  )
}
