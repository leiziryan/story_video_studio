import { curve } from './motion.mjs'
// Normalized, deterministic motion envelopes. Values are offsets from the posed clip.
const smooth = (t) => t * t * (3 - 2 * t)
const wave = (t) => Math.sin(2 * Math.PI * t)
function keys(t, points) {
  for (let i = 1; i < points.length; i++) {
    const [a, x] = points[i - 1],
      [b, y] = points[i]
    if (t <= b) return x + (y - x) * smooth((t - a) / (b - a))
  }
  return points.at(-1)[1]
}
const pose = (t) =>
  keys(t, [
    [0, 0],
    [0.14, -0.1],
    [0.68, 1.04],
    [1, 1],
  ])
const pulse = (t) => Math.sin(Math.PI * t) ** 2
export const presets = {
  breathing: (t, n) => wave(t * n) * Math.min(1, 8 * t, 8 * (1 - t)),
  blink: (t, n) =>
    keys((t * n) % 1, [
      [0, 0],
      [0.29, 1],
      [0.43, 1],
      [0.85, 0],
      [1, 0],
    ]),
  gaze: smooth,
  headTurn: pose,
  bodyFollow: smooth,
  secondaryMotion: (t) =>
    1 - Math.exp(-6 * t) * Math.cos(10 * t) + t * Math.exp(-6) * Math.cos(10),
  weightShift: pulse,
  settle: (t) => Math.cos(4 * Math.PI * t) * (1 - t) ** 3,
  hold: () => 1,
  sit: smooth,
  crouch: smooth,
  stand: (t) => 1 - smooth(t),
  walk: (t, n) => wave(t * n),
  run: (t, n) => Math.tanh(1.6 * wave(t * n)),
  turn: pose,
  stop: (t) => (1 - t) ** 2,
  jump: (t) =>
    t < 0.2
      ? -0.16 * pulse(t / 0.2)
      : t < 0.8
        ? 4 * ((t - 0.2) / 0.6) * (1 - (t - 0.2) / 0.6)
        : -0.18 * pulse((t - 0.8) / 0.2),
  land: (t) => -pulse(t),
  reach: pose,
  point: smooth,
  grip: smooth,
  wave: (t, n) => wave(t * n) * pulse(t),
  happy: pulse,
  surprise: (t) =>
    keys(t, [
      [0, 0],
      [0.18, 1],
      [0.5, 0.8],
      [1, 0],
    ]),
  fear: (t, n) => pulse(t) * (0.75 + 0.25 * wave(t * n)),
  sad: smooth,
  hesitate: (t) =>
    keys(t, [
      [0, 0],
      [0.3, 0.65],
      [0.6, 0.25],
      [1, 1],
    ]),
}
const contact = ['plant', 'grab', 'stride']
export function planActions(j, actor, events, frame, ok, scene) {
  ok(Array.isArray(j.actions ?? []), 'actions array')
  for (let x of j.actions ?? []) {
    const a = actor(x.actor),
      k = x.preset,
      e = events.get(x.event)
    ok(
      x.frame === undefined ||
        (x.offsetSec === undefined && x.edge === undefined),
      'offset needs event',
    )
    ok(
      x.persist === undefined || typeof x.persist === 'boolean',
      'persist boolean',
    )
    ok((x.frame === undefined) !== (x.event === undefined), 'action anchor')
    ok(
      ['start', 'end'].includes(x.edge ?? 'start') &&
        Number.isFinite(x.offsetSec ?? 0),
      'action edge',
    )
    const start =
      x.frame ??
      Math.ceil(
        ((e?.[(x.edge ?? 'start') + '_sec'] ?? NaN) + (x.offsetSec ?? 0)) *
          j.task.fps -
          1e-9,
      )
    frame(start)
    frame(start + x.duration - 1)
    ok(Number.isInteger(x.duration) && x.duration >= 2, 'duration >= 2 frames')
    ok(Object.hasOwn(presets, k) || contact.includes(k), 'preset ' + k)
    ok(Object.hasOwn(a.meta.controls, x.control), 'action control ' + x.control)
    const bone = a.meta.controls[x.control],
      property = x.property ?? 'rotation',
      cycles = x.cycles ?? 1
    ok(
      ['rotation', 'x', 'y', 'scaleX', 'scaleY'].includes(property) &&
        Number.isFinite(x.amount ?? 1) &&
        Number.isInteger(cycles) &&
        cycles >= 1 &&
        cycles <= 120,
      'action parameter',
    )
    const end = start + x.duration - 1
    if (k === 'stride') {
      ok(
        ['left', 'right'].includes(x.side) &&
          Number.isFinite(x.lift) &&
          x.lift >= 0,
        'stride side/lift',
      )
      ok(['walk', 'run'].includes(x.gait ?? 'walk'), 'stride gait')
      x = { ...x, path: j.moves?.[a.id] ?? [], origin: a.position }
    }
    if (k === 'plant' || k === 'stride') {
      ok(
        a.meta.capabilities.includes('ik') && a.ikTargets.includes(bone),
        'requires root-local IK target: ' + bone,
      )
      ok(!x.persist, 'plant duration defines stance')
    }
    if (k === 'grab') {
      ok(
        scene.layers.some((l) => l.id === x.layer) &&
          Array.isArray(x.offset ?? []) &&
          (x.offset ?? []).every(Number.isFinite) &&
          (!x.offset || x.offset.length === 2),
        'grab layer/offset',
      )
      ok(
        !j.actions.some(
          (y) =>
            y !== x &&
            y.preset === 'grab' &&
            y.layer === x.layer &&
            y.actor !== x.actor,
        ),
        'one prop owner',
      )
    }
    const list = (a.actions ??= [])
    ok(
      !list.some(
        (y) =>
          y.bone === bone &&
          ['plant', 'stride'].includes(y.preset) &&
          ['plant', 'stride'].includes(k) &&
          start <= y.end &&
          end >= y.start,
      ),
      'overlapping stance',
    )
    list.push({
      ...x,
      anchor: undefined,
      attach: undefined,
      start,
      end,
      bone,
      property,
      cycles,
    })
  }
}
export function offset(x, f) {
  if (f < x.start || (!x.persist && f > x.end)) return 0
  const t = Math.min(1, (f - x.start) / (x.end - x.start))
  return presets[x.preset](t, x.cycles) * (x.amount ?? 1)
}
export function adjust(actions, bones, f, rig) {
  for (const x of actions) {
    if (contact.includes(x.preset)) continue
    const delta = offset(x, f)
    if (delta) bones.bone(x.bone)[x.property] += delta
  }
  // Targets are root-local, with an identity skeleton root. Capture at contact.
  for (const x of actions) {
    if (!['plant', 'stride'].includes(x.preset) || f < x.start || f > x.end)
      continue
    const b = bones.bone(x.bone),
      p = rig.position,
      s = rig.scale.x
    x.anchor ??= [p.x + s * b.x, p.y + s * b.y]
    let [wx, wy] = x.anchor
    if (x.preset === 'stride') {
      // Alternate swing windows. During stance the previous landing stays in world space.
      const span = (x.end - x.start) / (2 * x.cycles)
      const time = Math.min(2 * x.cycles - 1e-9, (f - x.start) / span)
      const side = x.side === 'left' ? 0 : 1
      const index = Math.floor((time - side) / 2) * 2 + side
      const at = (i) =>
        curve(
          x.path,
          x.start + Math.min(2 * x.cycles, Math.max(0, i)) * span,
          x.origin,
        )
      const first = at(0),
        from = at(index < side || index === side ? 0 : index - 1),
        to = at(index === 2 * x.cycles - 2 ? index + 2 : index + 1)
      const t =
        index < side
          ? 0
          : Math.min(
              1,
              (time - index) /
                (x.gait === 'run' && index < 2 * x.cycles - 1 ? 1.28 : 1),
            )
      wx += from[0] + (to[0] - from[0]) * smooth(t) - first[0]
      wy +=
        from[1] + (to[1] - from[1]) * smooth(t) - first[1] + x.lift * pulse(t)
    }
    b.x = (wx - p.x) / s
    b.y = (wy - p.y) / s
  }
}
export function carry(rig, actions, props, f) {
  for (const x of actions) {
    if (x.preset !== 'grab' || f < x.start || f > x.end) continue
    const b = rig.bone(x.bone),
      p = props.get(x.layer).position
    const wx = rig.position.x + b.x * rig.scale.x,
      wy = rig.position.y + b.y * rig.scale.y
    x.attach ??= x.offset ?? [p.x - wx, p.y - wy]
    p.x = wx + x.attach[0]
    p.y = wy + x.attach[1]
  }
}
