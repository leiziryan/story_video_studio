import { curve } from './motion.mjs'

const pair = (v) =>
  Array.isArray(v) && v.length === 2 && v.every(Number.isFinite)
const clamp = (x, l, h) => Math.min(h, Math.max(l, x))
export function validateCamera(j, c, actor, frame, ok) {
  ok(
    !['follow', 'cameraMove', 'lookAt'].some((k) => Object.hasOwn(j, k)),
    'use framing for camera motion',
  )
  const d = j.framing
  if (d === undefined) return
  ok(d && typeof d === 'object' && !Array.isArray(d), 'framing object')
  if (d.path !== undefined) {
    ok(
      Object.keys(d).length === 1 && Array.isArray(d.path) && d.path.length > 0,
      'framing.path must stand alone',
    )
    let last = -1
    for (const k of d.path) {
      frame(k.frame)
      const v = k.value
      ok(
        k.frame > last &&
          Array.isArray(v) &&
          v.length === 6 &&
          v.every(Number.isFinite) &&
          v.slice(0, 3).some((x, i) => x !== v[i + 3]),
        'camera path position and target',
      )
      last = k.frame
    }
    return
  }
  ok(
    c.position[0] === c.target[0] &&
      c.position[1] === c.target[1] &&
      c.position[2] > c.target[2],
    'framing requires front camera',
  )
  const fields = [
    'subjects',
    'screen',
    'dead',
    'lead',
    'delay',
    'response',
    'speed',
    'acceleration',
    'bounds',
    'keys',
    'margin',
  ]
  ok(
    Object.keys(d).every((k) => fields.includes(k)),
    'unknown framing field',
  )
  const subjects = d.subjects ?? []
  ok(
    Array.isArray(subjects) &&
      new Set(subjects.map((s) => s.id)).size === subjects.length,
    'subjects',
  )
  for (const s of subjects) {
    actor(s.id)
    ok(
      pair(s.offset ?? [0, 0]) &&
        Number.isFinite(s.weight ?? 1) &&
        (s.weight ?? 1) > 0,
      'subject offset/weight',
    )
  }
  for (const k of ['screen', 'dead'])
    if (d[k] !== undefined)
      ok(pair(d[k]) && d[k].every((x) => x >= 0 && x <= 1), k)
  for (const k of ['lead', 'delay', 'response', 'speed', 'acceleration'])
    if (d[k] !== undefined)
      ok(
        Number.isFinite(d[k]) &&
          (k === 'lead' || k === 'delay' ? d[k] >= 0 && d[k] <= 2 : d[k] > 0),
        k,
      )
  if (d.bounds)
    ok(
      pair(d.bounds.min) &&
        pair(d.bounds.max) &&
        d.bounds.min.every((x, i) => x <= d.bounds.max[i]),
      'camera center bounds',
    )
  if (d.margin !== undefined)
    ok(
      subjects.length > 1 &&
        Number.isFinite(d.margin) &&
        d.margin >= 0 &&
        d.margin < 0.5,
      'group margin',
    )
  let last = -1
  ok(Array.isArray(d.keys ?? []), 'framing keys')
  for (const k of d.keys ?? []) {
    frame(k.frame)
    ok(
      k.frame > last &&
        Array.isArray(k.value) &&
        k.value.length === 3 &&
        k.value.every(Number.isFinite) &&
        k.value[2] > 0,
      'framing [panX,panY,zoom]',
    )
    last = k.frame
  }
}

export function director(d, c, aspect, rigs) {
  const subjects = (d.subjects ?? []).map((s) => ({
    ...s,
    p: rigs.find((r) => r.a.id === s.id).rig.position,
  }))
  const total = subjects.reduce((a, s) => a + (s.weight ?? 1), 0)
  const screen = d.screen ?? [0.5, 0.5],
    dead = d.dead ?? [0, 0]
  const height =
    c.height ??
    2 * (c.position[2] - c.target[2]) * Math.tan((c.fovY * Math.PI) / 360)
  const dt = 1 / 120,
    w = Math.min(40, d.response ?? 9)
  const position = [0, 0],
    velocity = [0, 0],
    previous = [],
    filtered = [0, 0],
    target = []
  const queue = [],
    lag = Math.round((d.delay ?? 0) * 120)
  let initialized = false,
    framedZoom
  return (f) => {
    let [x, y, zoom] = curve(d.keys, f, [0, 0, 1])
    const center = [0, 1].map((i) =>
      subjects.length
        ? subjects.reduce(
            (sum, s) =>
              sum +
              (s.weight ?? 1) * ((i ? s.p.y : s.p.x) + (s.offset?.[i] ?? 0)),
            0,
          ) / total
        : c.target[i],
    )
    if (d.margin !== undefined) {
      for (const s of subjects)
        for (let i = 0; i < 2; i++) {
          const delta =
            (i ? s.p.y : s.p.x) + (s.offset?.[i] ?? 0) - center[i] - (i ? y : x)
          const space = (delta > 0 ? 1 - screen[i] : screen[i]) - d.margin
          if (delta)
            zoom = Math.min(
              zoom,
              (Math.max(0.01, space) * height * (i ? 1 : aspect)) /
                Math.abs(delta),
            )
        }
      framedZoom =
        framedZoom === undefined
          ? zoom
          : framedZoom +
            (zoom - framedZoom) * (zoom < framedZoom ? 0.12 : 0.035)
      zoom = framedZoom
    }
    queue.push(center)
    const point = queue[0]
    if (queue.length > lag) queue.shift()
    const desired = []
    for (let i = 0; i < 2; i++) {
      const span = (height * (i ? 1 : aspect)) / zoom
      filtered[i] +=
        0.12 * ((point[i] - (previous[i] ?? point[i])) / dt - filtered[i])
      previous[i] = point[i]
      const focus =
        point[i] + filtered[i] * (d.lead ?? 0) + (0.5 - screen[i]) * span
      const radius = (span * dead[i]) / 2
      target[i] = clamp(target[i] ?? focus, focus - radius, focus + radius)
      desired[i] = clamp(
        target[i] + (i ? y : x),
        d.bounds?.min[i] ?? -Infinity,
        d.bounds?.max[i] ?? Infinity,
      )
      if (!initialized) position[i] = desired[i]
    }
    initialized = true
    const a = desired.map(
      (v, i) => w * w * (v - position[i]) - 2 * w * velocity[i],
    )
    const scale = Math.min(1, (d.acceleration ?? 24) / (Math.hypot(...a) || 1))
    for (let i = 0; i < 2; i++) velocity[i] += a[i] * dt * scale
    const limit = Math.min(1, (d.speed ?? 4) / (Math.hypot(...velocity) || 1))
    for (let i = 0; i < 2; i++) {
      velocity[i] *= limit
      const next = position[i] + velocity[i] * dt
      position[i] = clamp(
        next,
        d.bounds?.min[i] ?? -Infinity,
        d.bounds?.max[i] ?? Infinity,
      )
      if (position[i] !== next) velocity[i] = 0
    }
    return [position[0], position[1], zoom]
  }
}
