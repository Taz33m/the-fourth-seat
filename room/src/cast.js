// The three seats. Every movement chases a target like a weight on a spring, so it starts, overshoots and settles by itself.
import * as T from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { surface } from './surfaces.js';
import { edge, R, TZ } from './room.js';
const V = T.Vector3, Q = T.Quaternion, clamp = (x, a, b) => Math.max(a, Math.min(b, x));
export class Spring { constructor(x = 0, hz = 1.8, damp = .74) { this.x = this.to = x; this.v = 0; this.w = 2 * Math.PI * hz; this.d = damp; } step(dt) { const n = Math.max(1, Math.ceil(dt * 200)), h = dt / n; for (let i = 0; i < n; i++) { this.v += (this.w * this.w * (this.to - this.x) - 2 * this.d * this.w * this.v) * h; this.x += this.v * h; } return this.x; } }
const drift = (t, s) => Math.sin(t * .83 + s * 5.1) * .5 + Math.sin(t * 1.37 + s * 2.3) * .3 + Math.sin(t * 2.21 + s * 9.7) * .2;
const SKIN = { rule: [.035, .42, .90], prec: [.86, .060, .045], comp: [.006, .42, .27] };
const SUIT = { rule: { base: [.060, .066, .078], w: 'herringbone', s: 4.2, v: 1.15, b: .8 }, prec: { base: [.016, .028, .078], w: 'plain', s: 9, v: 1.1, b: .5, stripe: true }, comp: { base: [.42, .265, .135], w: 'thick', s: 6, v: 1, b: .5 } };
const TIE = { rule: [.03, .16, .50], prec: [.42, .012, .022], comp: [.012, .12, .075] };
const MOUTHS = ['grin', 'smile', 'talk', 'wide', 'o', 'flat'], EYES = ['happy', 'open', 'blink'], CHAT = ['talk', 'wide', 'o', 'talk', 'flat', 'wide'];
const words = {};
export function label(word, w = .40, h = .215) {
  const key = word + w; if (words[key]) return words[key]; const c = document.createElement('canvas'); c.width = 1024; c.height = Math.round(1024 * h / w); const x = c.getContext('2d'), dark = word === 'AGAINST';
  const lin = v => `rgb(${v.map(a => Math.round(a * 255)).join()})`; x.fillStyle = lin(dark ? [.010, .030, .090] : [.88, .88, .87]); x.fillRect(0, 0, c.width, c.height); x.fillStyle = lin(dark ? [.88, .88, .87] : [.006, .016, .05]); x.textAlign = 'center'; x.textBaseline = 'middle'; x.font = '700 100px "Public Sans"'; x.font = `700 ${100 * c.width * (dark ? .78 : .56) / x.measureText(word).width}px "Public Sans"`; x.fillText(word, c.width / 2, c.height * .53);
  const t = new T.CanvasTexture(c); t.colorSpace = T.NoColorSpace; t.anisotropy = 8; return words[key] = t;
}
export function board(light, w, h, d, two) {   // a voting card; two-sided ones say FOR on one face and AGAINST on the other
  const g = new T.Group(), side = (word, y, turn) => { const dark = word === 'AGAINST', b = new T.Mesh(new RoundedBoxGeometry(w, d / 2, h, 3, .004), surface({ is: ['PROBE'], light, base: dark ? [.010, .030, .090] : [.88, .88, .87], rough: .5 })); b.position.y = y * d / 4; const f = new T.Mesh(new T.PlaneGeometry(w - .012, h - .012), surface({ is: ['PROBE', 'LABEL'], light, label: label(word, w, h), rough: .5 })); f.rotation.set(Math.PI / 2, turn, 0); f.position.y = y * (d / 2 + .0008); g.add(b, f); };
  if (two) { side('FOR', -1, 0); side('AGAINST', 1, Math.PI); } return Object.assign(g, { side });
}
export class Seat {
  constructor(k, kit, n) {
    const { meta, tex, shape, names, bin } = kit, i = this.i = meta.cast[k]; this.k = k; this.n = n; const cloth = SUIT[k], s = this.s = i.side, o = this.o = s === 'L' ? 'R' : 'L'; this.sg = s === 'L' ? 1 : -1;
    const [lo, lw, lh] = i.light, light = this.light = new T.DataTexture(new Uint16Array(bin, lo, lw * lh * 4), lw, lh, T.RGBAFormat, T.HalfFloatType); light.wrapS = T.RepeatWrapping; light.minFilter = light.magFilter = T.LinearFilter; light.needsUpdate = true;
    const root = this.root = new T.Group(); root.position.set(...i.root); root.rotation.order = 'ZYX'; root.scale.setScalar(i.scale); this.bones = Array.from({ length: 7 }, () => new T.Matrix4());
    const wool = { is: ['SUIT', 'LIT', 'WEAVE', ...(cloth.stripe ? ['STRIPE'] : [])], base: cloth.base, weave: tex[cloth.w], weaveScale: cloth.s, weaveValue: cloth.v, boost: cloth.b, rough: .85 }, skin = { base: SKIN[k], rough: .42, coat: .12 }, plain = { is: ['SUIT', 'LIT'] };
    const kindOf = p => /^(jacket|trousers|lapels|vest)/.test(p) ? wool : /^hand/.test(p) ? { ...plain, ...skin } : /^(tie)/.test(p) || (p === 'square' && k === 'prec') ? { ...plain, base: TIE[k], rough: .36, coat: .15 } : /^(button|shoe)/.test(p) ? { ...plain, base: [.02, .016, .02], rough: .25, coat: .4 } : { ...plain, base: [.80, .81, .84], rough: .8 };
    this.mats = names(k + '.body').map(p => surface({ ...kindOf(p), bones: this.bones })); const body = new T.Mesh(shape(k + '.body'), this.mats); body.frustumCulled = false; root.add(body);
    const head = this.head = new T.Group(); head.position.set(...i.head); head.rotation.order = 'YXZ'; root.add(head); this.face = surface({ is: ['HEAD'], light, ...skin }); this.skull = new T.Mesh(shape(k + '.head'), this.face); head.add(this.skull); if (k === 'rule') head.add(new T.Mesh(shape('rule.glasses'), surface({ base: [.83, .58, .24], metal: 1, rough: .2, gain: .9 })));
    const pd = this.paddle = new T.Group(), stick = new T.Mesh(new RoundedBoxGeometry(.024, .016, .40, 2, .006), surface({ is: ['PROBE'], light, base: [.36, .20, .09], rough: .5 })); stick.position.z = .09; const b = this.board = board(light, .40, .215, .018, true); b.position.z = .375; pd.add(stick, b); root.add(pd);
    root.traverse(m => { m.layers.enable(1); m.userData.seat = k; });
    this.yaw = new Spring(0, 1.75); this.pitch = new Spring(8, 1.75); this.roll = new Spring(0, 1.75); this.up = new Spring(0, 1.9, .62); this.lean = new Spring(0, 1.3, .7); this.tap = new Spring(0, 2.4, .6); this.flip = new Spring(0, 1.5, .66); this.nod = new Spring(0, 2.2, .35);
    this.eyes = 'happy'; this.mouth = 'smile'; this.we = [1, 0, 0]; this.wm = [0, 1, 0, 0, 0, 0]; this.blinkAt = 1 + n * .7; this.talkTo = 0; this.to = null; this.tilt = 0; this.open = .42; this.down = 0;
    this.sgq(); this.anchor = new V();
  }
  sgq() { const sg = this.sg; this.qa = new Q().setFromEuler(new T.Euler(0, 0, -sg * 38 * R)).multiply(new Q().setFromEuler(new T.Euler(97 * R, 0, 0))); this.qb = new Q().setFromEuler(new T.Euler(4 * R, sg * 14 * R, 0, 'ZYX')); if (this.qa.dot(this.qb) < 0) this.qa.set(-this.qa.x, -this.qa.y, -this.qa.z, -this.qa.w); }
  get chest() { return new V(this.i.root[0], this.i.root[1], this.i.root[2] + .98); }
  aim(p) { const d = p.clone().sub(this.chest); let a = Math.atan2(d.y, d.x) / R - this.i.rz / R + 90; a = ((a + 180) % 360 + 360) % 360 - 180; return [a, clamp(-Math.atan2(d.z, Math.hypot(d.x, d.y)) / R * .8, -16, 20)]; }
  look(to, open = .42, tilt = 0, down = 0) { this.to = to; this.open = open; this.tilt = tilt; this.down = down; }
  mood(eyes, mouth) { this.eyes = eyes; this.mouth = mouth; }
  say(t, secs, track) { this.talkTo = t + secs; this.lean.to = 1; this.track = track && { at: t, track }; }
  lips(t) { if (!this.track) return CHAT[Math.floor(t * 8.5 + this.n) % 6]; const { at, track } = this.track, i = (t - at) * 30, v = track[Math.floor(i)] || 0; return v < .16 ? 'flat' : v < .42 ? 'o' : v < .72 ? 'talk' : Math.floor(i / 5) % 2 ? 'wide' : 'talk'; }
  vote(v) { this.flip.to = v === 'Against' ? 1 : 0; if (this.up.to < .5) this.flip.x = this.flip.to; this.up.to = 1; this.lean.v += 5; }
  step(t, dt, eye) {
    const { i, s, o, sg } = this, br = Math.sin(2 * Math.PI * (t / 3.4 + this.n * .31)); 
    if (this.to) { const c = clamp(this.aim(eye)[0], -75, 75), [a, p] = this.aim(this.to === 'you' ? eye : this.to.isSeat ? this.to.chest : this.to); this.yaw.to = clamp(this.to === 'you' ? a : c + (a - c) * this.open, -78, 78); this.pitch.to = p + this.down; this.roll.to = this.tilt; }
    if (t > this.talkTo) this.lean.to = 0; for (const k of ['yaw', 'pitch', 'roll', 'up', 'lean', 'tap', 'flip', 'nod']) this[k].step(dt);
    this.head.rotation.set((this.pitch.x + this.nod.x + .7 * br) * R, (this.roll.x + 1.6 * drift(t * .8, this.n)) * R, (this.yaw.x + 2 * drift(t * .6, this.n + 3)) * R); this.head.position.z = i.head[2] + .004 * br + .012 * this.lean.x; this.root.rotation.set(R * (1.4 * this.lean.x + .35 * br), 0, i.rz);
    // arms: each bone turns by the smallest amount that points it at its target
    const a = this.up.x, b = a > 0 && a < 1 ? 4 * a * (1 - a) : 0; this.pose(s === 'L' ? 1 : 4, s, q => { const p = new V(...i.lo[q + s]).lerp(new V(...i.hi[q + s]), a); p.x += sg * .03 * b; p.y -= .055 * b; if (a > .5) p.z += .004 * br; return p; }); this.pose(o === 'L' ? 1 : 4, o, q => { const p = new V(...i.rest[q + o]), k = this.tap.x; p.x -= sg * .05 * k; p.y -= .02 * k; p.z += (q === 'el' ? .03 : .13) * k; return p; });
    for (const m of this.mats) m.uniforms.raised.value = a;
    const z = clamp(a, 0, 1.06); this.paddle.quaternion.copy(this.qa).slerp(this.qb, Math.min(1, z)); if (z > 1) this.paddle.quaternion.multiply(new Q().setFromEuler(new T.Euler((z - 1) * 60 * R, 0, 0))); this.paddle.position.copy(this.grip); this.board.rotation.z = this.flip.x * Math.PI;
    // face
    let e = this.eyes; if (t > this.blinkAt) { e = 'blink'; if (t > this.blinkAt + .13) this.blinkAt = t + 2.2 + 2.6 * Math.abs(drift(t * 3.1, this.n)); } const m = t < this.talkTo ? this.lips(t) : this.mouth, f = 1 - Math.exp(-dt * 26);
    EYES.forEach((n, j) => this.we[j] += ((n === e) - this.we[j]) * f); MOUTHS.forEach((n, j) => this.wm[j] += ((n === m) - this.wm[j]) * f); const u = this.face.uniforms; u.eyes.value.set(...this.we); u.mouthA.value.set(...this.wm.slice(0, 3)); u.mouthB.value.set(...this.wm.slice(3));
    this.root.updateMatrixWorld(); this.anchor.set(0, 0, .44).applyMatrix4(this.head.matrixWorld);
  }
  pose(at, s, target) {
    const r = this.i.rest, J = ['sh', 'el', 'wr', 'tip'].map(q => new V(...r[q + s])); let head = J[0].clone(); const turn = new Q();
    ['el', 'wr', 'tip'].forEach((q, j) => { const was = J[j + 1].clone().sub(J[j]), dir = was.clone().applyQuaternion(turn).normalize(), want = target(q).sub(head).normalize(); turn.premultiply(new Q().setFromUnitVectors(dir, want)); this.bones[at + j].compose(head, turn, new V(1, 1, 1)).multiply(new T.Matrix4().makeTranslation(-J[j].x, -J[j].y, -J[j].z)); const next = head.clone().add(was.applyQuaternion(turn)); if (q === 'tip' && s === this.s) this.grip = head.clone().lerp(next, .62); head = next; });
  }
}
Seat.prototype.isSeat = true;
export class Cards {   // your own two cards, lying on the table until they are needed
  constructor(scene, light) { this.list = {}; for (const [s, w] of [[-1, 'For'], [1, 'Against']]) { const e = new T.Group(), h = new T.Group(), p = edge(270 + s * 19, -.20), b = board(light, .44, .25, .014); b.side(w.toUpperCase(), -1, 0); b.side(w.toUpperCase(), 1, Math.PI); b.position.z = .125; e.position.set(p.x, p.y, TZ + .018); e.rotation.z = s * 9 * R; h.rotation.x = -88 * R; h.add(b); e.add(h); scene.add(e); e.traverse(m => { m.userData.card = w; }); this.list[w] = { e, h, b, s, home: e.position.clone(), stand: new Spring(0, 2.1, .5), lift: new Spring(0, 1.7, .68), hover: new Spring(0, 3, .8), near: new Spring(0, 1.1, .8), away: new Spring(0, .9, 1) }; } }
  step(dt, spot) { for (const c of Object.values(this.list)) { const a = c.stand.step(dt), l = c.lift.step(dt), v = c.hover.step(dt), n = c.near.step(dt), m = 1 - l, at = (p, q, r) => p + (q - p) * n * m + (r - p) * l; c.h.rotation.x = (-88 + 64 * a + 8 * l) * R; c.e.position.set(at(c.home.x, c.s * .40, 0), at(c.home.y, -1.60, -1.52) - .8 * c.away.step(dt), at(c.home.z, TZ + .20, TZ + .36) + .05 * v * m); c.e.rotation.z = c.s * 9 * R * (1 - Math.min(1, n + l)); c.b.traverse(m => { if (m.material) m.material.uniforms.boost.value = spot * .35 + v * .12; }); } }
}
