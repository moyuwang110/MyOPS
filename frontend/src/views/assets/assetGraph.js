export function visibleRelation(r, labels) {
  if (['ve_rel_134','ve_rel_137'].includes(r.relation_type)) return false
  return !(labels[r.relation_type] === '管理' && ['ve_employee','person'].includes(r.src_type))
}

export function branches(rows, id, labels, types, direction='both') {
  const map = new Map()
  for (const r of rows) {
    if (!visibleRelation(r, labels)) continue
    const out = r.src_id === id
    if ((out && direction==='in') || (!out && direction==='out')) continue
    const side = out ? 'dst' : 'src'
    const code = r[side+'_type']
    const other = r[side+'_id']
    if (!code || !other) continue
    const key = [side,code,r.relation_type].join('/')
    if (!map.has(key)) map.set(key,{
      key, out, label:labels[r.relation_type] || r.relation_type,
      type:types[code] || code, items:[]
    })
    map.get(key).items.push({id:other,name:r[side+'_name'] || '#'+other,edge:r})
  }
  return [...map.values()].sort((a,b)=>Number(b.out)-Number(a.out) || a.type.localeCompare(b.type,'zh'))
}

export function occupied(rack) {
  return rack.devices.reduce((n,d)=>n+d.height,0)
}

export function fits(rack,device,start) {
  if (!device?.ci_id || !Number.isInteger(start) || start<1 || start+device.height-1>rack.units) return false
  return rack.devices.every(d=>d.ci_id===device.ci_id || start>=d.start_u+d.height || start+device.height<=d.start_u)
}
