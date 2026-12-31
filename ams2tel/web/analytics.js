'use strict';
/* Driver analytics: one driver's results, and how they drive compared with somebody else.
   Uses helpers from app.js and ranking.js, which are loaded first. */

const DAY = { day: 'numeric', month: 'short', year: 'numeric' };
const signedTime = (s, digits = 3) => (s < 0 ? '−' : '+') + Math.abs(s).toFixed(digits);

/* How often this driver had the quickest valid lap, in sessions with somebody else. */
function quickestCount(driver, session) {
  let won = 0, of = 0;
  for (const race of allRaces()) {
    const best = bestLaps(sessionLaps(race, session).filter(m => m.valid));
    if (best.length < 2 || !best.some(m => m.driver === driver)) continue;
    of += 1;
    if (best[0].driver === driver) won += 1;
  }
  return { won, of };
}

function renderTiles(driver) {
  const mine = laps.filter(m => m.driver === driver);
  const raced = allRaces().filter(r => sessionLaps(r, 5).some(m => m.driver === driver)).length;
  const race = quickestCount(driver, 5), qualifying = quickestCount(driver, 3);
  const ratio = r => (r.of ? `${r.won} of ${r.of}` : '–');
  const tiles = [
    ['Races', raced, ''],
    ['Laps recorded', mine.length, ''],
    ['Fastest lap of the race', ratio(race), race.of ? 'races shared with others' : 'no race shared with others yet'],
    ['Fastest in qualifying', ratio(qualifying), qualifying.of ? 'sessions shared with others' : 'no qualifying shared with others yet'],
    ['Valid laps', `${Math.round(100 * mine.filter(m => m.valid).length / mine.length)}%`, 'not marked invalid by the game'],
  ];
  $('tiles').replaceChildren(...tiles.map(([name, value, note]) => el('div', { className: 'tile' },
    el('small', { textContent: name }), el('div', { className: 'time', textContent: value }), el('small', { textContent: note }))));
}

const table = (head, rows) => el('table', {},
  el('thead', {}, el('tr', {}, ...head.map(h => el('th', { textContent: h })))),
  el('tbody', {}, ...rows));
const cells = values => values.map(v => (v instanceof Node ? el('td', {}, v) : el('td', { textContent: v })));

/* Everybody on this track, quickest first. */
function renderRanking(driver, here) {
  const best = bestLaps(here);
  $('ranking').replaceChildren(table(
    ['Driver', 'Best lap', 'Gap', 'Typical lap', 'Consistency', 'Laps', 'Car', 'Best lap set in'],
    best.map((m, i) => {
      const { typical, spread } = pace(here.filter(l => l.driver === m.driver));
      const row = el('tr', { className: m.driver === driver ? 'me' : '' }, ...cells([
        named(m.driver, iconColour(m.driver)), lapTime(m.lapTime) + (m.valid ? '' : ' (invalid)'),
        i ? signedTime(m.lapTime - best[0].lapTime) + 's' : 'fastest',
        typical === null ? '–' : lapTime(typical), spread === null ? '–' : `±${spread.toFixed(2)}s`,
        here.filter(l => l.driver === m.driver).length, m.car,
        `${SESSIONS[m.session] || 'Time trial'}, ${new Date(m.recorded).toLocaleDateString([], DAY)}`]));
      return row;
    })));
}

function renderSessions(driver, title) {
  const races = allRaces().filter(r => r.title === title);
  const rows = races.flatMap(race => race.sessions.map(session => {
    const all = sessionLaps(race, session), mine = all.filter(m => m.driver === driver);
    if (!mine.length) return null;
    const best = bestLaps(all), own = bestLaps(mine)[0], { typical } = pace(mine);
    const open = el('button', { textContent: 'Open' });
    open.setAttribute('aria-label', `Open ${SESSIONS[session]} of ${dateOf(race.start)}`);
    open.addEventListener('click', () => openRace(race, session));
    const start = Math.min(...all.map(m => m.event.start));
    return { start, row: el('tr', {}, ...cells([
      `${new Date(start * 1000).toLocaleDateString([], DAY)}, ${timeOf(start)}`, SESSIONS[session],
      lapTime(own.lapTime) + (own.valid ? '' : ' (invalid)'),
      best.length < 2 ? 'alone' : best[0] === own ? 'fastest' : `${signedTime(own.lapTime - best[0].lapTime)}s to ${best[0].driver}`,
      typical === null ? '–' : lapTime(typical), mine.length, open])) };
  })).filter(Boolean).sort((a, b) => b.start - a.start);
  $('history-part').hidden = !rows.length;
  $('history').replaceChildren(table(['Date', 'Session', 'Best lap', 'Gap', 'Typical lap', 'Laps', ''], rows.map(r => r.row)));
}

/* ---------- best lap against best lap ---------- */
function drivingStyle({ d, t, speed, throttle, brake, gear }) {
  let full = 0, braking = 0, coasting = 0, shifts = 0;
  for (let i = 1; i < d.length; i++) {
    const dt = t[i] - t[i - 1];
    if (throttle[i] >= 98) full += dt;
    if (brake[i] >= 5) braking += dt;
    else if (throttle[i] < 5) coasting += dt;
    if (gear[i] !== gear[i - 1]) shifts += 1;
  }
  const total = t[t.length - 1] - t[0];
  return { full: 100 * full / total, braking: 100 * braking / total, coasting: 100 * coasting / total,
    top: Math.max(...speed), slow: Math.min(...speed), shifts };
}

function renderStyle(a, b) {
  const x = drivingStyle(a.data), y = drivingStyle(b.data);
  const percent = v => v.toFixed(1) + '%', speed = v => Math.round(v) + ' km/h';
  const rows = [['Full throttle', 'full', percent], ['Braking', 'braking', percent], ['Coasting (no pedal)', 'coasting', percent],
    ['Top speed', 'top', speed], ['Lowest speed', 'slow', speed], ['Gear changes', 'shifts', String]];
  $('style').replaceChildren(table(['On their best lap', a.meta.driver, b.meta.driver],
    rows.map(([name, key, show]) => el('tr', {}, ...cells([name, show(x[key]), show(y[key])])))));
}

/* Bars up: slower than the other driver in that corner. Bars down: quicker. */
function renderCornerBars(a, b, found) {
  const zones = zonesOf(found, Math.max(a.meta.trackLength, b.meta.trackLength));
  const spent = ({ data }, z) => at(data.d, data.t, z.to) - at(data.d, data.t, z.from);
  const gaps = zones.map(z => ({ n: z.n, gap: spent(a, z) - spent(b, z) }));
  const worst = gaps.reduce((p, q) => (q.gap > p.gap ? q : p)), best = gaps.reduce((p, q) => (q.gap < p.gap ? q : p));
  const me = a.meta.driver, other = b.meta.driver;
  $('corner-text').textContent = [
    worst.gap >= 0.005 ? `${me} loses most in turn ${worst.n} (${signedTime(worst.gap, 2)}s)` : `${me} loses no time in any corner`,
    best.gap <= -0.005 ? `gains most in turn ${best.n} (${signedTime(best.gap, 2)}s)` : 'gains no time in any corner',
  ].join(' and ') + `, compared with ${other}.`;

  const w = Math.max($('corner-bars').clientWidth - 2, 70 + zones.length * 42), h = 240, left = 62, top = 26, bottom = 48;
  const hi = Math.max(0.02, worst.gap), lo = Math.min(-0.02, best.gap);
  const Y = v => top + (hi - v) / (hi - lo) * (h - top - bottom);
  const slot = (w - left - 8) / zones.length, bar = Math.min(28, slot * 0.6);
  const svg = svgEl('svg', { width: w, height: h, viewBox: `0 0 ${w} ${h}`, role: 'img',
    'aria-label': gaps.map(g => `turn ${g.n} ${signedTime(g.gap, 2)}`).join(', ') });
  svg.append(svgEl('text', { x: 10, y: Y(0) - 8 }, 'Slower'), svgEl('text', { x: 10, y: Y(0) + 16 }, 'Faster'));
  gaps.forEach(({ n, gap }, i) => {
    const x = left + slot * (i + 0.5), y = Y(gap);
    const box = svgEl('rect', { x: x - bar / 2, width: bar, y: Math.min(y, Y(0)), height: Math.max(1, Math.abs(y - Y(0))),
      rx: 2, fill: gap > 0 ? '#e34948' : '#3987e5' });
    box.append(svgEl('title', {}, `Turn ${n}: ${me} ${signedTime(gap, 3)}s against ${other}`));
    svg.append(box, svgEl('text', { class: 'value', x, y: gap > 0 ? y - 5 : y + 14, 'text-anchor': 'middle' }, signedTime(gap, 2)),
      svgEl('text', { x, y: h - 8, 'text-anchor': 'middle' }, n));
  });
  svg.append(svgEl('line', { x1: left, x2: w - 8, y1: Y(0), y2: Y(0), stroke: '#a5a49c' }), svgEl('text', { x: 10, y: h - 8 }, 'Turn'));
  $('corner-bars').replaceChildren(svg);
}

const opened = new Map();         // lap id -> promise of the lap, so switching back is instant
function openLap(meta) {
  if (!opened.has(meta.id)) {
    if (opened.size > 20) opened.clear();
    opened.set(meta.id, loadLap(meta).catch(error => { opened.delete(meta.id); throw error; }));
  }
  return opened.get(meta.id);
}

let duelTurn = 0;                 // only the latest choice may draw
let duelShown = '', duelWidth = 0;
async function renderDuel(driver, other, here) {
  const bestOf = name => bestLaps(here.filter(m => m.driver === name))[0];
  const pair = other ? `${bestOf(driver).id} ${bestOf(other).id}` : '';
  if (pair && pair === duelShown && duelWidth === innerWidth) return;     // nothing new to draw
  const turn = ++duelTurn;
  if (pair !== duelShown) $('duel').hidden = true;
  duelShown = '';
  $('duel-note').textContent = other ? 'Opening the laps…' : 'Nobody else has driven this track yet, so there is no one to compare with.';
  if (!other) return;
  try {
    const [a, b] = await Promise.all([bestOf(driver), bestOf(other)].map(openLap));
    const info = await trackInfo(a.meta);
    if (turn !== duelTurn || page !== 'drivers') return;
    $('duel').hidden = false;
    const cars = a.meta.car === b.meta.car ? `both in the ${a.meta.car}` : `${a.meta.car} against ${b.meta.car}, so part of the gap is the car`;
    $('duel-note').textContent = `Best laps: ${driver} ${lapTime(a.meta.lapTime)}, ${other} ${lapTime(b.meta.lapTime)}; ${cars}.`;
    renderStyle(a, b);
    $('corner-part').hidden = !info?.corners.length;
    if (info?.corners.length) renderCornerBars(a, b, info.corners);
    duelShown = pair;
    duelWidth = innerWidth;
  } catch (error) {
    if (turn === duelTurn) $('duel-note').textContent = `Could not open the laps: ${error.message}`;
  }
}

/* ---------- ranking ---------- */
let compared = null;              // names on the big graph; null means the first two of the ranking
const allDrivers = () => [...new Set(laps.map(m => m.driver))].sort((a, b) => a.localeCompare(b));
const iconColour = name => COLOURS[allDrivers().indexOf(name)] || '#a5a49c';

/* list: [{name, parts}]. One shape per driver on the same six axes, 0 in the middle, 100 outside. */
function radar(list, size) {
  const w = size * 1.5, h = size * 1.12, cx = w / 2, cy = h / 2, r = size * 0.36;
  const angle = i => -Math.PI / 2 + i * 2 * Math.PI / PARTS.length;
  const point = (i, v) => [cx + r * v / 100 * Math.cos(angle(i)), cy + r * v / 100 * Math.sin(angle(i))];
  const about = d => `${d.name}: ${PARTS.map(p => `${p.name} ${d.parts[p.key] === null ? 'not known' : Math.round(d.parts[p.key])}`).join(', ')}`;
  const svg = svgEl('svg', { class: 'radar', viewBox: `0 0 ${w} ${h}`, role: 'img', 'aria-label': list.map(about).join('. ') });
  for (const ring of [20, 40, 60, 80, 100]) svg.append(svgEl('polygon', { class: 'ring', points: PARTS.map((_, i) => point(i, ring)).join(' ') }));
  PARTS.forEach((part, i) => {
    const [x, y] = point(i, 100), side = Math.cos(angle(i)), up = Math.sin(angle(i));
    const middleOf = Math.abs(side) < 0.01;
    svg.append(svgEl('line', { class: 'ring', x1: cx, y1: cy, x2: x, y2: y }));
    const label = svgEl('text', { x: x + (middleOf ? 0 : side * 12), y: y + (middleOf ? (up < 0 ? -10 : 20) : up * 8 + 4),
      'text-anchor': middleOf ? 'middle' : side > 0 ? 'start' : 'end' }, part.name);
    if (list.length === 1) {
      const v = list[0].parts[part.key];
      label.append(svgEl('tspan', { class: 'value' }, v === null ? ' –' : ` ${Math.round(v)}`));
    }
    svg.append(label);
  });
  for (const d of list) {
    const colour = iconColour(d.name);
    const points = PARTS.map((p, i) => d.parts[p.key] !== null && point(i, d.parts[p.key])).filter(Boolean);
    svg.append(svgEl('polygon', { points: points.join(' '), fill: colour, 'fill-opacity': list.length > 2 ? 0.08 : 0.25,
      stroke: colour, 'stroke-width': 2, 'stroke-linejoin': 'round' }));
    for (const [x, y] of points) svg.append(svgEl('circle', { cx: x, cy: y, r: 4, fill: colour, stroke: '#1a1a19', 'stroke-width': 1.5 }));
  }
  return svg;
}

const raceCount = d => `from ${d.races} race${d.races > 1 ? 's' : ''}`;

function showProfile(row, driver) {
  const card = $('profile');
  const photo = el('div', { className: 'photo' });
  photo.dataset.name = driver.name;
  fillLeader(photo);
  card.style.setProperty('--driver', iconColour(driver.name));
  card.replaceChildren(photo, el('div', { className: 'about' }, el('strong', { textContent: driver.name }),
    el('small', { textContent: `Rating ${Math.round(driver.rating)} of 100 · ${raceCount(driver)}` }), radar([driver], 250)));
  card.hidden = false;
  const at = row.getBoundingClientRect(), w = card.offsetWidth, h = card.offsetHeight;
  const beside = at.right + 10 + w <= innerWidth;
  card.style.left = Math.max(8, beside ? at.right + 10 : Math.min(at.left, innerWidth - w - 8)) + 'px';
  card.style.top = Math.max(8, Math.min(innerHeight - h - 8, beside ? at.top - 20 : at.bottom + 8)) + 'px';
}
const hideProfile = () => { $('profile').hidden = true; };

function renderRanks() {
  const { drivers, scored } = rankDrivers(allRaces());
  hideProfile();
  $('standings').hidden = $('rank-more').hidden = !drivers.length;
  $('no-ranks').hidden = !!drivers.length;
  if (!drivers.length) return;
  const names = drivers.map(d => d.name);
  const picked = compared ? names.filter(n => compared.has(n)) : names.slice(0, 2);
  const focused = document.activeElement?.dataset.key;

  $('ranks').replaceChildren(...drivers.map((d, i) => {
    const on = picked.includes(d.name);
    const row = boardRow('button', i + 1, d.name, raceCount(d), Math.round(d.rating));
    row.dataset.key = `rank ${d.name}`;
    row.setAttribute('aria-pressed', on);
    row.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse') showProfile(row, d); });
    row.addEventListener('pointerleave', hideProfile);
    row.addEventListener('focus', () => { if (row.matches(':focus-visible')) showProfile(row, d); });
    row.addEventListener('blur', hideProfile);
    row.addEventListener('click', () => {
      compared = new Set(picked);
      if (!compared.delete(d.name)) compared.add(d.name);
      renderRanks();
    });
    return el('li', {}, row);
  }));
  const level = drivers.filter(d => Math.round(d.rating) === Math.round(drivers[0].rating));
  showLeaders($('rank-leader'), level.length > 1 ? 'Joint leader' : 'Leader', level.slice(0, 2).map(d => ({ name: d.name, value: `Rating ${Math.round(d.rating)} of 100` })));
  if (focused) document.querySelector(`#ranks [data-key="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });

  const list = drivers.filter(d => picked.includes(d.name));
  const score = v => (v === null ? '–' : Math.round(v));
  $('versus').replaceChildren(...(list.length ? [radar(list, 340), el('div', { className: 'scroll' }, el('table', {},
    el('thead', {}, el('tr', {}, el('th', { textContent: 'Out of 100' }), ...list.map(d => el('th', {}, named(d.name, iconColour(d.name)))))),
    el('tbody', {}, ...PARTS.map(p => {
      const top = Math.max(...list.map(d => d.parts[p.key] ?? -1).map(Math.round));
      return el('tr', {}, el('td', { textContent: p.name }), ...list.map(d => el('td', {
        className: list.length > 1 && score(d.parts[p.key]) === top ? 'top' : '', textContent: score(d.parts[p.key]) })));
    }))))] : [el('p', { className: 'hint', textContent: 'Click drivers in the ranking to compare them.' })]));

  $('rank-races').replaceChildren(table(['Race', ...names], [...scored].sort((a, b) => b.race.start - a.race.start).map(({ race, scores }) =>
    el('tr', {}, ...cells([`${race.title}, ${new Date(race.start * 1000).toLocaleDateString([], DAY)}`,
      ...names.map(n => { const s = scores[n]; return !s ? '–' : `${Math.round(s.rating)}${s.place ? ` · P${s.place}${s.estimated ? '*' : ''}` : ''}`; })])))));
  $('rank-note').textContent = scored.some(r => Object.values(r.scores).some(s => s.estimated))
    ? '* The place was worked out from laps completed and time since the start, because older versions did not save it.' : '';
}
document.addEventListener('keydown', e => { if (e.key === 'Escape') hideProfile(); });
window.addEventListener('scroll', hideProfile, { passive: true });
$('rank-parts').replaceChildren(table(['Quality', 'Weight', 'How it is scored, 0 to 100'], PARTS.map(p => el('tr', {}, ...cells([p.name, `${p.max}%`, p.how])))));

function renderDrivers() {
  const names = allDrivers();
  $('analytics').hidden = !names.length;
  $('no-drivers').hidden = !!names.length;
  if (!names.length) return;
  renderRanks();
  options('a-driver', names);
  const driver = $('a-driver').value;
  renderTiles(driver);

  // the track they drove last comes first
  options('a-track', laps.filter(m => m.driver === driver).sort((a, b) => (a.id < b.id ? 1 : -1)).map(trackTitle));
  const title = $('a-track').value;
  const here = laps.filter(m => trackTitle(m) === title);
  options('a-other', bestLaps(here).map(m => m.driver).filter(d => d !== driver));      // quickest first
  $('other-row').hidden = !$('a-other').value;
  renderRanking(driver, here);
  renderSessions(driver, title);
  renderDuel(driver, $('a-other').value, here);
}
for (const id of ['a-driver', 'a-track', 'a-other']) $(id).addEventListener('change', renderDrivers);
