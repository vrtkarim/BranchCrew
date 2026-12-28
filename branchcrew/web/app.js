'use strict'
const $ = selector => document.querySelector(selector)
const icons = {
  manager: '<circle cx="12" cy="5" r="3"/><rect x="2" y="16" width="7" height="6" rx="2"/><rect x="15" y="16" width="7" height="6" rx="2"/><path d="M12 8v4H5.5v4m6.5-4h6.5v4"/>',
  testing: '<path d="M8 3h8M10 3v7l-6 9q-1 2 2 2h12q3 0 2-2l-6-9V3M8 14h8"/>',
  developer: '<path d="m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16"/>',
  reviewer: '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6M7 10l2 2 4-4"/>',
  integration: '<circle cx="6" cy="5" r="3"/><circle cx="6" cy="19" r="3"/><circle cx="18" cy="16" r="3"/><path d="M6 8v8M6 8c0 5 12 0 12 5"/>',
  time: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l4 2"/>',
  checks: '<rect x="3" y="3" width="18" height="18" rx="5"/><path d="m7 12 3 3 7-7"/>',
  retry: '<path d="M3 5v6h6M4 10a8 8 0 1 1 0 6"/>',
  tokens: '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0"/>'
}
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[c])
const label = s => String(s || '').replaceAll('_', ' ').replace(/^./, c => c.toUpperCase())
const icon = id => `<span class="icon ${esc(id)}"><svg viewBox="0 0 24 24" aria-hidden="true">${icons[id] || icons.manager}</svg></span>`
const date = t => new Date(t * 1000).toLocaleString([], {month:'short', day:'numeric', hour:'2-digit', minute:'2-digit'})
function pill(status) {
  const cls = ['fixed','covered','passed','verified','completed'].includes(status) ? 'good' :
    status === 'failed' ? 'bad' : status === 'running' ? 'active' :
    status === 'needs_input' ? 'warn' : ''
  return `<span class="pill ${cls}">${esc(label(status))}</span>`
}
let rows = [], current, tab = 'checks', selected = location.hash.slice(1), pending = false
let historyKey = '', busy = false
async function api(path, options) {
  const response = await fetch('/api/runs' + path, options)
  const data = await response.json()
  if (!response.ok) throw Error(data.error)
  return data
}
function historyList() {
  const search = $('#search').value.toLowerCase()
  const filtered = rows.filter(r => `${r.ticket} ${r.title} ${r.status}`.toLowerCase().includes(search))
  $('#count').textContent = filtered.length
  $('#runs').innerHTML = filtered.map(r => `
    <button class="run" aria-current="${selected === r.id}" data-id="${esc(r.id)}">
      <span class="between"><span class="id">${esc(r.ticket)}</span>${pill(r.status)}</span>
      <strong>${esc(r.title)}</strong><time>${date(r.updated)}</time>
    </button>`).join('') || '<p class="empty">No matching runs</p>'
}
function choose(id) {
  selected = id
  current = null
  tab = 'checks'
  history.replaceState(null, '', '#' + id)
  historyList()
  $('#detail').hidden = true
  $('#empty').hidden = false
  $('#empty').textContent = 'Opening run…'
  refresh()
}
function metric(key, text, value) {
  return `<div class="metric">${icon(key)}<div><div class="muted">${text}</div><strong>${esc(value)}</strong></div></div>`
}
function render(r) {
  $('#empty').hidden = true
  $('#detail').hidden = false
  const title = r.ticket.title
  $('#title').textContent = title
  $('#description').textContent = r.ticket.description
  $('#meta').innerHTML = `<span class="id">${esc(r.ticket.id)}</span>${pill(r.status)}
    <span>${r.mode === 'ai' ? 'AI' : r.mode === 'reproduce' ? 'Reproduction' : 'Offline'} · ${r.runner === 'docker' ? 'Docker' : 'Local JDK'}</span>
    <time>${date(r.started_at ? Date.parse(r.started_at)/1000 : r.updated)}</time>`
  const notes = [r.needs_review && 'Human review required', r.error,
    ...((r.conflicts || []).map(c => `${c.branch} · ${c.paths.join(', ')}`)),
    r.status === 'needs_input' && r.decisions.at(-1).reason].filter(Boolean)
  $('#notice').hidden = !notes.length
  $('#notice').textContent = notes.join('\n')
  const tokens = r.token_usage || {}
  const traffic = tokens.total_tokens ?? ((tokens.input_tokens || 0) + (tokens.output_tokens || 0))
  const validation = r.checks.filter(c => c.phase === 'validation')
  const checks = validation.length ? validation : r.checks
  const duration = r.status === 'running' && r.started_at ? Math.max(r.seconds, (Date.now()-Date.parse(r.started_at))/1000) : r.seconds
  $('#metrics').innerHTML = metric('time','Duration',`${duration.toFixed(1)}s`) +
    metric('checks',validation.length ? 'Validation passed' : 'Checks passed', `${checks.filter(c=>c.passed).length} / ${checks.length}`) +
    metric('retry','Retries',r.retries ?? Math.max(0,r.attempts-1)) +
    metric('tokens','Tokens', r.mode === 'ai' && !Object.keys(tokens).length ? '—' : traffic.toLocaleString())
  $('#phase').textContent = r.status === 'running' ? label(r.phase) : Object.keys(r.agents).length + ' assigned'
  $('#flow').innerHTML = Object.entries(r.agents).map(([role, state]) => `
    <div class="step ${esc(state)}">${icon(role)}<strong>${esc(label(role))}</strong>
    <span class="label">${state==='completed' ? '✓' : state==='failed' ? '×' : '●'} ${esc(label(state))}</span></div>`).join('')
  $('#decisions').innerHTML = (r.decisions || []).map(d => `
    <li><strong>${esc(label(d.role || d.outcome))}</strong>${esc(d.reason)}</li>`).join('') ||
    '<p class="muted">This run predates decision logs.</p>'
  renderTab()
}
function row(left, middle, right, detail) {
  const cells = `<span>${esc(left)}</span><span>${esc(middle)}</span>${right}`
  return detail ? `<details><summary class="row">${cells}</summary><pre>${esc(detail)}</pre></details>` :
    `<div class="row">${cells}</div>`
}
function table(headers, items, placeholder) {
  return items.length ? `<div class="row head">${headers.map(h=>`<span>${h}</span>`).join('')}</div>` + items.join('') :
    `<p class="empty">${placeholder}</p>`
}
async function renderTab() {
  const r = current
  if (!r) return
  document.querySelectorAll('[data-tab]').forEach(b => b.setAttribute('aria-pressed', b.dataset.tab === tab))
  const box = $('#data')
  if (tab === 'checks') {
    const checks = [...r.checks]
    for (const attempt of r.rejections || []) {
      if (!checks.some(c => c.phase === attempt.phase))
        checks.push({phase:attempt.phase, suite:'Compiler', passed:false, detail:attempt.error})
    }
    box.innerHTML = table(['Phase','Suite','Result'], checks.reverse().map(c =>
      row(label(c.phase), c.suite, pill(c.passed ? 'passed' : 'failed'), c.detail)), 'Waiting for the first check…')
  } else if (tab === 'messages') {
    box.innerHTML = table(['Specialist','Response','Time'], (r.messages || []).map(m =>
      row(label(m.role), label(m.outcome || m.status), `<span class="duration">${m.duration == null ? '…' : m.duration.toFixed(2)+'s'}</span>`,
        `Manager → ${label(m.role)} · SendMessage\nRequest ID  ${m.request_id}\nReply ID    ${m.response_id || '—'}\nContext     ${r.run_id}`)),
      'No A2A exchanges recorded.')
  } else if (tab === 'branches') {
    const branches = Object.entries(r.branches).map(([role, branch]) => row(label(role),branch,pill(r.agents[role])))
    if (r.base_commit) branches.push(row('Base','main',`<code>${esc(r.base_commit.slice(0,8))}</code>`,r.base_commit))
    if (r.final_commit) branches.push(row('Final','main',`<code>${esc(r.final_commit.slice(0,8))}</code>`,r.final_commit))
    box.innerHTML = table(['Role','Branch','State'],branches,'No branches created.')
  } else {
    if (!r.final_commit) {
      box.innerHTML = '<p class="empty">A patch is available after a successful merge.</p>'
      return
    }
    box.textContent = 'Loading patch…'
    try {
      const {patch} = await api('/'+r.run_id+'/patch')
      if (current === r && tab === 'patch') box.innerHTML = '<pre class="patch">' +
        patch.split('\n').map(l=>`<span class="${l.startsWith('+')?'add':l.startsWith('-')?'remove':''}">${esc(l)}</span>`).join('\n') + '</pre>'
    } catch(e) { if (current === r && tab === 'patch') box.textContent = e.message }
  }
}
async function refresh() {
  if (pending) return
  pending = true
  try {
    const data = await api('')
    rows = data.runs
    busy = data.busy
    $('#submit').disabled = busy
    $('#submit').textContent = busy ? 'Run in progress' : 'Start run'
    if (!location.hash || (!rows.some(r=>r.id===selected) && !busy)) selected = rows[0]?.id
    const key = JSON.stringify(rows) + selected
    if (key !== historyKey) {
      historyList()
      historyKey = key
    }
    if (!selected) {
      $('#detail').hidden = true
      $('#empty').hidden = false
      $('#empty').innerHTML = '<h1>No runs yet</h1><p>Submit a ticket to watch BranchCrew work through a Java issue.</p><button class="primary" id="first">Create a ticket</button>'
    } else if (rows.some(r=>r.id===selected && (current?.updated!==r.updated || current?.run_id!==selected))) {
      const id = selected
      const report = await api('/'+id)
      if (id === selected) {
        current = report
        render(report)
      }
    } else if (current?.status === 'running' && current.started_at) {
      const elapsed = (Date.now()-Date.parse(current.started_at))/1000
      $('#metrics strong').textContent = Math.max(elapsed,current.seconds).toFixed(1)+'s'
    }
    $('#connection').textContent = 'Live'
    $('#connection').className = 'online'
  } catch(e) {
    $('#connection').textContent = 'Reconnecting'
    $('#connection').className = ''
  } finally { pending = false }
}
const form = $('#ticket')
function template() {
  const shifts = form.elements.project.value === 'shifts'
  form.elements.id.value = shifts ? 'shifts-coverage' : 'parcel-1'
  form.elements.kind.value = shifts ? 'coverage' : 'auto'
  form.elements.title.value = shifts ? 'Cover a zero-minute shift' : 'Free delivery is missing at the minimum qualifying subtotal'
  form.elements.description.value = shifts ? 'A shift starting and ending at noon should record zero minutes.' :
    'Standard delivery is free from 5000 cents. Customers still pay 499 cents at the exact threshold. Heavy parcels over 5000 g carry a separate 299-cent surcharge.'
  const fields = shifts ? [['Start minute',720],['End minute',720],['Expected minutes',0]] :
    [['Subtotal (¢)',5000],['Weight (g)',1200],['Expected fee (¢)',0]]
  $('#example').innerHTML = fields.map(([l,v],i)=>`<label>${l}<input name="n${i}" type="number" step="1" min="${!shifts && i===1 ? 1:0}" max="${shifts?1439:2147483647}" required value="${v}"></label>`).join('')
}
form.elements.project.onchange = template
function openForm() {
  $('#error').textContent = ''
  $('#dialog').showModal()
}
$('#new').onclick = openForm
$('#empty').onclick = e => { if (e.target.id === 'first') openForm() }
$('#close').onclick = () => $('#dialog').close()
form.onsubmit = async event => {
  event.preventDefault()
  const f = new FormData(form)
  const [a,b,c] = [0,1,2].map(i=>Number(f.get('n'+i)))
  const project = f.get('project')
  const example = project==='parcel' ? {subtotalCents:a,weightGrams:b,expectedCents:c} :
    {method:'ShiftMinutes.between',args:[a,b],expected:c}
  const ticket = {id:f.get('id'), title:f.get('title'), description:f.get('description'), kind:f.get('kind'), example}
  $('#submit').disabled = true
  try {
    const data = await api('', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({project,ticket})})
    $('#dialog').close()
    $('#search').value = ''
    choose(data.id)
  } catch(e) { $('#error').textContent = e.message }
  finally { $('#submit').disabled = busy }
}
$('#runs').onclick = e => { const b=e.target.closest('[data-id]'); if (b) choose(b.dataset.id) }
$('.tabs').onclick = e => { if (e.target.dataset.tab) { tab=e.target.dataset.tab; renderTab() } }
$('#search').oninput = historyList
template()
refresh()
setInterval(refresh, 1500)
