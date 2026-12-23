export const ticks = (frame, fps) => Math.floor((frame * 120) / fps)
export class Spring {
  constructor(x, omega = 16, damping = 0.86) {
    Object.assign(this, { x, v: 0, omega, damping })
  }
  step(target) {
    this.v +=
      (this.omega ** 2 * (target - this.x) -
        2 * this.omega * this.damping * this.v) /
      120
    return (this.x += this.v / 120)
  }
}
export function curve(keys, f, start) {
  if (!keys?.length) return [...start]
  let a = { frame: 0, value: start }
  for (const b of keys) {
    if (f < b.frame) {
      const t = (f - a.frame) / (b.frame - a.frame),
        s = t * t * (3 - 2 * t)
      return a.value.map((x, i) => x + (b.value[i] - x) * s)
    }
    a = b
  }
  return [...a.value]
}
