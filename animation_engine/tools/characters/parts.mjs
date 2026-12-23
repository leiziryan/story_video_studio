import fs from 'node:fs'
import path from 'node:path'
import { PNG } from 'pngjs'
import Ajv from 'ajv/dist/2020.js'

export const read = (file) => JSON.parse(fs.readFileSync(file, 'utf8'))
export const write = (file, data) =>
  fs.writeFileSync(file, JSON.stringify(data, null, 2) + '\n', { flag: 'wx' })
export function requireValid(ok, reason) {
  if (!ok) throw new Error(reason)
}

const validator = new Ajv({ strict: false, ownProperties: true, strictNumbers: true })
validator.addSchema(
  read(new URL('../../references/asset-contract.schema.json', import.meta.url)),
  'studio',
)
validator.addSchema(read(new URL('recipe.schema.json', import.meta.url)), 'recipe')
export function validate(type, data) {
  const key = type === 'recipe' ? 'recipe' : 'studio#/$defs/' + type
  requireValid(validator.validate(key, data), type + ': ' + validator.errorsText())
}

function sizeOK(w, h) {
  requireValid(
    w > 0 && h > 0 && w * h <= 16777216 && Math.max(w, h) <= 16384,
    'invalid or oversized image ' + w + 'x' + h,
  )
}

export function png(file) {
  const data = fs.readFileSync(file)
  sizeOK(data.readUInt32BE(16), data.readUInt32BE(20))
  return PNG.sync.read(data)
}

function measure(image, [x, y, w, h], id) {
  requireValid(x + w <= image.width && y + h <= image.height, id + ': crop outside source')
  let left = w,
    top = h,
    right = -1,
    bottom = -1,
    pixels = 0
  for (let j = 0; j < h; j++)
    for (let i = 0; i < w; i++) {
      if (!image.data[4 * ((y + j) * image.width + x + i) + 3]) continue
      pixels++
      left = Math.min(left, i)
      top = Math.min(top, j)
      right = Math.max(right, i)
      bottom = Math.max(bottom, j)
    }
  requireValid(pixels > 0, id + ': fully transparent')
  return { bounds: [left, top, right - left + 1, bottom - top + 1], pixels }
}

export function hierarchy(parts) {
  const byId = new Map(),
    orders = new Set(),
    sorted = [],
    visiting = new Set(),
    done = new Set()
  for (const part of parts) {
    requireValid(
      !byId.has(part.id) && !Object.hasOwn(Object.prototype, part.id),
      part.id + ': invalid or duplicate id',
    )
    requireValid(!orders.has(part.drawOrder), part.id + ': ambiguous drawOrder')
    byId.set(part.id, part)
    orders.add(part.drawOrder)
  }
  function visit(id) {
    if (done.has(id)) return
    requireValid(byId.has(id) && !visiting.has(id), id + ': missing parent or cycle')
    visiting.add(id)
    const part = byId.get(id)
    if (part.parent !== null) visit(part.parent)
    done.add(id)
    sorted.push(part)
  }
  byId.forEach((p) => visit(p.id))
  return sorted
}

// Keep only the current sheet, one part and a transparent assembly canvas.
export function extract(recipe, dir, prefix) {
  hierarchy(recipe.parts)
  const { contract, asset, canvas, origin, pixelsPerUnit } = recipe
  const [width, height] = canvas
  sizeOK(width, height)
  const assembly = new PNG({ width, height }),
    pieces = [],
    measurements = []
  assembly.data.fill(0)
  let previous, image
  for (const part of [...recipe.parts].sort((a, b) => a.drawOrder - b.drawOrder)) {
    const { id, parent, drawOrder, kind, source } = part
    if (source !== previous) image = png(path.join(dir, 'source', source))
    previous = source
    const crop = part.crop ?? [0, 0, image.width, image.height]
    const { bounds, pixels } = measure(image, crop, id)
    const [dx, dy, w, h] = (part.trim ?? !recipe.native) ? bounds : [0, 0, crop[2], crop[3]]
    const position = [part.position[0] + dx, part.position[1] + dy]
    const pivot = [part.pivot[0] - dx, part.pivot[1] - dy]
    const [x, y] = position
    requireValid(
      x >= 0 && y >= 0 && x + w <= width && y + h <= height,
      id + ': enlarge assembly canvas to fit part',
    )
    const piece = new PNG({ width: w, height: h })
    PNG.bitblt(image, piece, crop[0] + dx, crop[1] + dy, w, h, 0, 0)
    fs.writeFileSync(path.join(dir, 'parts', id + '.png'), PNG.sync.write(piece), { flag: 'wx' })
    pieces.push({
      id,
      parent,
      drawOrder,
      kind,
      position,
      pivot,
      crop,
      sheet: prefix + '/source/' + source,
      file: prefix + '/parts/' + id + '.png',
    })
    measurements.push({
      id,
      bounds,
      pixels,
      trim: [dx, dy],
      size: [w, h],
      anchor: [x + pivot[0], y + pivot[1]],
    })
    // Straight-alpha source-over. Replacement textures are not visible by default.
    if (kind === 'replacement') continue
    for (let j = 0; j < h; j++)
      for (let i = 0; i < w; i++) {
        const a = (j * w + i) * 4,
          b = ((y + j) * width + x + i) * 4
        const fg = piece.data[a + 3] / 255,
          bg = (assembly.data[b + 3] / 255) * (1 - fg)
        if (!fg) continue
        for (let c = 0; c < 3; c++)
          assembly.data[b + c] = Math.round(
            (piece.data[a + c] * fg + assembly.data[b + c] * bg) / (fg + bg),
          )
        assembly.data[b + 3] = Math.round((fg + bg) * 255)
      }
  }
  const data = { contract, asset, canvas, origin, pixelsPerUnit, parts: pieces }
  validate('parts', data)
  fs.writeFileSync(path.join(dir, 'assembly.png'), PNG.sync.write(assembly))
  write(path.join(dir, 'measurements.json'), measurements)
  write(path.join(dir, 'parts.json'), data)
  return { data, measurements }
}
