import * as T from 'three';
import { load, build, edge, BACK, R, TZ } from './room.js';
import { shared } from './surfaces.js';
import { Seat, Cards, Spring } from './cast.js';
import { Film } from './film.js';
import saved from './talk.json';
import { join } from './live.js';
const V = T.Vector3, $ = s => document.querySelector(s), clamp = (x, a, b) => Math.max(a, Math.min(b, x)), ease = x => { x = clamp(x, 0, 1); return x * x * x * (x * (6 * x - 15) + 10); };
let talk = saved; const live = new URLSearchParams(location.search).has('live');
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches, small = Math.min(innerWidth, innerHeight) < 600, q = new URLSearchParams(location.search);

const gl = new T.WebGLRenderer({ canvas: $('canvas'), antialias: false, powerPreference: 'high-performance' }); gl.outputColorSpace = T.LinearSRGBColorSpace; gl.autoClear = true; gl.setClearColor(0, 0);
const cam = new T.PerspectiveCamera(44, 1, .05, 200); cam.up.set(0, 0, 1); const mir = new T.PerspectiveCamera(); mir.layers.set(1);

// ---------- one clock: nothing in the room runs on its own timer
const due = []; function later(ms, f) { const x = { at: now + ms / 1000, f }; due.push(x); return x; } function drop(x) { const i = due.indexOf(x); if (i >= 0) due.splice(i, 1); }
function chime() { for (const x of due.filter(x => x.at <= now)) { drop(x); x.f(); } }

// ---------- places to look from: [position, target, width of view in degrees]
const VIEW = { door: [[-1.9, -8.7, 3.05], [-1.75, 1.4, 1.45], 65], talk: [[0, -4.75, 2.32], [0, 1.8, 1.46], 62], split: [[0, -7.75, 2.92], [0, 1.4, 1.50], 65], chair: [[-1.75, -7.3, 2.85], [.05, .7, 1.28], 60], seat: [[0, -3.02, 1.68], [0, 1.8, 1.02], 81] };
const eye = { from: VIEW.door, to: VIEW.door, t: 1, secs: 1, az: new Spring(0, 1.1, 1), el: new Spring(0, 1.1, 1), zoom: new Spring(1, 1.1, 1), turn: new Spring(0, .55, 1), near: new Spring(0, .5, 1), seated: false };
function go(name, secs) { eye.from = [cam.userData.p.toArray(), cam.userData.q.toArray(), cam.userData.w]; eye.to = VIEW[name]; eye.t = 0; eye.secs = calm ? .01 : secs; eye.az.to = eye.el.to = 0; eye.zoom.to = 1; eye.seated = name === 'seat'; }
function place(dt, t) {
  if (eye.film) return eye.film(t);   // a film moves the camera itself
  eye.t = Math.min(1, eye.t + dt / eye.secs); const k = ease(eye.t), mix = (a, b) => new V(...a).lerp(new V(...b), k), p = mix(eye.from[0], eye.to[0]), at = mix(eye.from[1], eye.to[1]), w = eye.from[2] + (eye.to[2] - eye.from[2]) * k; cam.userData.p = p.clone(); cam.userData.q = at.clone(); cam.userData.w = w;
  const az = eye.az.step(dt) + (calm ? 0 : .5 * Math.sin(t * .21)), el = eye.el.step(dt) + (calm ? 0 : .3 * Math.sin(t * .17 + 1)), z = eye.zoom.step(dt);
  if (eye.seated) { const d = at.clone().sub(p), a = Math.atan2(d.y, d.x) - az * R * 1.0, e = clamp(Math.atan2(d.z, Math.hypot(d.x, d.y)) + el * R, -.75, .6); at.set(p.x + Math.cos(a) * Math.cos(e), p.y + Math.sin(a) * Math.cos(e), p.z + Math.sin(e)); }
  else { const d = p.clone().sub(at), l = d.length() * z, a = Math.atan2(d.y, d.x) + az * R, e = clamp(Math.asin(d.z / d.length()) + el * R, -.02, .62); p.set(at.x + l * Math.cos(e) * Math.cos(a), at.y + l * Math.cos(e) * Math.sin(a), at.z + l * Math.sin(e)); p.x = clamp(p.x, -6.5, 6.5); p.y = clamp(p.y, -10, 7.5); p.z = clamp(p.z, .5, 5.6); }
  const asp = innerWidth / innerHeight; const turn = eye.turn.step(dt), near = eye.near.step(dt); if (asp < 1.1 && !eye.seated) { p.x = p.x * .2 - turn * .12; at.x = at.x * .2 + turn; p.y += near * 1.35; p.z -= near * .25; } const hw = Math.tan(w * R / 2); cam.fov = clamp(2 * Math.atan(hw / Math.max(asp, .1)) / R, 36, asp < 1 ? 72 : 60); cam.aspect = asp; cam.position.copy(p); cam.lookAt(at); cam.updateProjectionMatrix(); cam.updateMatrixWorld();
}

// ---------- speech bubbles that float over whoever is talking and stack upward
const bubbles = $('#bubbles'), stacks = {};
function speak(k, text) {
  const s = stacks[k] ||= Object.assign(document.createElement('div'), { className: 'stack' }); if (!s.isConnected) bubbles.append(s); [...s.children].forEach(b => b.classList.remove('new')); const b = document.createElement('div'); b.className = 'bubble new'; b.textContent = text; s.append(b);
  const live = [...s.children].filter(x => !x.classList.contains('gone')); if (live.length > 2) fade(live[0]); $('#aloud').textContent = `${NAME[k]}: ${text}`; return b;
}
function fade(b) { b.classList.add('gone'); later(350, () => b.remove()); }
function hush(k) { for (const n of k ? [k] : Object.keys(stacks)) for (const b of stacks[n]?.children || []) fade(b); }
function float(seats) {
  const W = innerWidth, H = innerHeight, v = new V(); for (const [k, s] of Object.entries(stacks)) {
    if (!s.children.length) continue; v.copy(k === 'you' ? CHAIR : seats[k].anchor); const far = v.distanceTo(cam.position); v.project(cam); const behind = v.z > 1, x = (v.x * .5 + .5) * W, y = (-v.y * .5 + .5) * H, w = s.offsetWidth, h = s.offsetHeight, z = clamp(5.6 / far, .82, 1.08), cx = clamp(x, w * z / 2 + 10, W - w * z / 2 - 10), cy = clamp(y - 6, h * z + 10, H - 10);
    s.style.visibility = behind ? 'hidden' : ''; s.style.transform = `translate(${cx.toFixed(1)}px,${cy.toFixed(1)}px) translate(-50%,-100%) scale(${z.toFixed(3)})`; s.style.setProperty('--tail', `${clamp((x - cx) / z, -w / 2 + 20, w / 2 - 20).toFixed(1)}px`);
  }
}
const NAME = { rule: 'Rulebook', prec: 'Precedent', comp: 'Company', you: 'You' }, CHAIR = (p => new V(p.x, p.y, 1.72))(edge(270, .62));

// ---------- the meeting
let kit, room, scene, film, seats = {}, cards, now = 0, spot = new Spring(0, .8, 1), swivel = new Spring(-24, .85, .62), crack = { v: 6, to: 6 }, state = 'load', chosen = null, skipping = null, run = 0, skipAll = false;
const wait = ms => skipAll ? Promise.resolve() : new Promise(ok => { const id = later(ms, done); function done() { drop(id); skipping = null; ok(); } skipping = done; });
const reading = s => Math.max(1900, 900 + s.length * 46);
function panel(kind) {
  const L = { item: [[talk.item, -.30, .40, .92], [talk.title, .42, .54, .262], [talk.company, .42, .21, .215, 500]], split: [[talk.item, -.30, .40, .92], [talk.title, .42, .54, .262], [talk.company, .42, .21, .215, 500]], end: [[talk.fund, -.34, .28, .98], ['is how NBIM voted', -.30, -.42, .235, 500]] }; room.panel.write(L[kind]);
}
function show(id) { document.querySelectorAll('.card').forEach(c => { const on = c.id === id; c.classList.toggle('on', on); c.inert = !on; }); $('#skip').classList.toggle('on', state === 'talk'); }
function others(k) { return Object.values(seats).filter(s => s.k !== k); }
async function meeting() {
  const me = ++run, off = () => me !== run; state = 'talk'; chosen = null; skipAll = false; show('none'); panel('item'); go('talk', 3.2); const { rule, prec, comp } = seats, wall = new V(0, BACK, 3.7);
  for (const s of Object.values(seats)) { s.look(wall, .30); s.mood('open', 'flat'); s.up.to = 0; } await wait(2600); if (off()) return;
  let n = 0; for (const turn of talk.turns) {
    const s = seats[turn.who]; eye.turn.to = s.anchor.x * .92; eye.near.to = 1; const before = turn.round > 1 && talk.turns.find(x => x.who === turn.who && x.round === 1).vote, first = turn.round === 1; n++;
    others(turn.who).forEach((o, i) => { o.look(s, .5, i ? 4 : -4); o.mood(o.eyes === 'happy' ? 'happy' : 'open', o.mouth === 'grin' ? 'smile' : o.mouth); });
    s.look(first ? 'you' : turn.who === 'rule' ? prec : turn.who === 'prec' ? comp : prec, .5, 3); s.mood('open', 'smile'); await wait(450); if (off()) return;
    for (let i = 0; i < turn.say.length; i++) {
      const text = turn.say[i], last = i === turn.say.length - 1; speak(turn.who, text); s.say(now, Math.min(3.2, .5 + text.length * .024)); if (turn.who === 'rule' && !first) { s.tap.to = 1; later(900, () => s.tap.to = 0); }
      if (last) { await wait(700); if (off()) return; if (before && before !== turn.vote) { s.mood('open', 'o'); await wait(500); s.vote(turn.vote); s.mood('happy', 'grin'); for (const o of others(turn.who)) o.mood('open', 'o'); prec.nod.v = 60; } else if (first) { s.vote(turn.vote); s.mood('happy', 'smile'); } else { s.lean.v += 4; s.up.v += 2.2; } }
      await wait(reading(text)); if (off()) return;
    }
    const k = turn.who; later(skipAll ? 0 : 900, () => hush(k));
  }
  hush(); skipAll = false; split();
}
function split() {
  state = 'split'; eye.turn.to = eye.near.to = 0; rest(); const [h, p] = words(); $('#split h2').textContent = h; $('#split p').textContent = p; if (new Set(['rule', 'prec', 'comp'].map(k => talk.turns.findLast(t => t.who === k).vote)).size > 1) crack.to = 2.2; go('split', 2.6); spot.to = 1.25; swivel.to = 0; for (const [i, s] of Object.values(seats).entries()) { s.look(i ? seats.rule : seats.prec, .5, i ? 4 : -4); s.mood('open', i ? 'o' : 'flat'); }
  later(1500, () => { if (state === 'split') for (const [i, s] of Object.values(seats).entries()) { s.look('you', 1, i % 2 ? -5 : 5); s.mood('happy', 'smile'); } }); later(calm ? 0 : 1300, () => state === 'split' && show('split'));
}
function words() { const v = ['rule', 'prec', 'comp'].map(k => talk.turns.findLast(t => t.who === k).vote), n = v.filter(x => x === 'For').length; return n === 0 || n === 3 ? ['It’s your call.', `All three say ${v[0]}. ${v[0] === talk.board ? 'But one of them objected at first' : 'That goes against the company’s board'}, so a person decides.`] : ['They can’t agree.', `Two say ${n === 2 ? 'For' : 'Against'}, one says ${n === 2 ? 'Against' : 'For'}. One objection is enough to hand it to a person.`]; }
function rest() { for (const k of ['rule', 'prec', 'comp']) { const v = talk.turns.findLast(t => t.who === k).vote; seats[k].vote(v); } }
function sit() { if (state !== 'split') return; state = 'seat'; show('seat'); go('seat', 2.2); const wide = innerWidth > innerHeight; for (const c of Object.values(cards.list)) { c.stand.to = 1; c.near.to = wide ? 1 : 0; } for (const s of Object.values(seats)) { s.look('you', 1, 0); s.mood('happy', 'smile'); } }
async function vote(v) {
  if (state !== 'seat') return; state = 'end'; chosen = v; if (live) { cards.list[v].lift.to = 1; await kit.live.vote(v); } const right = v === talk.fund; cards.list[v].lift.to = 1; cards.list[v].hover.to = 0; const no = cards.list[v === 'For' ? 'Against' : 'For']; no.stand.to = no.near.to = 0; no.away.to = 1; show('none');
  for (const s of Object.values(seats)) { const same = talk.turns.findLast(t => t.who === s.k).vote === v; s.look('you', 1, same ? 5 : -5); s.mood(same ? 'happy' : 'open', same ? 'grin' : 'o'); if (same) s.nod.v = 70; }
  $('#end h2').textContent = right ? 'You and the fund agree.' : 'The fund went the other way.'; $('#end .you').textContent = v; $('#end .fund').textContent = talk.fund;
  later(calm ? 0 : 1500, () => { if (state !== 'end') return; panel('end'); crack.to = 6; for (const s of Object.values(seats)) { s.look(new V(0, BACK, 3.7), .55); } });
  later(calm ? 0 : 3300, () => { if (state !== 'end') return; show('end'); for (const s of Object.values(seats)) { const same = talk.turns.findLast(t => t.who === s.k).vote === talk.fund; s.look('you', 1, 3); s.mood('happy', same ? 'grin' : 'flat'); } });
}
function again() { run++; hush(); state = 'talk'; spot.to = 0; swivel.to = -24; crack.to = 6; for (const c of Object.values(cards.list)) { c.stand.to = c.lift.to = c.hover.to = c.near.to = c.away.to = 0; } for (const s of Object.values(seats)) { s.up.to = 0; } meeting(); }

// ---------- hands on
const ray = new T.Raycaster(), at = new T.Vector2(); let hold = null, moved = 0, tell = true;
function under(e) { at.set(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2); ray.setFromCamera(at, cam); if (state === 'seat') { const h = ray.intersectObjects(Object.values(cards.list).map(c => c.e), true)[0]; if (h) return { card: h.object.userData.card }; } if (state === 'split' && ray.intersectObject(room.gold, false)[0]) return { chair: true }; const p = ray.intersectObjects(Object.values(seats).map(s => s.skull), false)[0]; return p ? { seat: p.object.userData.seat } : {}; }
const stage = $('canvas');
stage.addEventListener('pointerdown', e => { hold = [e.clientX, e.clientY, eye.az.to, eye.el.to]; moved = 0; stage.setPointerCapture(e.pointerId); });
stage.addEventListener('pointermove', e => {
  if (hold) { const dx = e.clientX - hold[0], dy = e.clientY - hold[1]; moved = Math.max(moved, Math.hypot(dx, dy)); const s = eye.seated ? .09 : .13, lim = eye.seated ? 72 : 48; eye.az.to = clamp(hold[2] - dx * s, -lim, lim); eye.el.to = clamp(hold[3] + dy * s * (eye.seated ? .8 : .7), eye.seated ? -30 : -14, eye.seated ? 26 : 24); if (moved > 24 && tell) { tell = false; $('#hint').classList.remove('on'); } return; }
  if (state === 'load') return; const u = under(e); stage.style.cursor = u.card || u.chair || (u.seat && state !== 'title') ? 'pointer' : 'grab'; for (const [k, c] of Object.entries(cards.list)) c.hover.to = u.card === k ? 1 : 0;
});
const lift = e => { const click = hold && moved < 6; hold = null; if (!click) return; const u = under(e); if (u.card) vote(u.card); else if (u.chair) sit(); else if (state === 'talk') skipping?.(); else if (u.seat && state !== 'title') recall(u.seat); };
stage.addEventListener('pointerup', lift); stage.addEventListener('pointercancel', () => hold = null);
stage.addEventListener('wheel', e => { e.preventDefault(); eye.zoom.to = clamp(eye.zoom.to * Math.exp(e.deltaY * .0012), .62, 1.25); }, { passive: false });
function recall(k) { hush(); const t = talk.turns.findLast(x => x.who === k); speak(k, t.say.at(-1)); seats[k].say(now, 1.6); drop(recall.id); recall.id = later(6500, () => hush(k)); }   // tap a seat to hear its last point again
addEventListener('keydown', e => { const d = { ArrowLeft: [-9, 0], ArrowRight: [9, 0], ArrowUp: [0, 6], ArrowDown: [0, -6] }[e.key]; if (d) { const lim = eye.seated ? 72 : 48; eye.az.to = clamp(eye.az.to + d[0], -lim, lim); eye.el.to = clamp(eye.el.to + d[1], -20, 24); e.preventDefault(); } else if (e.key === ' ' && state === 'talk' && e.target.tagName !== 'BUTTON') { skipping?.(); e.preventDefault(); } });
$('#start').onclick = () => { $('#hint').classList.add('on'); later(9000, () => $('#hint').classList.remove('on')); meeting(); }; $('#sit').onclick = sit; $('#again').onclick = again; $('#skip').onclick = () => { skipAll = true; skipping?.(); };
for (const [id, v] of [['#for', 'For'], ['#against', 'Against']]) { const b = $(id); b.onclick = () => vote(v); b.onpointerenter = b.onfocus = () => { if (state === 'seat') cards.list[v].hover.to = 1; }; b.onpointerleave = b.onblur = () => cards.list[v].hover.to = 0; }

// ---------- every frame
let sizeKey = '', px = Math.min(devicePixelRatio, small ? 1.5 : 2), slow = 0, frames = 0;
function fit() { const k = [innerWidth, innerHeight, px].join(); if (k === sizeKey) return; sizeKey = k; gl.setPixelRatio(px); gl.setSize(innerWidth, innerHeight, false); film.size(innerWidth, innerHeight, px, px >= 1.5 ? 2 : 4); fit.m?.dispose(); fit.m = new T.WebGLRenderTarget(Math.round(innerWidth * .75), Math.round(innerHeight * .75), { type: T.HalfFloatType, generateMipmaps: true, minFilter: T.LinearMipmapLinearFilter }); shared.mirror.value = fit.m.texture; }
function mirror() {   // the polished table shows whoever sits at it
  const h = TZ - .004, f = p => new V(p.x, p.y, 2 * h - p.z), d = new V(); cam.getWorldDirection(d); mir.position.copy(f(cam.position)); mir.up.set(0, 0, -1); mir.lookAt(f(cam.position.clone().add(d))); mir.projectionMatrix.copy(cam.projectionMatrix); mir.projectionMatrixInverse.copy(cam.projectionMatrixInverse); mir.updateMatrixWorld();
  shared.mirrorPV.value.multiplyMatrices(mir.projectionMatrix, mir.matrixWorldInverse); shared.mirrorOn.value = 0; shared.clipZ.value = TZ; gl.setRenderTarget(fit.m); gl.setClearColor(0, 0); gl.render(scene, mir); shared.clipZ.value = -10; shared.mirrorOn.value = 1;
}
function step(dt) {
  now += dt; chime(); fit(); place(dt, now); for (const s of Object.values(seats)) s.step(now, dt, cam.position); shared.spot.value = Math.max(0, spot.step(dt)); cards.step(dt, shared.spot.value); const w = swivel.step(dt) * R, p = edge(270, .62), c = Math.cos(w), s = Math.sin(w); room.gold.matrixAutoUpdate = false; room.gold.matrix.set(c, -s, 0, p.x - c * p.x + s * p.y, s, c, 0, p.y - s * p.x - c * p.y, 0, 0, 1, 0, 0, 0, 0, 1); room.gold.visible = cam.position.distanceTo(new V(p.x, p.y, 1)) > 1.25;
  crack.v += clamp(crack.to - crack.v, -dt * 3.6, dt * 3.6); room.cut.value = crack.v;
}
function frame(dt) { step(dt); mirror(); film.render(scene, cam, now); float(seats); }
let then = 0; function loop(t) { requestAnimationFrame(loop); const dt = Math.min(.05, (t - then) / 1000 || .016); then = t; frame(dt); if (++frames > 40) { slow += (dt > .026 ? 1 : -.5); slow = Math.max(0, slow); if (slow > 45 && px > .8) { px = Math.max(.8, px * .8); slow = 0; frames = 0; } } }   // a slower computer gets fewer pixels, not a choppy picture
(async () => {
  try {
    await Promise.all([document.fonts.load('700 40px "Public Sans"'), document.fonts.load('500 40px "Public Sans"')]); kit = await load(q.get('art') || 'art/', f => { $('#bar i').style.transform = `scaleX(${f})`; }); const b = build(gl, kit); scene = b.scene; room = b.room; film = new Film(gl, kit.look);
    ['rule', 'prec', 'comp'].forEach((k, n) => { const s = seats[k] = new Seat(k, kit, n); scene.add(s.root); s.look('you', 1, n ? -3 : 3); s.mood('happy', 'smile'); }); cards = new Cards(scene, seats.prec.light); panel('item'); state = live ? 'live' : 'title'; if (live) { film.last.uniforms.dim.value = 1; room.panel.write([]); } frame(.016); frame(.016); document.body.classList.add('ready'); if (!live) show('title');
    kit.live = live && join({ seats, cards, room, film, eye, spot, crack, swivel, go, speak, hush, wait, later, show, split, sit, vote, rest, others, stacks, CHAIR, set: x => { state = x; }, get state() { return state; }, get now() { return now; }, tell: t => { talk = t; }, get talk() { return talk; }, wall: new V(0, BACK, 3.7), feed: q.get('feed') });
    window.fourth = { frame, step, mirror, Vector3: V, T, go, seats, cards, eye, cam, gl, scene, room, shared, spot, crack, swivel, film, vote, sit, split, again, rest, talk, show, get state() { return state; }, run(secs, step = 1 / 60) { for (let i = 0; i < secs / step; i++) frame(step); }, get now() { return now; } }; if (!q.has('still')) requestAnimationFrame(loop);
  } catch (e) { console.error(e); $('#bar').hidden = true; $('#title p').textContent = 'The room could not load here. It needs a browser with WebGL 2, which most have. Try the latest Chrome, Safari or Firefox.'; document.body.classList.add('ready', 'broken'); }
})();
