// The made-up world of the demo. Nothing here exists: no customer, no person, no server.
const kinds = {
  up: 'Up to date', wait: 'Updates ready', hot: 'Attacked now, update ready', boot: 'Restart needed', bad: 'Needs attention', off: 'Off',
}

const customers = {
  northgate: 'Northgate Studio', fox: 'Fox Logistics', sunrise: 'Sunrise Bakery', linden: 'Linden Clinic', delta: 'Delta Print', harbour: 'Harbour School', own: 'Own environment',
}

// what a machine does -> what runs on it
const roles = [
  ['web', 'Debian 13', 'container'], ['mail', 'Debian 13', 'container'], ['app', 'Ubuntu 24.04', 'VM'], ['db', 'Debian 13', 'container'], ['files', 'Windows Server 2022', 'VM'],
  ['dns', 'Alpine 3.23', 'container'], ['proxy', 'Debian 12', 'container'], ['backup', 'Debian 13', 'container'], ['git', 'Rocky Linux 9', 'VM'], ['monitor', 'Debian 13', 'container'],
  ['print', 'Windows Server 2022', 'VM'], ['wiki', 'Ubuntu 24.04', 'container'], ['queue', 'Debian 13', 'container'], ['build', 'Ubuntu 24.04', 'VM'], ['desk', 'Windows Server 2025', 'VM'],
]

// name, customer, hosts, machines, last run, next run, and what stands out: machine -> [kind, updates, for security, a sentence]
const list = [
  { id: 'north-prod', of: 'northgate', hosts: 3, count: 52, last: 'last night 02:10', next: 'Saturday 22:00', copies: true, waits: true,
    odd: {
      mail02: ['bad', 0, 0, 'The mail server did not start after the update. The machine is back at its snapshot and works.'],
      app01: ['hot', 9, 3, 'A leak in openssl is being used to break in at this moment.'], db01: ['wait', 14, 2], dns01: ['wait', 6, 1], files01: ['wait', 3, 3], git01: ['wait', 22, 4], proxy01: ['wait', 11, 1],
      queue02: ['boot', 0, 0], build03: ['off', 0, 0],
    } },
  { id: 'north-test', of: 'northgate', hosts: 1, count: 10, last: 'last night 01:00', next: 'Friday 22:00', odd: {} },
  { id: 'fox-dc1', of: 'fox', hosts: 6, count: 96, last: 'Saturday 22:00', next: 'Saturday 22:00',
    odd: {
      web01: ['hot', 12, 4, 'A leak in the Linux kernel is being used to break in at this moment.'], web02: ['hot', 12, 4, 'A leak in the Linux kernel is being used to break in at this moment.'],
      app01: ['wait', 7, 2], app02: ['wait', 7, 2], db01: ['wait', 15, 1], files01: ['wait', 2, 2], files02: ['wait', 2, 2], proxy01: ['wait', 9, 1], git01: ['wait', 20, 3], wiki01: ['wait', 4, 0], monitor01: ['wait', 10, 1],
      dns06: ['off', 0, 0], print06: ['off', 0, 0],
    } },
  { id: 'fox-dc2', of: 'fox', hosts: 5, count: 64, last: 'last night 01:12', next: 'Saturday 23:30', odd: { print04: ['off', 0, 0] } },
  { id: 'fox-warehouse', of: 'fox', hosts: 1, count: 7, last: 'yesterday 22:40', next: 'Saturday 23:30', silent: true, odd: {} },
  { id: 'sunrise', of: 'sunrise', hosts: 2, count: 21, last: 'Sunday 23:30', next: 'Sunday 23:00',
    odd: {
      web01: ['wait', 31, 9, 'The first of these updates has been waiting for 29 days.'], app01: ['wait', 26, 7, 'The first of these updates has been waiting for 29 days.'], db01: ['wait', 18, 5, 'The first of these updates has been waiting for 26 days.'],
      desk01: ['wait', 3, 3, 'The first of these updates has been waiting for 26 days.'], mail01: ['wait', 8, 2],
    } },
  { id: 'linden', of: 'linden', hosts: 3, count: 30, last: 'last night 03:05', next: 'tomorrow 03:00', look: true, odd: { files01: ['boot', 0, 0], desk01: ['boot', 0, 0], desk02: ['boot', 0, 0] } },
  { id: 'delta', of: 'delta', hosts: 2, count: 19, last: 'last night 01:30', next: 'Friday 01:30', paused: '7 February', odd: {} },
  { id: 'harbour', of: 'harbour', hosts: 3, count: 24, last: 'Monday 20:00', next: 'Monday 20:00', odd: { web01: ['wait', 5, 1], print01: ['wait', 2, 2], desk01: ['boot', 0, 0] } },
  { id: 'office', of: 'own', hosts: 3, count: 35, last: 'last night 02:00', next: 'tomorrow 02:00', odd: { build02: ['off', 0, 0] } },
]

function machines(c) {
  const out = []
  for (let i = 0; i < c.count; i++) {
    const [role, os, sort] = roles[i % roles.length], name = role + String(Math.floor(i / roles.length) + 1).padStart(2, '0')
    const [kind, updates, security, why] = c.odd[name] ?? ['up', 0, 0]
    out.push({ name, os, sort, vmid: 100 + i, host: `${c.id}-${i % c.hosts + 1}`, kind, updates, security, why: why ?? '' })
  }
  return out
}

// how the updates went on a copy of each machine: [machine, outcome, what happened]
const tried = [
  ['proxy01', 'failed', 'nginx does not start any more after the update. It says: unknown directive in line 12 of its settings.'],
  ['git01', 'unsure', 'The copy did not answer within ten minutes, so nothing can be said about it.'],
  ['build03', 'unsure', 'The machine is off, so there is nothing to compare with.'],
]
const checked = 'Looked at on the copy: does it start, are the same services running, do the same ports answer, and are the updates really in.'

const history = [
  ['linden', 'Update, as planned', 'Went well', '3 updated, 26 were up to date, 1 skipped', 'last night 03:05', '19 minutes'],
  ['north-prod', 'Update, as planned', 'Needs attention', '8 updated, 42 were up to date, 1 put back, 1 skipped', 'last night 02:10', '41 minutes'],
  ['office', 'Update, as planned', 'Went well', '6 updated, 28 were up to date, 1 skipped', 'last night 02:00', '35 minutes'],
  ['delta', 'Update, as planned', 'Went well', '4 updated, 15 were up to date', 'last night 01:30', '16 minutes'],
  ['fox-dc2', 'Monthly round, everything else', 'Went well', '51 updated, 12 were up to date, 1 skipped', 'last night 01:12', '2 hours and 8 minutes'],
  ['north-test', 'Update, as planned', 'Went well', '10 updated', 'last night 01:00', '24 minutes'],
  ['fox-warehouse', 'Update, as planned', 'Went well', '2 updated, 5 were up to date', 'yesterday 22:40', '9 minutes'],
  ['north-prod', 'Monthly round, test group', 'Went well', '10 updated', 'Monday 22:00', '26 minutes'],
  ['harbour', 'Update, as planned', 'Went well', '11 updated, 13 were up to date', 'Monday 20:00', '52 minutes'],
  ['sunrise', 'Check, as planned', 'Went well', '21 looked at', 'Sunday 23:30', '3 minutes'],
  ['fox-dc1', 'Update, as planned', 'Went well', '37 updated, 57 were up to date, 2 skipped', 'Saturday 22:00', '1 hour and 44 minutes'],
]

const deeds = [
  ['Alex', 'Signed in', '', 'today 08:52'], ['Kim', 'Report made final', 'Harbour School, December 2026', 'yesterday 11:05'],
  ['Alex', 'Role changed: Pat, only approve rounds', '', 'Monday 09:31'], ['Sarah', 'Approval by somebody else switched on', 'Northgate Studio', '2 November 10:14'],
]

const reports = [
  { id: 'northgate-december', of: 'northgate', period: 'December 2026', state: 'Draft', number: '', made: '1 January, by itself',
    text: ['In December updates were installed 238 times, on 60 of the 62 machines. Of the 141 security updates, 97% were in place within 7 days. Two leaks that were being attacked were closed within 2 days.',
      'Two updates gave a problem. Both are solved. On 3 machines a problem was found on a copy, before the machine itself was updated.'] },
  { id: 'northgate', of: 'northgate', period: 'November 2026', state: 'Final', number: '2026-11-K7MWQP', made: '1 December, by Sarah', page: true,
    text: ['In November updates were installed 213 times, on 57 of the 59 machines. Of the 129 security updates, 96% were in place within 7 days. Two leaks that were being attacked were closed within 2 days.',
      'Two updates gave a problem. Both are solved. On 2 machines a problem was found on a copy, before the machine itself was updated.'] },
  { id: 'sunrise', of: 'sunrise', period: 'December 2026', state: 'Draft', number: '', made: '1 January, by itself',
    text: ['In December updates were installed 19 times, on 12 of the 21 machines. Of the 44 security updates, 61% were in place within 7 days. The agreement was 95%, so it was not met.',
      'The cluster was only checked and not updated since 14 December. 23 security updates are waiting, the oldest for 16 days.'] },
  { id: 'harbour', of: 'harbour', period: 'December 2026', state: 'Final', number: '2026-12-B3XTRD', made: 'yesterday 11:05, by Kim',
    text: ['In December updates were installed 96 times, on all 24 machines. Of the 58 security updates, 98% were in place within 7 days. No leak that was being attacked was found on these machines.',
      'No update went wrong. Two machines wait for a restart, planned for the first Monday of January.'] },
]

// who works here. `sees`: which customers, or everybody
const people = [
  { name: 'Alex', role: 'admin', sees: null }, { name: 'Sarah', role: 'admin', sees: null }, { name: 'Kim', role: 'work', sees: ['harbour', 'sunrise'] },
  { name: 'Sam', role: 'look', sees: ['linden'] }, { name: 'Pat', role: 'approve', sees: ['northgate'] },
]
const jobs = { look: 'Look', work: 'Look, check and update', admin: 'Administrator', approve: 'Only approve rounds' }

// whose yes counts for which customer, and who arranged that: this last person never approves
const approvers = { northgate: { who: ['Alex', 'Pat'], by: 'Sarah' } }

const before = [['north-prod', 'December 2026', 'Approved by Pat, ticket CHG-20611', '11 December 16:03'],
  ['north-prod', 'November 2026', 'Approved by James Hill, by phone on 16 November, written down by Sarah, ticket CHG-20417', '16 November 09:12']]

export { approvers, kinds, customers, checked, jobs }
export const world = () => structuredClone({
  clusters: list.map(c => ({ ...c, odd: undefined, machines: machines(c), run: null, round: c.waits ? 'waits' : '' })), history, deeds, reports, people, before, tried,
})
