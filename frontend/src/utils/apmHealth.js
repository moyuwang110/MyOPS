export function state(row) {
  if (!row.n) return '暂无数据'
  if (row.n < 10) return '样本不足'
  const failureRate = row.errors / row.n
  if (failureRate >= 0.05 || row.p95 >= 2000) return '严重'
  if (failureRate >= 0.01 || row.p95 >= 500) return '警告'
  return '正常'
}

const colors = { 严重: '#dc4848', 警告: '#da8500', 正常: '#15976a' }
export function tone(row) {
  return { '--tone': colors[state(row)] || '#8896aa' }
}

export function serviceCards(objects) {
  return objects.map(o => ({
    ...o,
    main: o.nodes.find(n => n.kind === 'server') || {},
    children: o.nodes.filter(n => n.kind !== 'server'),
  }))
}
