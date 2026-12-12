"use strict";
// La página. No sabe cómo se manejan las luces: eso lo hace motor.js (celu por Bluetooth, o Mac por WiFi).
const VERSION = '15';
const $ = id => document.getElementById(id);
const guardado = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } };
const guardar = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { } };
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const plano = s => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const ESTRELLA = '<svg viewBox="0 0 24 24"><path d="m12 3.500 2.600 5.400 5.900.8-4.300 4.100 1 5.900-5.200-2.800-5.200 2.800 1-5.900-4.300-4.100 5.900-.8z"/></svg>';
const CORTE = 9;

let D = null;                                   // datos.json
let S = { actual: null, auto: null, temp: 0, dj: null, brillo: 100, velocidad: 100, quieto: false };
let FAV = guardado('fav', []), TAB = guardado('pestana15', 'Fijas'), ABIERTOS = new Set(), tocado = 0;

// ---------- lista de efectos ----------
function tarjeta(k, n) {
  const e = D.efectos[k], fav = FAV.includes(k);
  const [nom, resto] = e[0].split(' · ');
  return `<div class="card${k === S.actual ? ' act' : ''}${n === 0 ? ' ancha' : ''}" data-k="${k}"><button class="ir"><canvas class="luz" width="${n === 0 ? 66 : 36}" height="${n === 0 ? 46 : 46}"></canvas>` +
    `<span class="txt"><span class="nm">${esc(nom)}</span><span class="ds">${esc((resto ? resto + '. ' : '') + e[3])}</span></span></button>` +
    `<button class="fav" aria-pressed="${fav}" aria-label="${fav ? 'Quitar de' : 'Guardar en'} favoritos: ${esc(e[0])}">${ESTRELLA}</button></div>`;
}
const COMP = {};
function compilar(txt) {            // igual que _compilar en efectos.py
  if (COMP[txt]) return COMP[txt];
  const pasos = []; let ini = 0;
  for (const parte of txt.split('|')) for (let rep = 0; rep < 2; rep++) parte.trim().split(/\s+/).forEach((p, n) => {
    const [quien, d] = p.split(':'), dur = +(d || 1);
    pasos.push([ini, dur, quien === '*' ? ['123456'] : quien === '_' ? [] : quien.split('/'), n + rep]); ini += dur;
  });
  return COMP[txt] = { pasos, total: ini };
}
function colores([txt, seg, piso, pal], t) {
  if (!seg) return [...txt].map(c => [pal[+c], 1]);
  const { pasos, total } = compilar(txt), b0 = t / seg, ciclo = Math.floor(b0 / total), b = b0 - ciclo * total;
  let j = pasos.length - 1; while (pasos[j][0] > b) j--;
  return [0, 1, 2, 3, 4, 5].map(i => {
    const k = String((ciclo % 2 ? 5 - i : i) + 1), g = pasos[j][2].findIndex(x => x.includes(k));
    return g >= 0 ? [pal[(pasos[j][3] + g + ciclo) % 4], 1] : [pal[(ciclo + 3) % 4], piso];
  });
}
// ---------- qué color tiene cada foco en el segundo t: [[r,g,b] x 6] ----------
let PREV = null, LUGAR = {};
function focosDe(k, t) {
  const e = D.efectos[k];
  if (e[10]) return colores(e[10], t * e[7] / 100).map(([c, v]) => c.map(x => x * v));
  if (!PREV || LUGAR[k] === undefined) return APAGADOS;
  const [base, n] = LUGAR[k], q = t * PREV.fps % n, a = Math.floor(q), f = q - a;
  const lee = (c, i, m) => { const z = (base + c) * 18 + i * 3 + m, b = PREV.b[z >> 1]; return (z & 1 ? b & 15 : b >> 4) * 17; };
  return [0, 1, 2, 3, 4, 5].map(i => [0, 1, 2].map(m => lee(a, i, m) * (1 - f) + lee((a + 1) % n, i, m) * f));
}
const APAGADOS = Array(6).fill([0, 0, 0]);
async function cargarPrevias() {
  const j = await (await fetch('previas.json?v=' + VERSION)).json(), x = atob(j.d);
  j.b = Uint8Array.from(x, c => c.charCodeAt(0)); let z = 0; j.claves.forEach((k, i) => { LUGAR[k] = [z, j.cuadros[i]]; z += j.cuadros[i]; }); PREV = j;
}
const rgba = (c, a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
// ---------- la pared: seis focos alumbrando desde arriba, del 1 al 6 ----------
const MAPAS = {}, CURVA = new Uint8ClampedArray(4096).map((_, i) => 255 * Math.pow(i / 4095, 1 / 2.2));
const LINEAL = new Float32Array(256).map((_, i) => Math.pow(i / 255, 2));
function mapa(w, h, alto) {              // cuánta luz de cada foco le llega a cada punto de la pared (ángulo y distancia)
  const id = w + 'x' + h; if (MAPAS[id]) return MAPAS[id];
  const prof = .46, m = new Float32Array(w * h * 6);
  for (let i = 0; i < 6; i++) {
    let max = 0;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const dx = (x + .5) / w * 6 - i - .5, dy = (y + .5) / h * alto + .12, r = Math.hypot(dx, dy, prof);
      const v = Math.pow(dy / r, 3) * prof / Math.pow(r, 1.6) * (Math.exp(-((dx / (.46 + .085 * dy)) ** 2)) + .035); m[(y * w + x) * 6 + i] = v; if (v > max) max = v;
    }
    for (let j = i; j < m.length; j += 6) m[j] /= max;
  }
  return MAPAS[id] = m;
}
const IMAGEN = new WeakMap();
function iluminar(cv, cols, alto) {
  const w = cv.width, h = cv.height, m = mapa(w, h, alto || 5.4);
  let im = IMAGEN.get(cv); if (!im || im.width !== w || im.height !== h) { im = new ImageData(w, h); IMAGEN.set(cv, im); }
  const l = new Float32Array(18), d = im.data;
  for (let i = 0; i < 6; i++) for (let k = 0; k < 3; k++) l[i * 3 + k] = LINEAL[Math.max(0, Math.min(255, cols[i][k] | 0))];
  for (let j = 0, p = 0, q = 0; j < w * h; j++, p += 6, q += 4) {
    let R = .0075, G = .0055, B = .011;
    for (let i = 0; i < 6; i++) { const f = m[p + i]; R += f * l[i * 3]; G += f * l[i * 3 + 1]; B += f * l[i * 3 + 2]; }
    const x = Math.max(R, G, B), e = x * 1.9, t = (e / (1 + e)) * 1.28 / x, blanco = Math.max(0, x - .85) * .07;   // sube sin perder el color
    d[q] = CURVA[Math.min(4095, (R * t + blanco) * 4095 | 0)]; d[q + 1] = CURVA[Math.min(4095, (G * t + blanco) * 4095 | 0)]; d[q + 2] = CURVA[Math.min(4095, (B * t + blanco) * 4095 | 0)]; d[q + 3] = 255;
  }
  cv.getContext('2d').putImageData(im, 0, 0);
}
const QUIETO_PAGINA = matchMedia('(prefers-reduced-motion:reduce)').matches;
const VISTAS = new Set(), ojo = new IntersectionObserver(es => es.forEach(x => x.isIntersecting ? VISTAS.add(x.target) : VISTAS.delete(x.target)), { rootMargin: '40px' });
const mirar = raiz => raiz.querySelectorAll('.luz').forEach(c => ojo.observe(c));
let suaves = APAGADOS.map(c => [...c]), tFoto = 0, antes = 0, nCuadro = 0;
const DESTELLO = [0, 1, 2, 3, 4, 5].map(() => [null, 0]);          // lo que acabas de tocar, al tiro
function queHacen(dt) {                    // de qué color está cada foco ahora
  if (JUEGO === 'pintar') return PINT.map(c => c.map(v => v * Math.pow(S.brillo / 100, .6)));
  let cols = APAGADOS;
  if (S.actual) {
    const v = Motor.vivo && Motor.vivo(), e = D.efectos[S.actual];
    if (v) { const sube = Math.pow(S.brillo / 100, -.4); cols = [0, 1, 2, 3, 4, 5].map(i => [v[i * 3] * sube, v[i * 3 + 1] * sube, v[i * 3 + 2] * sube]); }
    else if (S.actual === 'mi_efecto' && INV && INV.cols.length === 6 && INV.mov === 'Fijo') cols = INV.cols;
    else { if (!S.quieto) tFoto += dt * S.velocidad / (e[7] || 100); cols = focosDe(S.actual, tFoto); }
  }
  if (JUEGO === 'tocar') cols = cols.map((c, i) => { const [x, t] = DESTELLO[i], f = x ? Math.max(0, 1 - (performance.now() - t) / 900) ** 2 : 0; return c.map((v, m) => Math.max(v, x ? x[m] * f : 0)); });
  return cols;
}
function cuadro(ahora) {
  requestAnimationFrame(cuadro);
  if (!D || document.hidden || ahora - antes < 30) return;
  const dt = Math.min(.1, (ahora - antes) / 1000); antes = ahora; nCuadro++;
  const cols = queHacen(dt);
  suaves = suaves.map((c, i) => c.map((v, m) => v + (cols[i][m] - v) * (cols[i][m] > v ? .75 : .4)));
  const cv = $('foto');
  if (scrollY < cv.clientHeight) {
    const an = cv.clientWidth > 700 ? 120 : 72, al = Math.round(an * cv.clientHeight / cv.clientWidth);
    if (cv.width !== an || cv.height !== al) { cv.width = an; cv.height = al; delete MAPAS[an + 'x' + al]; }
    iluminar(cv, suaves, 5.4);
  }
  if (nCuadro % 8 === 0) {
    const m = suaves.reduce((a, b) => Math.max(...b) > Math.max(...a) ? b : a), x = Math.max(...m), c = x > 40 ? m.map(v => v * 255 / x) : [255, 255, 255], e = document.documentElement.style;
    e.setProperty('--viva', `rgb(${c.map(v => v | 0)})`); e.setProperty('--sobre', c[0] * .3 + c[1] * .59 + c[2] * .11 > 120 ? '#15111c' : '#fff');
  }
  if (nCuadro % 2) return;
  const t = QUIETO_PAGINA ? 3 : ahora / 1000;
  VISTAS.forEach(cv => {
    if (!cv.isConnected) return VISTAS.delete(cv);
    const k = cv.closest('.card').dataset.k, inv = k.startsWith('inv:') && GUARDADOS[+k.slice(4)], e = inv ? null : D.efectos[k];
    const fija = inv ? true : !!e[9] && !!e[10]; if (fija && cv.dataset.lista) return;
    if (!inv && !e[10] && !PREV) return;
    iluminar(cv, inv ? [0, 1, 2, 3, 4, 5].map(i => inv.cols[i % inv.cols.length]) : focosDe(k, t), 5.4); if (fija) cv.dataset.lista = 1;
  });
}
requestAnimationFrame(cuadro);

function bloque(titulo, sub, ks) {
  const todo = ABIERTOS.has(titulo) || ks.length <= CORTE + 4;
  return `<section data-g="${esc(titulo)}">${titulo === TAB ? '' : `<h2>${esc(titulo)}</h2>`}<p class="sub">${esc(sub)}</p>` +
    `<div class="grid">${(todo ? ks : ks.slice(0, CORTE)).map(tarjeta).join('')}</div>` +
    (todo && ks.length <= CORTE + 4 ? '' : `<button class="mas">${todo ? 'Ver menos' : 'Ver las ' + ks.length}</button>`) + '</section>';
}
function pintaLista() {
  const q = plano($('buscar').value.trim());
  $('crear').hidden = TAB !== 'Crear' || !!q;
  let h = '';
  if (q) {
    const pals = q.split(/\s+/);
    const ks = Object.keys(D.efectos).sort((a, b) => b.startsWith('fj_') - a.startsWith('fj_')).filter(k => { const e = D.efectos[k], t = plano(e[0] + ' ' + e[2] + ' ' + e[3]); return e[2] !== 'Creado por ti' && pals.every(p => t.includes(p)); });
    h = ks.length ? `<section><h2>${ks.length} ${ks.length === 1 ? 'luz' : 'luces'}</h2><p class="sub">${ks.length > 60 ? 'Van los primeros 60. Escribe otra palabra para achicar la lista.' : 'En todas las pestañas'}</p><div class="grid">${ks.slice(0, 60).map(tarjeta).join('')}</div></section>`
      : '<p class="vacio">No hay luces con esas palabras. Prueba con un color, un lugar o un momento, como «rosa» o «leer».</p>';
  } else if (TAB === 'Favoritos') {
    const ks = FAV.filter(k => D.efectos[k]);
    if (GUARDADOS.length) h += `<section><h2>Tus inventos</h2><p class="sub">Los que guardaste al inventar o pintar</p><div class="grid">${GUARDADOS.map((g, i) => tarjetaInvento(g, i)).join('')}</div></section>`;
    h += ks.length ? `<section><h2>Favoritos</h2><p class="sub">Los que guardaste con la estrella</p><div class="grid">${ks.map(tarjeta).join('')}</div></section>`
      : GUARDADOS.length ? '' : '<p class="vacio">Todavía no guardas ninguno. Toca la estrella de una luz y aparece aquí.</p>';
  } else if (TAB !== 'Crear') {
    for (const g of D.categorias.find(c => c[0] === TAB)[1])
      h += bloque(g, D.sub[g], Object.keys(D.efectos).filter(k => D.efectos[k][2] === g && !ESCONDIDOS.has(k)));
  }
  $('lista').innerHTML = h; mirar($('lista'));
  pintaOreja();
}
function pintaPestanas() {
  $('pestanas').innerHTML = [...D.categorias.map(c => c[0]), 'Favoritos', 'Crear'].map(t => `<button aria-current="${t === TAB}" data-t="${t}">${t}</button>`).join('');
}
$('pestanas').onclick = e => {
  const b = e.target.closest('button'); if (!b) return;
  TAB = b.dataset.t; guardar('pestana15', TAB); $('buscar').value = '';
  $('pestanas').querySelectorAll('button').forEach(x => x.setAttribute('aria-current', x === b));
  pintaLista();
  const p = $('pestanas'); p.scrollTo({ left: b.offsetLeft - 60, behavior: 'smooth' });
  const tope = $('lista').offsetTop - p.offsetHeight - 26;
  if (scrollY > tope) scrollTo(0, tope);
};
let tBuscar; $('buscar').oninput = () => { clearTimeout(tBuscar); tBuscar = setTimeout(pintaLista, 150); };
$('lista').onclick = e => {
  const card = e.target.closest('.card'), mas = e.target.closest('.mas');
  if (mas) {
    const s = mas.closest('section'), g = s.dataset.g, cerrar = ABIERTOS.has(g);
    cerrar ? ABIERTOS.delete(g) : ABIERTOS.add(g); pintaLista();
    if (cerrar) document.querySelector(`section[data-g="${g}"]`).scrollIntoView();
  } else if (card) {
    const k = card.dataset.k;
    if (k.startsWith('inv:')) {
      const g = GUARDADOS[+k.slice(4)];
      if (e.target.closest('.fav')) { GUARDADOS = GUARDADOS.filter(x => x !== g); guardar('inventos', GUARDADOS); pintaLista(); }
      else { salirJuego(); usarInvento(g); }
      return;
    }
    if (e.target.closest('.fav')) {
      FAV = FAV.includes(k) ? FAV.filter(x => x !== k) : [...FAV, k]; guardar('fav', FAV);
      if (TAB === 'Favoritos' && !$('buscar').value) pintaLista(); else { const b = card.querySelector('.fav'), si = FAV.includes(k); b.setAttribute('aria-pressed', si); b.setAttribute('aria-label', (si ? 'Quitar de' : 'Guardar en') + ' favoritos: ' + D.efectos[k][0]); }
    } else { tocado = 0; salirJuego(); tFoto = 0; Motor.prender(k); }
  }
};

// ---------- estado que manda el motor ----------
function onEstado(n) {
  if (!D) return;
  const cambio = n.actual !== S.actual;
  if (cambio) tocado = 0;
  if (Date.now() - tocado < 1500) { n.brillo = S.brillo; n.velocidad = S.velocidad; }   // no le muevas la barra mientras la mueve
  S = { ...S, ...n };
  const e = S.actual && D.efectos[S.actual];
  document.querySelectorAll('.card').forEach(c => c.classList.toggle('act', c.dataset.k === S.actual));
  const [nom, resto] = !e ? ['Luces apagadas'] : S.actual === 'mi_efecto' && INV ? [INV.nombre] : e[0].split(' · ');
  if ($('ahora').textContent !== nom) { $('ahora').textContent = nom; $('ahora').classList.remove('entra'); void $('ahora').offsetWidth; $('ahora').classList.add('entra'); caber(); }
  $('detalle').textContent = S.actual === 'mi_efecto' && INV ? (INV.mov === 'Fijo' ? 'Inventada, se queda quieta' : 'Inventada, se mueve como ' + INV.mov) : e ? (resto ? resto + '. ' : '') + e[3] : 'Elige una, o deja que la app te invente otra';
  $('bQuieto').classList.toggle('on', !!S.quieto); $('bAuto').classList.toggle('on', !!S.auto); $('bTemp').classList.toggle('on', S.temp > 0);
  $('filaVel').hidden = !e || !!e[9] || S.actual === 'pintar' || S.actual === 'tocar' || S.actual === 'mi_efecto' && INV && INV.mov === 'Fijo';
  if (JUEGO && S.actual !== JUEGO && Date.now() - tJuego > 2500) salirJuego(); $('bQuieto').textContent = S.quieto ? 'Seguir' : 'Detener';
  pintaBarras(); pintaModos(); pintaOreja();
  if (!MIO_LISTO && S.mio) { MIO_LISTO = true; SEL = S.mio.colores.map(aHex); MOV = S.mio.mov; pintaCrear(); }
}
function caber() {                       // achica el nombre hasta que quepa la palabra más larga
  const h = $('ahora'); h.style.fontSize = '';
  for (let f = parseFloat(getComputedStyle(h).fontSize); h.scrollWidth > h.clientWidth + 1 && f > 22;) h.style.fontSize = (f -= 2) + 'px';
}
addEventListener('resize', caber); if (document.fonts) document.fonts.ready.then(caber);
function pintaBarras() {
  const e = S.actual && D.efectos[S.actual];
  for (const [id, out, v] of [['brillo', 'vb', S.brillo], ['velocidad', 'vv', S.velocidad]]) {
    const el = $(id); if (+el.value !== v) el.value = v;
    el.style.setProperty('--p', (v - el.min) / (el.max - el.min) * 100 + '%');
    $(out).textContent = id === 'velocidad' && e && e[9] ? 'Fijo' : v + '%';
  }
  $('bReset').hidden = !e || (S.brillo === e[8] && (e[9] || S.velocidad === e[7]));
}
for (const id of ['brillo', 'velocidad']) $(id).oninput = () => { tocado = Date.now(); S[id] = +$(id).value; pintaBarras(); Motor.ajustar(id, S[id]); };
$('bReset').onclick = () => { tocado = 0; Motor.restablecer(); };
function pintaModos() {
  const c = [];
  if (S.auto) c.push(`Al azar: ${D.tipos[S.auto.tipo][0].toLowerCase()}, cada ${S.auto.cada} min`);
  if (S.temp > 0) { const m = Math.ceil(S.temp / 60); c.push('Se apaga en ' + (m >= 60 ? Math.floor(m / 60) + ' h ' + m % 60 + ' min' : m + ' min')); }
  if (S.dj && S.actual) {
    if (S.dj.vibra && /^(dj|pz_vibra)$/.test(S.actual)) c.push(`<i style="background:${S.dj.color}"></i>${esc(S.dj.vibra.replace(/^\S+\s/, ''))}`);
    if (S.actual === 'dj' && S.dj.a_tiempo) c.push(esc(S.dj.estilo.replace('✨ ', '')));
    c.push(S.dj.a_tiempo && S.dj.bpm ? `Pegado al ritmo, ${S.dj.bpm} BPM` : S.dj.volumen < .03 ? 'No escucho música' : 'Buscando el ritmo');
  }
  if (S.mic) c.push(esc(S.mic));
  const h = c.map(x => `<span class="chip">${x}</span>`).join('');
  if ($('modos').innerHTML !== h) $('modos').innerHTML = h;
}

// ---------- con qué micrófono escucha (solo con el Mac) ----------
let orejaT = 0;
function pintaOreja() {
  const conMusica = S.actual && D.efectos[S.actual][5];
  $('oreja').hidden = !Motor.oreja || !(TAB === 'Música' || conMusica) || !!$('buscar').value.trim();
  if ($('oreja').hidden) return;
  $('oreja').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b.dataset.o === S.oreja));
  const oye = S.dj && S.dj.oye, cambiando = Date.now() - orejaT < 8000;
  $('orejaTxt').textContent = !conMusica ? (S.oreja === 'iphone' ? 'Deja el iPhone al lado del HomePod y elige un efecto de música.' : 'Elige un efecto de música para empezar a escuchar.')
    : oye === S.oreja ? (oye === 'iphone' ? 'Escuchando por el iPhone. Déjalo al lado del HomePod.' : 'Escuchando por el Mac.')
    : cambiando ? 'Cambiando de micrófono…'
    : S.oreja === 'iphone' && oye === 'mac' ? 'El Mac todavía no ve el iPhone, así que escucha con el suyo. Déjalo bloqueado al lado del HomePod y se cambia solo.' : 'Esperando el micrófono…';
}
$('oreja').onclick = e => { const b = e.target.closest('button'); if (b) { orejaT = Date.now(); S.oreja = b.dataset.o; pintaOreja(); Motor.oreja(b.dataset.o); } };

// ---------- botones de abajo ----------
$('stop').onclick = () => { salirJuego(); Motor.parar(); };
$('bQuieto').onclick = () => Motor.quieto(!S.quieto);
function hoja(t, p, h, alTocar) {
  $('hT').textContent = t; $('hP').textContent = p; $('hO').innerHTML = h; $('hoja').hidden = false; $('hC').focus({ preventScroll: true });
  $('hO').onclick = e => { const b = e.target.closest('button'); if (b) alTocar(b); };
}
const cerrarHoja = () => { $('hoja').hidden = true; };
$('hC').onclick = cerrarHoja;
$('hoja').onclick = e => { if (e.target.id === 'hoja') cerrarHoja(); };
document.addEventListener('keydown', e => { if (e.key === 'Escape') cerrarHoja(); });
let tipo = 'tranquilo';
$('bAuto').onclick = () => hoja('Al azar', 'Va cambiando solo de efecto, cada uno con su velocidad e intensidad.',
  '<h3>Qué efectos</h3><div class="ops">' + Object.entries(D.tipos).map(([k, v]) => `<button data-t="${k}" aria-pressed="${k === tipo}">${v[0]}</button>`).join('') + '</div>' +
  '<h3>Cambiar cada</h3><div class="ops">' + [1, 3, 5, 10].map(m => `<button data-m="${m}">${m} min</button>`).join('') +
  (S.auto ? '<button class="full" data-off="1">Desactivar</button>' : '') + '</div>', b => {
    if (b.dataset.t) { tipo = b.dataset.t; $('hO').querySelectorAll('[data-t]').forEach(x => x.setAttribute('aria-pressed', x === b)); return; }
    Motor.aleatorio(b.dataset.off ? null : tipo, +b.dataset.m); cerrarHoja();
  });
$('bTemp').onclick = () => hoja('Apagar en', 'Las luces se apagan solas cuando se acabe el tiempo.',
  '<div class="ops">' + [[15, '15 min'], [30, '30 min'], [60, '1 hora'], [90, '1 h 30'], [120, '2 horas'], [180, '3 horas']].map(([m, n]) => `<button data-m="${m}">${n}</button>`).join('') +
  (S.temp > 0 ? '<button class="full" data-m="0">Cancelar el timer</button>' : '') + '</div>', b => { Motor.temporizador(+b.dataset.m); cerrarHoja(); });

// ---------- crear ----------
const COLS = ['ff0000', 'ff3c00', 'ff7800', 'ffb400', 'ffe600', 'b4ff00', '00ff3c', '00ffa0', '00e6ff', '0096ff', '0028ff', '5a00ff', '9600ff', 'd200ff', 'ff00c8', 'ff0078',
  'ffffff', 'ffb4c8', 'ffc8a0', 'fff0a0', 'b4ffc8', 'a0e6ff', 'c8b4ff', 'ffa0e6'];
const aHex = c => c.map(x => x.toString(16).padStart(2, '0')).join('');
const deHex = h => [0, 2, 4].map(j => parseInt(h.slice(j, j + 2), 16));
let SEL = ['ff0078', '9600ff', 'ff7800'], MOV = 'Ola', MIO_LISTO = false;
function pintaCrear() {
  $('paleta').innerHTML = COLS.map(c => `<button aria-label="Color ${c}" aria-pressed="${SEL.includes(c)}" data-c="${c}" style="background:#${c}"></button>`).join('');
  $('elegidos').innerHTML = SEL.length ? SEL.map((c, i) => `<span style="background:#${c}">${i + 1}</span>`).join('') : 'Toca los colores de arriba';
  $('nsel').textContent = SEL.length + ' de 6';
  $('prenderMio').disabled = !SEL.length;
  $('movs').innerHTML = Object.entries(D.movs).map(([g, l]) => `<div class="gr">${g}</div>` + l.map(m => `<button class="mv" aria-pressed="${m === MOV}" data-m="${m}">${m}</button>`).join('')).join('');
}
$('paleta').onclick = e => { const b = e.target.closest('button'); if (!b) return; const c = b.dataset.c; SEL = SEL.includes(c) ? SEL.filter(x => x !== c) : SEL.length < 6 ? [...SEL, c] : SEL; pintaCrear(); };
$('elegidos').onclick = e => { const s = e.target.closest('span'); if (s) { SEL.splice(+s.textContent - 1, 1); pintaCrear(); } };
$('movs').onclick = e => { const b = e.target.closest('.mv'); if (b) { MOV = b.dataset.m; pintaCrear(); } };
$('prenderMio').onclick = () => { salirJuego(); usarInvento({ nombre: 'Tu mezcla', cols: SEL.map(deHex), mov: MOV }); };

// ======================= Jugar =======================
let ESCONDIDOS = new Set(), JUEGO = null, tJuego = 0, TINTA = 'ff0000', PINT = APAGADOS.map(c => [...c]);
let INV = guardado('invento', null), GUARDADOS = guardado('inventos', []), ESTILO = 'Cualquiera';
const uno = l => l[Math.floor(Math.random() * l.length)], azarEntre = (a, b) => a + Math.random() * (b - a);
const TINTAS = ['ff0000', 'ff5000', 'ffb000', 'ffe800', '80ff00', '00ff30', '00ffb0', '00d0ff', '0070ff', '0010ff', '7000ff', 'ff00c0', 'ff0060'];
function tono(h, s = 1, v = 1) {
  const f = n => { const k = (n + h * 6) % 6; return Math.round(255 * v * (1 - s * Math.max(0, Math.min(k, 4 - k, 1)))); };
  return [f(5), f(3), f(1)];
}
// ---- Inventa una: colores que combinan + un movimiento + un nombre, distinto cada vez ----
const COSA = ['Mango', 'Pantera', 'Volcán', 'Cometa', 'Sirena', 'Jaguar', 'Tucán', 'Medusa', 'Guayaba', 'Cobra', 'Selva', 'Martini', 'Cassette', 'Planeta', 'Tigre', 'Pulpo', 'Diamante', 'Tornado', 'Maracuyá', 'Motel', 'Dragón', 'Flamenco', 'Karaoke', 'Satélite', 'Coctel', 'Iguana', 'Perla', 'Trueno', 'Papaya', 'Espejismo'];
const COMO = ['de medianoche', 'en Tokio', 'a las 3', 'sin dormir', 'en llamas', 'del futuro', 'bajo cero', 'con hielo', 'de otro planeta', 'en Marte', 'al revés', 'sin frenos', 'en cámara lenta', 'bajo el agua', 'en La Habana', 'con limón', 'de contrabando', 'en Las Vegas', 'de domingo', 'sin permiso', 'en el espacio', 'con chile', 'a escondidas', 'de verano'];
function paletaNueva() {
  const h = Math.random(), giro = azarEntre(-.03, .03);
  const t = uno([[0, .5], [0, .33, .66], [0, .08, .5], [0, .42, .58], [0, .25, .5, .75], [0, .08, .16, .58], [0, .12, .24, .36], [0, .5, .05, .55]]);
  const p = t.map((x, i) => tono((h + x + giro * i + 1) % 1, 1, 1));
  if (Math.random() < .22) p.push([255, 235, 215]);
  return p.sort(() => Math.random() - .5);
}
function inventar() {
  const estilo = ESTILO === 'Cualquiera' ? uno(['Fija', 'Tranquila', 'Tranquila', 'Loca', 'Loca']) : ESTILO, p = paletaNueva();
  let cols = p, mov = 'Fijo';
  if (estilo === 'Fija') cols = [...uno(['000111', '010101', '012210', '011110', '012012', '001122', '010010', '012321', '000010', '012120', '110011', '012330'])].map(c => p[+c % p.length]);
  else mov = uno(D.vivos[estilo === 'Tranquila' ? 'Tranquilas' : 'Locas'].filter(m => !INV || m !== INV.mov));
  usarInvento({ nombre: uno(COSA) + ' ' + uno(COMO), cols, mov });
}
function usarInvento(g) { INV = g; guardar('invento', g); tocado = 0; tFoto = 0; Motor.mio(g.cols, g.mov); if (S.actual === 'mi_efecto') onEstado({}); }
function tarjetaInvento(g, i) {
  return `<div class="card" data-k="inv:${i}"><button class="ir"><canvas class="luz" width="36" height="46"></canvas><span class="txt"><span class="nm">${esc(g.nombre)}</span><span class="ds">${g.mov === 'Fijo' ? 'Quieta' : 'Se mueve como ' + esc(g.mov)}</span></span></button>` +
    `<button class="fav" aria-pressed="true" aria-label="Borrar ${esc(g.nombre)}">${ESTRELLA}</button></div>`;
}
function guardarInvento(g, b) {
  if (!GUARDADOS.some(x => x.nombre === g.nombre)) { GUARDADOS = [g, ...GUARDADOS].slice(0, 60); guardar('inventos', GUARDADOS); if (TAB === 'Favoritos') pintaLista(); }
  b.textContent = 'Guardada en Favoritos'; setTimeout(() => { if (b.isConnected) b.textContent = 'Guardar'; }, 1800);
}
$('jInventar').onclick = () => { if (JUEGO) salirJuego(); inventar(); PANEL = 'inventar'; pintaPanel(); scrollTo({ top: 0, behavior: 'smooth' }); };
// ---- Pintar y Tocar: la pared de arriba responde a los dedos ----
let PANEL = null, CINTA = null, vuelta = null;         // CINTA: ritmo grabado [[ms, foco, color]]
function pintaPanel() {
  const p = $('panel'); p.hidden = !PANEL; $('jPintar').setAttribute('aria-pressed', JUEGO === 'pintar'); $('jTocar').setAttribute('aria-pressed', JUEGO === 'tocar');
  document.body.classList.toggle('jugando', !!JUEGO); document.body.classList.toggle('con-panel', !!PANEL); if (!PANEL) return;
  const b = (a, t, si) => `<button data-a="${a}"${si === undefined ? '' : ` aria-pressed="${si}"`}>${t}</button>`;
  if (PANEL === 'inventar') { p.innerHTML = '<p>Toca otra vez y sale una distinta. ¿Cómo la quieres?</p><div class="accs cuatro">' + ['Cualquiera', 'Fija', 'Tranquila', 'Loca'].map(x => b('estilo:' + x, x, x === ESTILO)).join('') + '</div><div class="accs">' + b('guardar', 'Guardar') + '</div>'; return; }
  const tocar = PANEL === 'tocar';
  p.innerHTML = `<p>${tocar ? 'Toca los números de arriba, con varios dedos si quieres.' : 'Elige un color y pasa el dedo por los números de arriba.'}</p><div class="tintas">` +
    `<button class="azar" data-c="azar" aria-label="Color al azar" aria-pressed="${TINTA === 'azar'}"></button>` + TINTAS.map(c => `<button data-c="${c}" aria-label="Color ${c}" aria-pressed="${TINTA === c}" style="background:#${c}"></button>`).join('') +
    (tocar ? '' : `<button class="nada" data-c="000000" aria-label="Apagar ese foco" aria-pressed="${TINTA === '000000'}"></button>`) + `<button data-c="fff0e0" aria-label="Blanco" aria-pressed="${TINTA === 'fff0e0'}" style="background:#fff0e0"></button></div><div class="accs">` +
    (tocar ? (CINTA && CINTA.lista ? b('borrar', 'Parar el ritmo') : CINTA ? b('repetir', 'Repetir lo que toqué') : b('grabar', 'Grabar un ritmo')) : b('todas', 'Todas igual') + b('revolver', 'Revolver') + b('guardar', 'Guardar')) + b('salir', 'Listo') + '</div>';
}
function entrarJuego(j) {
  if (JUEGO === j) return salirJuego();
  pararCinta(); 
  if (j === 'pintar') {                                  // parte con los colores que ya había
    const hay = suaves.some(c => Math.max(...c) > 25);
    PINT = hay ? suaves.map(c => { const m = Math.max(...c); return m < 20 ? [0, 0, 0] : c.map(v => Math.round(v * 255 / m)); }) : ['ff0000', '0010ff', 'ff0000', '0010ff', 'ff0000', '0010ff'].map(deHex);
    Motor.pintar(PINT);
  } else { TINTA = 'azar'; Motor.prender('tocar'); }
  JUEGO = PANEL = j; tJuego = Date.now(); pintaPanel(); scrollTo({ top: 0, behavior: 'smooth' });
}
function salirJuego() { if (!JUEGO && !PANEL) return; pararCinta(); JUEGO = PANEL = null; pintaPanel(); }
$('jPintar').onclick = () => entrarJuego('pintar'); $('jTocar').onclick = () => entrarJuego('tocar');
$('dedos').innerHTML = [1, 2, 3, 4, 5, 6].map(n => `<button data-n="${n - 1}" aria-label="Foco ${n}">${n}</button>`).join('');
const colorTinta = () => TINTA === 'azar' ? deHex(uno(TINTAS)) : deHex(TINTA), DEDO = {};
function golpear(n, col) { DESTELLO[n] = [col, performance.now()]; Motor.tocar(n, col); }
function usarFoco(n) {
  tJuego = Date.now(); const c = colorTinta();
  if (JUEGO === 'pintar') { PINT[n] = c; Motor.pintar(PINT); }
  else { golpear(n, c); if (CINTA && !CINTA.lista) { if (!CINTA.golpes.length) CINTA.t0 = performance.now(); CINTA.golpes.push([performance.now() - CINTA.t0, n, c]); } }
}
const focoEn = e => Math.max(0, Math.min(5, Math.floor(e.clientX / innerWidth * 6)));
$('dedos').onpointerdown = e => { e.preventDefault(); DEDO[e.pointerId] = focoEn(e); try { $('dedos').setPointerCapture(e.pointerId); } catch (x) { } usarFoco(DEDO[e.pointerId]); };
$('dedos').onpointermove = e => { if (DEDO[e.pointerId] === undefined) return; const n = focoEn(e); if (n !== DEDO[e.pointerId]) { DEDO[e.pointerId] = n; usarFoco(n); } };
$('dedos').onpointerup = $('dedos').onpointercancel = e => { delete DEDO[e.pointerId]; };
$('dedos').onclick = e => { if (e.detail === 0 && e.target.dataset.n) usarFoco(+e.target.dataset.n); };       // con teclado
document.addEventListener('keydown', e => { if (JUEGO && !e.repeat && /^[1-6]$/.test(e.key) && e.target.tagName !== 'INPUT') usarFoco(+e.key - 1); });
function pararCinta() { clearInterval(vuelta); vuelta = null; CINTA = null; }
function repetir() {
  const g = CINTA.golpes; if (!g.length) { pararCinta(); return; }
  const fin = g[g.length - 1][0], paso = g.length > 1 ? fin / (g.length - 1) : 600, largo = Math.max(400, fin + Math.min(900, paso)), t0 = performance.now(); let v = 0, i = 0;
  CINTA.lista = true;
  vuelta = setInterval(() => { const t = performance.now() - t0; while (t >= v * largo + g[i][0]) { golpear(g[i][1], g[i][2]); if (++i === g.length) { i = 0; v++; } } }, 12);
}
$('panel').onclick = e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.c) { TINTA = b.dataset.c; pintaPanel(); return; }
  const [a, x] = b.dataset.a.split(':');
  if (a === 'estilo') { ESTILO = x; inventar(); }
  else if (a === 'guardar') return guardarInvento(JUEGO === 'pintar' ? { nombre: uno(COSA) + ' ' + uno(COMO), cols: PINT.map(c => [...c]), mov: 'Fijo' } : INV, b);
  else if (a === 'todas') { const c = colorTinta(); PINT = PINT.map(() => [...c]); Motor.pintar(PINT); }
  else if (a === 'revolver') { const p = paletaNueva(); PINT = PINT.map(() => uno(p)); Motor.pintar(PINT); }
  else if (a === 'grabar') CINTA = { golpes: [] };
  else if (a === 'repetir') repetir();
  else if (a === 'borrar') pararCinta();
  else if (a === 'salir') return salirJuego();
  pintaPanel();
};

async function arrancar() {
  try { D = await (await fetch('datos.json?v=' + VERSION)).json(); }
  catch (e) { $('aviso').hidden = false; $('aviso').textContent = 'No se pudieron cargar los efectos. Recarga la página.'; return; }
  if (![...D.categorias.map(c => c[0]), 'Favoritos', 'Crear'].includes(TAB)) TAB = 'Fijas';
  ESCONDIDOS = new Set(D.ocultos);
  pintaPestanas(); pintaLista(); pintaCrear(); pintaBarras(); cargarPrevias();
  document.querySelector('#pestanas [aria-current=true]').scrollIntoView({ inline: 'center', block: 'nearest' });
  Motor.iniciar();
}
