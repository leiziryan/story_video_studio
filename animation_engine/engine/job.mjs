import { validateCamera } from './camera.mjs'
import { planActions } from './performance.mjs'
import fs from 'node:fs'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import {
  read,
  validate,
  requireValid as ok,
} from '../tools/characters/parts.mjs'
export function prepare(root, j, sample) {
  root = fs.realpathSync(root)
  const files = new Map(),
    models = new Map()
  function local(name) {
    const p = fs.realpathSync(path.resolve(root, name))
    ok(p.startsWith(root + '/'), 'outside project ' + name)
    return p
  }
  function serve(name) {
    ok(/^[\w./-]+\.(png|json)$/i.test(name), 'asset path ' + name)
    files.set(name, local(name))
  }
  const { shot: s, task: t, width, height } = j
  validate('shot', s)
  validate('taskExcerpt', t)
  ok(
    s.mode === 'video' &&
      t.mode === 'video' &&
      s.id === t.id &&
      s.scene.id === t.scene_id,
    'shot/task mismatch',
  )
  ok(
    [width, height].every((x) => Number.isInteger(x) && x > 0 && x % 2 === 0) &&
      width * height <= 16777216 &&
      t.fps <= 120,
    'dimensions/fps',
  )
  const key = (a) => a.id + '/' + a.version
  const scene = read(local('animation/scenes/' + key(s.scene) + '/scene.json'))
  validate('scene', scene)
  ok(key(scene.asset) === key(s.scene), 'scene version')
  const inside = (p) =>
    !scene.area ||
    [0, 1].every((i) => scene.area.min[i] <= p[i] && p[i] <= scene.area.max[i])
  if (scene.area) ok(inside(scene.area.min), 'invalid activity area')
  for (const p of Object.values(scene.anchors ?? {}))
    ok(inside(p), 'anchor outside area')
  const ids = new Set()
  for (const l of scene.layers) {
    ok(!ids.has(l.id), 'duplicate layer')
    ids.add(l.id)
    serve(l.file)
  }
  const events = new Map()
  for (const e of t.events) {
    ok(
      !events.has(e.id) &&
        e.start_sec <= e.end_sec &&
        e.end_sec <= t.frames / t.fps + 1e-8,
      'event ' + e.id,
    )
    events.set(e.id, e)
  }
  const frame = (f) =>
    ok(Number.isInteger(f) && f >= 0 && f < t.frames, 'frame ' + f)
  const actors = s.actors.map((a) => {
    if (a.anchor) {
      ok(
        Object.hasOwn(scene.anchors ?? {}, a.anchor),
        'unknown anchor ' + a.anchor,
      )
      a = { ...a, position: scene.anchors[a.anchor] }
    }
    ok(inside(a.position), 'actor outside area ' + a.id)
    for (const k of j.moves?.[a.id] ?? [])
      ok(inside(k.value), 'move outside area ' + a.id)
    ok(!ids.has(a.id), 'duplicate ' + a.id)
    ids.add(a.id)
    const k = key(a.character),
      base = 'animation/characters/' + k + '/'
    if (!models.has(k)) {
      execFileSync(process.execPath, [
        fileURLToPath(new URL('../tools/characters/cli.mjs', import.meta.url)),
        'check',
        a.character.id,
        root,
        String(a.character.version),
      ])
      const meta = read(local(base + 'character.json')),
        model = read(local(meta.model))
      serve(meta.model)
      const neutral = '__studio_setup__'
      ok(!model.animations.some((a) => a.name === neutral), 'reserved clip')
      // rig-play requires a live track to advance adjustment and physics.
      model.editorOrder?.animations?.push(neutral)
      model.animations.push({
        name: neutral,
        duration: 60,
        bones: [],
        slots: [],
        constraints: {
          ik: [],
          transform: [],
          path: [],
          physics: [],
          slider: [],
        },
        attachments: [],
        drawOrder: [],
        events: [],
      })
      files.set(meta.model, Buffer.from(JSON.stringify(model)))
      for (const p of model.pages)
        serve(path.posix.join(path.dirname(meta.model), p.name))
      const spec = read(local(base + 'rig.json'))
      const ikTargets = (spec.constraints ?? [])
        .filter(
          (c) =>
            c.type === 'ik' &&
            spec.bones.some(
              (b) => b.name === c.target && b.parent === meta.bones.root,
            ),
        )
        .map((c) => c.target)
      models.set(k, {
        ikTargets,
        meta,
        url: meta.model,
        ppu: read(local(base + 'parts.json')).pixelsPerUnit,
      })
    }
    const m = models.get(k),
      values = Object.assign(Object.create(null), a.controls)
    if (a.clip) ok(Object.hasOwn(m.meta.clips, a.clip), 'clip ' + a.clip)
    return { ...a, ...m, values, cues: [] }
  })
  const actor = (id) => {
    const a = actors.find((a) => a.id === id)
    ok(a, 'actor ' + id)
    return a
  }
  planActions(j, actor, events, frame, ok, scene)
  for (const c of s.timeline ?? []) {
    const a = actor(c.actor),
      e = events.get(c.event)
    const f =
      c.frame ??
      Math.ceil(
        ((e?.[c.edge + '_sec'] ?? NaN) + (c.offsetSec ?? 0)) * t.fps - 1e-9,
      )
    frame(f)
    a.values[c.control] ??= 0
    if (!f) a.values[c.control] = c.value
    a.cues.push({ ...c, frame: f })
  }
  for (const id of Object.keys(j.bindings ?? {})) actor(id)
  for (const a of actors)
    for (const name of [
      ...Object.keys(a.values),
      ...Object.keys(j.bindings?.[a.id] ?? {}),
    ]) {
      ok(Object.hasOwn(a.meta.controls, name), 'control ' + name)
      const {
        omega = 16,
        damping = 0.86,
        gain = 30,
        property = 'rotation',
      } = j.bindings?.[a.id]?.[name] ?? {}
      ok(
        ['rotation', 'x', 'y', 'scaleX', 'scaleY'].includes(property) &&
          Number.isFinite(gain) &&
          omega > 0 &&
          omega <= 45 &&
          damping >= 0.4 &&
          damping <= 1.2,
        'spring ' + name,
      )
    }
  for (const x of j.tracks ?? []) {
    frame(x.frame)
    const a = actor(x.actor)
    ok(x.clip === null || Object.hasOwn(a.meta.clips, x.clip), 'track clip')
    ok(
      Number.isInteger(x.track ?? 0) &&
        (x.track ?? 0) >= 0 &&
        (x.track ?? 0) < 32 &&
        (x.mix ?? 0) >= 0 &&
        (x.alpha ?? 1) >= 0 &&
        (x.alpha ?? 1) <= 1,
      'mix',
    )
  }
  ok(
    typeof (j.freeze ?? false) === 'boolean' && Array.isArray(j.hold ?? []),
    'freeze/hold',
  )
  for (const id of j.hold ?? []) actor(id)
  validateCamera(j, scene.camera, actor, frame, ok)
  for (const id of Object.keys(j.moves ?? {})) actor(id)
  for (const keys of Object.values(j.moves ?? {})) {
    let last = -1
    for (const k of keys) {
      frame(k.frame)
      ok(
        k.frame > last &&
          k.value.length === 3 &&
          k.value.every(Number.isFinite),
        'curve',
      )
      last = k.frame
    }
  }
  const n = j.warmup ?? 60
  ok(Number.isInteger(n) && n >= 0 && n <= 600, 'warmup')
  return { files, data: { ...j, actors, scene, sample } }
}
