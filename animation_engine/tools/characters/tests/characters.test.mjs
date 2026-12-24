import { PNG as Png } from 'pngjs'
import test from 'node:test'
import assert from 'node:assert/strict'
import {
  mkdtempSync as temp,
  readFileSync,
  writeFileSync,
  rmSync,
  existsSync,
  symlinkSync,
  readdirSync,
  copyFileSync,
} from 'node:fs'
import path from 'node:path'
import { tmpdir } from 'node:os'
import { run } from '../cli.mjs'
import { read, png, write } from '../parts.mjs'
import { fixture } from './demo.mjs'

function setup(t) {
  const root = temp(path.join(tmpdir(), 'studio asset-')),
    src = path.join(root, 'input')
  t.after(() => rmSync(root, { recursive: true, force: true }))
  fixture(src)
  const file = path.join(src, 'recipe.json'),
    recipe = read(file)
  function save() {
    writeFileSync(file, JSON.stringify(recipe))
  }
  const dir = path.join(root, 'animation/characters/test_actor/1')
  const art = path.join(root, 'assets/characters/test_actor/1')
  return {
    root,
    src,
    recipe,
    save,
    dir,
    art,
    build: () => run('build', src, root),
    prepare: () => run('prepare', src, root),
  }
}

test('crop, alpha trim and placement preserve pivots and source bytes', (t) => {
  const { prepare, src, recipe, save, dir } = setup(t)
  const sheet = readFileSync(path.join(src, 'sheet.png'))
  const a = prepare().sample
  const m = read(path.join(a, 'measurements.json'))
  assert.deepEqual(
    m.map((p) => p.anchor),
    [
      [132, 134],
      [96, 174],
    ],
  )
  assert.deepEqual(m[0].trim, [11, 13])
  assert.deepEqual(m[0].size, [35, 95])
  const tail = read(path.join(a, 'parts.json')).parts[0]
  assert.deepEqual(tail.pivot, [17, 87])
  assert.deepEqual(tail.position, [115, 47])
  const img = png(path.join(a, 'assembly.png'))
  assert.deepEqual(
    [...img.data.subarray((124 * 224 + 132) * 4, (124 * 224 + 132) * 4 + 4)],
    [148, 76, 36, 255],
  )
  recipe.parts.forEach((p) => (p.trim = false))
  save()
  assert.deepEqual(png(path.join(prepare().sample, 'assembly.png')).data, img.data)
  assert.deepEqual(readFileSync(path.join(src, 'sheet.png')), sheet)
  assert.ok(!existsSync(dir))
})

test('real packed build, physics, native motion and immutable version reuse', (t) => {
  const { build, dir, art, recipe, save } = setup(t)
  const result = build()
  assert.equal(result.summary.FAIL, 0)
  assert.ok(result.summary.PASS > 0 && result.summary.SKIP > 0)
  assert.deepEqual(result.character.capabilities, ['physics'])
  const model = read(path.join(dir, 'compiled/skeleton.model.json'))
  assert.equal(model.pages.length, 1)
  assert.equal(model.constraints.length, 2)
  assert.equal(model.meshes[0].slot, 'tail')
  assert.equal(model.bones.find((b) => b.name === 'tail').rotation, 90)
  assert.equal(model.animations[0].name, 'idle')
  const { checks } = read(path.join(dir, 'report.json'))
  assert.ok(checks.SKIP.some((s) => s.includes('ROUNDTRIP')))
  assert.ok(checks.PASS.some((s) => s.includes('A15_IDLE_NO_MESH_BONE_KEYS')))
  assert.equal(build().status, 'reuse')
  recipe.parts[0].position[0]++
  save()
  assert.throws(build, /increment version/)
  recipe.asset.version++
  save()
  assert.equal(build().key, 'test_actor/2')
  recipe.asset.version--
  save()
  writeFileSync(path.join(art, 'parts/tail.png'), 'manual')
  assert.throws(build, /changed output/)
  assert.equal(readFileSync(path.join(art, 'parts/tail.png'), 'utf8'), 'manual')
})

test('standalone transparent PNG with no motion compiles as setup pose', (t) => {
  const { recipe, src, save, build, dir } = setup(t)
  const { sample } = run('prepare', src, path.dirname(src))
  copyFileSync(path.join(sample, 'parts/body.png'), path.join(src, 'body.png'))
  recipe.parts = [
    {
      id: 'body',
      source: 'body.png',
      kind: 'rigid',
      parent: null,
      drawOrder: 0,
      position: [0, 0],
      pivot: [40, 80],
    },
  ]
  delete recipe.controls
  delete recipe.clips
  delete recipe.bones
  rmSync(path.join(src, 'motion.json'))
  save()
  assert.deepEqual(build().character.clips, {})
  assert.deepEqual(read(path.join(dir, 'report.json')).setup, { clip: null, automatic: false })
})

test('native rig-c IK and slider with a depth mesh', (t) => {
  const { recipe, src, save, build, dir } = setup(t)
  recipe.native = true
  recipe.parts.pop()
  recipe.parts[0].kind = 'face'
  recipe.bones = { root: 'root', wrist: 'goal' }
  recipe.controls = { 'head.yaw': 'dial' }
  recipe.clips = {}
  recipe.depthMaps = ['face_depth.png']
  save()

  const rig = {
    spec: 'rigc-rig/1',
    name: 'actor',
    invariants: { meshSlots: 1, meshTriangles: 128 },
    images: 'parts',
    skeleton: { width: 224, height: 216 },
    bones: [
      { name: 'root' },
      { name: 'face', parent: 'root', x: 0, y: 60 },
      { name: 'arm', parent: 'root', length: 30 },
      { name: 'paw', parent: 'arm', x: 30, length: 30 },
      { name: 'goal', parent: 'root', x: 45, y: 15 },
      { name: 'dial', parent: 'root' },
    ],
    slots: [{ name: 'face', bone: 'face', attachment: 'face' }],
    skins: {
      default: {
        face: {
          face: {
            type: 'mesh',
            image: 'body.png',
            generator: {
              kind: 'grid',
              cols: 7,
              rows: 7,
              depth: { image: 'face_depth.png', near: 'white', zScale: 10 },
            },
          },
        },
      },
    },
    constraints: [
      {
        type: 'ik',
        name: 'reach',
        bones: ['arm', 'paw'],
        target: 'goal',
        mix: 1,
        bendPositive: true,
        stretch: false,
        softness: 0,
      },
      {
        type: 'slider',
        name: 'yaw',
        bone: 'dial',
        property: 'x',
        local: true,
        from: -1,
        to: 0,
        scale: 0.5,
        max: 1,
        loop: false,
        additive: true,
        animation: 'yaw',
      },
    ],
  }
  const motion = {
    spec: 'rigc-motion/1',
    archetype: 'actor',
    cut: 'test',
    easings: {},
    animations: {
      yaw: {
        loop: false,
        duration: 1,
        tracks: [],
        deform: [
          {
            slot: 'face',
            attachment: 'face',
            keys: [0, 0.5, 1].map((t) => ({
              t,
              transform: { kind: 'yaw', degrees: 8 * t - 4, depth: true, narrowing: false },
            })),
          },
        ],
      },
    },
  }
  write(path.join(src, 'rig.json'), rig)
  writeFileSync(path.join(src, 'motion.json'), JSON.stringify(motion))
  const depth = new Png({ width: 100, height: 120 })
  for (let i = 0; i < 12000; i++) {
    const x = (i % 100) - 50,
      y = Math.floor(i / 100) - 60
    const z = Math.max(0, Math.round(255 * (1 - (x / 50) ** 2 - (y / 60) ** 2)))
    depth.data.set([z, z, z, 255], i * 4)
  }
  writeFileSync(path.join(src, 'face_depth.png'), Png.sync.write(depth))
  const { character } = build()
  assert.deepEqual(character.capabilities.sort(), ['depthDeform', 'ik', 'slider'])
  assert.equal(read(path.join(dir, 'compiled/skeleton.model.json')).deformTransforms.length, 3)
})

test('invalid input or failed compiler leaves no published asset', (t) => {
  const { src, recipe, save, build, dir, art, root } = setup(t)
  const tail = recipe.parts[1]
  tail.parent = 'tail'
  save()
  assert.throws(build, /cycle/)
  tail.parent = 'body'
  tail.crop = [100, 0, 3, 3]
  save()
  assert.throws(build, /fully transparent/)
  tail.crop = [100, 0, 200, 90]
  save()
  assert.throws(build, /outside/)
  tail.crop = [100, 0, 60, 120]
  recipe.controls.bad = 'missing'
  save()
  assert.throws(build, /unknown bone/)
  delete recipe.controls.bad
  save()
  writeFileSync(path.join(src, 'motion.json'), '{}')
  assert.throws(build, /rig-c build failed/)
  assert.ok(!existsSync(dir) && !existsSync(art))
  assert.deepEqual(readdirSync(root), ['input'])
})

test('reject escaping paths and symlinked output', (t) => {
  const { root, recipe, save, build } = setup(t)
  recipe.parts[0].source = '../sheet.png'
  save()
  assert.throws(build, /recipe/)
  recipe.parts[0].source = 'sheet.png'
  save()
  symlinkSync(tmpdir(), path.join(root, 'assets'))
  assert.throws(build, /symlink/)
})

test('native preparation does not require finished specs', (t) => {
  const { recipe, save, prepare, build } = setup(t)
  recipe.native = true
  recipe.parts.pop()
  recipe.parts[0].kind = 'face'
  save()
  assert.equal(prepare().status, 'prepared')
  assert.throws(build, /rig.json/)
})

test('angled chain reconstructs every vertex in setup pose', (t) => {
  const { recipe, save, build, dir } = setup(t)
  recipe.parts[1].tip = [45, 22]
  save()
  build()
  const rig = read(path.join(dir, 'rig.json'))
  const mesh = rig.skins.default.tail.tail
  const bone = rig.bones.find((b) => b.name === 'tail')
  const angle = (bone.rotation * Math.PI) / 180
  for (const [i, influences] of mesh.weights.entries()) {
    let x = 0,
      y = 0,
      total = 0
    for (const influence of influences) {
      const px = influence.x + (influence.bone === 'tail_tip' ? bone.length : 0)
      x += influence.weight * (Math.cos(angle) * px - Math.sin(angle) * influence.y)
      y += influence.weight * (Math.sin(angle) * px + Math.cos(angle) * influence.y)
      total += influence.weight
    }
    assert.ok(Math.abs(total - 1) < 1e-8)
    assert.ok(Math.abs(x - (mesh.uvs[2 * i] * 35 - 17)) < 1e-8)
    assert.ok(Math.abs(y - (87 - mesh.uvs[2 * i + 1] * 95)) < 1e-8)
  }
})
