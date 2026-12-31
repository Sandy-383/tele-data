'use strict';
/* Profile pictures: the round icon beside every driver's name, and choosing your own. */

let pictures = { pictures: {}, suits: {}, me: null, error: null };

function initials(name) {
  const words = name.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  return (words.length > 1 ? words[0][0] + words[1][0] : (words[0] || '?').slice(0, 2)).toUpperCase();
}
function fillIcon(icon) {
  const name = icon.dataset.name, id = pictures.pictures[name];
  if (icon.dataset.shows === (id || 'letters')) return;
  icon.dataset.shows = id || 'letters';
  const letters = initials(name);
  if (!id) return icon.replaceChildren(letters);
  const image = el('img', { src: `${API}/picture/${id}`, alt: '', draggable: false });
  image.addEventListener('error', () => {               // server out of reach: try again at the next refresh
    icon.replaceChildren(letters);
    icon.dataset.shows = '';
  });
  icon.replaceChildren(image);
}

function face(name, colour) {
  const icon = el('span', { className: 'icon small' });
  icon.setAttribute('aria-hidden', 'true');             // the name is always written beside it
  icon.dataset.name = name;
  icon.style.borderColor = colour;
  fillIcon(icon);
  return icon;
}
/* Icon and text that stay on one line. */
const named = (name, colour, text = name) => el('span', { className: 'named' }, face(name, colour), el('span', { textContent: text }));

/* ---------- leaderboard: a bar per driver, and the whole photo of whoever leads ---------- */
function boardRow(tag, place, name, detail, value) {
  const icon = face(name, iconColour(name));
  icon.className = 'icon square';
  const row = el(tag, { className: 'board-row' }, el('span', { className: 'place', textContent: place }),
    el('span', { className: 'strip' }, icon, el('span', { className: 'name', textContent: name }), el('small', { textContent: detail })),
    el('span', { className: 'score', textContent: value }));
  row.style.setProperty('--driver', iconColour(name));
  return row;
}

/* ---------- the background behind a photo, in the colours of the suit ---------- */
const rgbOf = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
const hexOf = rgb => '#' + rgb.map(v => Math.round(Math.min(255, Math.max(0, v))).toString(16).padStart(2, '0')).join('');
const mix = (hex, other, share) => hexOf(rgbOf(hex).map((v, i) => v * share + rgbOf(other)[i] * (1 - share)));
function hueOf([r, g, b]) {
  const top = Math.max(r, g, b), range = top - Math.min(r, g, b);
  if (!range) return 0;
  const h = top === r ? (g - b) / range : top === g ? 2 + (b - r) / range : 4 + (r - g) / range;
  return (h * 60 + 360) % 360;
}
const vivid = (hue, light) => {                          // a rich colour of that hue
  const f = n => { const k = (n + hue / 30) % 12; return light - 0.85 * Math.min(light, 1 - light) * Math.max(-1, Math.min(k - 3, 9 - k, 1)); };
  return hexOf([f(0), f(8), f(4)].map(v => v * 255));
};

/* The one or two main colours of the clothes in a photo, or null for a black, white or grey suit. */
function suitColours(image) {
  const w = 120, h = Math.max(1, Math.round(w * image.naturalHeight / image.naturalWidth));
  const ctx = el('canvas', { width: w, height: h }).getContext('2d');
  ctx.drawImage(image, 0, 0, w, h);
  const { data } = ctx.getImageData(0, 0, w, h);
  let first = h, last = 0, clear = 0;
  for (let i = 0; i < w * h; i++) {
    if (data[i * 4 + 3] < 200) { clear += 1; continue; }
    first = Math.min(first, i / w | 0);
    last = i / w | 0;
  }
  const cutout = clear > w * h * 0.05;
  const hues = new Float64Array(36), light = new Float64Array(36);
  let seen = 0;
  // below the head; with a real background behind the driver, only the middle
  for (let y = Math.round(first + (last - first) * 0.42); y <= last; y++) {
    for (let x = cutout ? 0 : w * 0.3 | 0; x < (cutout ? w : w * 0.7); x++) {
      const i = (y * w + x) * 4, rgb = [data[i], data[i + 1], data[i + 2]];
      if (data[i + 3] < 200) continue;
      seen += 1;
      const range = Math.max(...rgb) - Math.min(...rgb), hue = hueOf(rgb);
      if (range < 28 || (hue >= 5 && hue <= 42 && range < 140)) continue;      // grey, or skin
      hues[hue / 10 | 0] += range;
      light[hue / 10 | 0] += range * Math.max(...rgb);
    }
  }
  const around = n => [n + 35, n, n + 1].reduce((s, k) => s + hues[k % 36], 0);
  const order = [...hues.keys()].sort((a, b) => around(b) - around(a));
  const strength = n => around(n) / Math.max(1, seen);
  if (strength(order[0]) < 3) return null;
  const apart = (a, b) => Math.min(Math.abs(a - b), 36 - Math.abs(a - b));
  const second = order.find(n => apart(n, order[0]) >= 4 && strength(n) > Math.max(2.5, strength(order[0]) * 0.4));
  const colour = n => {
    const near = [n + 35, n, n + 1].map(k => k % 36), sum = near.reduce((s, k) => s + hues[k], 0);
    const x = near.reduce((s, k) => s + hues[k] * Math.cos((k * 10 + 5) * Math.PI / 180), 0);
    const y = near.reduce((s, k) => s + hues[k] * Math.sin((k * 10 + 5) * Math.PI / 180), 0);
    const bright = near.reduce((s, k) => s + light[k], 0) / sum / 255;
    return vivid((Math.atan2(y, x) * 180 / Math.PI + 360) % 360, Math.min(0.5, Math.max(0.3, bright * 0.55)));
  };
  if (second === undefined) return [colour(order[0]), mix(colour(order[0]), '#000000', 0.35)];
  // the cooler, darker colour on top and the warmer one below
  const warm = n => Math.cos((n * 10 - 15) * Math.PI / 180);
  return [order[0], second].sort((a, b) => warm(a) - warm(b)).map(colour);
}

/* For a black or white suit: the racing colours of the maker whose cars they drive most. */
const MAKERS = [[/mercedes|amg/i, '#00a796'], [/bmw/i, '#1c4fa8', '#d3203a'], [/mclaren/i, '#f07a00'], [/ferrari/i, '#d40000'], [/audi/i, '#c8102e'],
  [/lamborghini/i, '#7da30f'], [/porsche/i, '#b8923a'], [/aston/i, '#00665e'], [/alpine|renault/i, '#1f5fd0'], [/chevrolet|corvette|camaro/i, '#d9a400'],
  [/ford/i, '#1a4fa3'], [/nissan|toyota|honda|mitsubishi/i, '#c4122f'], [/cadillac/i, '#8c6d1f'], [/lotus/i, '#1f6b3a']];
function makerColours(name) {
  const count = {};
  for (const m of laps) if (m.driver === name) for (const [pattern, a, b] of MAKERS) if (pattern.test(m.car)) { (count[a] ??= { n: 0, a, b }).n += 1; break; }
  const top = Object.values(count).sort((x, y) => y.n - x.n)[0];
  return top ? [top.a, top.b || mix(top.a, '#000000', 0.35)] : ['#565b66', '#17181c'];
}

/* Where the driver is in a cut-out photo, so the empty edges can be trimmed. Null for an ordinary photo. */
function figureBox(image) {
  const w = 120, h = Math.max(1, Math.round(w * image.naturalHeight / image.naturalWidth));
  const ctx = el('canvas', { width: w, height: h }).getContext('2d');
  ctx.drawImage(image, 0, 0, w, h);
  const { data } = ctx.getImageData(0, 0, w, h);
  let left = w, right = -1, top = h, bottom = -1, clear = 0;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      if (data[(y * w + x) * 4 + 3] < 100) { clear += 1; continue; }
      left = Math.min(left, x); right = Math.max(right, x); top = Math.min(top, y); bottom = Math.max(bottom, y);
    }
  }
  if (clear < w * h * 0.05 || right < 0) return null;
  return `inset(${[top / h, (w - 1 - right) / w, (h - 1 - bottom) / h, left / w].map(v => (v * 100).toFixed(1) + '%').join(' ')})`;
}
function trim(image) {
  const box = figureBox(image);
  if (box) image.style.setProperty('--figure', box); else image.style.removeProperty('--figure');
  return !!box;
}

const suitOf = new Map();         // picture id -> colours of the photo, or null
const automatic = (name, id) => suitOf.get(id) || makerColours(name);
function paint(node, [a, b]) {
  const [r, g, blue] = rgbOf(a);
  node.style.setProperty('--suit', a);
  node.style.setProperty('--suit-end', b);
  node.style.setProperty('--suit-ink', (r * 299 + g * 587 + blue * 114) / 1000 > 105 ? '#101012' : '#ffffff');
}
function dress(photo) {
  const name = photo.dataset.name, id = pictures.pictures[name], box = photo.closest('.panel, .leader') || photo;
  if (id && (pictures.suits?.[name] || suitOf.has(id))) return paint(box, pictures.suits?.[name] || automatic(name, id));
  if (!id) for (const key of ['--suit', '--suit-end', '--suit-ink']) box.style.removeProperty(key);
}

function fillLeader(photo) {
  const name = photo.dataset.name, id = pictures.pictures[name];
  dress(photo);
  if (photo.dataset.shows === (id || 'letters')) return;
  photo.dataset.shows = id || 'letters';
  const letters = () => {
    const icon = el('span', { className: 'icon', textContent: initials(name) });
    icon.style.borderColor = iconColour(name);
    photo.replaceChildren(icon);
  };
  if (!id) return letters();
  const image = el('img', { src: `${API}/picture/${id}/full`, alt: `Photo of ${name}`, draggable: false });
  image.addEventListener('load', () => {
    image.style.setProperty('--shape', image.naturalWidth / image.naturalHeight);
    if (!suitOf.has(id)) suitOf.set(id, suitColours(image));
    photo.classList.toggle('cutout', trim(image));
    dress(photo);
  });
  image.addEventListener('error', () => { letters(); photo.dataset.shows = ''; });
  photo.replaceChildren(image);
}

/* leaders: [{name, value}], more than one when they are level. */
function showLeaders(box, title, leaders) {
  const signature = JSON.stringify([title, leaders, leaders.map(d => iconColour(d.name))]);
  if (box.dataset.shows === signature) return;          // keeps the photo from blinking at every refresh
  box.dataset.shows = signature;
  box.replaceChildren(...leaders.map(({ name, value }) => {
    const photo = el('div', { className: 'photo' });
    photo.dataset.name = name;
    fillLeader(photo);
    const leader = el('figure', { className: 'leader' }, photo, el('figcaption', {},
      el('small', { textContent: title }), el('strong', { textContent: name }), el('span', { textContent: value })));
    leader.style.setProperty('--driver', iconColour(name));
    return leader;
  }));
}

function showPictures(answer) {
  pictures = answer;
  document.querySelectorAll('.icon[data-name]').forEach(fillIcon);
  document.querySelectorAll('.photo[data-name]').forEach(fillLeader);
  const mine = $('my-picture');
  mine.hidden = !pictures.me;
  if (pictures.me && mine.dataset.me !== pictures.me) {
    mine.dataset.me = pictures.me;
    mine.replaceChildren(face(pictures.me, '#a5a49c'), 'My picture');
  }
}
async function loadPictures() {
  try {
    const response = await fetch(`${API}/pictures`);
    if (response.ok) showPictures(await response.json());
  } catch { /* the initials stay until the next refresh */ }
}

/* ---------- choosing one ---------- */
const SIDE = 256;
let photo = null, photoAt = [0, 0], photoDrag = null;
let suit = null, suitBefore = null;     // colours chosen by the driver; null: taken from the photo

function drawPhoto() {
  const canvas = $('p-canvas'), ctx = canvas.getContext('2d');
  ctx.fillStyle = '#2a2a28';
  ctx.fillRect(0, 0, SIDE, SIDE);
  if (!photo) return;
  const scale = SIDE / Math.min(photo.width, photo.height) * $('p-zoom').value;
  const w = photo.width * scale, h = photo.height * scale;
  // the picture always covers the whole circle
  photoAt = [Math.min((w - SIDE) / 2, Math.max((SIDE - w) / 2, photoAt[0])), Math.min((h - SIDE) / 2, Math.max((SIDE - h) / 2, photoAt[1]))];
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(photo, (SIDE - w) / 2 + photoAt[0], (SIDE - h) / 2 + photoAt[1], w, h);
}
function setPhoto(image) {
  photo = image;
  photoAt = [0, 0];
  $('p-zoom').value = 1;
  $('p-adjust').hidden = !image;
  drawPhoto();
  previewWhole();
}

/* The whole photo on its background, as the others will see it. */
function previewWhole() {
  const id = pictures.pictures[pictures.me];
  $('p-suit').hidden = !pictures.suits || !(photo || id);
  if ($('p-suit').hidden) return showSuit();
  const image = $('p-whole');
  image.onload = () => { trim(image); suitOf.set(photo ? 'new' : id, suitColours(image)); showSuit(); };
  const kind = photo && wholePhoto();
  image.src = photo ? `data:image/${kind.startsWith('UklGR') ? 'webp' : 'jpeg'};base64,${kind}` : `${API}/picture/${id}/full`;
}
function showSuit() {
  const colours = suit || automatic(pictures.me, photo ? 'new' : pictures.pictures[pictures.me]);
  paint($('p-stage'), colours);
  $('p-top').value = colours[0];
  $('p-bottom').value = colours[1];
  $('p-match').disabled = !suit;
  $('p-save').disabled = !photo && JSON.stringify(suit) === JSON.stringify(suitBefore);
}
for (const id of ['p-top', 'p-bottom']) $(id).addEventListener('input', () => { suit = [$('p-top').value, $('p-bottom').value]; showSuit(); });
$('p-match').addEventListener('click', () => { suit = null; showSuit(); });

$('my-picture').addEventListener('click', () => {
  $('p-error').textContent = pictures.error || '';
  $('p-file').value = '';
  $('p-file').disabled = !!pictures.error;
  $('p-remove').hidden = !pictures.pictures[pictures.me];
  suit = suitBefore = pictures.suits?.[pictures.me] || null;
  setPhoto(null);
  const now = $('my-picture').querySelector('img');
  if (now && now.naturalWidth) $('p-canvas').getContext('2d').drawImage(now, 0, 0, SIDE, SIDE);
  $('p-dialog').showModal();
});
$('p-file').addEventListener('change', async () => {
  const file = $('p-file').files[0];
  $('p-error').textContent = '';
  if (!file) return;
  try {
    const image = await createImageBitmap(file);
    suit = null;                                         // a new suit: take its colours again
    setPhoto(image);
  } catch {
    setPhoto(null);
    $('p-error').textContent = 'That file cannot be opened as a picture. Use a JPG or PNG.';
  }
});
$('p-zoom').addEventListener('input', drawPhoto);
$('p-canvas').addEventListener('pointerdown', e => { photoDrag = [e.clientX, e.clientY]; $('p-canvas').setPointerCapture(e.pointerId); });
$('p-canvas').addEventListener('pointermove', e => {
  if (!photoDrag) return;
  const scale = SIDE / $('p-canvas').clientWidth;
  photoAt = [photoAt[0] + (e.clientX - photoDrag[0]) * scale, photoAt[1] + (e.clientY - photoDrag[1]) * scale];
  photoDrag = [e.clientX, e.clientY];
  drawPhoto();
});
for (const name of ['pointerup', 'pointercancel']) $('p-canvas').addEventListener(name, () => { photoDrag = null; });
$('p-canvas').addEventListener('keydown', e => {
  const move = { ArrowLeft: [-8, 0], ArrowRight: [8, 0], ArrowUp: [0, -8], ArrowDown: [0, 8] }[e.key];
  if (!move) return;
  e.preventDefault();
  photoAt = [photoAt[0] + move[0], photoAt[1] + move[1]];
  drawPhoto();
});

/* The whole photo, at most 1000 pixels on its longer side. A see-through background stays see-through. */
function wholePhoto() {
  const scale = Math.min(1, 1000 / Math.max(photo.width, photo.height));
  const canvas = el('canvas', { width: Math.max(1, Math.round(photo.width * scale)), height: Math.max(1, Math.round(photo.height * scale)) });
  const ctx = canvas.getContext('2d');
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(photo, 0, 0, canvas.width, canvas.height);
  const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
  let clear = false;
  for (let i = 3; i < pixels.length && !clear; i += 4) clear = pixels[i] < 250;
  const attempt = type => {
    for (const quality of [0.86, 0.7, 0.5, 0.3]) {
      const url = canvas.toDataURL(type, quality);
      if (!url.startsWith(`data:${type}`)) return null;                   // this browser cannot make that kind
      if (url.length < 780_000) return url.split(',')[1];
    }
    return null;
  };
  const cutout = clear && attempt('image/webp');
  if (cutout) return cutout;
  ctx.globalCompositeOperation = 'destination-over';
  ctx.fillStyle = '#101012';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  return attempt('image/jpeg');
}

async function savePicture(wish) {
  $('p-error').textContent = '';
  try {
    const response = await send(`${API}/pictures`, JSON.stringify(wish));
    const answer = await response.json();
    if (!response.ok) throw new Error(answer.error);
    showPictures(answer);
    $('p-dialog').close();
  } catch (error) {
    $('p-error').textContent = `Not saved: ${error.message}`;
  }
}
$('p-form').addEventListener('submit', event => {
  event.preventDefault();
  savePicture({ suit, ...(photo && { image: $('p-canvas').toDataURL('image/jpeg', 0.88).split(',')[1], full: wholePhoto() }) });
});
$('p-remove').addEventListener('click', () => savePicture({ image: null }));
$('p-cancel').addEventListener('click', () => $('p-dialog').close());
