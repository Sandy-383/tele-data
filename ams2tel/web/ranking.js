'use strict';
/* The driver rating, 0 to 100. Everything here works on lap descriptions only and touches
   no screen, so tests/test_ranking.py can run it on its own.

   Six qualities are scored from 0 to 100 in every race, then averaged over the driver's
   races, so driving more races does not raise the rating. A driver is only compared with
   drivers in the same car class. A quality that cannot be measured is left out and the
   others count for more, so nobody loses points for something that was not recorded. */
const PARTS = [
  { key: 'pace', name: 'Race pace', max: 30, how: 'Typical race lap against the best typical lap. 5% slower or more scores 0.' },
  { key: 'qualifying', name: 'Qualifying', max: 20, how: 'Best qualifying lap against the fastest one. 5% slower or more scores 0.' },
  { key: 'steady', name: 'Consistency', max: 15, how: 'How close normal laps are to the typical lap. 2% apart or more scores 0.' },
  { key: 'finish', name: 'Race result', max: 15, how: 'Share of the group finished ahead of: first scores 100, last scores 0, however many raced.' },
  { key: 'fastest', name: 'Fastest lap', max: 10, how: 'Best race lap against the fastest race lap. 5% slower or more scores 0.' },
  { key: 'clean', name: 'Clean laps', max: 10, how: 'Share of race laps the game did not mark invalid.' },
];
/* One number from the six scores, by weight. */
function rate(parts) {
  const known = PARTS.filter(p => parts[p.key] !== null);
  return known.reduce((s, p) => s + p.max * parts[p.key], 0) / known.reduce((s, p) => s + p.max, 0);
}

const mean = list => list.reduce((a, b) => a + b, 0) / list.length;
const middle = list => {
  const s = [...list].sort((a, b) => a - b), n = s.length;
  return n % 2 ? s[n >> 1] : (s[n / 2 - 1] + s[n / 2]) / 2;
};

/* Laps at a normal pace: within 7% of the driver's best valid lap, so no pit stops or spins.
   Invalid laps count, or a driver with many would have no pace at all, but not ones so
   quick that they must be a shortcut. Lap 1 of a race is left out because of the start. */
function paceLaps(list) {
  const best = Math.min(...list.filter(m => m.valid).map(m => m.lapTime));
  return list.filter(m => m.lapTime <= best * 1.07 && m.lapTime >= best * (m.valid ? 1 : 0.97)
    && !(m.event?.session === 5 && m.event.lap === 1));
}
function pace(list) {
  const times = paceLaps(list).map(m => m.lapTime);
  if (times.length < 3) return { typical: null, spread: null };      // too few to judge
  const typical = middle(times);
  return { typical, spread: mean(times.map(t => Math.abs(t - typical))) };
}

/* Drivers in finishing order, or null if it cannot be known. */
function finishingOrder(drivers) {
  const last = drivers.map(({ name, race }) => {
    const m = race.reduce((a, b) => (b.event.lap > a.event.lap ? b : a));
    return { name, lap: m.event.lap, counted: m.event.estimated, position: m.position, finished: m.finished === 1,
      took: m.endedAt - m.raceStart, ended: m.endedAt };
  });
  if (last.every(d => d.position > 0)) {      // saved by the game: finishers first, then who got furthest
    last.sort((a, b) => b.finished - a.finished || (a.finished ? 0 : b.lap - a.lap) || a.position - b.position);
    return { order: last.map(d => d.name), estimated: false };
  }
  if (last.some(d => d.counted || !d.ended)) return null;
  // Older laps: most laps, then first over the line. Time since the start, because PC clocks differ.
  const key = last.every(d => Number.isFinite(d.took) && d.took < 1e6) ? 'took' : 'ended';
  last.sort((a, b) => b.lap - a.lap || a[key] - b[key]);
  return { order: last.map(d => d.name), estimated: true };
}

/* Scores of 0 to 100 per part, and the rating, of everybody in one race. */
function scoreRace(raceLaps, qualifyingLaps) {
  const all = {};
  for (const m of raceLaps) (all[m.driver] ??= []).push(m);
  const classes = {};
  for (const [name, race] of Object.entries(all)) {
    (classes[race[race.length - 1].carClass] ??= []).push({ name, race, ...pace(race) });
  }
  const best = list => Math.min(...list.filter(m => m.valid).map(m => m.lapTime));
  const limit = v => Math.min(100, Math.max(0, v));
  const near = (time, record) => (Number.isFinite(time) ? limit(100 * (1 - (time / record - 1) / 0.05)) : null);
  const result = {};
  for (const field of Object.values(classes)) {
    const counted = field.filter(d => d.typical !== null);
    if (counted.length < 2) continue;           // nobody to compare with
    const finish = finishingOrder(field);
    const topPace = Math.min(...counted.map(d => d.typical));
    const topLap = Math.min(...counted.map(d => best(d.race)));
    const grid = Object.fromEntries(field.map(d => [d.name, best(qualifyingLaps.filter(m => m.driver === d.name))]));
    const timed = Object.values(grid).filter(Number.isFinite);
    for (const d of counted) {
      const place = finish ? finish.order.indexOf(d.name) + 1 : null;
      const parts = {
        finish: place && 100 * (field.length - place) / (field.length - 1),
        pace: near(d.typical, topPace),
        fastest: near(best(d.race), topLap),
        qualifying: timed.length > 1 ? near(grid[d.name], Math.min(...timed)) : null,
        steady: limit(100 * (1 - d.spread / d.typical / 0.02)),
        clean: 100 * d.race.filter(m => m.valid).length / d.race.length,
      };
      result[d.name] = { parts, rating: rate(parts), place, estimated: !!finish?.estimated };
    }
  }
  return result;
}

/* races: [{id, laps}] with every lap's event. */
function rankDrivers(races) {
  const scored = races.map(race => ({ race,
    scores: scoreRace(race.laps.filter(m => m.event.session === 5), race.laps.filter(m => m.event.session === 3)) }))
    .filter(r => Object.keys(r.scores).length);
  const names = [...new Set(scored.flatMap(r => Object.keys(r.scores)))];
  const drivers = names.map(name => {
    const mine = scored.map(r => r.scores[name]).filter(Boolean);
    const parts = Object.fromEntries(PARTS.map(({ key }) => {
      const known = mine.map(r => r.parts[key]).filter(v => v !== null);
      return [key, known.length ? mean(known) : null];
    }));
    return { name, rating: rate(parts), races: mine.length, parts };
  });
  drivers.sort((a, b) => b.rating - a.rating || a.name.localeCompare(b.name));
  return { drivers, scored };
}

/* ---------- championships ---------- */
const POINT_TABLES = { f1: [25, 18, 15, 12, 10, 8, 6, 4, 2, 1], close: [10, 8, 6, 5, 4, 3, 2, 1] };

/* championship: {start, end, points, bonus, skipped: [lap ids]}. Races count by when they started. */
function championshipTable(allRacesList, championship) {
  const { start, end, points, bonus, skipped } = championship;
  const mine = allRacesList.filter(r => r.session === 5 && r.start >= start && (!end || r.start <= end)).sort((a, b) => a.start - b.start);
  const totals = {}, races = [];
  let unknown = 0;
  for (const race of mine) {
    const left = race.laps.some(m => skipped.includes(m.id));
    const all = {};
    for (const m of race.laps) if (m.event.session === 5) (all[m.driver] ??= []).push(m);
    const finish = finishingOrder(Object.entries(all).map(([name, laps]) => ({ name, race: laps })));
    if (!finish) { unknown += 1; continue; }
    const furthest = name => Math.max(...all[name].map(m => m.event.lap));
    const quickest = session => race.laps.filter(m => m.event.session === session && m.valid)
      .reduce((a, b) => (!a || b.lapTime < a.lapTime ? b : a), null)?.driver;
    const pole = bonus && quickest(3), fastest = bonus && quickest(5);
    const results = {};
    finish.order.forEach((name, i) => {
      const extra = [name === pole && 'pole', name === fastest && 'fastest lap'].filter(Boolean);
      const classified = furthest(name) >= furthest(finish.order[0]) / 2;
      results[name] = { place: i + 1, bonus: extra, estimated: finish.estimated,
        points: (classified && POINT_TABLES[points][i] || 0) + extra.length };
    });
    races.push({ race, results, skipped: left });
    if (left) continue;
    for (const [name, r] of Object.entries(results)) {
      const t = totals[name] ??= { name, points: 0, wins: 0, podiums: 0, races: 0, places: [] };
      t.points += r.points;
      t.races += 1;
      t.wins += r.place === 1;
      t.podiums += r.place <= 3;
      t.places[r.place] = (t.places[r.place] || 0) + 1;
    }
  }
  // equal points: most wins, then most second places, and so on
  const countback = (a, b) => {
    for (let p = 1; p < 65; p++) if ((a.places[p] || 0) !== (b.places[p] || 0)) return (b.places[p] || 0) - (a.places[p] || 0);
    return 0;
  };
  const standings = Object.values(totals).sort((a, b) => b.points - a.points || countback(a, b) || a.name.localeCompare(b.name));
  return { standings, races, unknown };
}

/* The result of one race with its points: from the championship it counts for, a running one
   first, or else plain F1 points. Null if the finishing order cannot be known. */
function raceResult(race, allRacesList, championships) {
  const found = championships.map(championship => {
    const rounds = championshipTable(allRacesList, championship).races.filter(r => !r.skipped);
    const at = rounds.findIndex(r => r.race.id === race.id);
    return at < 0 ? null : { championship, round: at + 1, results: rounds[at].results };
  }).filter(Boolean).sort((a, b) => !!a.championship.end - !!b.championship.end || b.championship.start - a.championship.start)[0];
  const results = found ? found.results
    : championshipTable([race], { start: 0, end: null, points: 'f1', bonus: false, skipped: [] }).races[0]?.results;
  if (!results) return null;
  const order = Object.entries(results).map(([name, r]) => ({ name, ...r })).sort((a, b) => a.place - b.place);
  return { order, estimated: order[0].estimated, round: found?.round || null, championship: found?.championship.name || null };
}
