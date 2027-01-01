// Rebuild from the pinned local US Atlas files described in docs/geography.md.
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'

function source(file, digest) {
  const data = readFileSync(new URL('../../.cache/us-atlas-' + file, import.meta.url))
  if (createHash('sha256').update(data).digest('hex') !== digest)
    throw new Error('Unexpected geography source version')
  return data
}

const atlas = JSON.parse(
  source(
    'states-albers-10m.json',
    '6e7bb086a3c791490361968a3094f377f7726c5d0c4900fec03cc42db2305a3d',
  ),
)
const license = source(
  'LICENSE',
  '8048290dfdb6e83fbed17e8985c8cfc4ce9da9b842642f3d3e497280790cfa31',
)
const codes =
  '01AL 02AK 04AZ 05AR 06CA 08CO 09CT 10DE 11DC 12FL 13GA 15HI 16ID 17IL 18IN 19IA 20KS 21KY 22LA 23ME 24MD 25MA 26MI 27MN 28MS 29MO 30MT 31NE 32NV 33NH 34NJ 35NM 36NY 37NC 38ND 39OH 40OK 41OR 42PA 44RI 45SC 46SD 47TN 48TX 49UT 50VT 51VA 53WA 54WV 55WI 56WY'.split(
    ' ',
  )
const byId = new Map(codes.map((pair) => [pair.slice(0, 2), pair.slice(2)]))
const { scale, translate } = atlas.transform
const arcs = atlas.arcs.map((arc) => {
  let x = 0,
    y = 0
  return arc.map(([dx, dy]) => {
    x += dx
    y += dy
    return [x * scale[0] + translate[0], y * scale[1] + translate[1]].map(
      (v) => Math.round(v * 10) / 10,
    )
  })
})
function ring(ids) {
  return ids.flatMap((id, index) => {
    const points = id < 0 ? arcs[~id].toReversed() : arcs[id]
    return index ? points.slice(1) : points
  })
}

// Use the largest polygon for the approximate label position, including island groups.
function center(points) {
  let x = 0,
    y = 0,
    area = 0
  for (let i = 1; i < points.length; i++) {
    const [a, b] = points[i - 1],
      [c, d] = points[i]
    const w = a * d - c * b
    area += w
    x += (a + c) * w
    y += (b + d) * w
  }
  return { area: Math.abs(area), x: Math.round(x / (3 * area)), y: Math.round(y / (3 * area)) }
}
const states = atlas.objects.states.geometries
  .map((g) => {
    const code = byId.get(g.id)
    const polygons = g.type === 'MultiPolygon' ? g.arcs : [g.arcs]
    const rings = polygons.flat().map(ring)
    const path = rings.map((points) => 'M' + points.join(' ') + 'Z').join('')
    const { x, y } = rings.map(center).sort((a, b) => b.area - a.area)[0]
    if (!code || !path || !Number.isFinite(x + y)) throw new Error('Invalid geometry')
    return { code, name: g.properties.name, x, y, path }
  })
  .sort((a, b) => a.code.localeCompare(b.code))
if (new Set(states.map((g) => g.code)).size !== 51) throw new Error('Incomplete map')
writeFileSync(
  new URL('../src/assets/us-states.json', import.meta.url),
  JSON.stringify(states) + '\n',
)
writeFileSync(new URL('../public/us-atlas-LICENSE.txt', import.meta.url), license)
