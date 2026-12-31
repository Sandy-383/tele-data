'use strict';
/* Championships page. The standings come from championshipTable in ranking.js. */

let championships = { list: [], error: null };
let shownChampionship = null, championshipSignature = '';

async function loadChampionships() {
  const response = await fetch(`${API}/championships`);
  if (!response.ok) throw new Error();
  const fresh = await response.json();
  const changed = JSON.stringify(fresh) !== JSON.stringify(championships);
  championships = fresh;
  renderChampionships();
  if (changed && page === 'race') renderRace();
}

async function changeChampionship(wish) {
  const response = await send(`${API}/championships`, JSON.stringify(wish));
  const answer = await response.json();
  if (!response.ok) throw new Error(answer.error);
  championships = answer;
  renderChampionships();
}
const attempt = wish => changeChampionship(wish).catch(error => alert(`That did not work: ${error.message}`));

function renderChampionships() {
  const signature = JSON.stringify([championships, listed, shownChampionship]);
  if (page !== 'champs' || signature === championshipSignature) return;
  championshipSignature = signature;
  const { list, error } = championships;
  $('c-problem').textContent = error || '';
  $('c-start').disabled = !!error;
  $('c-none').hidden = !!list.length || !!error;
  $('c-pick').hidden = list.length < 2;
  $('c-body').hidden = !list.length;
  if (!list.length) return;
  // running ones first, newest first
  const order = [...list].sort((a, b) => !!a.end - !!b.end || b.start - a.start);
  const current = order.find(c => c.id === shownChampionship) || order[0];
  shownChampionship = current.id;
  $('c-list').replaceChildren(...order.map(c => el('option', { value: c.id, textContent: c.name + (c.end ? ' (ended)' : '') })));
  $('c-list').value = current.id;

  const { standings, races, unknown } = championshipTable(allRaces(), current);
  const counted = races.filter(r => !r.skipped);
  $('c-title').textContent = current.name;
  const day = s => new Date(s * 1000).toLocaleDateString([], DAY);
  $('c-about').textContent = [`${current.end ? `${day(current.start)} to ${day(current.end)}` : `Running since ${day(current.start)}`}`,
    `started by ${current.by}`, `${counted.length} race${counted.length === 1 ? '' : 's'}`,
    `${POINT_TABLES[current.points].join(', ')} points${current.bonus ? ', and 1 each for pole and fastest lap' : ''}`].join(' · ');

  $('c-board').hidden = $('c-more').hidden = !standings.length;
  if (standings.length) {
    const first = standings.filter(d => d.points === standings[0].points && d.wins === standings[0].wins);
    const title = current.end ? 'Champion' : 'Championship leader';
    showLeaders($('c-leader'), first.length > 1 ? `Joint ${title.toLowerCase()}` : title, first.slice(0, 2).map(d => ({ name: d.name, value: `${d.points} points` })));
    const driven = counted.flatMap(r => sessionLaps(r.race, 5)).sort((a, b) => (a.id < b.id ? 1 : -1));     // newest first
    $('c-rows').replaceChildren(...standings.map((d, i) => boardRow('li', i + 1, d.name, driven.find(m => m.driver === d.name)?.car || '', d.points)));
  }
  $('c-empty').hidden = !!standings.length;
  $('c-standings').replaceChildren(table(['', 'Driver', 'Points', 'Behind', 'Wins', 'Podiums', 'Races'], standings.map((d, i) => {
    const who = named(d.name, iconColour(d.name));
    return el('tr', {}, ...cells([i + 1, who, el('strong', { textContent: d.points }), i ? standings[0].points - d.points : '–', d.wins, d.podiums, d.races]));
  })));

  $('c-races-part').hidden = !races.length;
  const names = standings.map(d => d.name);
  $('c-races').replaceChildren(table(['Race', ...names, ''], [...races].reverse().map(({ race, results, skipped }) => {
    const open = el('button', { textContent: `${race.title}, ${day(race.start)}`, className: 'link' });
    open.addEventListener('click', () => openRace(race));
    const leave = el('button', { textContent: skipped ? 'Count it' : 'Leave out' });
    leave.addEventListener('click', () => {
      // a race is remembered by its laps; bringing it back must forget all of them
      const marked = race.laps.filter(m => current.skipped.includes(m.id));
      if (!skipped) attempt({ action: 'skip', id: current.id, lap: race.laps[0].id, on: true });
      else marked.reduce((before, m) => before.then(() => attempt({ action: 'skip', id: current.id, lap: m.id, on: false })), Promise.resolve());
    });
    return el('tr', { className: skipped ? 'skipped' : '' }, ...cells([open, ...names.map(n => {
      const r = results[n];
      return skipped ? 'left out' : !r ? '–' : `${r.points} · P${r.place}${r.estimated ? '*' : ''}${r.bonus.length ? ` (${r.bonus.join(', ')})` : ''}`;
    }), current.canEdit ? leave : '']));
  })));
  $('c-note').textContent = [
    counted.some(r => Object.values(r.results).some(x => x.estimated)) ? '* Worked out from laps completed and time since the start, because somebody had an older version of the program.' : '',
    unknown ? `${unknown} race${unknown > 1 ? 's' : ''} left out because the finishing order is not known.` : '',
    'A driver scores after completing at least half of the winner\'s laps.'].filter(Boolean).join(' ');

  $('c-buttons').hidden = !current.canEdit;
  $('c-end').textContent = current.end ? 'Continue it' : 'End championship';
}

$('c-list').addEventListener('change', () => { shownChampionship = $('c-list').value; renderChampionships(); });
$('c-end').addEventListener('click', () => {
  const current = championships.list.find(c => c.id === shownChampionship);
  if (current.end || confirm(`End ${current.name}? Later races will not count. You can continue it again.`)) {
    attempt({ action: current.end ? 'reopen' : 'end', id: current.id });
  }
});
$('c-delete').addEventListener('click', () => {
  const current = championships.list.find(c => c.id === shownChampionship);
  if (confirm(`Delete ${current.name}? The races and lap times stay.`)) attempt({ action: 'delete', id: current.id });
});

$('c-start').addEventListener('click', () => {
  $('c-error').textContent = '';
  $('c-name').value = '';
  const past = allRaces().filter(r => r.session === 5).sort((a, b) => b.start - a.start).slice(0, 30);
  $('c-from').replaceChildren(el('option', { value: '', textContent: 'The next race we drive' }),
    ...past.map(r => el('option', { value: r.start, textContent: `${r.title}, ${dateOf(r.start)}, ${timeOf(r.start)}` })));
  $('c-dialog').showModal();
});
$('c-cancel').addEventListener('click', () => $('c-dialog').close());
$('c-form').addEventListener('submit', async event => {
  event.preventDefault();
  $('c-error').textContent = '';
  const name = $('c-name').value.trim();
  // two minutes early, because a lap that uploads late can move the start of a race a little
  const start = $('c-from').value ? +$('c-from').value - 120 : null;
  try {
    const before = new Set(championships.list.map(c => c.id));
    await changeChampionship({ action: 'start', name, start, points: $('c-points').value, bonus: $('c-bonus').checked });
    shownChampionship = championships.list.find(c => !before.has(c.id))?.id ?? shownChampionship;
    $('c-dialog').close();
    renderChampionships();
  } catch (error) {
    $('c-error').textContent = error.message;
  }
});
