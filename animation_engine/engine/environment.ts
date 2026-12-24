import * as T from 'three'

// Independent of simulation substeps and wall time. One draw per particle layer.
export function layerMesh(l, map, updates) {
  const a = l.ambient,
    kind = a?.type,
    opacity = l.opacity ?? 1
  const particles = ['leaves', 'dust', 'fireflies'].includes(kind)
  const geo = new T.PlaneGeometry(...l.size)
  const mat = new T.MeshBasicMaterial({
    map,
    transparent: true,
    depthWrite: false,
    opacity,
  })
  const mesh = particles
    ? new T.InstancedMesh(geo, mat, a.count ?? 16)
    : new T.Mesh(geo, mat)
  const tmp = new T.Object3D()
  if (particles) mesh.frustumCulled = false
  if (kind === 'sway') {
    geo.translate(0, l.size[1] / 2, 0)
    mesh.position.y = -l.size[1] / 2
  }
  const factor = 1 - (l.parallax ?? 1)
  if (a || factor)
    updates.push((time, camera, origin) => {
      mesh.position.x = factor * (camera.position.x - origin[0])
      mesh.position.y =
        factor * (camera.position.y - origin[1]) -
        (kind === 'sway' ? l.size[1] / 2 : 0)
      if (!a) return
      const phase = time / a.period + (a.phase ?? 0),
        angle = phase * 2 * Math.PI
      const amount = a.amount ?? 0.08
      if (kind === 'sway') mesh.rotation.z = amount * Math.sin(angle)
      if (kind === 'drift') mesh.position.x += amount * Math.sin(angle)
      if (kind === 'glow')
        mat.opacity =
          opacity *
          T.MathUtils.clamp(1 - (amount * (1 + Math.sin(angle))) / 2, 0, 1)
      if (!particles) return
      const [w, h] = a.spread ?? [4, 3]
      for (let i = 0; i < mesh.count; i++) {
        const u = (i * 0.618034 + 0.3) % 1,
          v = (i * 0.414214 + 0.2) % 1
        const theta = angle + u * 13
        const fall = phase + v
        const y = kind === 'leaves' ? 0.5 - (fall - Math.floor(fall)) : v - 0.5
        tmp.position.set(
          (u - 0.5) * w + amount * Math.sin(theta),
          y * h + (kind === 'leaves' ? 0 : amount * Math.cos(theta * 2)),
          0,
        )
        tmp.rotation.z = kind === 'leaves' ? Math.sin(theta) * 0.8 : 0
        tmp.scale.setScalar(
          (0.6 + 0.4 * v) *
            (kind === 'fireflies' ? 0.6 + 0.4 * Math.sin(theta * 2) : 1),
        )
        tmp.updateMatrix()
        mesh.setMatrixAt(i, tmp.matrix)
      }
      mesh.instanceMatrix.needsUpdate = true
    })
  return mesh
}

export function shadowFor(config, rig, scene, updates) {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 64
  const ctx = canvas.getContext('2d')!
  const gradient = ctx.createRadialGradient(32, 32, 0, 32, 32, 32)
  gradient.addColorStop(0, '#24182c')
  gradient.addColorStop(1, 'rgba(36,24,44,0)')
  ctx.fillStyle = gradient
  ctx.fillRect(0, 0, 64, 64)
  const map = new T.CanvasTexture(canvas)
  map.colorSpace = T.SRGBColorSpace
  const mesh = new T.Mesh(
    new T.PlaneGeometry(...config.size),
    new T.MeshBasicMaterial({
      map,
      transparent: true,
      depthWrite: false,
      opacity: config.opacity ?? 0.35,
    }),
  )
  const group = new T.Group()
  group.renderOrder = rig.renderOrder - 0.5
  group.add(mesh)
  scene.add(group)
  updates.push(() => group.position.copy(rig.position))
  return { mesh, map }
}
