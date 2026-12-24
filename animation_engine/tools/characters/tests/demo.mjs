// Numeric fixture for testing the compiler. No user assets or model downloads.
import fs from 'node:fs'
import path from 'node:path'
import { PNG } from 'pngjs'
import { write } from '../parts.mjs'
import { pathToFileURL } from 'node:url'

export function fixture(dir) {
  fs.mkdirSync(dir, { recursive: true })
  const sheet = new PNG({ width: 160, height: 120 })
  sheet.data.fill(0)
  for (let y = 0; y < 120; y++)
    for (let x = 0; x < 160; x++) {
      const body = ((x - 50) / 42) ** 2 + ((y - 60) / 50) ** 2 < 1
      const tail = ((x - 128) / 18) ** 2 + ((y - 60) / 48) ** 2 < 1
      if (body || tail)
        sheet.data.set(body ? [148, 76, 36, 255] : [245, 164, 65, 198], 4 * (y * 160 + x))
    }
  fs.writeFileSync(path.join(dir, 'sheet.png'), PNG.sync.write(sheet), { flag: 'wx' })
  write(path.join(dir, 'recipe.json'), {
    contract: 1,
    asset: { id: 'test_actor', version: 1 },
    canvas: [224, 216],
    origin: [96, 174],
    pixelsPerUnit: 100,
    bones: { root: 'root', torso: 'body', 'tail.base': 'tail', 'tail.end': 'tail_tip' },
    controls: { 'tail.raise': 'tail' },
    clips: { idle: 'idle' },
    parts: [
      {
        id: 'body',
        parent: null,
        kind: 'rigid',
        source: 'sheet.png',
        crop: [0, 0, 100, 120],
        position: [46, 64],
        pivot: [50, 110],
        drawOrder: 1,
      },
      {
        id: 'tail',
        parent: 'body',
        kind: 'weighted_mesh',
        source: 'sheet.png',
        crop: [100, 0, 60, 120],
        position: [104, 34],
        pivot: [28, 100],
        tip: [28, 14],
        drawOrder: 0,
        physics: { strength: 220, damping: 0.82, inertia: 0.3 },
      },
    ],
  })
  write(path.join(dir, 'motion.json'), {
    spec: 'rigc-motion/1',
    archetype: 'test_actor',
    cut: 'idle',
    easings: {},
    animations: {
      idle: {
        loop: true,
        duration: 2,
        tracks: [
          {
            bone: 'body',
            property: 'rotate',
            keys: [
              { t: 0, v: [0] },
              { t: 1, v: [2] },
              { t: 2, v: [0] },
            ],
          },
        ],
      },
    },
  })
}
if (import.meta.url === pathToFileURL(process.argv[1]).href) fixture(process.argv[2])
