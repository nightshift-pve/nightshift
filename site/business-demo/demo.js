// The demo of Nightshift Business: a play with made-up customers, written for this page only. It is not the product and holds nothing of it.
// Nothing is sent and nothing is kept: a new page starts at the beginning.
import { approvers, checked, customers, jobs, kinds, world } from './data.js'

const $ = id => document.getElementById(id)
const safe = text => String(text).replace(/[&<>"']/g, x => `&#${x.charCodeAt(0)};`)
const some = (n, one, more) => `${n} ${n === 1 ? one : more}`
const order = ['bad', 'silent', 'hot', 'wait', 'boot', 'up']                     // the worst first
const drawing = path => `<svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="${path}"/></svg>`
const alarm = 'M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14M10 6.8v3.7M10 13v.2'
const signs = Object.fromEntries(Object.entries({ bad: alarm, hot: alarm, silent: 'M8.2 5.5l1.6-1.6a3.4 3.4 0 0 1 4.8 4.8L13 10.3M11.8 14.5l-1.6 1.6a3.4 3.4 0 0 1-4.8-4.8L7 9.7M4 4l12 12', wait: 'M10 16V4.5M5.5 9 10 4.5 14.5 9', boot: 'M15.5 7A6.3 6.3 0 1 0 16.3 11M16 3.6V7.2h-3.6', up: 'M4.8 10.6l3.4 3.4 7-7.6' }).map(([k, path]) => [k, drawing(path)]))

let state = world(), me = 'Alex', only = '', find = '', group = 'need', asking = '', findMachine = '', step = -1, from = ''

// who may do what ------------------------------------------------------------------------------------------------------------------------
const user = () => state.people.find(p => p.name === me)
const sees = of => user().role === 'admin' || !user().sees || user().sees.includes(of)
const works = c => ['admin', 'work'].includes(user().role) && !c.look && !c.silent
const approves = c => !!approvers[c.of]?.who.includes(me)
const waiting = c => c.round === 'waits' || c.round === 'no'                         // after a no it keeps waiting, and a yes is still possible
const clusters = () => state.clusters.filter(c => sees(c.of))
const cluster = id => clusters().find(c => c.id === id)
const pages = () => user().role === 'approve' ? [['approval', 'Approval']]
  : [['', 'Clusters'], ['customers', 'Customers'], ['approval', 'Approval'], ['reports', 'Reports'], ['history', 'History'], ...(user().role === 'admin' ? [['settings', 'Settings']] : [])]

// what a cluster looks like ----------------------------------------------------------------------------------------------------------------
const amount = (c, kind) => c.machines.filter(m => m.kind === kind).length
function look(c) {
  const n = Object.fromEntries(Object.keys(kinds).map(k => [k, amount(c, k)])), words = []
  if (n.bad) words.push(some(n.bad, 'machine needs attention', 'machines need attention'))
  if (n.hot) words.push(some(n.hot, 'machine is open to an attack that goes on now', 'machines are open to an attack that goes on now'))
  if (n.wait && words.length < 2) words.push(some(n.wait + (words.length ? 0 : n.hot), 'machine with updates', 'machines with updates'))
  if (n.boot && words.length < 2) words.push(some(n.boot, 'restart needed', 'restarts needed'))
  const kind = c.silent ? 'silent' : order.find(k => n[k]) ?? 'up'
  return { n, kind, words: c.silent ? 'No contact for 3 hours' : c.run ? c.run.text : words.join(', ') || 'Everything up to date' }
}
const strip = n => `<span class="strip" aria-hidden="true">${['bad', 'hot', 'wait', 'boot', 'up', 'off'].filter(k => n[k]).map(k => `<i class="${k}" data-size="${n[k]}"></i>`).join('')}</span>`

// the pages ----------------------------------------------------------------------------------------------------------------------------------
function overview() {
  const all = clusters().map(c => ({ c, ...look(c) })), total = {}
  for (const k of Object.keys(kinds)) total[k] = all.reduce((sum, x) => sum + x.n[k], 0)
  const has = (x, k) => k === 'silent' ? x.kind === 'silent' : k === 'up' ? x.kind === 'up' : !x.c.silent && x.n[k] > 0
  const rows = all.filter(x => (!only || has(x, only)) && `${customers[x.c.of]} ${x.c.id}`.toLowerCase().includes(find.toLowerCase()))
  rows.sort((a, b) => group === 'need' ? order.indexOf(a.kind) - order.indexOf(b.kind) : customers[a.c.of].localeCompare(customers[b.c.of]))
  const names = { bad: 'Needs attention', silent: 'No contact', hot: 'Attacked now', wait: 'Updates ready', boot: 'Restart needed', up: 'Everything up to date' }
  const guests = new Set(all.filter(x => x.c.of !== 'own').map(x => x.c.of)).size
  let last = ''
  return `<div class="title"><div><h1>All clusters</h1><p>${some(guests, 'customer', 'customers')}${all.some(x => x.c.of === 'own') ? ' and your own environment' : ''}, ${some(all.length, 'cluster', 'clusters')}, ${all.reduce((s, x) => s + x.c.hosts, 0)} hosts, ${all.reduce((s, x) => s + x.c.machines.length, 0)} machines</p></div>
    <input id="find" type="search" value="${safe(find)}" placeholder="Search a customer or cluster" aria-label="Search a customer or cluster" autocomplete="off"></div>
  <section class="box sum">${strip(total)}<div class="filters" role="group" aria-label="Show only">${order.map(k => `<button id="only-${k}" data-only="${k}" aria-pressed="${only === k}"><b class="${k}" aria-hidden="true">${signs[k]}</b>${names[k]} <em>${all.filter(x => has(x, k)).length}</em></button>`).join('')}</div></section>
  <div class="over"><h2>${some(rows.length, 'cluster', 'clusters')}</h2><div class="pick" role="group" aria-label="Order"><button id="by-need" data-group="need" aria-pressed="${group === 'need'}">By urgency</button><button id="by-customer" data-group="customer" aria-pressed="${group === 'customer'}">By customer</button></div></div>
  <div class="box rows" id="rows">${rows.map(({ c, n, kind, words }) => {
    const head = group === 'customer' && last !== c.of ? `<h3>${customers[last = c.of]}</h3>` : ''
    const mark = waiting(c) ? 'waits for approval' : c.paused ? `paused until ${c.paused}` : ''
    return `${head}<a class="line" id="row-${c.id}" href="#/cluster/${c.id}"><b class="tile ${kind}" aria-hidden="true">${signs[kind]}</b><span class="name"><strong>${c.id}</strong><small>${customers[c.of]}${mark ? ` · ${mark}` : ''}</small></span>
      <span class="much">${strip(n)}<small>${c.machines.length} machines</small></span><span class="says"><span class="${kind}">${words}</span><small>Last run ${c.last}</small></span><span class="when"><small>Next run</small>${c.next}</span></a>`
  }).join('') || '<p class="none">Nothing here. Try another word, or another filter.</p>'}</div>`
}

function customerList() {
  return `<div class="title"><h1>Customers</h1></div><div class="box rows narrow">${Object.keys(customers).filter(k => clusters().some(c => c.of === k)).map(k => {
    const mine = clusters().filter(c => c.of === k)
    return `<a class="line two" href="#/customers/${k}"><strong>${customers[k]}</strong><small>${some(mine.length, 'cluster', 'clusters')}, ${mine.reduce((s, c) => s + c.machines.length, 0)} machines</small></a>`
  }).join('')}</div>`
}

function customer(k) {
  const mine = clusters().filter(c => c.of === k), papers = state.reports.filter(r => r.of === k)
  return `<div class="title"><div><h1>${customers[k]}</h1><p><a href="#/customers">All customers</a></p></div></div>
  <div class="box rows">${mine.map(c => { const x = look(c); return `<a class="line two" href="#/cluster/${c.id}"><span><b class="dot ${x.kind}"></b><strong>${c.id}</strong></span><small>${x.words}</small></a>` }).join('')}</div>
  <div class="cards"><section class="box"><h2>What you agreed</h2><dl><dt>Security updates placed on time</dt><dd>95% within 7 days</dd><dt>Attacked leak closed</dt><dd>within 3 days</dd></dl><p>Every report says whether that was met.</p></section>
  <section class="box"><h2>Reports</h2>${papers.map(r => `<p><a href="#/reports/${r.id}">${r.period}</a>, ${r.state.toLowerCase()}</p>`).join('') || '<p>No report yet.</p>'}</section>
  <section class="box"><h2>Approval by somebody else</h2><p>${approvers[k] ? `On. After the test group, ${approvers[k].who.join(' or ')} says yes or no to the rest of the monthly round. A ticket number is asked for. ${approvers[k].by} arranged this, and can therefore never approve here.` : 'Off for this customer. The monthly round goes on by itself when the test group went well.'}</p></section></div>`
}

const rounds = { waits: ['Waits for approval', 'wait'], yes: ['Approved, starts Saturday 22:00', 'up'], no: ['Not approved, keeps waiting', 'bad'], done: ['Approved and done', 'up'] }
function approvals() {
  const waits = clusters().filter(c => c.round && c.round !== 'done')
  return `<div class="title"><h1>Approval</h1></div><h2>Waits for approval</h2>
  <div class="box rows">${waits.map(c => `<a class="line two" href="#/approval/${c.id}"><span><b class="dot ${rounds[c.round][1]}"></b><strong>${c.id}</strong><small> ${customers[c.of]}, January 2027</small></span><small>${rounds[c.round][0]}. The test group went well: 10 machines</small></a>`).join('') || '<p class="none">Nothing waits for you.</p>'}</div>
  <h2>Decided before</h2><div class="box scroll" tabindex="0" role="region" aria-label="Decided before"><table><thead><tr><th>Round</th><th>Decision</th><th>When</th></tr></thead><tbody>${state.before.filter(b => cluster(b[0])).map(b => `<tr><td><strong>${b[0]}</strong><small>${b[1]}</small></td><td>${safe(b[2])}</td><td>${b[3]}</td></tr>`).join('')}</tbody></table></div>`
}

const outcome = { failed: ['bad', 'Went wrong on a copy, waits'], unsure: ['boot', 'Could not be judged on a copy, waits'], none: ['boot', 'Not carried out on a copy, waits'] }
function copies(c, short) {
  const cannot = c.machines.filter(m => m.os.startsWith('Windows')).length, good = c.machines.length - state.tried.length - cannot
  return `${state.tried.map(([name, how, why]) => `<details class="${outcome[how][0]}" id="copy-${name}"><summary><b class="dot ${outcome[how][0]}"></b><strong>${name}</strong><span>${outcome[how][1]}</span></summary><p>${why}</p><p>${checked}</p></details>`).join('')}
    <details><summary><b class="dot up"></b><strong>${good} machines went well on a copy</strong></summary><p>${checked}</p></details>
    <details><summary><b class="dot off"></b><strong>${cannot} machines cannot be tried on a copy</strong></summary><p>These run Windows, and for that it does not work yet. The round takes them along without it.</p></details>${short ? '' : '<p class="quiet">A good result on a copy says a lot, but it is no guarantee.</p>'}`
}

function round(id) {
  const c = cluster(id), goes = user().role !== 'approve'          // who only approves does not see the cluster itself
  if (!c?.waits) return nothing()
  return `<div class="title"><div><h1>${c.id}</h1><p>${customers[c.of]}, January 2027 · <a href="#/approval">Approval</a></p></div></div>
  <div class="cards"><section class="box"><h2>The round</h2><dl><dt>State</dt><dd class="${rounds[c.round][1]}">${c.run ? c.run.text : rounds[c.round][0]}</dd><dt>Test group</dt><dd>Went well: 10 machines</dd><dt>The others start</dt><dd>Saturday 22:00</dd><dt>On a copy</dt><dd>${state.tried.length} machines wait: no good result</dd></dl></section>
  <section class="box" id="decide"><h2>Your decision</h2>${c.round === 'no' ? '<p class="bad">Not approved. The round keeps waiting, and a yes is still possible.</p>' : ''}${!waiting(c) ? `<p>${c.round === 'yes' ? 'Approved. The round goes on by itself at its own time.' : 'Approved, and the round is over.'}</p>${c.run ? `<progress max="${c.run.names.length}" value="${c.run.at}" aria-label="Progress"></progress>` : c.round === 'yes' ? '<p class="act"><button class="main" id="night" data-act="night">Demo: skip to Saturday night</button></p>' : goes ? `<p class="act"><a class="button" href="#/cluster/${c.id}">See how it went</a></p>` : ''}`
    : approves(c) ? '<label for="ticket">Ticket number</label><input id="ticket" autocomplete="off" maxlength="40" placeholder="CHG-20733"><label for="remark">Remark, or why not</label><input id="remark" autocomplete="off" maxlength="120"><p id="missing" class="bad" role="alert"></p><p class="act"><button class="main" id="yes" data-act="yes">Approve</button><button id="no" data-act="no">Do not approve</button></p><p class="quiet">Once approved, the round goes on by itself at its own time. Until then it keeps waiting.</p>'
      : `<p>${approvers[c.of].by === me ? 'You arranged who approves for this customer. So somebody else has to do it' : 'You can read along here. It is up to somebody else'}: ${approvers[c.of].who.join(' or ')}.</p>`}</section></div>
  <h2>Tried on a copy first</h2><p class="quiet under">Each machine was updated on a copy of itself. A machine that waits is left out of the round; an approval does not change that.</p><div class="box folds" id="copies">${copies(c)}</div>
  <h2>Updates that wait now</h2><div class="box folds">${c.machines.filter(m => m.updates).map(m => `<p class="fact"><b class="dot ${m.kind}"></b><strong>${m.name}</strong><span>${said(m)}</span></p>`).join('') || '<p class="none">None any more.</p>'}</div>`
}

function reportList() {
  const mine = state.reports.filter(r => sees(r.of))
  return `<div class="title"><div><h1>Reports</h1><p>By itself on the first of the month, or when you ask for one.</p></div></div><div class="box scroll" tabindex="0" role="region" aria-label="Reports"><table><thead><tr><th>Customer</th><th>Period</th><th>State</th><th>Made</th></tr></thead><tbody>${mine.map(r => `<tr><td><a href="#/reports/${r.id}">${customers[r.of]}</a><small>${r.number}</small></td><td>${r.period}</td><td>${r.state}</td><td>${r.made}</td></tr>`).join('')}</tbody></table></div>${mine.length ? '' : '<p class="none">No report yet for the customers you see.</p>'}`
}
function report(id) {
  const r = state.reports.find(x => x.id === id && sees(x.of))
  if (!r) return nothing()
  return `<div class="title"><div><h1>${customers[r.of]}</h1><p>${r.period}${r.number ? ` · ${r.number}` : ''} · <a href="#/reports">All reports</a></p></div>${r.page ? '<a class="button main" href="../business-report.pdf">Open the report (PDF)</a>' : ''}</div>
  <div class="cards paper"><section class="box"><h2>Summary</h2>${r.text.map(t => `<p>${t}</p>`).join('')}</section>${r.page ? '<a class="sheets" href="../business-report.pdf" aria-label="Open the report (PDF)"><img src="../business-cover.jpg" width="876" height="1240" alt="The cover of the report"><img src="../business-summary.jpg" width="876" height="1240" alt="The management summary"></a>'
    : `<section class="box"><h2>${r.state}</h2><p>${r.state === 'Draft' ? 'You look at it, add your advice, and then make it final.' : 'A final report never changes any more.'} In this demo only the <a href="#/reports/northgate">November report of Northgate Studio</a> can be opened.</p></section>`}</div>`
}

function past(id) {
  const mine = state.history.filter(h => cluster(h[0]) && (!id || h[0] === id))
  return `<div class="title"><div><h1>History</h1>${id ? `<p>${safe(id)} · <a href="#/history">Everything</a></p>` : ''}</div></div><div class="box scroll" tabindex="0" role="region" aria-label="Runs"><table><thead><tr><th>Cluster</th><th>Run</th><th>Result</th><th>Started</th></tr></thead><tbody>${mine.map(h => `<tr><td><a href="#/cluster/${h[0]}">${h[0]}</a><small>${customers[cluster(h[0]).of]}</small></td><td>${h[1]}</td><td><span class="${h[2] === 'Went well' ? 'up' : 'bad'}">${h[2]}</span><small>${h[3]}</small></td><td>${h[4]}<small>${h[5]}</small></td></tr>`).join('')}</tbody></table></div>
  ${user().role === 'admin' && !id ? `<h2>Who did what</h2><div class="box scroll" tabindex="0" role="region" aria-label="Who did what"><table><tbody>${state.deeds.map(d => `<tr><td>${d[0]}</td><td>${safe(d[1])}</td><td>${safe(d[2])}</td><td>${d[3]}</td></tr>`).join('')}</tbody></table></div>` : ''}`
}

function settings() {
  if (user().role !== 'admin') return nothing()
  return `<div class="title"><div><h1>Users</h1><p>Choose per colleague which customers they see and what they may do.</p></div></div><div class="box folds" id="people">${state.people.map(p => `<div class="fact person"><strong>${p.name}</strong><label class="hide" for="job-${p.name}">What ${p.name} may do</label><select id="job-${p.name}" data-job="${p.name}"${p.name === me ? ' disabled' : ''}>${Object.entries(jobs).map(([k, v]) => `<option value="${k}"${k === p.role ? ' selected' : ''}>${v}</option>`).join('')}</select>
    <span>${p.role === 'admin' || !p.sees ? 'Everybody' : p.sees.map(k => customers[k]).join(', ')}</span>${p.name === me ? '<em>you</em>' : `<button data-as="${p.name}" id="as-${p.name}">Demo: look as ${p.name}</button>`}</div>`).join('')}</div><p class="quiet">Everybody signs in with a password and a code from their phone. An administrator can sign somebody out everywhere at once.</p>`
}
const nothing = () => '<div class="title"><div><h1>Not for you</h1><p>This page is not there, or this person may not see it. That is how it works for your colleagues too.</p></div></div>'

// one cluster, on top of the list ------------------------------------------------------------------------------------------------------------
const said = m => m.updates ? `${m.kind === 'hot' ? 'Attacked now, ' : ''}${some(m.updates, 'update', 'updates')}${m.security ? `, ${m.security} for security` : ''}` : kinds[m.kind]
function panel(c) {
  const { n, kind, words } = look(c), can = works(c), busy = c.run
  const rank = ['bad', 'hot', 'wait', 'boot', 'off', 'up'], all = [...c.machines].sort((a, b) => rank.indexOf(a.kind) - rank.indexOf(b.kind) || a.name.localeCompare(b.name))
  const shown = all.filter(m => `${m.name} ${m.os} ${m.vmid} ${said(m)}`.toLowerCase().includes(findMachine.toLowerCase()))
  const ready = n.hot + n.wait, attention = all.filter(m => m.kind === 'bad' || m.kind === 'hot')
  const buttons = busy ? '' : asking === 'all' ? `<p>Update all machines of ${c.id}? Its hosts are left out.</p><p class="act"><button class="main" id="sure" data-act="update">Yes, update</button><button id="cancel" data-act="cancel">Cancel</button></p>`
    : `<p class="act">${ready && (!c.round || c.round === 'done') ? '<button class="main" id="ask" data-act="ask">Update</button>' : ''}<button id="check" data-act="check">Check</button></p>`
  return `<div class="head"><b class="tile ${kind}" aria-hidden="true">${signs[kind]}</b><div><h2 id="panel-name">${c.id}</h2><p>${customers[c.of]} (made up), ${some(c.hosts, 'host', 'hosts')}, ${c.machines.length} machines</p></div><button id="close" data-act="close" aria-label="Close">×</button></div>
  <section class="box" id="now"><p class="big ${kind}">${words}</p><p class="quiet">${c.silent ? 'Last contact 3 hours ago. What you see here is from then. The cluster goes on by itself at its own time.' : 'Last contact 2 seconds ago'}</p>${busy ? `<progress max="${busy.names.length || 1}" value="${busy.at}" aria-label="Progress"></progress>` : ''}
    ${waiting(c) && !c.silent ? '<p class="quiet">A round waits for approval. Until then only one machine at a time can be updated from here.</p>' : ''}${can ? buttons : ''}</section>
  ${c.waits ? `<section class="box"><h3>Approval</h3><p class="fact"><b class="dot ${rounds[c.round][1]}"></b><strong>January 2027</strong><span>${rounds[c.round][0]}</span></p><p class="act"><a class="button" id="round" href="#/approval/${c.id}">Look at the round</a></p></section>` : ''}
  ${c.copies ? `<section class="box folds"><h3>Tried on a copy first</h3>${copies(c, true)}</section>` : `<section class="box"><h3>Tried on a copy first</h3><p class="fact"><b class="dot off"></b><strong>Switched off</strong></p><p class="quiet">When it is on, each machine is updated on a copy of itself before the monthly round. When that goes wrong or cannot be judged, the machine itself waits. In this demo it is on for <a href="#/cluster/north-prod">north-prod</a>.</p></section>`}
  ${attention.length ? `<section class="box folds"><h3>What needs attention</h3>${attention.map(m => `<p class="fact"><b class="dot ${m.kind}"></b><strong>${m.name}</strong><span>${said(m)}</span><small>${m.why}</small></p>`).join('')}</section>` : ''}
  <section class="box folds"><h3>Planning</h3>${c.paused ? `<p class="fact"><strong>Paused</strong><span>until ${c.paused}</span></p>` : ''}<p class="fact"><strong>Last run</strong><span>${c.last}</span></p><p class="fact"><strong>Next run</strong><span>${c.next}</span></p></section>
  <section class="box"><h3>What you may do here</h3><p>${c.look ? 'Only look.' : 'Look, check and update.'} The cluster decides this itself.</p></section>
  <section class="box folds" id="all"><h3>All machines</h3><input id="find-machine" type="search" value="${safe(findMachine)}" placeholder="Search a machine, a system or a number" aria-label="Search a machine" autocomplete="off">${shown.map(m => `<details id="m-${m.name}"><summary><b class="dot ${m.kind}"></b><strong>${m.name}</strong><span>${said(m)}</span></summary><p>${m.os}, ${m.sort} ${m.vmid} on ${m.host}</p>${m.why ? `<p>${m.why}</p>` : ''}${can && m.updates && !busy ? `<p class="act"><button id="u-${m.name}" data-one="${m.name}">Update this machine</button></p>` : ''}</details>`).join('') || '<p class="none">No machine with that name.</p>'}</section>
  <p class="links"><a href="#/history/${c.id}">History of this cluster</a></p>`
}

// putting it on the screen, and leaving the eye and the keyboard where they were -------------------------------------------------------------
const drawn = new Map()
function put(at, html) {
  if (drawn.get(at) === html) return
  const had = at.contains(document.activeElement) ? document.activeElement : null, open = [...at.querySelectorAll('details[open]')].map(d => d.id).filter(Boolean), top = $('panel').scrollTop
  const kept = [...at.querySelectorAll('input')].map(i => [i.id, i.value]), caret = had?.selectionStart
  at.innerHTML = html; drawn.set(at, html)
  if (at.id === 'inside') $('panel').scrollTop = top
  for (const id of open) if ($(id)) $(id).open = true
  for (const [id, value] of kept) if (id && $(id)) $(id).value = value
  for (const i of at.querySelectorAll('.strip i')) i.style.flexGrow = i.dataset.size
  const again = had && (had.id ? $(had.id) : null)
  if (again) { again.focus({ preventScroll: true }); if (caret !== undefined && again.matches('input')) again.setSelectionRange(caret, caret) } else if (had && at.id === 'inside') $('close')?.focus()
  else if (had && at.id === 'content') at.focus({ preventScroll: true })              // what had the keyboard is gone, such as the button that was just pressed
}
const place = () => location.hash.replace(/^#\/?/, '').split('/').filter(Boolean)
function draw() {
  const [page = '', id] = place(), tab = page === 'cluster' ? '' : page
  put($('tabs'), pages().map(([k, name]) => `<a href="#/${k}"${k === tab ? ' aria-current="page"' : ''}>${name}</a>`).join(''))
  put($('who'), `<b aria-hidden="true">${me[0]}</b><span>${me}<small>${jobs[user().role]}</small></span>`)
  const open = pages().some(p => p[0] === tab), one = page === 'cluster' && open ? cluster(id) : null
  const shows = new Map(Object.entries({ '': overview, customers: () => !id ? customerList() : clusters().some(c => c.of === id) ? customer(id) : nothing(), approval: () => id ? round(id) : approvals(), reports: () => id ? report(id) : reportList(), history: () => id && !cluster(id) ? nothing() : past(id), settings }))
  const show = shows.has(tab) && open && (page !== 'cluster' || one) ? shows.get(tab) : nothing
  put($('content'), typeof show === 'function' ? show() : nothing())
  if (one) { put($('inside'), panel(one)); if (!$('panel').open) $('panel').showModal() } else if ($('panel').open) { $('panel').close(); $('panel').scrollTop = 0; drawn.delete($('inside')) }
  // the bar stands in the panel while that is open: everything outside it is out of reach then
  const home = one ? $('panel') : document.body
  if ($('tour').parentElement !== home) home.append($('tour'))
  put($('bar'), `<p><b>Demo, made up</b><span>Every customer, person and machine is made up. Nothing is sent.</span></p><p><button id="guide" data-act="guide">Show me around</button><label for="as">Look as</label><select id="as" aria-label="Look as">${state.people.map(p => `<option${p.name === me ? ' selected' : ''} value="${p.name}">${p.name}: ${jobs[p.role].toLowerCase()}</option>`).join('')}</select><button id="reset" data-act="reset">Start again</button><a href="../business.html">Back to the site</a></p>`)
}

// what happens when somebody does something ----------------------------------------------------------------------------------------------------
function start(c, names, done) {
  if (c.run) return
  c.run = { names, at: 0, text: `Starting, ${some(names.length, 'machine', 'machines')}` }
  const next = () => {
    if (!c.run) return
    const name = names[c.run.at - 1], m = c.machines.find(x => x.name === name)
    if (m && done !== 'check') Object.assign(m, { kind: 'up', updates: 0, security: 0, why: '' })
    if (c.run.at === names.length) { c.run = null; finish(c, names, done); draw(); return }
    c.run.at++; c.run.text = `${done === 'check' ? 'Checking' : 'Updating'}, ${c.run.at} of ${names.length}`; draw()
    c.clock = setTimeout(next, names.length > 12 ? 260 : 700)
  }
  c.clock = setTimeout(next, 500); draw()
}
function finish(c, names, done) {
  c.last = 'just now'
  if (done === 'round') { c.round = 'done'; c.last = 'Saturday 22:00' }
  state.history.unshift([c.id, done === 'check' ? 'Check, from here' : done === 'round' ? 'Monthly round, everything else' : 'Update, from here', 'Went well', done === 'check' ? `${names.length} looked at` : `${names.length} updated${done === 'round' ? `, ${c.machines.length - names.length - state.tried.length} were up to date, ${state.tried.length} skipped` : ''}`, c.last, done === 'round' ? '1 hour and 12 minutes' : '4 minutes'])
}
const note = (what, about) => state.deeds.unshift([me, what, about, 'just now'])
const acts = {
  close: () => { location.hash = '#/' }, ask: () => { asking = 'all' }, cancel: () => { asking = '' },
  update: c => { asking = ''; note('Update started', c.id); start(c, c.machines.filter(m => m.updates).map(m => m.name), 'update') },
  check: c => { note('Check started', c.id); start(c, c.machines.slice(0, 8).map(m => m.name), 'check') },
  yes: c => decide(c, 'yes'), no: c => decide(c, 'no'),
  night: c => { if (user().role !== 'approve') location.hash = `#/cluster/${c.id}`; start(c, c.machines.filter(m => m.updates && !state.tried.some(t => t[0] === m.name)).map(m => m.name), 'round') },
  reset: () => { for (const c of state.clusters) clearTimeout(c.clock); state = world(); me = 'Alex'; only = find = asking = findMachine = ''; group = 'need'; step = -1; tour(); location.hash = '#/'; scrollTo(0, 0) },
  guide: () => { acts.reset(); step = 0; tour() }, next: () => { step++; tour() }, back: () => { step--; tour() }, stop: () => { step = -1; tour(); $('guide').focus() },
}
function decide(c, how) {
  const ticket = $('ticket').value.trim(), remark = $('remark').value.trim()
  if (how === 'yes' && !ticket) { $('missing').textContent = 'This customer asks for a ticket number.'; $('ticket').focus(); return }
  if (how === 'no' && !remark) { $('missing').textContent = 'Say why not, so that it can be read later.'; $('remark').focus(); return }
  c.round = how
  state.before.unshift([c.id, 'January 2027', `${how === 'yes' ? 'Approved' : 'Not approved'} by ${me}${ticket ? `, ticket ${ticket}` : ''}${remark ? `: “${remark}”` : ''}`, 'just now'])
  note(how === 'yes' ? 'Round approved' : 'Round not approved', c.id)
}

// a walk of two minutes -----------------------------------------------------------------------------------------------------------------------------
const walk = [
  ['#/', 'rows', 'Every customer on one screen', 'The cluster that needs you stands on top. Here that is north-prod: a mail server did not start after an update, and was put back by itself.'],
  ['#/cluster/fox-dc1', 'now', 'Look at one cluster', 'Two servers have a leak that is being attacked at this moment. You could update them from here. The cluster decides whether that is allowed.'],
  ['#/approval/north-prod', 'copies', 'First on a copy', 'Before the monthly round, each machine is updated on a closed-off copy. On the copy of proxy01, nginx did not start any more. So the real proxy01 is left alone.'],
  ['#/approval/north-prod', 'decide', 'Somebody says yes', 'The test group went well. Now somebody with another account looks and approves the rest, with a ticket number.'],
  ['#/reports/northgate', 'content', 'Work your customer can see', 'On the first of the month there is a report: what was done, how fast, what went wrong and what is still open.'],
  ['#/settings', 'people', 'Everybody their own part', 'Kim sees two customers. Pat only approves rounds. Pick one of them below under “Look as”, and see what they see.'],
]
function tour() {
  for (const x of document.querySelectorAll('.lit')) x.classList.remove('lit')
  const at = $('tour'), s = walk[step]
  at.hidden = !s
  if (!s) { step = -1; put(at, ''); return }
  if (location.hash !== s[0]) location.hash = s[0]
  draw()
  put(at, `<h2>${s[2]}</h2><p>${s[3]}</p><p class="act"><small>${step + 1} of ${walk.length}</small>${step ? '<button id="back" data-act="back">Back</button>' : ''}${step < walk.length - 1 ? '<button class="main" id="next" data-act="next">Next</button>' : ''}<button id="stop" data-act="stop">${step < walk.length - 1 ? 'Stop' : 'Look around yourself'}</button></p>`)
  if (step) $(s[1])?.classList.add('lit')
  $(s[1])?.scrollIntoView({ block: s[1] === 'content' || s[1] === 'rows' ? 'start' : 'center', behavior: 'auto' });
  ($('next') ?? $('stop')).focus({ preventScroll: true })
}

document.addEventListener('click', e => {
  const b = e.target.closest('button, a'), [page, id] = place(), c = ['cluster', 'approval'].includes(page) ? cluster(id) : null
  if (e.target === $('panel')) { acts.close(); return }                         // next to the panel
  if (!b || b.disabled) return
  const d = b.dataset
  if (d.only) only = only === d.only ? '' : d.only
  else if (d.group) group = d.group
  else if (d.one) { note('Update started', `${c.id}, ${d.one}`); start(c, [d.one], 'update') } else if (d.as) become(d.as)
  else if (d.act) acts[d.act](c)
  else return
  draw()
})
function become(name) { me = (state.people.find(p => p.name === name) || state.people[0]).name; if (step >= 0) { step = -1; tour() } only = find = asking = findMachine = ''; location.hash = `#/${pages()[0][0]}` }
document.addEventListener('input', e => {
  if (e.target.id === 'find') find = e.target.value
  else if (e.target.id === 'find-machine') findMachine = e.target.value
  else return
  draw()
})
document.addEventListener('change', e => {
  if (e.target.id === 'as') become(e.target.value)
  else if (e.target.dataset.job) { const p = state.people.find(x => x.name === e.target.dataset.job); p.role = Object.keys(jobs).find(j => j === e.target.value) || p.role; note(`Role changed: ${p.name}, ${jobs[p.role].toLowerCase()}`, '') } else return
  draw()
})
$('panel').addEventListener('cancel', e => { e.preventDefault(); acts.close() })
addEventListener('hashchange', () => {
  asking = findMachine = ''; draw()
  if (step >= 0 && location.hash !== walk[step][0]) { step = -1; tour() }
  if (step >= 0 || $('panel').open) { from = $('panel').open ? `row-${place()[1]}` : ''; return }
  const row = place().length ? null : $(from)                                   // out of the panel: back to the line it came from
  from = ''
  if (row) row.focus(); else { scrollTo(0, 0); $('content').focus({ preventScroll: true }) }
})
draw()
