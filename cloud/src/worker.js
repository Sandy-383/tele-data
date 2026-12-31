// Stores laps in R2 and hands them back. Every request needs a driver key.
// Lap bodies stay gzipped and are never parsed here, to fit the free plan's CPU limit.
const MAX_BYTES = 3 * 1024 * 1024;
const LAP = /^\/api\/laps\/([0-9]{8}-[0-9]{6}-[0-9]{6})$/;
const TEXT = ['track', 'variation', 'car', 'carClass', 'compound', 'recorded', 'gameName'];
const NUMBERS = ['session', 'trackLength', 'lapTime', 'trackTemp'];
const OPTIONAL = ['lapNumber', 'endedAt', 'raceStart', 'position', 'finished'];

const json = (value, status = 200) => Response.json(value, { status, headers: { 'Cache-Control': 'no-store' } });

function driverFor(request, env) {
  const key = (request.headers.get('Authorization') || '').replace(/^Bearer /, '');
  let keys;
  try { keys = JSON.parse(env.DRIVER_KEYS || '{}'); } catch { return null; }
  return key && Object.hasOwn(keys, key) ? keys[key] : null;
}

function cleanMeta(header) {
  const bytes = Uint8Array.from(atob(header), c => c.charCodeAt(0));
  const raw = JSON.parse(new TextDecoder().decode(bytes));
  const meta = {};
  for (const k of TEXT) meta[k] = String(raw[k] ?? '').slice(0, 80);
  for (const k of NUMBERS) {
    if (!Number.isFinite(raw[k])) throw new Error(`bad ${k}`);
    meta[k] = raw[k];
  }
  if (!meta.track || !(meta.lapTime > 0)) throw new Error('missing track or lap time');
  for (const k of OPTIONAL) if (Number.isFinite(raw[k])) meta[k] = raw[k];
  meta.valid = raw.valid === true;
  meta.drsFitted = raw.drsFitted === true;
  meta.sectors = (Array.isArray(raw.sectors) ? raw.sectors : []).filter(Number.isFinite).slice(0, 5);
  return meta;
}

async function listLaps(env) {
  const laps = [];
  let cursor;
  do {
    const page = await env.LAPS.list({ prefix: 'laps/', include: ['customMetadata'], cursor });
    for (const object of page.objects) {
      try { laps.push(JSON.parse(object.customMetadata.meta)); } catch { /* not one of ours */ }
    }
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor);
  return laps;
}

export default {
  async fetch(request, env) {
    const driver = driverFor(request, env);
    if (!driver) return json({ error: 'unknown driver key' }, 401);
    const path = new URL(request.url).pathname;

    if (path === '/api/me' && request.method === 'GET') return json({ name: driver.name, admin: !!driver.admin });
    if (path === '/api/laps' && request.method === 'GET') return json(await listLaps(env));

    const match = path.match(LAP);
    if (!match) return json({ error: 'not found' }, 404);
    const id = match[1], name = `laps/${id}.json.gz`;

    if (request.method === 'GET') {
      const object = await env.LAPS.get(name);
      if (!object) return json({ error: 'not found' }, 404);
      return new Response(object.body, { headers: { 'Content-Type': 'application/gzip' } });
    }
    if (request.method === 'PUT') {
      const existing = await env.LAPS.head(name);
      if (existing) {
        const owner = JSON.parse(existing.customMetadata.meta).driver;
        return owner === driver.name ? json({ ok: true }) : json({ error: 'id already used' }, 409);
      }
      let meta;
      try { meta = cleanMeta(request.headers.get('X-Lap-Meta')); } catch (e) { return json({ error: e.message }, 400); }
      const body = await request.arrayBuffer();
      if (!body.byteLength || body.byteLength > MAX_BYTES) return json({ error: 'bad size' }, 413);
      // The name comes from the key, so nobody can upload as somebody else.
      Object.assign(meta, { id, driver: driver.name });
      await env.LAPS.put(name, body, { customMetadata: { meta: JSON.stringify(meta) } });
      return json({ ok: true }, 201);
    }
    if (request.method === 'DELETE') return json({ error: 'saved laps cannot be deleted' }, 403);
    return json({ error: 'method not allowed' }, 405);
  },
};
