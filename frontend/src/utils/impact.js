export function groupImpact(rows) {
  const groups = new Map()
  for (const row of rows) {
    const id = row.source || row.name
    if (!id) continue
    if (!groups.has(id)) groups.set(id, { id, name: row.name, source: row.source, calls: [], errors: 0 })
    const g = groups.get(id)
    g.calls.push(row)
    g.errors += Number(row.errors) || 0
  }
  return [...groups.values()].sort((a, b) => b.errors - a.errors)
}
