export function filterModels(models, keyword) {
  const query = keyword.trim().toLowerCase()
  if (!query) return models
  return models.filter(({ name, code }) =>
    [name, code].some(value => value?.toLowerCase().includes(query))
  )
}
