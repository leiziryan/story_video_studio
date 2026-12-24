import fs from 'node:fs'
import path from 'node:path'
import { createHash } from 'node:crypto'
import { pathToFileURL } from 'node:url'
import {
  read,
  write,
  png,
  validate,
  requireValid as ok,
} from '../characters/parts.mjs'

const digest = (file) =>
  createHash('sha256').update(fs.readFileSync(file)).digest('hex')
export function build(input, project) {
  const root = fs.realpathSync(project),
    src = fs.realpathSync(input)
  const scene = read(path.join(src, 'scene.json'))
  validate('scene', scene)
  const { id, version } = scene.asset
  const rel = 'animation/scenes/' + id + '/' + version
  let parent = root
  for (const name of ['animation', 'scenes', id]) {
    parent = path.join(parent, name)
    if (!fs.existsSync(parent)) fs.mkdirSync(parent)
    ok(fs.lstatSync(parent).isDirectory(), 'unsafe scene directory')
  }
  const dest = path.join(root, rel),
    temp = fs.mkdtempSync(path.join(parent, '.scene-'))
  try {
    fs.mkdirSync(path.join(temp, 'textures'))
    const ids = new Set(),
      manifest = {}
    for (const layer of scene.layers) {
      ok(!ids.has(layer.id), 'duplicate layer ' + layer.id)
      ids.add(layer.id)
      const name = layer.file
      ok(/^[a-zA-Z0-9_-]+\.png$/.test(name), 'expected local PNG ' + name)
      const file = path.join(src, name),
        copy = path.join(temp, 'textures', name)
      if (!Object.hasOwn(manifest, name)) {
        ok(fs.lstatSync(file).isFile(), 'expected regular file')
        fs.copyFileSync(file, copy, fs.constants.COPYFILE_EXCL)
        const im = png(copy)
        ok(
          im.data.some((a, i) => i % 4 === 3 && a > 0),
          'empty ' + name,
        )
        manifest[name] = digest(copy)
      }
      layer.file = rel + '/textures/' + name
    }
    write(path.join(temp, 'scene.json'), scene)
    manifest['scene.json'] = digest(path.join(temp, 'scene.json'))
    write(path.join(temp, 'manifest.json'), manifest)
    if (fs.existsSync(dest)) {
      ok(
        fs.lstatSync(dest).isDirectory() &&
          JSON.stringify(read(path.join(dest, 'manifest.json'))) ===
            JSON.stringify(manifest),
        'use new scene version',
      )
      for (const [name, hash] of Object.entries(manifest))
        ok(
          digest(
            path.join(dest, name === 'scene.json' ? name : 'textures/' + name),
          ) === hash,
          'changed ' + name,
        )
      return 'reuse ' + rel
    }
    fs.renameSync(temp, dest)
    return 'built ' + rel
  } finally {
    fs.rmSync(temp, { recursive: true, force: true })
  }
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href)
  console.log(build(...process.argv.slice(2)))
