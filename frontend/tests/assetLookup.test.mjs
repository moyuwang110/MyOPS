import assert from 'node:assert/strict'
import test from 'node:test'
import { ipv4Number, findSubnet, lookupLinks } from '../src/utils/assetLookup.js'

test('address validation and subnet boundaries', () => {
  for (const ip of ['', '1.2.3', '10.0.0.256', '::1', '01.2.3.4']) assert.equal(ipv4Number(ip), null)
  assert.equal(ipv4Number('255.255.255.255'), 4294967295)
  const nets = [{cidr:'192.168.0.0/16'}, {cidr:'192.168.8.0/24'}, {cidr:'192.168.8.1/32'}]
  assert.equal(findSubnet(nets, '192.168.8.1'), nets[2])
  assert.equal(findSubnet(nets, '192.168.8.255'), nets[1])
  assert.equal(findSubnet(nets, '192.168.9.0'), nets[0])
  assert.equal(findSubnet(nets, '192.169.0.0'), null)
})
test('cross links prefer IP and exclude the source', () => {
  const ip = '10.2.3.4'
  const links = lookupLinks({name:'machine', attributes:{primary_ip: ip}}, '/assets')
  assert.deepEqual(links.map(i => i.path), ['/vms','/ipam'])
  assert.equal(links[0].query.keyword, ip)
  assert.equal(links[1].query.ip, ip)
  assert.deepEqual(lookupLinks({ip}, '/ipam').map(i => i.path), ['/assets','/vms'])
  assert.equal(lookupLinks({guest_ip:ip}, '/vms')[0].query.keyword, ip)
})
test('hostname fallback never selects an arbitrary network', () => {
  assert.deepEqual(lookupLinks({guest_hostname:'db01'}, '/vms').map(i => i.query), [{keyword:'db01'}])
  assert.deepEqual(lookupLinks({}, '/assets'), [])
})
