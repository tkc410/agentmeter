// agentmeter view. Vanilla JS, no dependencies.
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const usd = (v, d = 4) => `$${Number(v || 0).toFixed(d)}`;
const num = (v) => Number(v || 0).toLocaleString('en-US');
let CFG = null;
let current = null;      // {id, case, steps:[], ...}
let pollTimer = null;

async function api(path, body) {
  const res = await fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined);
  const data = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}
function err(box, e) { const b = $(box); if (!e) { b.classList.add('hidden'); return; } b.textContent = e.message || String(e); b.classList.remove('hidden'); }
const expectPill = (exp) => exp.startsWith('trip:') ? `<span class="pill halt">${esc(exp.slice(5))}</span>` : `<span class="pill ok">${exp === 'completed' ? 'completes' : 'warned'}</span>`;

// ---------- sidebar ----------
async function loadCases() {
  const cases = await api('/api/cases');
  $('cases').innerHTML = cases.map((c) => `<button class="item" type="button" data-case="${esc(c.id)}">
    <span class="t">${esc(c.id)} ${expectPill(c.expect)}<span class="run">RUN ▸</span></span><span class="s">${esc(c.title)}</span></button>`).join('');
}

// ---------- gauges ----------
function gaugeRow(name, frac, warnFrac, valueText, opts = {}) {
  const cls = frac >= 1 ? 'halt' : (warnFrac != null && frac >= warnFrac ? 'warn' : '');
  const w = Math.max(0, Math.min(1, frac)) * 100;
  return `<div class="gauge ${opts.off ? 'off' : ''}" title="${esc(opts.title || '')}">
    <span class="n">${esc(name)}</span>
    <div class="track"><div class="fill ${cls}" style="width:${w}%"></div>${warnFrac != null && warnFrac < 1 ? `<div class="tick" style="left:${warnFrac * 100}%"></div>` : ''}</div>
    <span class="v">${valueText}</span></div>`;
}
function renderGauges(snap) {
  if (!snap) { $('detGauges').innerHTML = '<p class="hint">waiting for the first step…</p>'; $('budGauges').innerHTML = ''; return; }
  $('detGauges').innerHTML = snap.detectors.map((d) => {
    const ctx = d.name === 'context_growth';
    const frac = d.trip_at ? d.level / d.trip_at : 0;
    const warnFrac = d.trip_at && d.warn_at != null ? d.warn_at / d.trip_at : null;
    const val = ctx ? `${d.level.toFixed(2)} / ${d.trip_at.toFixed(2)} ${d.armed ? '' : '· idle'}` : `${d.level} / ${d.trip_at} ${esc(d.unit)}`;
    const title = `${d.name}: warn at ${d.warn_at}, trip at ${d.trip_at}, action ${d.action}${ctx ? '. Armed only once context growth is super-linear' : ''}`;
    return gaugeRow(d.name, ctx && !d.armed ? Math.min(frac, 0.999) : frac, warnFrac, val, { title, off: ctx && !d.armed });
  }).join('') + `<p class="hint" style="margin:6px 0 0">tick = warn · end of bar = trip · action on trip: ${snap.detectors.map((d) => `${esc(d.name)} → <code>${esc(d.action)}</code>`).join(', ')}</p>`;
  const wf = CFG?.budgets?.warn_fraction ?? 0.8;
  $('budGauges').innerHTML = snap.budgets.map((b) => {
    const val = b.unit === '$' ? `${usd(b.used, 2)} / ${usd(b.limit, 2)}` : `${num(Math.round(b.used))} / ${num(b.limit)} ${b.unit === 'tokens' ? 'tok' : esc(b.unit)}`;
    return gaugeRow(b.name.replace('max_', ''), b.fraction, wf, val);
  }).join('') + `<p class="hint" style="margin:6px 0 0">warn at ${Math.round(wf * 100)}% · on exceed: <code>${esc(CFG?.budgets?.on_exceed || 'stop')}</code> · time is simulated for scripted agents</p>`;
}

// ---------- chart: cumulative $ vs step ----------
function niceStep(max) { const raw = max / 4; const p = 10 ** Math.floor(Math.log10(raw)); return [1, 2, 2.5, 5, 10].map((m) => m * p).find((s) => s >= raw); }
function chart(run) {
  const W = 880, H = 270, P = { l: 52, r: 16, t: 16, b: 32 };
  const proj = run.projection || [], met = run.steps.map((s) => s.cumulative_usd);
  const budget = CFG?.budgets?.max_usd ?? 1;
  const n = Math.max(proj.length, met.length, 2);
  const ymax = Math.max(budget * 1.1, ...proj, ...met) * 1.05;
  const x = (i) => P.l + (i / n) * (W - P.l - P.r);
  const y = (v) => H - P.b - (v / ymax) * (H - P.t - P.b);
  const path = (arr) => arr.length ? `M${x(0)},${y(0)} ` + arr.map((v, i) => `L${x(i + 1).toFixed(1)},${y(v).toFixed(1)}`).join(' ') : '';
  const ys = niceStep(ymax); const yt = []; for (let v = 0; v <= ymax + 1e-9; v += ys) yt.push(v);
  const xs = Math.max(1, Math.ceil(n / 10)); const xt = []; for (let i = 0; i <= n; i += xs) xt.push(i);
  const trip = run.trip;
  const warns = run.steps.filter((s) => s.events.some((e) => e.startsWith('warn:')));
  return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Cumulative cost by step, metered against the unmetered projection">
    ${yt.map((v) => `<line x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${P.l - 6}" y="${y(v) + 4}" text-anchor="end">$${v.toFixed(ys < 0.1 ? 2 : (ys < 1 ? 1 : 0))}</text>`).join('')}
    ${xt.map((i) => `<text x="${x(i)}" y="${H - 12}" text-anchor="middle">${i}</text>`).join('')}
    <text x="${W - P.r}" y="${H - 1}" text-anchor="end">step</text>
    <line x1="${P.l}" x2="${W - P.r}" y1="${y(budget)}" y2="${y(budget)}" stroke="var(--halt)" stroke-dasharray="6 4" opacity=".7"/>
    <text x="${P.l + 6}" y="${y(budget) - 6}" style="fill:var(--halt)">budget ${usd(budget, 2)}</text>
    <path d="${path(proj)}" fill="none" stroke="var(--proj)" stroke-width="2" stroke-dasharray="5 4"/>
    ${proj.length ? `<text x="${x(proj.length)}" y="${y(proj[proj.length - 1]) - 8}" text-anchor="end">unmetered ${usd(proj[proj.length - 1], 2)}${run.projection_status === 'stopped:max_iterations' ? ' (max_iterations)' : ''}</text>` : ''}
    <path d="${path(met)}" fill="none" stroke="var(--accent)" stroke-width="2.8" stroke-linejoin="round" stroke-linecap="round"/>
    ${warns.map((s) => `<circle cx="${x(s.index)}" cy="${y(s.cumulative_usd)}" r="5" fill="var(--warn)" stroke="var(--panel)" stroke-width="1.5"><title>warn at step ${s.index}</title></circle>`).join('')}
    ${trip ? `<line x1="${x(trip.at_step)}" x2="${x(trip.at_step)}" y1="${P.t}" y2="${H - P.b}" stroke="var(--halt)" stroke-width="1.5"/>
      <circle cx="${x(trip.at_step)}" cy="${y(trip.spent_usd)}" r="6" fill="var(--halt)" stroke="var(--panel)" stroke-width="2"/>
      <text x="${x(trip.at_step) + (trip.at_step > n * 0.6 ? -8 : 8)}" y="${P.t + 12}" text-anchor="${trip.at_step > n * 0.6 ? 'end' : 'start'}" style="fill:var(--halt);font-weight:700">TRIP @ step ${trip.at_step}: ${esc(trip.detector)} · ${usd(trip.spent_usd, 2)}</text>` : ''}
  </svg>
  <div class="legend"><span><span class="sw" style="background:var(--accent)"></span>metered (this run)</span>
    <span><span class="sw" style="background:var(--proj)"></span>unmetered projection (same agent, no meter)</span>
    <span><span class="sw" style="background:var(--halt)"></span>budget / trip</span>
    <span><span class="sw" style="background:var(--warn)"></span>warning sent to the agent</span></div>`;
}

// ---------- run view ----------
function stepRow(s, evidence, fresh) {
  const isModel = s.kind === 'model';
  const argText = s.args && Object.keys(s.args).length ? Object.values(s.args).map((v) => String(v)).join(', ') : '';
  const call = isModel ? `<code>${esc(s.name)}</code>${s.final ? ' <span class="pill ok">final answer</span>' : ''}`
    : `<code>${esc(s.name)}(${esc(argText.length > 70 ? argText.slice(0, 69) + '…' : argText)})</code>${s.error ? `<div class="errtxt">✗ ${esc(s.error)}</div>` : ''}`;
  const ev = s.events.map((e) => { const [k, d] = e.split(':'); return `<span class="pill ${k === 'warn' ? 'warn' : 'halt'}">${esc(k.replace('_', ' '))} ${esc(d)}</span>`; }).join(' ');
  const cls = [evidence.has(s.index) ? 'evidence' : '', s.events.some((e) => e.startsWith('warn')) ? 'warned' : '', s.final ? 'final' : '', fresh ? 'fresh' : ''].join(' ');
  return `<tr class="${cls}" id="step-${s.index}"><td class="num">${s.index}</td><td><span class="kind ${s.kind}">${s.kind}</span></td><td>${call}</td>
    <td class="num">${isModel ? `${num(s.tokens_in)} / ${num(s.tokens_out)}` : ''}</td><td class="num">${usd(s.cost_usd)}</td><td class="num">${usd(s.cumulative_usd)}</td><td>${ev}</td></tr>`;
}

function banner(run) {
  const c = run.case;
  const spent = run.steps.length ? run.steps[run.steps.length - 1].cumulative_usd : 0;
  const budget = CFG?.budgets?.max_usd ?? 1;
  let cls = '', big, sub;
  if (!run.done) { big = `<span class="pill run">running</span> ${esc(c.id)} · step ${run.steps.length} · ${usd(spent, 2)}`; sub = esc(c.story); }
  else if (run.status === 'error') { cls = 'halt'; big = 'Error'; sub = esc(run.error); }
  else if (run.trip) { cls = 'halt'; big = `STOPPED · ${esc(run.trip.reason)}`; sub = `${usd(run.trip.spent_usd, 2)} of ${usd(budget, 2)} at step ${run.trip.at_step} · action <code>${esc(run.trip.action)}</code> · status <code>${esc(run.status)}</code>`; }
  else if (run.status === 'warned_then_completed') { cls = 'warn'; big = `Warned, then completed · ${usd(spent, 2)}`; sub = 'The agent took the warning and answered with what it had.'; }
  else { cls = 'ok'; big = `Completed untouched · ${run.steps.length} steps · ${usd(spent, 2)}`; sub = 'No detector tripped, no warning sent.'; }
  const proj = run.projection?.length ? run.projection[run.projection.length - 1] : null;
  const saved = run.done && proj != null ? ` · unmetered run: ${usd(proj, 2)} in ${run.projection.length} steps → saved ${usd(proj - spent, 2)}` : '';
  $('banner').className = `banner ${cls}`;
  $('banner').innerHTML = `<div class="big">${big}</div><div class="sub">${sub}${saved}</div>${run.done && run.run_id ? `<div class="sub">receipt: <code>receipts/${esc(run.run_id)}.json</code> · expected: ${expectPill(c.expect)}</div>` : ''}`;
}

function renderTrip(run) {
  const t = run.trip;
  if (!t) { $('tripCard').classList.add('hidden'); return; }
  const det = (CFG?.detectors || {})[t.detector];
  const details = Object.entries(t.details || {}).map(([k, v]) => `${esc(k)}=${esc(typeof v === 'number' ? +v.toFixed(4) : v)}`).join(' · ');
  $('tripCard').innerHTML = `<h3>Trip</h3><div class="r">${esc(t.reason)}</div>
    <div class="kv"><span class="k">detector</span><span><code>${esc(t.detector)}</code>${det ? ` <span class="hint">(warn_at ${esc(det.warn_at ?? det.warn_fraction)}, trip_at ${esc(det.trip_at ?? det.trip_fraction)})</span>` : ''}</span>
    <span class="k">action</span><span><code>${esc(t.action)}</code>${t.action === 'stop_with_summary' ? ' · one final "answer with what you have" call, no more tools' : ''}</span>
    <span class="k">at step</span><span>${t.at_step}</span>
    <span class="k">spent</span><span>${usd(t.spent_usd, 4)} of ${usd(CFG?.budgets?.max_usd ?? 1, 2)}</span>
    <span class="k">evidence</span><span>${t.evidence.map((i) => `<a href="#step-${i}" class="mono">step ${i}</a>`).join(', ')} <span class="hint">(highlighted below)</span></span>
    ${details ? `<span class="k">details</span><span class="mono">${details}</span>` : ''}
    ${t.also?.length ? `<span class="k">also tripped</span><span>${t.also.map(esc).join(', ')}</span>` : ''}</div>`;
  $('tripCard').classList.remove('hidden');
}

function renderWarnings(run) {
  if (!run.warnings.length) { $('warnCard').classList.add('hidden'); return; }
  $('warnCard').innerHTML = `<h3>Warnings sent to the agent</h3>${run.warnings.map((w) => `<div class="note"><b>step ${w.at_step}</b> · ${esc(w.reason)}<br><span class="mono">"${esc(w.note)}"</span></div>`).join('')}`;
  $('warnCard').classList.remove('hidden');
}

function renderAnswer(run) {
  if (!run.done || !run.final_answer) { $('answerCard').classList.add('hidden'); return; }
  $('answerCard').innerHTML = `<h3>Final answer ${run.trip ? '<small>· produced by stop_with_summary</small>' : ''}</h3><div class="answer">${esc(run.final_answer)}</div>`;
  $('answerCard').classList.remove('hidden');
}

function render(run, freshFrom) {
  banner(run);
  renderGauges(run.snapshot);
  $('chart').innerHTML = chart(run);
  renderTrip(run);
  renderWarnings(run);
  renderAnswer(run);
  const evidence = new Set(run.trip ? run.trip.evidence : []);
  $('steps').innerHTML = run.steps.map((s) => stepRow(s, evidence, s.index > freshFrom)).join('');
  $('stepCount').textContent = `· ${run.steps.length}${run.done ? '' : '…'}`;
}

async function poll() {
  if (!current) return;
  const id = current.id;
  try {
    const v = await api(`/api/run?id=${encodeURIComponent(id)}&since=${current.steps.length}`);
    if (!current || current.id !== id) return;
    const before = current.steps.length;
    Object.assign(current, { ...v, steps: current.steps.concat(v.steps) });
    render(current, before);
    if (v.done) { setBusy(false); return; }
  } catch (x) { err('runErr', x); setBusy(false); return; }
  pollTimer = setTimeout(poll, 200);
}

function setBusy(on) { document.querySelectorAll('#cases .item').forEach((b) => { b.disabled = on; }); }

async function runCase(caseId) {
  clearTimeout(pollTimer);
  err('runErr', null);
  setBusy(true);
  document.querySelectorAll('#cases .item').forEach((b) => b.setAttribute('aria-current', String(b.dataset.case === caseId)));
  try {
    const { id } = await api('/api/run', { case: caseId });
    current = { id, steps: [], warnings: [], trip: null, done: false, case: { id: caseId, story: '', expect: '' } };
    $('hero').classList.add('hidden');
    $('run').classList.remove('hidden');
    poll();
  } catch (x) { err('runErr', x); setBusy(false); }
}

// ---------- bench ----------
function renderBench(b) {
  if (!b || !b.rows) return;
  const pct = b.unmetered_usd ? Math.round(100 * b.saved_usd / b.unmetered_usd) : 0;
  $('bench').innerHTML = `<div class="stats">
      <div class="stat good"><div class="k">dollars saved</div><div class="v">${usd(b.saved_usd, 2)}</div><div class="hint">of ${usd(b.unmetered_usd, 2)} unmetered (${pct}%)</div></div>
      <div class="stat"><div class="k">runs stopped</div><div class="v">${b.runs_stopped} / ${b.rows.length}</div><div class="hint">${b.failures_stopped_as_expected}/${b.failure_cases} failure cases by the expected detector</div></div>
      <div class="stat ${b.false_trips ? 'bad' : 'good'}"><div class="k">false trips</div><div class="v">${b.false_trips}</div><div class="hint">across ${b.healthy_cases} healthy runs</div></div>
      <div class="stat ${b.all_as_expected ? 'good' : 'bad'}"><div class="k">outcomes as expected</div><div class="v">${b.all_as_expected ? 'all' : 'NO'}</div></div></div>
    <table><thead><tr><th>scenario</th><th class="num">unmetered</th><th class="num">metered</th><th class="num">saved</th><th>stopped at</th><th>reason</th><th>expected</th></tr></thead><tbody>
    ${b.rows.map((r) => `<tr><td><code>${esc(r.scenario)}</code></td><td class="num">${usd(r.unmetered_usd, 2)}</td><td class="num">${usd(r.metered_usd, 2)}</td><td class="num">${usd(r.saved_usd, 2)}</td>
      <td>${r.stopped_at ? `step ${r.stopped_at}` : '—'}</td><td class="mono">${esc(r.reason)}</td>
      <td>${r.false_trip ? '<span class="pill halt">false trip</span>' : (r.as_expected ? '<span class="pill ok">as expected</span>' : '<span class="pill halt">unexpected</span>')}</td></tr>`).join('')}
    </tbody></table>`;
}
async function runBench() {
  const btn = $('runBench'); btn.disabled = true; const old = btn.textContent; btn.textContent = 'Running every case twice…';
  err('benchErr', null);
  try { renderBench(await api('/api/bench', {})); } catch (x) { err('benchErr', x); } finally { btn.disabled = false; btn.textContent = old; }
}

// ---------- wiring ----------
document.addEventListener('click', (e) => {
  const tab = e.target.closest('[data-tab]');
  if (tab) {
    document.querySelectorAll('[data-tab]').forEach((b) => b.setAttribute('aria-selected', String(b === tab)));
    $('runView').classList.toggle('hidden', tab.dataset.tab !== 'run');
    $('benchView').classList.toggle('hidden', tab.dataset.tab !== 'bench');
    return;
  }
  const c = e.target.closest('[data-case]');
  if (c && !c.disabled) runCase(c.dataset.case);
});
$('runBench').addEventListener('click', runBench);

(async () => {
  try {
    CFG = await api('/api/config');
    await loadCases();
    renderBench(await api('/api/bench'));
  } catch (x) { err('runErr', x); }
})();
