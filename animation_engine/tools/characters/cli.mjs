import fs from 'node:fs'
import path from 'node:path'
import { createHash } from 'node:crypto'
import { pathToFileURL } from 'node:url'
import { extract, read, write, validate, requireValid, png } from './parts.mjs'
import { autoRig, character, compile, versions } from './rig.mjs'

const mkdir = (dir) => fs.mkdirSync(dir, { recursive: true })
const hash = (file) => createHash('sha256').update(fs.readFileSync(file)).digest('hex')
const exists = (file) => !!fs.lstatSync(file, { throwIfNoEntry: false })

function local(root, rel) {
  let loc = root
  for (const name of rel.split('/')) {
    requireValid(name && !['.', '..'].includes(name) && !name.includes('\\'), 'invalid path ' + rel)
    loc = path.join(loc, name)
    requireValid(!fs.lstatSync(loc, { throwIfNoEntry: false })?.isSymbolicLink(), 'symlink: ' + loc)
  }
  return loc
}

function inventory(dir) {
  const list = {}
  for (const name of fs.readdirSync(dir, { recursive: true }).sort()) {
    const file = local(dir, name)
    if (fs.statSync(file).isFile()) list[name] = hash(file)
  }
  return list
}

function verify(root, asset) {
  validateRef(asset)
  const key = asset.id + '/' + asset.version
  const dir = local(root, 'animation/characters/' + key)
  const record = read(local(dir, 'manifest.json'))
  const base = 'animation/characters/' + key + '/'
  const art = 'assets/characters/' + key + '/'
  for (const file of [
    'character.json',
    'parts.json',
    'rig.json',
    'motion.json',
    'report.json',
    'compiled/skeleton.model.json',
    'compiled/skeleton.atlas',
  ]) {
    requireValid(record.files[base + file], 'incomplete manifest: ' + file)
  }
  for (const [name, digest] of Object.entries(record.files)) {
    requireValid(name.startsWith(base) || name.startsWith(art), 'foreign manifest entry')
    requireValid(hash(local(root, name)) === digest, 'changed output: ' + name)
  }
  const parts = read(local(dir, 'parts.json'))
  validate('parts', parts)
  requireValid(
    parts.asset.id === asset.id && parts.asset.version === asset.version,
    'part version mismatch',
  )
  for (const part of parts.parts) requireValid(record.files[part.file], 'untracked part: ' + part.id)
  const meta = read(local(dir, 'character.json'))
  validate('character', meta)
  requireValid(meta.asset.id === asset.id && meta.asset.version === asset.version, 'version mismatch')
  requireValid(meta.model === base + 'compiled/skeleton.model.json', 'wrong model location')
  const model = read(local(root, meta.model))
  for (const page of model.pages)
    requireValid(record.files[base + 'compiled/' + page.name], 'untracked page')
  const recipe = read(local(root, 'assets/characters/' + key + '/source/recipe.json'))
  requireValid(
    JSON.stringify(character(recipe, model, 'animation/characters/' + key)) === JSON.stringify(meta),
    'mapping mismatch',
  )
  return record
}

function validateRef({ id, version }) {
  requireValid(
    typeof id === 'string' &&
      /^[a-zA-Z0-9_-]+$/.test(id) &&
      Number.isSafeInteger(version) &&
      version > 0,
    'invalid id/version',
  )
}

function checkImages(value, allowed) {
  if (!value || typeof value !== 'object') return
  for (const [name, item] of Object.entries(value)) {
    if (name === 'image') requireValid(allowed.has(item), 'undeclared rig texture: ' + item)
    else checkImages(item, allowed)
  }
}

export function run(action, input, project) {
  const root = fs.realpathSync(project)
  const src = fs.realpathSync(input)
  const raw = fs.readFileSync(local(src, 'recipe.json'))
  const recipe = JSON.parse(raw)
  validate('recipe', recipe)
  validateRef(recipe.asset)
  const key = recipe.asset.id + '/' + recipe.asset.version
  const assets = 'assets/characters/' + key,
    base = 'animation/characters/' + key
  const dest = local(root, base),
    art = local(root, assets)
  const inputs = new Set([
    'recipe.json',
    ...recipe.parts.map((p) => p.source),
    ...(recipe.sources ?? []),
    ...(recipe.depthMaps ?? []),
  ])
  requireValid(recipe.native || !recipe.depthMaps?.length, 'depthMaps require native:true')
  if (recipe.native && (action === 'build' || exists(path.join(src, 'rig.json')))) inputs.add('rig.json')
  else requireValid(!exists(path.join(src, 'rig.json')), 'set native:true to use existing rig.json')
  if (exists(path.join(src, 'motion.json'))) inputs.add('motion.json')
  const fingerprints = Object.fromEntries(
    [...inputs].sort().map((name) => [name, hash(local(src, name))]),
  )
  requireValid(
    fingerprints['recipe.json'] === createHash('sha256').update(raw).digest('hex'),
    'recipe changed during build',
  )
  if (action === 'build' && (exists(dest) || exists(art))) {
    requireValid(exists(dest) && exists(art), 'incomplete version; inspect before recovery: ' + key)
    const prior = verify(root, recipe.asset)
    requireValid(
      JSON.stringify(prior.inputs) === JSON.stringify(fingerprints),
      'version already exists; increment version',
    )
    return { status: 'reuse', key, summary: prior.summary }
  }
  const work = fs.mkdtempSync(path.join(root, '.character-'))
  try {
    const a = path.join(work, assets),
      b = path.join(work, base)
    mkdir(path.join(a, 'source'))
    mkdir(path.join(a, 'parts'))
    mkdir(b)
    for (const name of inputs) fs.copyFileSync(local(src, name), path.join(a, 'source', name))
    for (const name of inputs)
      requireValid(
        hash(path.join(a, 'source', name)) === fingerprints[name],
        'input changed during build: ' + name,
      )
    const prepared = extract(recipe, a, assets)
    if (action === 'prepare') {
      const preview = local(root, 'build/character_samples/' + key)
      mkdir(preview)
      const snapshot = fs.mkdtempSync(path.join(preview, 'sample-'))
      fs.renameSync(a, path.join(snapshot, 'art'))
      return { status: 'prepared', key, sample: path.join(snapshot, 'art') }
    }
    requireValid(action === 'build', 'expected prepare or build')
    fs.renameSync(path.join(a, 'parts.json'), path.join(b, 'parts.json'))
    const source = (name) => read(path.join(a, 'source', name))
    const rig = recipe.native ? source('rig.json') : autoRig(recipe, prepared)
    const images = new Set(recipe.parts.map((p) => p.id + '.png'))
    if (recipe.native) {
      requireValid(!recipe.parts.some((p) => p.tip || p.physics), 'native rig owns tip and physics')
      for (const name of recipe.depthMaps ?? []) {
        requireValid(!images.has(name), 'depth map conflicts with part: ' + name)
        png(path.join(a, 'source', name))
        fs.copyFileSync(path.join(a, 'source', name), path.join(a, 'parts', name))
        images.add(name)
      }
    }
    checkImages(rig, images)
    rig.images = path.relative(b, path.join(a, 'parts'))
    const motion = inputs.has('motion.json')
      ? source('motion.json')
      : {
          spec: 'rigc-motion/1',
          archetype: rig.name,
          cut: 'setup',
          easings: {},
          animations: {},
        }
    write(path.join(b, 'rig.json'), rig)
    write(path.join(b, 'motion.json'), motion)
    const tools = versions()
    const { checks, model } = compile(b)
    const meta = character(recipe, model, base)
    write(path.join(b, 'character.json'), meta)
    const summary = Object.fromEntries(Object.entries(checks).map(([k, v]) => [k, v.length]))
    write(path.join(b, 'report.json'), {
      tools,
      profile: 'rig-play',
      summary,
      checks,
      constraints: model.constraints,
      meshBones: model.meshBones,
      pages: model.pages.map((p) => p.name),
      setup: { clip: null, automatic: false },
    })
    const files = inventory(work)
    write(path.join(b, 'manifest.json'), { inputs: fingerprints, files, summary, tools })
    verify(work, recipe.asset)
    mkdir(path.dirname(art))
    mkdir(path.dirname(dest))
    requireValid(!exists(dest) && !exists(art), 'version created concurrently')
    fs.renameSync(a, art)
    try {
      fs.renameSync(b, dest)
    } catch (error) {
      fs.renameSync(art, a)
      throw error
    }
    return { status: 'built', key, summary, character: meta, report: base + '/report.json' }
  } finally {
    fs.rmSync(work, { recursive: true, force: true })
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const [action, input, project, version] = process.argv.slice(2)
    let result
    if (action === 'doctor') result = versions()
    else if (action === 'check' && version) {
      const { summary, tools } = verify(fs.realpathSync(project), {
        id: input,
        version: Number(version),
      })
      result = { status: 'verified', summary, tools }
    } else if (['prepare', 'build'].includes(action) && project) result = run(action, input, project)
    else
      throw new Error('doctor | prepare INPUT PROJECT | build INPUT PROJECT | check ID PROJECT VERSION')
    console.log(JSON.stringify(result, null, 2))
  } catch (error) {
    console.error(
      JSON.stringify({ status: 'FAIL', reason: error.message, checks: error.checks }, null, 2),
    )
    process.exitCode = 1
  }
}
