import { director } from './camera.mjs'
import { layerMesh, shadowFor } from './environment'
import { adjust, carry } from './performance.mjs'
import * as T from 'three'
import { loadModel } from '@rig-c/play'
import { ThreeRig } from '@rig-c/three'
import { Spring, ticks, curve } from './motion.mjs'
import hook from 'shot-hook'

async function run(j) {
  const {
    width: w,
    height: h,
    task: { fps, frames },
    scene: { camera: c, layers },
    actors,
    tracks = [],
    moves = {},
    bindings = {},
    warmup = 60,
    freeze = false,
    sample,
  } = j
  const renderer = new T.WebGLRenderer({
    antialias: true,
    alpha: sample,
    premultipliedAlpha: false,
  })
  const scene = new T.Scene(),
    gl = renderer.getContext(),
    cache = new Map(),
    textures = new Map(),
    rigs = [],
    planes = []
  renderer.setSize(w, h)
  const r = w / h,
    d = c.height / 2
  const camera =
    c.type === 'perspective'
      ? new T.PerspectiveCamera(c.fovY, r, 0.01, 10000)
      : new T.OrthographicCamera(-r * d, r * d, d, -d, 0.01, 10000)
  const ws = new WebSocket(
    location.origin.replace('http', 'ws') + location.pathname,
  )
  try {
    await new Promise((ok, no) => {
      ws.onopen = ok
      ws.onerror = () => no(Error('socket'))
    })
    const updates = []
    const props = new Map()
    const order = [...layers, ...actors].sort(
      (a, b) => a.position[2] - b.position[2],
    )
    for (const l of layers) {
      if (!textures.has(l.file))
        textures.set(l.file, await new T.TextureLoader().loadAsync(l.file))
      const map = textures.get(l.file)
      map.colorSpace = T.SRGBColorSpace
      const plane = layerMesh(l, map, updates)
      planes.push(plane)
      const group = new T.Group()
      props.set(l.id, group)
      group.renderOrder = order.indexOf(l) + 1
      group.add(plane)
      scene.add(group)
      group.position.fromArray(l.position)
    }
    for (const a of actors) {
      if (!cache.has(a.url))
        cache.set(
          a.url,
          await loadModel({ modelUrl: new URL(a.url, location.href).href }),
        )
      const rig = new ThreeRig(cache.get(a.url), { renderer })
      const channels = Object.entries(a.values).map(([name, target]) => {
        const {
          property = 'rotation',
          gain = 30,
          omega,
          damping,
        } = bindings[a.id]?.[name] ?? {}
        return {
          name,
          property,
          gain,
          bone: a.meta.controls[name],
          spring: new Spring(target, omega, damping),
        }
      })
      rigs.push({ a, rig, channels })
      rig.renderOrder = order.indexOf(a) + 1
      scene.add(rig)
      if (j.scene.shadow) {
        const { mesh, map } = shadowFor(j.scene.shadow, rig, scene, updates)
        planes.push(mesh)
        textures.set(Symbol(), map)
      }
      rig.scale.setScalar(a.scale / a.ppu)
      rig.position.fromArray(curve(moves[a.id], 0, a.position))
      rig.play('__studio_setup__', { loop: true })
      a.clock = 0
      rig.player.adjust = (b) => {
        for (const ch of channels)
          b.bone(ch.bone)[ch.property] += ch.gain * ch.spring.x
        if (a.actions) adjust(a.actions, b, a.clock, rig)
      }
    }
    const frameCamera =
      j.framing && !j.framing.path ? director(j.framing, c, r, rigs) : null
    function updateCamera(f) {
      if (!frameCamera) {
        const [x, y, z, tx, ty, tz] = curve(j.framing?.path, f, [
          ...c.position,
          ...c.target,
        ])
        camera.position.set(x, y, z)
        camera.lookAt(tx, ty, tz)
        return
      }
      const [x, y, zoom] = frameCamera(f)
      camera.position.set(x, y, c.position[2])
      camera.lookAt(x, y, c.target[2])
      if (camera.zoom !== zoom) {
        camera.zoom = zoom
        camera.updateProjectionMatrix()
      }
    }
    function step(f, warming = false) {
      for (const { rig, a, channels } of rigs) {
        if (!warming && j.hold?.includes(a.id)) continue
        a.clock = f
        const [x, y, z] = curve(moves[a.id], f, a.position)
        if (x !== rig.position.x || y !== rig.position.y)
          rig.player.moved({
            x: (x - rig.position.x) / rig.scale.x,
            y: (y - rig.position.y) / rig.scale.y,
          })
        rig.position.set(x, y, z)
        for (const ch of channels) ch.spring.step(a.values[ch.name])
      }
      if (frameCamera || j.framing?.path) updateCamera(f)
      if (!warming) hook({ frame: f, scene, camera, rigs, fps })
      for (const { rig, a } of rigs)
        if (warming || !j.hold?.includes(a.id)) rig.update(1 / 120)
    }
    updateCamera(0)
    for (let i = 0; i < warmup; i++) step(0, true)
    const bytes = new Uint8Array(4 + w * h * 4),
      header = new DataView(bytes.buffer),
      pixels = bytes.subarray(4)
    let draws = 0,
      steps = 0,
      signature = []
    for (let i = 0; i < (sample ? 1 : frames); i++) {
      if (!freeze || !i) {
        for (const { a, rig } of rigs) {
          if (i && j.hold?.includes(a.id)) continue
          if (!i && a.clip) rig.play(a.meta.clips[a.clip], { loop: true })
          for (const t of tracks)
            if (t.actor === a.id && t.frame === i) {
              const {
                track = 0,
                mix = 0.18,
                alpha = 1,
                additive = false,
                loop = false,
              } = t
              if (t.clip == null && track === 0)
                rig.play('__studio_setup__', { loop: true, mix })
              else if (t.clip == null) rig.player.clear(track, { mix })
              else
                rig.play(a.meta.clips[t.clip], {
                  track,
                  mix,
                  alpha,
                  additive,
                  loop,
                })
            }
          for (const cue of a.cues)
            if (cue.frame === i) a.values[cue.control] = cue.value
        }
        if (!i) {
          hook({ frame: 0, scene, camera, rigs, fps })
          for (const { rig } of rigs) rig.update(0)
        } else
          for (let k = ticks(i - 1, fps) + 1; k <= ticks(i, fps); k++) {
            step(k === ticks(i, fps) ? i : (k * fps) / 120)
            steps++
          }
        for (const { a, rig } of rigs)
          if (a.actions && (!i || !j.hold?.includes(a.id)))
            carry(rig, a.actions, props, i)
        for (const update of updates) update(i / fps, camera, c.position)
        renderer.render(scene, camera)
        draws++
        gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, pixels)
        if (gl.isContextLost() || gl.getError()) throw Error('WebGL readback')
        const pose = rigs.flatMap(({ a, rig }) =>
          Object.values(a.meta.bones).flatMap((name) => {
            const b = rig.bone(name)
            return [b.x, b.y, b.rotationX]
          }),
        )
        if (!pose.every(Number.isFinite)) throw Error('unstable pose ' + i)
        if (i === 0 || i === Math.floor(frames / 2) || i === frames - 1)
          signature.push(pose)
      }
      header.setUint32(0, i)
      await new Promise<void>((ok, no) => {
        ws.onmessage = (e) => (e.data === String(i) ? ok() : no(Error('ack')))
        ws.onclose = () => no(Error('closed'))
        ws.send(bytes)
      })
    }
    return {
      draws,
      steps,
      signature,
      models: cache.size,
      calls: renderer.info.render.calls,
    }
  } finally {
    ws.close()
    for (const { rig } of rigs) rig.destroy()
    for (const m of cache.values()) m.dispose()
    for (const p of planes) {
      p.dispose?.()
      p.geometry.dispose()
      p.material.dispose()
    }
    for (const t of textures.values()) t.dispose()
    renderer.dispose()
    renderer.forceContextLoss()
  }
}
const report = (x) =>
  fetch('result', { method: 'POST', body: JSON.stringify(x) })
fetch('job')
  .then((r) => r.json())
  .then(run)
  .then(report)
  .catch((e) => report({ error: String(e.stack || e) }))
