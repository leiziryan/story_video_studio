import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import { fixture } from '../tools/characters/demo.mjs'
import { run } from '../tools/characters/cli.mjs'
import { render } from './render.mjs'
import { prepare } from './job.mjs'
import { ticks, Spring } from './motion.mjs'
test('clock and spring', () => {
  assert.equal(ticks(335, 24), 1675)
  assert.equal(ticks(29, 29), 120)
  const s = new Spring(0)
  for (let i = 0; i < 120; i++) s.step(1)
  assert.ok(Math.abs(1 - s.x) < 0.0001)
})
test('offline', async (t) => {
  const root = fs.mkdtempSync(os.tmpdir() + '/stage-')
  t.after(() => fs.rmSync(root, { recursive: true, force: true }))
  fixture(root + '/input')
  run('build', root + '/input', root)
  const dir = root + '/animation/scenes/set/1'
  fs.mkdirSync(dir, { recursive: true })
  const scene = { id: 'set', version: 1 }
  fs.writeFileSync(
    dir + '/scene.json',
    JSON.stringify({
      contract: 1,
      asset: scene,
      camera: {
        type: 'orthographic',
        height: 3,
        position: [0, 0, 5],
        target: [0, 0, 0],
      },
      layers: [
        {
          id: 'bg',
          file: 'input/sheet.png',
          position: [0, 0, -1],
          size: [5, 3],
        },
      ],
    }),
  )
  const a = {
    id: 'one',
    character: { id: 'test_actor', version: 1 },
    position: [0, -0.5, 0],
    scale: 1,
    clip: 'idle',
  }
  const j = {
    width: 640,
    height: 360,
    shot: {
      contract: 1,
      id: 'test',
      mode: 'video',
      scene,
      actors: [a, { ...a, id: 'two', position: [1, 0, 1] }],
      timeline: [
        {
          actor: 'one',
          control: 'tail.raise',
          event: 'word',
          edge: 'start',
          value: 0.7,
        },
      ],
    },
    task: {
      id: 'test',
      scene_id: 'set',
      mode: 'video',
      fps: 29,
      frames: 30,
      events: [{ id: 'word', start_sec: 0.2, end_sec: 0.4 }],
    },
    moves: { one: [{ frame: 25, value: [-0.8, 0, 0] }] },
    follow: 'one',
    actions: [
      {
        actor: 'one',
        preset: 'headTurn',
        control: 'tail.raise',
        event: 'word',
        duration: 20,
        amount: 8,
      },
      {
        actor: 'one',
        preset: 'grab',
        control: 'tail.raise',
        frame: 3,
        duration: 12,
        layer: 'bg',
      },
    ],
    tracks: [
      {
        actor: 'one',
        track: 1,
        clip: 'idle',
        frame: 4,
        additive: true,
        alpha: 0.4,
      },
      { actor: 'one', track: 1, clip: null, frame: 19 },
    ],
  }
  assert.equal(prepare(root, j, false).data.actors[0].cues[0].frame, 6)
  assert.throws(() => prepare(root, { ...j, tracks: [{ frame: 30 }] }, false))
  const m = await render(root, j, root + '/a.mp4')
  console.log(m.ms)
  assert.equal(m.steps, 120)
  assert.equal(m.models, 1)
  assert.notDeepEqual(m.signature[0], m.signature[1])
  const repeat = await render(root, j, root + '/repeat.mp4')
  assert.deepEqual(m.signature, repeat.signature)
  const plain = structuredClone(j)
  for (const actor of plain.shot.actors) delete actor.clip
  Object.assign(plain, { moves: {}, tracks: [], actions: [], hold: ['two'] })
  const setup = await render(root, plain, root + '/setup.mp4')
  const half = setup.signature[0].length / 2
  assert.notDeepEqual(
    setup.signature[0].slice(0, half),
    setup.signature[2].slice(0, half),
  )
  assert.deepEqual(
    setup.signature[0].slice(half),
    setup.signature[2].slice(half),
  )
  const p = await render(root, j, root + '/a.png')
  assert.deepEqual(p.signature[0], m.signature[0])
  const still = await render(root, { ...j, freeze: true }, root + '/b.mp4')
  assert.equal(still.draws, 1)
  assert.equal(still.count, 30)
  fs.writeFileSync(
    root + '/fail.ts',
    'export default ()=>{throw Error("hook failed")}',
  )
  await assert.rejects(
    render(root, j, root + '/fail.png', root + '/fail.ts'),
    /hook failed/,
  )
  assert.ok(
    !fs.existsSync(root + '/fail.png') &&
      !fs.readdirSync(root).some((x) => x.startsWith('.stage-')),
  )
})

import { adjust, carry, offset, presets } from './performance.mjs'
test('envelopes, alternating IK stance and prop release', () => {
  for (const preset of Object.keys(presets)) {
    const x = { preset, start: 0, end: 24, cycles: 2 }
    for (let i = 0; i <= 24; i++) assert.ok(Number.isFinite(offset(x, i)))
    assert.equal(offset(x, 25), 0)
  }
  const rig = { scale: { x: 1 }, position: { x: 0, y: 0 } }
  const actions = ['left', 'right'].map((side) => ({
    side,
    bone: side,
    preset: 'stride',
    start: 0,
    end: 24,
    cycles: 2,
    lift: 1,
    path: [{ frame: 24, value: [4, 0, 0] }],
    origin: [0, 0, 0],
  }))
  const pose = (f) => {
    rig.position.x = f / 6
    const b = { left: { x: 0, y: 0 }, right: { x: 0, y: 0 } }
    rig.bone = (id) => b[id]
    adjust(actions, rig, f, rig)
    return b
  }
  pose(0)
  const mid = pose(3)
  assert.equal(mid.left.y, 1)
  assert.equal(mid.right.x + rig.position.x, 0)
  const end = pose(24)
  assert.ok(Math.abs(end.left.x) + Math.abs(end.right.x) < 1e-7)
  const p = { position: { x: 5, y: 0 } },
    props = new Map([['cup', p]])
  const grab = [
    { preset: 'grab', bone: 'left', start: 0, end: 3, layer: 'cup' },
  ]
  carry(rig, grab, props, 0)
  rig.position.x += 2
  carry(rig, grab, props, 2)
  rig.position.x += 1
  carry(rig, grab, props, 4)
  assert.equal(p.position.x, 7)
})
