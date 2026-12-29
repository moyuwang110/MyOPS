export function ipv4Number(value) {
  const parts = String(value ?? '').trim().split('.')
  if (parts.length !== 4 || parts.some(p => !/^(0|[1-9]\d{0,2})$/.test(p) || +p > 255)) return null
  return parts.reduce((n, part) => n * 256 + Number(part), 0)
}

export function findSubnet(subnets, ip) {
  const target = ipv4Number(ip)
  if (target === null) return null
  let best = null
  let longest = -1
  for (const subnet of subnets) {
    const [address, mask, extra] = String(subnet.cidr).split('/')
    const base = ipv4Number(address)
    if (base === null || extra !== undefined || !/^\d{1,2}$/.test(mask) || +mask > 32) continue
    const size = 2 ** (32 - Number(mask))
    if (+mask > longest && Math.floor(target / size) === Math.floor(base / size)) {
      longest = +mask
      best = subnet
    }
  }
  return best
}

export function lookupLinks(row, source) {
  const attrs = row.attributes || {}
  const ip = [row.guest_ip, row.ip, attrs.primary_ip, attrs.guest_ip, attrs.ip]
    .find(value => ipv4Number(value) !== null)
  const keyword = String(ip || row.guest_hostname || row.hostname || row.name || '').trim()
  if (!keyword) return []
  const links = [
    { path: '/assets', label: '资产台账', query: { keyword } },
    { path: '/vms', label: '虚拟机', query: { keyword } },
  ]
  if (ip) links.push({ path: '/ipam', label: 'IP 地址', query: { ip: keyword } })
  return links.filter(link => link.path !== source)
}
