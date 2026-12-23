import { spawnSync } from 'node:child_process'
import path from 'node:path'
import fs from 'node:fs'
import { fileURLToPath } from 'node:url'
import { hierarchy, png, read, requireValid, validate } from './parts.mjs'

const modules = fileURLToPath(new URL('node_modules/', import.meta.url))
const bundled = path.join(modules, '@oven/bun-darwin-aarch64/bin/bun')
const bun = process.env.BUN_BIN || (fs.existsSync(bundled) ? bundled : 'bun')
const core = path.join(modules, '@rig-c/core')

export function versions() {
  const result = spawnSync(bun, ['--version'], { encoding: 'utf8' })
  requireValid(result.status === 0, 'Bun missing: run npm ci --ignore-scripts or set BUN_BIN')
  const version = result.stdout.trim()
  const [major, minor] = version.split('.').map(Number)
  requireValid(major > 1 || (major === 1 && minor >= 4), 'Bun >=1.4 required')
  return { bun: version, rigc: read(path.join(core, 'package.json')).version }
}

// Project pixels onto the local +X axis. At rest both links reconstruct
// the same vertex. Only the blend around the middle hinge changes on rotation.
function mesh(id, [w, h], [px, py], angle, half) {
  const cols = 8,
    rows = 8,
    uvs = [],
    weights = [],
    triangles = [],
    order = []
  for (let j = 0; j <= rows; j++)
    for (let i = 0; i <= cols; i++) {
      const u = i / cols,
        v = j / rows,
        dx = u * w - px,
        dy = py - v * h
      const x = dx * Math.cos(angle) + dy * Math.sin(angle),
        y = dy * Math.cos(angle) - dx * Math.sin(angle)
      const blend = Math.max(0, Math.min(1, 0.5 + (x - half) / half))
      weights.push(
        [
          { bone: id, x, y, weight: 1 - blend },
          { bone: id + '_tip', x: x - half, y, weight: blend },
        ].filter((a) => a.weight > 0),
      )
      uvs.push([u, v])
      const k = j * (cols + 1) + i
      if (i < cols && j < rows) triangles.push(k, k + cols + 1, k + 1, k + 1, k + cols + 1, k + cols + 2)
    }
  for (let i = 0; i < cols; i++) order.push(i)
  for (let j = 0; j < rows; j++) order.push(j * (cols + 1) + cols)
  for (let i = cols; i > 0; i--) order.push(rows * (cols + 1) + i)
  for (let j = rows; j > 0; j--) order.push(j * (cols + 1))
  for (let j = 1; j < rows; j++) for (let i = 1; i < cols; i++) order.push(j * (cols + 1) + i)
  return {
    type: 'mesh',
    image: id + '.png',
    uvs: order.flatMap((i) => uvs[i]),
    weights: order.map((i) => weights[i]),
    triangles: triangles.map((i) => order.indexOf(i)),
  }
}

export function autoRig(recipe, { data, measurements }) {
  const { asset, canvas, origin } = data
  const rig = {
    spec: 'rigc-rig/1',
    name: asset.id,
    images: 'parts',
    skeleton: { width: canvas[0], height: canvas[1] },
    bones: [{ name: 'root' }],
    slots: [],
    skins: { default: {} },
    constraints: [],
  }
  const transforms = new Map([['root', { anchor: origin, angle: 0 }]])
  const inputs = new Map(recipe.parts.map((p) => [p.id, p]))
  const metrics = new Map(measurements.map((p) => [p.id, p]))
  for (const { id, parent, kind, pivot } of hierarchy(data.parts)) {
    const { anchor, size } = metrics.get(id),
      input = inputs.get(id)
    requireValid(!transforms.has(id), id + ': reserved bone')
    const up = transforms.get(parent ?? 'root')
    const dx = anchor[0] - up.anchor[0],
      dy = up.anchor[1] - anchor[1]
    const bone = {
      name: id,
      parent: parent ?? 'root',
      x: dx * Math.cos(up.angle) + dy * Math.sin(up.angle),
      y: dy * Math.cos(up.angle) - dx * Math.sin(up.angle),
    }
    let angle = 0,
      attachment
    rig.bones.push(bone)
    if (kind === 'weighted_mesh') {
      requireValid(input.tip && !inputs.has(id + '_tip'), id + ': missing tip or conflicting bone')
      const x = input.tip[0] - input.pivot[0],
        y = input.pivot[1] - input.tip[1]
      const half = Math.hypot(x, y) / 2
      requireValid(half > 0, id + ': zero length chain')
      angle = Math.atan2(y, x)
      bone.length = half
      rig.bones.push({ name: id + '_tip', parent: id, x: half, y: 0, length: half })
      attachment = mesh(id, size, pivot, angle, half)
    } else {
      requireValid(
        kind === 'rigid' && !input.tip,
        id + ': use native rig for face/replacement, tip only for weighted_mesh',
      )
      attachment = {
        image: id + '.png',
        x: size[0] / 2 - pivot[0],
        y: pivot[1] - size[1] / 2,
        width: size[0],
        height: size[1],
      }
    }
    bone.rotation = ((angle - up.angle) * 180) / Math.PI
    transforms.set(id, { anchor, angle })
    if (input.physics) {
      requireValid(kind === 'weighted_mesh', id + ': physics needs weighted_mesh')
      for (const name of [id, id + '_tip'])
        rig.constraints.push({
          type: 'physics',
          name: 'swing_' + name,
          bone: name,
          rotate: 1,
          fps: 120,
          mass: 1,
          mix: 1,
          limit: Math.hypot(...canvas),
          ...input.physics,
        })
    }
    rig.skins.default[id] = { [id]: attachment }
  }
  const meshes = data.parts.filter((p) => p.kind === 'weighted_mesh').length
  if (meshes) rig.invariants = { meshSlots: meshes, meshTriangles: 128 }
  rig.slots = data.parts.map(({ id }) => ({ name: id, bone: id, attachment: id }))
  return rig
}

export function compile(dir) {
  const out = path.join(dir, 'compiled')
  const result = spawnSync(
    bun,
    [
      path.join(core, 'cli_core.ts'),
      'build',
      '--rig',
      'rig.json',
      '--motion',
      'motion.json',
      '--out',
      'compiled',
      '--profile',
      'rig-play',
      '--pack',
    ],
    { cwd: dir, encoding: 'utf8', timeout: 120000, maxBuffer: 8 * 1024 * 1024 },
  )
  if (result.error) throw result.error
  const log = result.stdout + '\n' + result.stderr
  const checks = { PASS: [], FAIL: [], SKIP: [] }
  // The unpacked and packed gates may have different outcomes. Report the last pass.
  const last = log.split('profile rig-play — every assertion applies').at(-1)
  for (const [, status, detail] of last.matchAll(/^\s*(PASS|FAIL|SKIP)\s+(.+)$/gm))
    checks[status].push(detail.trim())
  if (result.status !== 0 || checks.FAIL.length || !checks.PASS.length) {
    throw Object.assign(
      new Error('rig-c build failed: ' + (checks.FAIL.join('\n') || log.slice(-2600))),
      { checks },
    )
  }
  const counts = last.match(/\((\d+) passed, (\d+) failed\), (\d+) skipped/)
  requireValid(
    counts && ['PASS', 'FAIL', 'SKIP'].every((k, i) => checks[k].length === Number(counts[i + 1])),
    'incomplete rig-c assertion report',
  )
  fs.writeFileSync(path.join(dir, 'build.log'), log.replaceAll(dir, '<character>'))
  const model = read(path.join(out, 'skeleton.model.json'))
  requireValid(
    model.pages.length && fs.statSync(path.join(out, 'skeleton.atlas')).size,
    'missing packed atlas',
  )
  for (const page of model.pages) {
    requireValid(path.basename(page.name) === page.name, 'invalid atlas page')
    const { width, height } = png(path.join(out, page.name))
    requireValid(width === page.width && height === page.height, 'atlas page mismatch: ' + page.name)
  }
  return { checks, model }
}

export function character(recipe, model, base) {
  const names = new Set(model.bones.map((b) => b.name))
  const clips = new Set(model.animations.map((a) => a.name))
  const bones = { root: 'root', ...recipe.bones },
    controls = recipe.controls ?? {}
  for (const [key, name] of [...Object.entries(bones), ...Object.entries(controls)])
    requireValid(names.has(name), 'unknown bone: ' + key + ' -> ' + name)
  requireValid(bones.root === model.bones[0].name, 'root must map to skeleton root')
  for (const [key, name] of Object.entries(recipe.clips ?? {}))
    requireValid(clips.has(name), 'unknown clip: ' + key + ' -> ' + name)
  const capabilities = [...new Set(model.constraints.map((c) => c.kind))]
  if (model.deformTransforms?.some((d) => d.stated?.includes('depth=true')))
    capabilities.push('depthDeform')
  const manifest = {
    contract: 1,
    asset: recipe.asset,
    model: base + '/compiled/skeleton.model.json',
    bones,
    controls,
    clips: recipe.clips ?? {},
    capabilities,
  }
  validate('character', manifest)
  return manifest
}
