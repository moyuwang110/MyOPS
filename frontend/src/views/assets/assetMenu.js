export function buildGroups(types, meta = {}, term = '') {
  const key = term.trim().toLowerCase()
  const groups = new Map((meta.groups || []).map(g => [
    g.id, { ...g, name: g.name === '计算机' ? '服务器' : g.name, models: [] }
  ]))
  const other = { id: 'other', name: '未分组', models: [] }
  for (const model of types) {
    const group = groups.get(meta.membership?.[model.id]) || other
    if ([group.name, model.name, model.code].some(s => s.toLowerCase().includes(key))) {
      group.models.push(model)
    }
  }
  return [...groups.values(), other].filter(g => g.models.length)
    .sort((a,b) => Number(b.name === '服务器') - Number(a.name === '服务器'))
}

export function initialModel(types, meta, preferred) {
  if (types.some(t=>t.code===preferred)) return preferred
  return buildGroups(types,meta)[0]?.models[0]?.code || ''
}
