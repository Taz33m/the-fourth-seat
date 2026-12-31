// A live meeting: the room follows what the board on this computer is doing right now.
import { Vector3 as V } from 'three';
import { TZ } from './room.js';
const $ = s => document.querySelector(s), SEATS = ['rule', 'prec', 'comp'];
export function join(g) {
  const { seats, room, film, later, wait, hush, speak, others, wall } = g, talk = { company: '', item: '', title: '', board: '', fund: '', turns: [] }, marks = {}, lit = {}; let meet = null, inbox = [], wake = null, ended = null, seen = 0, dots = [], player = null; g.tell(talk);
  const audio = new Audio(); audio.preload = 'auto';
  const papers = s => new V(s.i.root[0] * .72, s.i.root[1] * .72 - .1, TZ);
  const next = () => inbox.length ? Promise.resolve(inbox.shift()) : new Promise(ok => { wake = ok; }), put = e => { if (wake) { const w = wake; wake = null; w(e); } else inbox.push(e); };
  const think = on => { for (const k of SEATS) { hush(k); if (on) { const s = seats[k]; s.look(papers(s), .8, 0, 8); s.mood('open', 'flat'); } } dots.forEach(drop => drop()); dots = []; if (on) SEATS.forEach((k, i) => later(500 + i * 260, () => { if (!thinking) return; const b = speak(k, ''); b.classList.add('dots'); b.innerHTML = '<i></i><i></i><i></i>'; })); thinking = on; }; let thinking = false;
  const ballot = () => room.panel.ballot(meet, marks, lit);
  const glow = n => { lit[n] = 1; ballot(); for (let i = 1; i <= 12; i++) later(120 + i * 40, () => { lit[n] = 1 - i / 12; if (!opened) ballot(); }); }; let opened = false;
  const sound = async e => { if (!e.sound || g.feed) return; audio.src = e.sound; try { await audio.play(); $('#sound').classList.remove('on'); } catch { $('#sound').classList.add('on'); } };
  $('#sound').onclick = () => { $('#sound').classList.remove('on'); audio.play().catch(() => 0); };
  const sheet = src => { for (let i = 0; i <= 20; i++) later(250 + i * 34, () => player === src && room.panel.page(src, i / 20)); player = src; };

  const on = {
    async meeting(e) { meet = e; talk.company = e.company; ballot(); g.go('talk', .01); g.eye.near.to = 0; for (let i = 0; i <= 40; i++) later(i * 40, () => { const k = i / 40; film.last.uniforms.dim.value = (1 - k) ** 2; }); for (const s of Object.values(seats)) { s.look(wall, .3); s.mood('open', 'flat'); } g.crack.to = 6; await wait(1500); think(true); },
    async item(e) { marks[e.number] = e.person ? 'person' : 'agree'; glow(e.number); await wait(e.person ? 260 : 90); },
    async agreed() { think(false); for (const s of Object.values(seats)) { s.look('you', 1); s.mood('happy', 'grin'); s.nod.v = 60; } later(900, () => note('All three agree on every vote. Nothing needs you.')); },
    async open(e) { think(false); await wait(900); opened = true; Object.assign(talk, { item: e.number, title: e.title, board: e.board }); room.panel.item(e.number, e.title, talk.company); $('#seat h2').textContent = e.title; $('#seat p').textContent = `The company’s board says ${e.board}. Pick a card.`; for (const s of Object.values(seats)) { s.look(wall, .3); s.mood('open', 'flat'); } await wait(1700); },
    async turn(e) {
      think(false); talk.turns.push(e); const s = seats[e.who], was = talk.turns.filter(t => t.who === e.who).at(-2), moved = was && was.vote !== e.vote, to = e.round === 1 ? 'you' : e.round === 3 ? g.CHAIR : others(e.who).find(o => talk.turns.findLast(t => t.who === o.k)?.vote !== e.vote) || others(e.who)[0];
      if (!e.say) { s.nod.v = 80; s.mood('happy', 'smile'); if (moved) s.vote(e.vote); await wait(700); return; }
      g.eye.turn.to = s.anchor.x * .92; g.eye.near.to = 1; for (const [i, o] of others(e.who).entries()) { o.look(s, .5, i ? 4 : -4); o.mood(o.eyes === 'happy' ? 'happy' : 'open', o.mouth === 'grin' ? 'smile' : o.mouth); hush(o.k); }
      hush('you'); g.crack.to = 6; s.look(to, e.round === 1 ? .5 : .7, 3); s.mood('open', 'smile'); await wait(260); const secs = e.secs || .6 + e.say.length * .05; speak(e.who, e.say); s.say(g.now, secs, e.mouth); sound(e); if (e.source) sheet(e.source); else { player = null; room.panel.item(talk.item, talk.title, talk.company); } await wait(secs * 620);
      if (moved) { s.mood('open', 'o'); await wait(240); s.vote(e.vote); s.mood('happy', 'grin'); for (const o of others(e.who)) o.mood('open', 'o'); await wait(secs * 380 + 500); } else { if (e.round === 1) s.vote(e.vote); else { s.lean.v += 4; s.up.v += 2.2; } await wait(secs * 380 + 260); s.mood('happy', 'smile'); }
    },
    async you(e) { $('.card.on')?.classList.remove('on'); note(''); g.set('live'); g.crack.to = 6; if (g.eye.seated || g.view !== 'chair') { g.go('chair', 1.5); g.view = 'chair'; } hush(); speak('you', e.text); later(350, () => { for (const [i, k] of SEATS.entries()) later(i * 90, () => { seats[k].look(g.CHAIR, 1, i % 2 ? 5 : -5); seats[k].mood('open', 'o'); }); }); await wait(Math.max(1500, 700 + e.text.length * 32)); think(true); },
    async yours() { if (inbox.length) return; hush(); if (player) { player = null; } const split = new Set(SEATS.map(k => talk.turns.findLast(t => t.who === k).vote)).size > 1; room.panel.item(talk.item, talk.title, talk.company, split); g.split(); g.view = 'split'; note('Type in Claude Code to speak in the room.'); },
    async trouble(e) { think(false); note(e.text); },
    async end(e) { talk.fund = e.fund; ended?.(e); note(''); if (g.state === 'end') return; if (g.state !== 'seat') { g.set('split'); g.sit(); await wait(1700); } done = true; g.vote(e.you); },
  }; let done = false;
  const note = s => { $('#note').textContent = s; $('#note').classList.toggle('on', !!s); };
  (async () => { for (;;) { const e = await next(); seen++; await on[e.type]?.(e); } })();
  if (g.feed) fetch(g.feed).then(r => r.json()).then(es => { window.feed = es; }); else { const s = new EventSource('/events'); let n = 0, got = 0; s.onopen = () => { n = 0; }; s.onmessage = m => { if (++n > got) { got = n; put(JSON.parse(m.data)); } }; }
  return { put, on, talk, async vote(v) { if (done || g.feed) { if (g.feed) talk.fund ||= window.feed.find(e => e.type === 'end').fund; return; } const end = new Promise(ok => { ended = ok; }); done = true; await fetch('/vote', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ vote: v }) }); await end; } };
}
