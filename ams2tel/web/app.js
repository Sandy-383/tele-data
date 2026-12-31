'use strict';
const COLOURS = ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181'];
const SESSIONS = { 1: 'Practice', 2: 'Test', 3: 'Qualifying', 5: 'Race' };
const PANELS = [
  { key: 'speed', name: 'Speed (km/h)', height: 260 },
  { key: 'delta', name: 'Delta to fastest (s)', height: 130, digits: 3 },
  { key: 'throttle', name: 'Throttle (%)', height: 130, range: [0, 100] },
  { key: 'brake', name: 'Brake (%)', height: 110, range: [0, 100] },
  { key: 'rpm', name: 'RPM', height: 130 },
  { key: 'gear', name: 'Gear', height: 110, step: true },
  { key: 'steer', name: 'Steering (-1 left, 1 right)', height: 110, digits: 2 },
  { key: 'drs', name: 'DRS (1 = open)', height: 70, range: [0, 1], step: true, onlyIf: m => m.drsFitted },
];
const PAD = { left: 46, right: 24, top: 6, bottom: 18 };
const $ = id => document.getElementById(id);
const site = document.body.classList.contains('site');   // the website, not the program
const API = site ? '/site' : '/api';

let corners = [];                // numbered corners of the track on screen
let raceLap = null;               // a lap of the race on screen; race ids can change as laps arrive
let raceTab = 'session';          // 'session' or 'telemetry'
let raceSession = 5;              // which of the race's sessions is shown
const hiddenDrivers = new Set();
let laps = [];                    // metadata of every saved lap
const selected = new Map();       // id -> {meta, data, colour}
let view = [0, 1];                // visible distance range
let cursor = null;                // distance under the crosshair
let playTime = 0, playing = false, lastFrame = 0, drag = null, panels = [];

const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const lapTime = s => `${Math.floor(s / 60)}:${(s % 60).toFixed(3).padStart(6, '0')}`;
const lapName = m => (!m.event ? '' : `${m.event.session === 3 ? 'Qualifying lap' : 'Lap'} ${m.event.lap}`);
const groupKey = m => [m.track, m.variation].join(' · ');
const chosen = () => [...selected.values()];
const fastest = () => chosen().reduce((a, b) => (b.meta.lapTime < a.meta.lapTime ? b : a));
const trackLength = () => Math.max(...chosen().map(l => l.meta.trackLength));

/* During a shift the game reports neutral for about 0.1 s, then sometimes a
   wrong gear for a single frame. Show the previous gear until it settles. */
function holdGear({ gear, t }) {
  let held = gear[0];
  for (let i = 0; i < gear.length;) {
    let end = i + 1;
    while (end < gear.length && gear[end] === gear[i]) end++;
    const lasted = t[Math.min(end, gear.length - 1)] - t[i];
    if (lasted < (gear[i] === 0 ? 0.3 : 0.05)) gear.fill(held, i, end);
    else held = gear[i];
    i = end;
  }
}

/* When the game freezes for a moment, one frame can have the new distance with the
   old time. Drop such frames, or the car appears to jump ahead. */
function dropStaleFrames(data) {
  const { d, t, speed } = data;
  const keep = [0];
  for (let i = 1; i < d.length; i++) {
    const last = keep[keep.length - 1];
    const metres = d[i] - d[last], expected = metres / Math.max(1, (speed[i] + speed[last]) / 7.2);
    if (metres > 15 && t[i] - t[last] < 0.4 * expected && i < d.length - 1) continue;
    keep.push(i);
  }
  if (keep.length === d.length || keep.length < 0.98 * d.length) return;
  for (const name of Object.keys(data)) data[name] = keep.map(i => data[name][i]);
}

/* Do the lines a-b and c-d cross? */
function crosses(a, b, c, d) {
  const side = (p, q, r) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
  return side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0;
}

/* Where to write each corner number: outside the bend if there is room, otherwise
   wherever is clearest of the track and of the other numbers. All in pixels. */
function placeNumbers(path, spots, distance) {
  const placed = [];
  for (const { x, y, ox, oy } of spots) {
    let best = null, bestRoom = -1;
    for (const [reach, turn] of [[1, 0], [1, 0.6], [1, -0.6], [1, Math.PI], [1, 2.5], [1, -2.5], [1.5, 0], [1.5, Math.PI], [1, 1.2], [1, -1.2]]) {
      const cx = x + distance * reach * (ox * Math.cos(turn) - oy * Math.sin(turn));
      const cy = y + distance * reach * (ox * Math.sin(turn) + oy * Math.cos(turn));
      let track = Math.min(...path.map(q => Math.hypot(q[0] - cx, q[1] - cy)));
      // with another piece of track in between, it would look like that piece's number
      const from = [x + (cx - x) * 0.35, y + (cy - y) * 0.35];
      if (path.some((q, k) => k && crosses(from, [cx, cy], path[k - 1], q))) track *= 0.3;
      const others = Math.min(Infinity, ...placed.map(q => Math.hypot(q[0] - cx, q[1] - cy) * 0.7));
      const room = Math.min(track, others);
      if (room > bestRoom + 0.5) { best = [cx, cy]; bestRoom = room; }
      if (room >= distance * 0.85) break;
    }
    placed.push(best);
  }
  return placed;
}

/* Value of `ys` at position x, where xs is increasing. */
function at(xs, ys, x, step) {
  let lo = 0, hi = xs.length - 1;
  if (x <= xs[0]) return ys[0];
  if (x >= xs[hi]) return ys[hi];
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (xs[mid] <= x) lo = mid; else hi = mid;
  }
  return step ? ys[lo] : ys[lo] + (ys[hi] - ys[lo]) * (x - xs[lo]) / (xs[hi] - xs[lo]);
}

function computeDeltas() {
  if (!selected.size) return;
  const ref = fastest().data;
  for (const lap of chosen()) {
    lap.data.delta = lap.data.d.map((d, i) => lap.data.t[i] - at(ref.d, ref.t, d));
  }
}

/* ---------- lap list ---------- */
/* Refill a dropdown, keeping the choice if it still exists. */
function options(id, values, all) {
  const select = $(id), previous = select.value;
  const list = [...new Set(values)];
  const items = list.map(v => el('option', { value: v, textContent: v }));
  if (all) items.unshift(el('option', { value: '', textContent: all }));
  select.replaceChildren(...items);
  select.value = list.includes(previous) ? previous : all ? '' : list[0] ?? '';
}

/* ---------- races ---------- */
let page = 'home';                // 'home' (race cards), 'race' (one of them), 'drivers' (analytics.js) or 'champs' (championship.js)
const currentRace = () => {
  const card = laps.find(m => m.id === raceLap)?.event?.card;
  return card && allRaces().find(r => r.id === card);
};
const trackName = m => [m.track, m.variation].map(t => t.replace(/_/g, ' ')).filter((t, i, all) => t && (i === 0 || t !== all[0]));
/* "Spielberg", "Spielberg Modern" -> "Spielberg Modern" */
const fullTitle = m => {
  const [track, layout] = trackName(m);
  return !layout ? track : layout.toLowerCase().startsWith(track.toLowerCase()) ? layout : `${track} ${layout}`;
};
/* The game calls today's layouts "Monza 2020", which reads like the date of the race. Titles leave
   that year out, unless two layouts would then have the same name. */
const withoutYear = title => title.replace(/ 20\d\d$/, '');
let titles = new Map(), titlesOf = null;
const trackTitle = m => {
  if (titlesOf !== laps) {
    titlesOf = laps;
    const all = [...new Set(laps.map(fullTitle))];
    titles = new Map(all.map(t => [t, all.some(o => o !== t && withoutYear(o) === withoutYear(t)) ? t : withoutYear(t)]));
  }
  return titles.get(fullTitle(m)) ?? fullTitle(m);
};
const dateOf = start => new Date(start * 1000).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'long', year: 'numeric' });
const timeOf = start => new Date(start * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

/* One entry per card: a race with its qualifying, or a session on its own. */
function allRaces() {
  const races = new Map();
  for (const m of laps) {
    if (!m.event) continue;
    const id = m.event.card;
    if (!races.has(id)) races.set(id, { id, title: trackTitle(m), laps: [] });
    races.get(id).laps.push(m);
  }
  for (const r of races.values()) {
    r.sessions = [...new Set(r.laps.map(m => m.event.session))].sort((a, b) => b - a);   // the race first
    r.session = r.sessions[0];
    r.start = Math.min(...r.laps.filter(m => m.event.session === r.session).map(m => m.event.start));
    r.drivers = [...new Set(r.laps.map(m => m.driver))].sort((a, b) => a.localeCompare(b));
  }
  return [...races.values()];
}
const sessionLaps = (race, session) => race.laps.filter(m => m.event.session === session);
const driverColour = (race, driver) => COLOURS[race.drivers.indexOf(driver)] || '#a5a49c';

/* One quickest lap per driver, quickest first. A valid lap beats an invalid one. */
function bestLaps(list) {
  const best = {};
  for (const m of list) {
    const b = best[m.driver];
    if (!b || (m.valid === b.valid ? m.lapTime < b.lapTime : m.valid)) best[m.driver] = m;
  }
  return Object.values(best).sort((x, y) => y.valid - x.valid || x.lapTime - y.lapTime);
}

const tracks = new Map();         // track -> promise of {outline, corners}, shared by all its cards
function trackInfo(lap) {
  const key = groupKey(lap);
  if (!tracks.has(key)) {
    tracks.set(key, fetch(`${API}/track/${lap.id}`)
      .then(r => { if (!r.ok) throw new Error(); return r.json(); })
      .catch(() => { tracks.delete(key); return null; }));
  }
  return tracks.get(key);
}

async function drawOutline(svg, race) {
  const info = await trackInfo(race.laps[0]);
  if (!info) return;              // the card still works without a picture
  const xs = info.outline.map(q => q[0]), ys = info.outline.map(q => -q[1]);
  const x = Math.min(...xs), y = Math.min(...ys);
  svg.setAttribute('viewBox', `${x} ${y} ${Math.max(...xs) - x || 1} ${Math.max(...ys) - y || 1}`);
  const line = document.createElementNS(svg.namespaceURI, 'polyline');
  line.setAttribute('points', [...info.outline, info.outline[0]].map(q => `${q[0]},${-q[1]}`).join(' '));
  svg.replaceChildren(line);
}

function raceCard(race) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('aria-hidden', 'true');
  drawOutline(svg, race);
  const main = sessionLaps(race, race.session);
  const n = new Set(main.map(m => m.driver)).size, count = main.length;
  const pole = race.session === 5 && bestLaps(sessionLaps(race, 3))[0];
  const card = el('button', { className: 'race', title: race.drivers.join(', ') });
  const drivers = race.drivers.filter(d => main.some(m => m.driver === d));
  card.append(svg, el('div', { className: 'text' },
    el('div', { className: 'name', textContent: race.title }),
    el('small', { textContent: `${dateOf(race.start)}, ${timeOf(race.start)}` }),
    el('small', { textContent: `${SESSIONS[race.session]} · ${n} driver${n > 1 ? 's' : ''} · ${count} lap${count > 1 ? 's' : ''}` }),
    ...(pole ? [el('small', { textContent: `Qualifying: ${pole.driver} ${lapTime(pole.lapTime)}` })] : []),
    el('div', { className: 'faces' }, ...drivers.map(d => face(d, driverColour(race, d))))));
  card.addEventListener('click', () => openRace(race));
  return card;
}

function renderGallery() {
  const races = allRaces();
  const names = [...new Set(races.map(r => r.title))].sort();
  options('track', names, 'All tracks');
  const shown = races.filter(r => !$('track').value || r.title === $('track').value);
  const newest = (a, b) => b.start - a.start;
  const sort = $('sort').value;
  shown.sort({
    new: newest,
    old: (a, b) => a.start - b.start,
    track: (a, b) => a.title.localeCompare(b.title) || newest(a, b),
    drivers: (a, b) => b.drivers.length - a.drivers.length || newest(a, b),
  }[sort]);
  if (!shown.length) {
    $('races').replaceChildren(el('p', { className: 'hint', textContent: races.length
      ? 'No races on this track.'
      : 'No races yet. They appear here after someone finishes a lap in a race, qualifying or practice.' }));
    return;
  }
  // Headings follow the sort: a month for dates, the track for names.
  const heading = r => sort === 'track' ? r.title
    : sort === 'drivers' ? `${r.drivers.length} driver${r.drivers.length > 1 ? 's' : ''}`
      : new Date(r.start * 1000).toLocaleDateString([], { month: 'long', year: 'numeric' });
  const nodes = [];
  let last = null;
  for (const race of shown) {
    if (heading(race) !== last) {
      last = heading(race);
      nodes.push(el('h3', { textContent: last }), el('div', { className: 'grid' }));
    }
    nodes[nodes.length - 1].append(raceCard(race));
  }
  $('races').replaceChildren(...nodes);
}

/* ---------- session view ---------- */
const svgEl = (tag, attributes = {}, text = '') => {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.textContent = text;
  return node;
};
const swatchOf = colour => {
  const swatch = el('span', { className: 'swatch' });
  swatch.style.background = colour;
  return swatch;
};
const full = m => !selected.has(m.id) && selected.size >= COLOURS.length;
const aboutLap = m => [m.compound, m.valid ? '' : 'invalid lap', m.shared ? '' : 'on this PC only'].filter(Boolean).join(' · ');

function renderRace() {
  const race = currentRace();
  if (!race) return;
  if (!race.sessions.includes(raceSession)) raceSession = race.session;
  const focused = document.activeElement?.dataset.key;
  $('race-title').textContent = race.title;
  const layout = fullTitle(race.laps[0]);
  $('race-date').textContent = `${SESSIONS[race.session]} started ${dateOf(race.start)}, ${timeOf(race.start)}`
    + (layout === race.title ? '' : ` · ${layout.slice(race.title.length + 1)} track layout`);
  $('tab-session').setAttribute('aria-pressed', raceTab === 'session');
  $('tab-telemetry').setAttribute('aria-pressed', raceTab === 'telemetry');
  $('picked').textContent = selected.size ? `${selected.size} lap${selected.size > 1 ? 's' : ''}` : '';

  $('sessions').hidden = race.sessions.length < 2;
  $('sessions').replaceChildren(...[...race.sessions].reverse().map(session => {
    const button = el('button', { textContent: SESSIONS[session] });
    button.dataset.key = `session ${session}`;
    button.setAttribute('aria-pressed', session === raceSession);
    button.addEventListener('click', () => { raceSession = session; renderRace(); });
    return button;
  }));

  const all = sessionLaps(race, raceSession);
  const present = race.drivers.filter(d => all.some(m => m.driver === d));
  $('drivers').replaceChildren(...present.map(driver => {
    const button = el('button', {}, named(driver, driverColour(race, driver)));
    button.dataset.key = `driver ${driver}`;
    button.setAttribute('aria-pressed', !hiddenDrivers.has(driver));
    button.addEventListener('click', () => {
      if (!hiddenDrivers.delete(driver)) hiddenDrivers.add(driver);
      renderRace();
    });
    return button;
  }));

  const drivers = present.filter(d => !hiddenDrivers.has(d));
  const list = all.filter(m => drivers.includes(m.driver));
  $('compare-best').disabled = !list.length;
  const quickest = bestLaps(all.filter(m => m.valid))[0];       // of everybody, also when some are switched off
  renderPoster(race, all, quickest);
  renderPace(race, drivers, list, quickest);
  renderTimes(race, drivers, list, quickest);
  renderResults(race, list, quickest);
  if (raceTab === 'telemetry' && document.activeElement !== $('pick-lap') && document.activeElement !== $('pick-driver')) renderPicker();
  if (focused) document.querySelector(`#race [data-key="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
}

/* Choosing laps without leaving the Telemetry tab. */
function renderPicker() {
  const race = currentRace();
  $('picker').hidden = page !== 'race';
  if (!race) return;
  options('pick-driver', race.drivers);
  const mine = race.laps.filter(m => m.driver === $('pick-driver').value);
  const previous = $('pick-lap').value;
  const free = mine.filter(m => !selected.has(m.id));
  $('pick-lap').replaceChildren(...race.sessions.map(session => {
    const group = sessionLaps({ laps: mine }, session).sort((a, b) => a.event.lap - b.event.lap || (a.id < b.id ? -1 : 1));
    const best = bestLaps(group)[0];
    return el('optgroup', { label: SESSIONS[session] }, ...group.map(m => el('option', {
      value: m.id, disabled: selected.has(m.id),
      textContent: [`${lapName(m)}: ${lapTime(m.lapTime)}`, m.valid ? '' : 'invalid', m === best ? 'best' : '',
        selected.has(m.id) ? 'added' : ''].filter(Boolean).join(' · '),
    })));
  }).filter(group => group.children.length));
  // keep the choice; after adding it, offer that driver's next lap
  const start = mine.find(m => m.id === previous);
  const after = start && free.filter(m => m.event.session === start.event.session && m.event.lap > start.event.lap)
    .sort((a, b) => a.event.lap - b.event.lap)[0];
  const firstSession = race.sessions.find(s => free.some(m => m.event.session === s));
  const next = free.find(m => m.id === previous) || after || bestLaps(sessionLaps({ laps: free }, firstSession))[0];
  $('pick-lap').value = next?.id ?? '';
  const isFull = selected.size >= COLOURS.length;
  $('pick-add').disabled = !next || isFull;
  $('pick-hint').textContent = isFull ? 'That is 5 laps. Remove one to add another.'
    : !next ? 'All of this driver\'s laps are added.' : 'Up to 5 laps, from any drivers.';
}

/* The result with photos of the first three: places and points for a race, quickest laps for anything else. */
function renderPoster(race, all, quickest) {
  const best = bestLaps(all), result = raceSession === 5 ? raceResult(race, allRaces(), championships.list) : null;
  const order = result ? result.order.map(r => ({ ...r, lap: best.find(m => m.driver === r.name) }))
    : best.filter(m => m.valid).map((m, i) => ({ name: m.driver, place: i + 1, lap: m }));
  $('poster').hidden = !order.length;
  const start = Math.min(...all.map(m => m.event.start));
  const signature = JSON.stringify([race.id, raceSession, start, race.title, result, order.map(d => [d.name, d.lap.id, driverColour(race, d.name)]), quickest?.id]);
  if ($('poster').dataset.shows === signature) return;    // keeps the photos from blinking
  $('poster').dataset.shows = signature;
  const value = d => (result ? el('span', { className: 'value' }, String(d.points), el('small', { textContent: d.points === 1 ? 'pt' : 'pts' }))
    : el('span', { className: `value time${d.lap === quickest ? ' purple' : ''}`, textContent: lapTime(d.lap.lapTime) }));
  const panels = order.slice(0, 3).map(d => {
    const photo = el('div', { className: 'photo' });
    photo.dataset.name = d.name;
    const panel = el('figure', { className: `panel place-${d.place}` }, el('span', { className: 'position', textContent: d.place }), photo, value(d),
      el('figcaption', { textContent: d.name }));
    panel.style.setProperty('--driver', driverColour(race, d.name));
    fillLeader(photo);
    return panel;
  });
  const others = order.slice(3).map(d => el('li', {}, el('span', { className: 'place', textContent: d.place }),
    face(d.name, driverColour(race, d.name)), el('span', { className: 'name', textContent: d.name }), el('span', { className: 'car', textContent: d.lap.car }), value(d)));
  const lines = [];
  if (result && quickest) lines.push(el('p', { className: 'fastest' }, el('span', { className: 'purple', textContent: 'Fastest lap' }),
    ` ${quickest.driver} · ${lapTime(quickest.lapTime)} · ${lapName(quickest)}`));
  if (result) lines.push(el('p', { className: 'hint', textContent: (result.championship ? `Points for ${result.championship}.` : 'F1 points. This race is not part of a championship.')
    + (result.estimated ? ' The order was worked out from laps completed and time, because older versions did not save it.' : '') }));
  $('poster').replaceChildren(el('h3', { textContent: result ? 'Results' : 'Fastest' }),
    el('p', { className: 'which' }, el('strong', { textContent: result?.round ? `Round ${result.round}` : SESSIONS[raceSession] }), ` / ${race.title}`),
    el('p', { className: 'when', textContent: `${dateOf(start)} · ${timeOf(start)}` }),
    el('div', { className: 'panels' }, ...panels), ...(others.length ? [el('ol', { className: 'others' }, ...others)] : []), ...lines);
}

/* Lap time against lap number, one line per driver. */
function renderPace(race, drivers, list, quickest) {
  const svg = $('pace').querySelector('svg');
  $('tip').hidden = true;
  $('pace').hidden = !list.length;
  if (!list.length || raceTab !== 'session') return;
  const times = list.map(m => m.lapTime).sort((a, b) => a - b);
  const limit = times[(times.length - 1) >> 1] * 1.07;
  const slow = times.filter(t => t > limit).length;
  $('slow-row').hidden = !slow;
  $('slow-text').textContent = `Show ${slow} much slower lap${slow > 1 ? 's' : ''} (pit stops, spins)`;
  const shown = $('slow').checked ? list : list.filter(m => m.lapTime <= limit);

  const w = svg.clientWidth, h = svg.clientHeight, left = 52, right = 16, top = 10, bottom = 38;
  const last = Math.max(...list.map(m => m.event.lap)), first = Math.min(...list.map(m => m.event.lap));
  let lo = Math.min(...shown.map(m => m.lapTime)), hi = Math.max(...shown.map(m => m.lapTime));
  const room = Math.max(0.2, (hi - lo) * 0.08);
  lo -= room; hi += room;
  const X = n => (last === first ? (left + w - right) / 2 : left + 12 + (n - first) / (last - first) * (w - left - right - 24));
  const Y = t => top + (hi - t) / (hi - lo) * (h - top - bottom);
  const nodes = [];
  const step = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300].find(s => (hi - lo) / s <= 6) || 600;
  for (let i = Math.ceil(lo / step); i * step <= hi; i++) {
    const t = i * step, y = Y(t);
    nodes.push(svgEl('line', { class: 'grid-line', x1: left, x2: w - right, y1: y, y2: y }),
      svgEl('text', { x: left - 8, y: y + 4, 'text-anchor': 'end' }, step < 1 ? lapTime(t).slice(0, -2) : lapTime(t).slice(0, -4)));
  }
  const every = [1, 2, 5, 10, 20, 50, 100].find(s => (last - first) / s <= w / 45) || 200;
  for (let n = first; n <= last; n++) {
    if (n % every && last - first >= every) continue;
    nodes.push(svgEl('text', { x: X(n), y: h - bottom + 18, 'text-anchor': 'middle' }, n));
  }
  nodes.push(svgEl('text', { x: (left + w - right) / 2, y: h - 4, 'text-anchor': 'middle' }, 'Lap number'));

  const hits = [];
  for (const driver of drivers) {
    const colour = driverColour(race, driver);
    const mine = shown.filter(m => m.driver === driver).sort((a, b) => a.event.lap - b.event.lap || (a.id < b.id ? -1 : 1));
    nodes.push(svgEl('polyline', { class: 'pace-line', stroke: colour, points: mine.map(m => `${X(m.event.lap)},${Y(m.lapTime)}`).join(' ') }));
    for (const m of mine) {
      const x = X(m.event.lap), y = Y(m.lapTime), on = selected.has(m.id);
      const purple = m === quickest;
      nodes.push(svgEl('circle', { class: purple ? 'quickest' : '', cx: x, cy: y, r: purple ? 7 : on ? 6 : 4.5, fill: purple ? '#a855f7' : m.valid ? colour : '#1a1a19',
        stroke: on ? '#ffffff' : m.valid ? '#1a1a19' : colour, 'stroke-width': 2 }));
      const hit = svgEl('circle', { class: 'hit', cx: x, cy: y, r: 11 });
      hit.addEventListener('pointerenter', () => {
        $('tip').textContent = `${m.driver} · ${lapName(m)}\n${lapTime(m.lapTime)}${purple ? ' · fastest lap' : ''}\n${aboutLap(m)}`;
        $('tip').hidden = false;
        const half = $('tip').offsetWidth / 2;
        $('tip').style.left = Math.min(w - half, Math.max(half, x + 10)) + 'px';
        $('tip').style.top = Math.max($('tip').offsetHeight + 4, y + 8) + 'px';
      });
      hit.addEventListener('pointerleave', () => { $('tip').hidden = true; });
      hit.addEventListener('click', () => { if (!full(m)) toggle(m, !on); });
      hits.push(hit);
    }
  }
  svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
  svg.replaceChildren(...nodes, ...hits);
}

/* Every driver's time for lap 1, lap 2 and so on. */
function renderTimes(race, drivers, list, quickest) {
  $('times').hidden = !list.length;
  $('times-note').textContent = !list.length ? 'Choose a driver on the left.' : [
    list.some(m => m.event.estimated) ? 'Some laps came from an older version that did not save lap numbers, so their numbers are estimated.' : '',
    list.includes(quickest) ? 'Purple: the fastest lap of the session.' : '',
    list.some(m => !m.valid) ? 'Dashed: the game marked the lap invalid.' : '',
    'N/A: no full lap was recorded.'].filter(Boolean).join(' ');
  if (!list.length) return;
  const numbers = Array.from({ length: Math.max(...list.map(m => m.event.lap)) }, (_, i) => i + 1);
  const pill = m => {
    const lap = selected.get(m.id);
    const button = el('button', { className: m === quickest ? 'best' : m.valid ? '' : 'invalid', disabled: full(m),
      title: [aboutLap(m), m === quickest ? 'fastest lap' : ''].filter(Boolean).join(' · ') }, lapTime(m.lapTime));
    if (m.compound) button.append(el('span', { className: `tyre ${m.compound[0].toUpperCase()}`, textContent: m.compound[0].toUpperCase() }));
    button.dataset.key = m.id;
    button.setAttribute('aria-pressed', !!lap);
    button.setAttribute('aria-label', `${m.driver}, ${lapName(m)}, ${lapTime(m.lapTime)}, ${button.title}`);
    if (lap) button.style.setProperty('--lap', lap.colour);
    button.addEventListener('click', () => toggle(m, !selected.has(m.id)));
    return button;
  };
  const rows = drivers.map(driver => el('tr', {}, el('th', {}, named(driver, driverColour(race, driver))),
    ...numbers.map(n => {
      const found = list.filter(m => m.driver === driver && m.event.lap === n).sort((a, b) => (a.id < b.id ? -1 : 1));
      return found.length ? el('td', {}, ...found.map(pill)) : el('td', { className: 'none', textContent: 'N/A' });
    }), el('td')));
  $('times').replaceChildren(el('table', {},
    el('thead', {}, el('tr', {}, el('th', { textContent: 'Lap' }), ...numbers.map(n => el('th', { textContent: n })), el('th'))),
    el('tbody', {}, ...rows)));
}

function renderResults(race, list, quickest) {
  $('results').hidden = !list.length;
  const best = bestLaps(list);
  const row = (tag, cells) => el('tr', {}, ...cells.map(c => (c instanceof Node ? el(tag, {}, c) : el(tag, { textContent: c }))));
  $('results').replaceChildren(el('table', {},
    el('thead', {}, row('th', ['Driver', 'Car', raceSession === 3 ? 'Qualifying time' : 'Best lap', 'Gap', 'Laps recorded'])),
    el('tbody', {}, ...best.map(m => {
      const gap = m.lapTime - best[0].lapTime;
      return row('td', [named(m.driver, driverColour(race, m.driver)), m.car,
        m === quickest ? el('span', { className: 'purple', textContent: lapTime(m.lapTime) }) : lapTime(m.lapTime) + (m.valid ? '' : ' (invalid)'),
        m === best[0] ? 'fastest' : (gap < 0 ? '' : '+') + gap.toFixed(3) + 's', list.filter(l => l.driver === m.driver).length]);
    }))));
}

/* ---------- pages ---------- */
function show(where, tab = 'session') {
  page = where;
  raceTab = tab;
  const race = page === 'race';
  $('gallery').hidden = page !== 'home';
  $('drivers-page').hidden = page !== 'drivers';
  $('champs-page').hidden = page !== 'champs';
  $('menu-races').setAttribute('aria-pressed', page === 'home' || race);
  $('menu-champs').setAttribute('aria-pressed', page === 'champs');
  $('menu-drivers').setAttribute('aria-pressed', page === 'drivers');
  $('race').hidden = !race;
  $('session').hidden = tab !== 'session';
  document.querySelector('main').hidden = !race || tab === 'session';
  if (playing) $('play').click();
  if (page === 'home') renderGallery();
  if (page === 'drivers') renderDrivers();
  if (page === 'champs') { championshipSignature = ''; renderChampionships(); refreshChampionships(); }
  if (race) { renderRace(); refreshChampionships(); }
  renderPicker();
  draw();                         // charts have no size until they are on screen
}

function openRace(race, session = race.session) {
  raceLap = race.laps[0].id;
  raceSession = session;
  hiddenDrivers.clear();
  $('slow').checked = false;
  selected.clear();
  show('race');
  rebuild();
  window.scrollTo(0, 0);
}

let listed = '';
async function refreshChampionships() {
  if (page !== 'champs' && page !== 'race') return;       // a race shows its round and points
  try { await loadChampionships(); } catch { if (page === 'champs') $('c-problem').textContent = 'Could not load the championships. Trying again.'; }
}
async function refreshLaps() {
  refreshChampionships();
  loadPictures();
  const fresh = await (await fetch(`${API}/laps`)).json();
  const signature = JSON.stringify(fresh.map(l => [l.id, l.driver, l.shared, l.event]));
  if (signature === listed) return;
  listed = signature;
  laps = fresh;
  if (page === 'race' && !currentRace()) show('home');       // it is no longer listed
  else if (page === 'home') renderGallery();
  else if (page === 'drivers') renderDrivers();
  else if (page === 'champs') renderChampionships();
  else renderRace();
}

async function loadLap(meta) {
  const response = await fetch(`${API}/laps/${meta.id}`);
  const lap = await response.json();
  if (!response.ok) throw new Error(lap.error);
  holdGear(lap.data);
  dropStaleFrames(lap.data);
  return lap;
}

async function toggle(meta, on) {
  if (on) {
    let lap;
    try { lap = await loadLap(meta); } catch (error) { alert(`Could not open that lap: ${error.message}`); return renderRace(); }
    const race = currentRace();
    if (page !== 'race' || !race?.laps.some(m => m.id === meta.id)) return;      // they went elsewhere meanwhile
    const used = chosen().map(l => l.colour);
    if (selected.size >= COLOURS.length) return renderRace();
    // the driver's own colour, then one that is nobody's, then any free one
    const order = [driverColour(race, meta.driver), ...COLOURS.slice(race.drivers.length), ...COLOURS];
    lap.colour = order.find(c => COLOURS.includes(c) && !used.includes(c));
    selected.set(meta.id, lap);
  } else {
    selected.delete(meta.id);
  }
  rebuild();
}

/* ---------- viewer ---------- */
function rebuild() {
  if (page === 'race') { renderRace(); renderPicker(); }
  $('empty').hidden = selected.size > 0;
  $('content').hidden = selected.size === 0;
  playing = false;
  $('play').textContent = 'Play';
  if (!selected.size) return;
  computeDeltas();
  view = [0, trackLength()];
  cursor = null;
  playTime = 0;
  $('scrub').value = 0;

  const ref = fastest();
  const track = groupKey(ref.meta);
  corners = [];
  trackInfo(ref.meta).then(info => {
    if (!info || !selected.size || groupKey(fastest().meta) !== track) return;
    corners = info.corners;
    renderCorners();
    draw();
  });
  renderCorners();
  $('cards').replaceChildren(...chosen().map(lap => {
    const gap = lap === ref ? 'fastest' : `+${(lap.meta.lapTime - ref.meta.lapTime).toFixed(3)}s`;
    const title = named(lap.meta.driver || 'Driver', lap.colour, [lap.meta.driver || 'Driver', lapName(lap.meta), lap.meta.car].filter(Boolean).join(' · '));
    const drop = el('button', { className: 'drop', textContent: 'Remove', title: 'Take this lap out of the comparison. It stays saved.' });
    drop.setAttribute('aria-label', `Remove ${lap.meta.driver} ${lapName(lap.meta)} from the comparison`);
    drop.addEventListener('click', () => toggle(lap.meta, false));
    return el('div', { className: 'card' }, title,
      el('div', { className: 'time', textContent: lapTime(lap.meta.lapTime) }),
      el('div', { className: 'gap', textContent: gap + (lap.meta.valid ? '' : ' · invalid') }), drop);
  }));

  panels = PANELS.filter(p => !p.onlyIf || chosen().some(l => p.onlyIf(l.meta))).map(p => {
    const canvas = el('canvas');
    canvas.style.height = p.height + 'px';
    canvas.setAttribute('aria-label', p.name);
    const values = el('div', { className: 'values' });
    const panel = { ...p, canvas, values };
    canvas.addEventListener('pointerdown', e => {
      drag = { from: distanceAt(e), to: distanceAt(e) };
      canvas.setPointerCapture(e.pointerId);
    });
    canvas.addEventListener('pointermove', e => {
      cursor = distanceAt(e);
      if (drag) drag.to = cursor;
      draw();
    });
    canvas.addEventListener('pointerup', () => {
      if (drag && Math.abs(drag.to - drag.from) > 30) zoom([drag.from, drag.to].sort((a, b) => a - b));
      drag = null;
      draw();
    });
    canvas.addEventListener('pointerleave', () => { if (!drag && !playing) { cursor = null; draw(); } });
    canvas.addEventListener('dblclick', () => zoom([0, trackLength()]));
    panel.box = el('div', { className: 'chart' },
      el('div', { className: 'head' }, el('span', { textContent: p.name }), values), canvas);
    return panel;
  });
  $('charts').replaceChildren(...panels.map(p => p.box));
  zoom(view);
}

/* Every corner owns the track from halfway along the straight before it to halfway
   along the one after, so nothing between corners is left out. */
function zonesOf(list, length) {
  const half = i => (list[i].end + list[i + 1].start) / 2;
  return list.map((c, i) => ({ ...c, from: i ? half(i - 1) : 0, to: i < list.length - 1 ? half(i) : length }));
}

function renderCorners() {
  $('corners').hidden = !corners.length;
  if (!corners.length) return;
  const list = chosen(), zones = zonesOf(corners, trackLength());
  const cells = zones.map(z => {
    const times = list.map(({ data }) => at(data.d, data.t, z.to) - at(data.d, data.t, z.from));
    const slowest = list.map(({ data }) => {
      let low = Infinity;
      data.d.forEach((d, i) => { if (d >= z.start && d <= z.end) low = Math.min(low, data.speed[i]); });
      return low;
    });
    return { times, slowest, best: Math.min(...times) };
  });
  const head = el('tr', {}, el('th', { textContent: 'Turn' }), ...zones.map(z => {
    const button = el('button', { textContent: z.n, title: `Zoom the charts to turn ${z.n} (${z.side})` });
    button.addEventListener('click', () => zoom([Math.max(0, z.start - 150), Math.min(trackLength(), z.end + 120)]));
    return el('th', {}, button);
  }));
  const rows = list.map((lap, i) => {
    return el('tr', {}, el('th', {}, named(lap.meta.driver, lap.colour, `${lap.meta.driver} ${lapName(lap.meta)} ${lapTime(lap.meta.lapTime)}`)), ...cells.map(c => {
      const best = c.times[i] === c.best;
      return el('td', { className: best && list.length > 1 ? 'best' : '' },
        list.length === 1 ? c.times[i].toFixed(2) + 's' : best ? 'best' : '+' + (c.times[i] - c.best).toFixed(2),
        el('small', { textContent: Number.isFinite(c.slowest[i]) ? `${Math.round(c.slowest[i])} km/h` : '' }));
    }));
  });
  $('corners').replaceChildren(
    el('p', { textContent: (list.length > 1 ? 'Seconds lost to the quickest lap in each corner' : 'Seconds spent in each corner')
      + ', with the lowest speed below. Each includes half the straight before and after. Click a number to zoom in.' }),
    el('table', {}, el('thead', {}, head), el('tbody', {}, ...rows)));
}

function whereIs(d) {
  if (d === null || !corners.length) return '';
  const inside = corners.find(c => d >= c.start && d <= c.end);
  if (inside) return `Turn ${inside.n}`;
  const next = corners.find(c => c.start > d);
  return `Before turn ${(next || corners[0]).n}`;
}

function zoom(range) {
  view = range;
  $('reset').hidden = view[0] <= 0 && view[1] >= trackLength();
  draw();
}

function distanceAt(event) {
  const box = event.target.getBoundingClientRect();
  const f = (event.clientX - box.left - PAD.left) / (box.width - PAD.left - PAD.right);
  return view[0] + Math.min(1, Math.max(0, f)) * (view[1] - view[0]);
}

function context(canvas) {
  const scale = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (canvas.width !== Math.round(w * scale) || canvas.height !== Math.round(h * scale)) {
    canvas.width = Math.round(w * scale);
    canvas.height = Math.round(h * scale);
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(scale, 0, 0, scale, 0, 0);
  ctx.clearRect(0, 0, w, h);
  ctx.font = '11px system-ui, sans-serif';
  return { ctx, w, h };
}

function drawPanel(p) {
  const { ctx, w, h } = context(p.canvas);
  const [d0, d1] = view;
  let [lo, hi] = p.range || [Infinity, -Infinity];
  if (!p.range) {
    for (const { data } of chosen()) {
      data.d.forEach((d, i) => {
        if (d >= d0 && d <= d1) { lo = Math.min(lo, data[p.key][i]); hi = Math.max(hi, data[p.key][i]); }
      });
    }
    if (!(lo <= hi)) [lo, hi] = [0, 1];
    if (hi - lo < 0.1) { lo -= 0.05; hi += 0.05; }
  }
  const pad = (hi - lo) * 0.05;
  lo -= pad; hi += pad;
  const X = d => PAD.left + (d - d0) / (d1 - d0) * (w - PAD.left - PAD.right);
  const Y = v => PAD.top + (hi - v) / (hi - lo) * (h - PAD.top - PAD.bottom);
  const line = (x1, y1, x2, y2, colour) => {
    ctx.strokeStyle = colour; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
  };

  ctx.fillStyle = '#a5a49c';
  ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
  for (let i = 0; i <= 2; i++) {
    const v = lo + pad + (hi - lo - 2 * pad) * i / 2;
    line(PAD.left, Y(v), w - PAD.right, Y(v), '#2a2a28');
    ctx.fillText(v.toFixed(Math.abs(hi - lo) < 3 ? 2 : Math.abs(hi - lo) < 20 && !p.step ? 1 : 0), PAD.left - 6, Y(v));
  }
  ctx.textAlign = 'center'; ctx.textBaseline = 'alphabetic';
  let lastLabel = -Infinity;
  ctx.setLineDash([3, 4]);
  for (const c of corners) {
    if (c.apex < d0 || c.apex > d1) continue;
    line(X(c.apex), PAD.top, X(c.apex), h - PAD.bottom, '#4a4a45');
    if (X(c.apex) - lastLabel < 14) continue;       // no room for the number
    lastLabel = X(c.apex);
    ctx.fillText(c.n, lastLabel, h - 4);
  }
  ctx.setLineDash([]);
  fastest().meta.sectors.forEach((s, i) => {
    if (s > 50 && s > d0 && s < d1) {
      line(X(s), PAD.top, X(s), h - PAD.bottom, '#55554f');
      ctx.fillText(`S${i + 2}`, X(s) + 10, PAD.top + 9);
    }
  });

  ctx.save();
  ctx.beginPath();
  ctx.rect(PAD.left, 0, w - PAD.left - PAD.right, h - PAD.bottom);
  ctx.clip();
  for (const { data, colour } of chosen()) {
    ctx.strokeStyle = colour; ctx.lineWidth = 2; ctx.lineJoin = 'round';
    ctx.beginPath();
    data.d.forEach((d, i) => {
      const x = X(d), y = Y(data[p.key][i]);
      if (i === 0) ctx.moveTo(x, y);
      else {
        if (p.step) ctx.lineTo(x, Y(data[p.key][i - 1]));
        ctx.lineTo(x, y);
      }
    });
    ctx.stroke();
  }
  ctx.restore();

  if (drag) {
    ctx.fillStyle = 'rgba(255,255,255,0.08)';
    ctx.fillRect(X(Math.min(drag.from, drag.to)), PAD.top, Math.abs(X(drag.to) - X(drag.from)), h - PAD.top - PAD.bottom);
  }
  if (cursor !== null && cursor >= d0 && cursor <= d1) line(X(cursor), PAD.top, X(cursor), h - PAD.bottom, '#f2f2ee');

  p.values.replaceChildren(...(cursor === null ? [] : chosen().map(({ data, colour }) => {
    const swatch = el('span', { className: 'swatch' });
    swatch.style.background = colour;
    return el('span', {}, swatch, at(data.d, data[p.key], cursor, p.step).toFixed(p.digits || 0));
  })));
}

function drawMap() {
  const { ctx, w, h } = context($('map'));
  const ref = fastest().data;
  const minX = Math.min(...ref.x), maxX = Math.max(...ref.x);
  const minZ = Math.min(...ref.z), maxZ = Math.max(...ref.z);
  const k = Math.min((w - 48) / (maxX - minX || 1), (h - 48) / (maxZ - minZ || 1));
  const P = (x, z) => [w / 2 + (x - (minX + maxX) / 2) * k, h / 2 - (z - (minZ + maxZ) / 2) * k];

  // Split the track into short pieces and colour each by whoever was quickest through it.
  const pieces = 60, step = trackLength() / pieces;
  ctx.lineWidth = 7; ctx.lineCap = 'round';
  for (let n = 0; n < pieces; n++) {
    let best = null, bestTime = Infinity;
    for (const lap of chosen()) {
      const used = at(lap.data.d, lap.data.t, (n + 1) * step) - at(lap.data.d, lap.data.t, n * step);
      if (used < bestTime) { bestTime = used; best = lap; }
    }
    ctx.strokeStyle = selected.size > 1 ? best.colour : '#6b6a63';
    ctx.beginPath();
    for (let i = 0; i <= 8; i++) {
      const d = (n + i / 8) * step;
      ctx.lineTo(...P(at(ref.d, ref.x, d), at(ref.d, ref.z, d)));
    }
    ctx.stroke();
  }
  const [sx, sy] = P(ref.x[0], ref.z[0]);
  ctx.fillStyle = '#f2f2ee';
  ctx.fillText('Start', Math.min(sx + 8, w - 28), sy - 10);

  ctx.font = '600 12px system-ui, sans-serif';
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  const path = [];
  for (let i = 0; i < ref.x.length; i += Math.ceil(ref.x.length / 200)) path.push(P(ref.x[i], ref.z[i]));
  placeNumbers(path, corners.map(c => {
    const [x, y] = P(c.x, c.z);
    return { x, y, ox: c.ox, oy: -c.oz };
  }), 14).forEach(([x, y], i) => ctx.fillText(corners[i].n, x, y));

  for (const { data, colour } of chosen()) {
    let d = null;
    if (playing || playTime > 0) d = at(data.t, data.d, playTime);
    else if (cursor !== null) d = cursor;
    if (d === null) continue;
    ctx.beginPath();
    ctx.arc(...P(at(data.d, data.x, d), at(data.d, data.z, d)), 6, 0, 7);
    ctx.fillStyle = colour; ctx.fill();
    ctx.lineWidth = 2; ctx.strokeStyle = '#ffffff'; ctx.stroke();
  }
}

function draw() {
  if (!selected.size) return;
  panels.forEach(drawPanel);
  drawMap();
  $('clock').textContent = lapTime(playTime);
  $('where').textContent = whereIs(cursor);
}

/* ---------- playback ---------- */
const duration = () => Math.max(...chosen().map(l => l.meta.lapTime));
function seek(seconds) {
  playTime = Math.min(duration(), Math.max(0, seconds));
  $('scrub').value = 1000 * playTime / duration();
  const ref = fastest().data;
  cursor = at(ref.t, ref.d, playTime);
  draw();
}
function frame(now) {
  if (!playing) return;
  seek(playTime + (now - lastFrame) / 1000 * $('rate').value);
  lastFrame = now;
  if (playTime >= duration()) { playing = false; $('play').textContent = 'Play'; }
  else requestAnimationFrame(frame);
}
$('play').addEventListener('click', () => {
  playing = !playing;
  $('play').textContent = playing ? 'Pause' : 'Play';
  if (!playing) return;
  if (playTime >= duration()) playTime = 0;
  lastFrame = performance.now();
  requestAnimationFrame(frame);
});
$('restart').addEventListener('click', () => seek(0));
$('scrub').addEventListener('input', () => seek($('scrub').value / 1000 * duration()));
$('reset').addEventListener('click', () => zoom([0, trackLength()]));
$('compare-best').addEventListener('click', async () => {
  const best = bestLaps(sessionLaps(currentRace(), raceSession).filter(m => !hiddenDrivers.has(m.driver)));
  selected.clear();
  show('race', 'telemetry');
  for (const m of best.slice(0, COLOURS.length)) await toggle(m, true);
});
const leaveFor = where => () => { selected.clear(); raceLap = null; show(where); rebuild(); window.scrollTo(0, 0); };
for (const id of ['home', 'menu-races']) $(id).addEventListener('click', leaveFor('home'));
$('menu-drivers').addEventListener('click', leaveFor('drivers'));
$('menu-champs').addEventListener('click', leaveFor('champs'));
$('tab-session').addEventListener('click', () => show('race', 'session'));
$('tab-telemetry').addEventListener('click', () => show('race', 'telemetry'));
$('pick-driver').addEventListener('change', renderPicker);
$('picker').addEventListener('submit', event => {
  event.preventDefault();
  const lap = laps.find(m => m.id === $('pick-lap').value);
  if (lap && !selected.has(lap.id) && !full(lap)) toggle(lap, true);
});
$('slow').addEventListener('change', renderRace);
for (const id of ['track', 'sort']) $(id).addEventListener('change', renderGallery);

async function openSettings() {
  const values = await (await fetch('/api/settings')).json();
  $('gameName').value = values.gameName;
  $('server').value = values.server;
  $('key').value = '';
  $('key').placeholder = values.hasKey ? 'saved (leave blank to keep it)' : '';
  $('settings-error').textContent = '';
  $('settings').showModal();
}
$('open-settings').addEventListener('click', openSettings);
$('close-settings').addEventListener('click', () => $('settings').close());
$('settings-form').addEventListener('submit', async event => {
  event.preventDefault();
  const body = JSON.stringify({ gameName: $('gameName').value, server: $('server').value, key: $('key').value });
  const response = await fetch('/api/settings', { method: 'POST', headers: { 'X-Telemetry': '1' }, body });
  if (response.ok) $('settings').close();
  else $('settings-error').textContent = (await response.json()).error;
});
if (!site) fetch('/api/settings').then(r => r.json()).then(values => { if (!values.server) openSettings(); });

/* ---------- website sign-in ---------- */
let signed = null;
function signedIn(yes) {
  $('sign-in').hidden = yes;
  $('sign-out').hidden = $('menu').hidden = !yes;
  if (yes === signed) return;
  signed = yes;
  if (!yes) { championships = { list: [], error: null }; showPictures({ pictures: {}, suits: {}, me: null, error: null }); selected.clear(); laps = []; listed = ''; raceLap = null; }   // leave nothing on screen
  show('home');
  rebuild();
  if (!yes) { $('gallery').hidden = true; $('site-key').focus(); }
}
const send = (path, body) => fetch(path, { method: 'POST', headers: { 'X-Telemetry': '1' }, body });
$('sign-in').addEventListener('submit', async event => {
  event.preventDefault();
  $('sign-in-error').textContent = '';
  try {
    const response = await send('/site/login', JSON.stringify({ key: $('site-key').value }));
    if (!response.ok) { $('sign-in-error').textContent = (await response.json()).error; return; }
    $('site-key').value = '';
    await refreshSite();
  } catch {
    $('sign-in-error').textContent = 'The server laptop is not answering. Try again in a moment.';
  }
});
$('sign-out').addEventListener('click', async () => {
  try { await send('/site/logout'); await refreshSite(); } catch { $('status').textContent = 'Could not sign out. Try again.'; }
});
async function refreshSite() {
  const response = await fetch('/site/me');
  if (response.status === 401) { $('status').textContent = ''; return signedIn(false); }
  if (!response.ok) throw new Error();
  $('status').textContent = `Signed in as ${(await response.json()).name}`;
  signedIn(true);
  await refreshLaps();
}
if (site) {
  $('open-settings').hidden = true;
  $('gallery').hidden = $('menu').hidden = true;
}
window.addEventListener('resize', () => { draw(); if (page === 'race') renderRace(); else if (page === 'drivers') renderDrivers(); });

async function poll() {
  if (site) {
    try { await refreshSite(); } catch { $('status').textContent = 'The server laptop is not answering. Trying again.'; }
    return setTimeout(poll, 15000);
  }
  try {
    const status = await (await fetch('/api/status')).json();
    $('status').textContent = status.message + (status.saved ? ` · ${status.saved} saved this run` : '') + (status.note ? ` · ${status.note}` : '');
    $('sync').textContent = status.sync;
    await refreshLaps();
  } catch {
    $('status').textContent = 'The recorder has stopped. Close the program and open it again.';
  }
  setTimeout(poll, 1500);
}
poll();
