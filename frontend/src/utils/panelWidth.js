export function limits(panel, viewport) {
  if (panel === 'sidebar') {
    return { min: 190, max: Math.max(190, Math.min(420, Math.floor(viewport * .36))), initial: 230 }
  }
  const max = Math.floor(viewport * .96)
  return { min: Math.min(560, max), max, initial: 930 }
}

export function bounded(value, {min, max, initial}) {
  const size = Number.isFinite(value) && value > 0 ? value : initial
  return Math.min(max, Math.max(min, Math.round(size)))
}
