"use strict";
// La página. No sabe cómo se manejan las luces: eso lo hace motor.js (celu por Bluetooth, o Mac por WiFi).
const VERSION='22';
const $ = id => document.getElementById(id);
const guardado = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } };
const guardar = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { } };
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const plano = s => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const ESTRELLA = '<svg viewBox="0 0 24 24"><path d="m12 3.500 2.600 5.400 5.900.8-4.300 4.100 1 5.900-5.200-2.800-5.200 2.800 1-5.900-4.300-4.100 5.900-.8z"/></svg>';
const CORTE = 9;

let D = null;                                   // datos.json
let S = { actual: null, auto: null, temp: 0, dj: null, brillo: 100, velocidad: 100, quieto: false };
let FAV = guardado('fav', []), TAB = guardado('pestana16', 'Fijas'), ABIERTOS = new Set(), tocado = 0;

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
const LINEAL = new Float32Array(256).map((_, i) => Math.pow(i / 255, 1.3));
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
    let R = .006, G = .0045, B = .009;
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
    iluminar(cv, inv ? coloresInvento(inv) : focosDe(k, t), 5.4); if (fija) cv.dataset.lista = 1;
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
    const gs = D.categorias.find(c => c[0] === TAB)[1];
    if (gs.length > 4) h += `<div id="atajos" role="group" aria-label="Ir a un grupo">${gs.map(g => `<button class="atajo" data-g="${esc(g)}">${esc(g)}</button>`).join('')}</div>`;
    for (const g of gs)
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
  if (ELIGE && b.dataset.t === 'Crear') return;
  TAB = b.dataset.t; guardar('pestana16', TAB); $('buscar').value = '';
  $('pestanas').querySelectorAll('button').forEach(x => x.setAttribute('aria-current', x === b));
  pintaLista();
  const p = $('pestanas'); p.scrollTo({ left: b.offsetLeft - 60, behavior: 'smooth' });
  const tope = $('lista').offsetTop - p.offsetHeight - 26;
  if (scrollY > tope) scrollTo(0, tope);
};
let tBuscar; $('buscar').oninput = () => { clearTimeout(tBuscar); tBuscar = setTimeout(pintaLista, 150); };
$('lista').onclick = e => {
  const at = e.target.closest('.atajo');
  if (at) return scrollTo({ top: document.querySelector(`section[data-g="${at.dataset.g}"]`).getBoundingClientRect().top + scrollY - $('pestanas').offsetHeight - 12, behavior: QUIETO_PAGINA ? 'auto' : 'smooth' });
  const card = e.target.closest('.card'), mas = e.target.closest('.mas');
  if (mas) {
    const s = mas.closest('section'), g = s.dataset.g, cerrar = ABIERTOS.has(g);
    cerrar ? ABIERTOS.delete(g) : ABIERTOS.add(g); pintaLista();
    if (cerrar) document.querySelector(`section[data-g="${g}"]`).scrollIntoView();
  } else if (card) {
    const k = card.dataset.k;
    if (k.startsWith('inv:')) {
      if (ELIGE) { $('eligeTxt').textContent = 'Tus inventos no sirven para esto. Elige una de otra pestaña.'; return; }
      const g = GUARDADOS[+k.slice(4)];
      if (e.target.closest('.fav')) { GUARDADOS = GUARDADOS.filter(x => x !== g); guardar('inventos', GUARDADOS); pintaLista(); }
      else { salirJuego(); usarInvento(g); }
      return;
    }
    if (ELIGE) return elegida(k);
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
  $('detalle').textContent = S.actual === 'mi_efecto' && INV ? dice(INV) : e ? (resto ? resto + '. ' : '') + e[3] : 'Elige una, o deja que la app te invente otra';
  $('bQuieto').classList.toggle('on', !!S.quieto); $('bAuto').classList.toggle('on', !!S.auto); $('bTemp').classList.toggle('on', S.temp > 0);
  $('filaVel').hidden = !e || !!e[9] || S.actual === 'pintar' || S.actual === 'tocar' || S.actual === 'mi_efecto' && (inventoFijo(INV) || esNoche(INV));
  if (JUEGO && S.actual !== JUEGO && Date.now() - tJuego > 2500) salirJuego(); $('bQuieto').textContent = S.quieto ? 'Seguir' : 'Detener';
  pintaBarras(); pintaModos(); pintaOreja();
  if (!MIO_LISTO && S.mio && !/^=|\|/.test(S.mio.mov)) { MIO_LISTO = true; SEL = S.mio.colores.map(aHex); MOV = S.mio.mov; pintaCrear(); }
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
    if (S.actual === 'dj') { if (S.dj.genero || S.dj.parte) c.push(`<i style="background:${S.dj.color}"></i>${esc([S.dj.genero, S.dj.parte.toLowerCase()].filter(Boolean).join(', '))}`); }
    else if (S.dj.vibra && S.actual === 'pz_vibra') c.push(`<i style="background:${S.dj.color}"></i>${esc(S.dj.vibra.replace(/^\S+\s/, ''))}`);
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
let INV = guardado('invento', null), GUARDADOS = guardado('inventos', []), ESTILO = 'Sorpresa';
const uno = l => l[Math.floor(Math.random() * l.length)], azarEntre = (a, b) => a + Math.random() * (b - a);
const TINTAS = ['ff0000', 'ff5000', 'ffb000', 'ffe800', '80ff00', '00ff30', '00ffb0', '00d0ff', '0070ff', '0010ff', '7000ff', 'ff00c0', 'ff0060'];
function tono(h, s = 1, v = 1) {
  const f = n => { const k = (n + h * 6) % 6; return Math.round(255 * v * (1 - s * Math.max(0, Math.min(k, 4 - k, 1)))); };
  return [f(5), f(3), f(1)];
}
// ---- Inventa una: colores que combinan + un movimiento + un nombre, distinto cada vez ----
const COSA = ['Mango', 'Pantera', 'Volcán', 'Cometa', 'Sirena', 'Jaguar', 'Tucán', 'Guayaba', 'Selva', 'Martini', 'Cassette', 'Tigre', 'Tornado', 'Maracuyá', 'Dragón', 'Flamenco', 'Satélite', 'Coctel', 'Iguana', 'Trueno', 'Papaya', 'Espejismo'];
const COMO = ['de medianoche', 'en Tokio', 'a las 3', 'sin dormir', 'en llamas', 'del futuro', 'con hielo', 'en Marte', 'al revés', 'sin frenos', 'en La Habana', 'con limón', 'de contrabando', 'en Las Vegas', 'sin permiso', 'en el espacio', 'de verano'];
const SUAVES = ['Seda', 'Luna', 'Durazno', 'Canela', 'Nube', 'Terciopelo', 'Miel', 'Pétalo', 'Brisa', 'Lavanda', 'Siesta', 'Marea', 'Almendra', 'Rocío', 'Susurro', 'Perla'];
const COMO2 = ['de domingo', 'en voz baja', 'en cámara lenta', 'con lluvia', 'bajo las sábanas', 'sin apuro', 'de abril', 'frente al mar', 'a escondidas', 'de madrugada', 'con vainilla', 'de invierno'];
// paletas armadas a mano: el primero manda, el segundo acompaña, el tercero y el cuarto dan el acento
const PALETAS = {
  'Romántica': ['ffb38a c9a2ff ff9db4', 'ff9aa8 ffd0c0 f0a0e8', 'ffa884 a4b4ff e0a4f0', 'd85090 ff9c8c ffc8a0', 'b04078 ffa07c e890c0', 'ffa04c d0485c ff8c90', 'e888b0 b890f0 ffd8c0', 'c03c58 ff8488 ffb070', '9060d0 ff90b8 ffc0a0', 'f07868 ffac78 e080b0'],
  'Relajo': ['5078c8 4c98b0 d0e8ff', 'ffa87c ff9c94 ffe2bc', '3878c8 48c8c0 ffd0a0', '6858d0 5090e0 c0a8ff', '28a078 60d0b0 ffe0a0', 'd87848 ffb070 a070c0', '4060c0 9070e0 ff9898', '308898 70c8b0 ffc890', '8870d8 c090f0 ffb898', 'e8a058 d07068 8068b8'],
  'Amigos': ['ff5040 3850f0 ffb050', 'e83090 4838d8 ff8040 ffe8d0', '1850d0 30d8d8 ff6098', 'ff7050 ffc050 e040a0 40c8c0', '7030e0 f030a0 ffa040', 'ff8830 d83870 5040d0 ffd890', '10a0b0 ff6c20 ffd078', 'f04080 ffb848 30c8b0', '6030c8 30a0e8 ffa860', 'c02880 ff7848 48d0c0'],
  'Loca': ['ff2028 1838f8 ffb830', 'ff3c98 38d0f0 6028e0', '48e080 a030f0 ff5040', 'ff6018 7018f0 20d0c0', 'ffd030 f02080 2048f0', 'e020c0 20e0b0 ffa020', 'ff1848 ffc020 20a0ff', '9028ff b8f030 ff4080'],
};
PALETAS.Gamer = ['ff2880 20d0f0 7030ff', '20c8ff 40e080 b040ff', 'ff3028 6020c0 ffc040', '80f020 6020c0 20d0c0', 'ff60b0 40d0f0 8040e8', '2080ff ff7818 8040d0', 'ffe020 ff3060 2050ff', '20f080 1080ff d030f0'];
PALETAS.Noche = ['2838a8 ffb468 6848b8', '182c98 4868d0 c8d8ff', 'ffa050 c04890 5838c0', '3040c8 ff3078 20a0f0', '482890 8868f0 ffb070', '1c3ca0 2088b0 a8a0ff', 'a050c8 3848d0 ff8888'];
PALETAS['Una luz'] = ['ffb468', 'ff9848', '4868ff', 'ff3098', 'ff2828', '9050f0', 'b8d0ff', '28c8c0'];
PALETAS.Fija = [...PALETAS.Amigos, ...PALETAS['Romántica'], ...PALETAS.Relajo, ...PALETAS.Loca];
const FOCO = h => { const v = deHex(h).map(x => Math.pow(x / 255, 2.2)), m = Math.max(...v); return v.map(x => x / m * 255); };   // de color de pantalla a ampolleta
const fuerza = (c, f) => c.map(v => Math.round(v * f * f * f));
function variar(h) {                       // corre apenas el tono, para que nunca salga igual
  const [r, g, b] = deHex(h).map(x => x / 255), M = Math.max(r, g, b), m = Math.min(r, g, b), d = M - m || 1e-6;
  const t = (M === r ? (g - b) / d + 6 : M === g ? (b - r) / d + 2 : (r - g) / d + 4) / 6;
  return aHex(tono((t + azarEntre(-.028, .028) + 1) % 1, d / M, M));
}
// lo que entiende cuando le escriben: [palabras, colores, ánimo]
const SABE = [
  ['rojo roja rojos pasion fuego infierno', 'ff2028 f04030 ff7030'], ['azul azules', '2050f0 3890f0 1830b0'], ['celeste cielo', '58b8f8 a0d8ff 3880e0'], ['verde verdes', '30c060 70e080 108858'],
  ['morado morada violeta purpura uva', '8838e8 b060f0 5828c0'], ['lila lavanda', 'b890ff d8a8ff 8868e0'], ['rosa rosado rosada', 'ff80a8 ffa8c0 f04888'], ['fucsia magenta', 'ff2090 d020b0 ff60b0'],
  ['naranjo naranja anaranjado', 'ff8028 ffa040 f05020'], ['amarillo amarilla limon', 'ffd030 ffe070 f0a020'], ['dorado oro champana champagne', 'ffb858 ffd898 e08830'], ['turquesa calipso menta', '30d0c0 80e8d0 1898a8'],
  ['blanco blanca clara claro', 'fff0e0 ffe0c0 ffd0a0'], ['cafe chocolate canela', 'd07838 a04828 ffb880'], ['durazno melon', 'ffb08c ff9078 ffd0b0'],
  ['mar playa oceano isla costa', '2078d8 38c8d0 ffd098', 'Relajo'], ['caribe tropical tropico hawaii brasil', '20c8c0 ff6850 ffc040', 'Amigos'], ['atardecer ocaso crepusculo', 'ff9040 f05868 8848c0', 'Relajo'],
  ['amanecer', 'ffb888 f890a8 88a8f0', 'Relajo'], ['bosque selva jardin planta plantas', '209058 70c068 ffc878', 'Relajo'], ['lluvia tormenta trueno rayo relampago', '4870c0 6848c0 c8e0ff', 'Noche'], ['nieve hielo invierno frio', 'b0d8ff 5090f0 e8f4ff', 'Relajo'],
  ['espacio galaxia universo estrellas planeta luna', '5028c0 2848d8 e058c0', 'Relajo'], ['noche medianoche madrugada lofi', '3838b8 6830b8 ffb070', 'Noche'], ['fogata chimenea velas vela', 'e04828 ff8838 ffd090', 'Relajo'], ['verano piscina', '28b8e0 ff7890 ffd860', 'Amigos'],
  ['otono', 'e07028 c83830 f0b048', 'Relajo'], ['primavera flor flores', 'ff90b8 88d070 ffe090', 'Relajo'], ['desierto marte', 'e07040 ffb070 9858b0'], ['aurora', '40e090 28b0b0 9050e8', 'Relajo'],
  ['tokio neon cyberpunk futuro', 'ff3098 30c8f0 6828d8', 'Amigos'], ['las vegas casino', 'ffb840 f02838 a030d0', 'Loca'], ['halloween terror miedo', 'ff6818 6020b8 50c030', 'Loca'], ['navidad pascua', 'e02838 28a850 ffc868', 'Amigos'],
  ['mango', 'ffb030 ff7828 f04038'], ['sandia frutilla cereza', 'ff3858 ff8098 50c878'], ['vino uva', 'a02050 d84060 ffb078', 'Romántica'], ['algodon azucar chicle dulce tierno tierna ternura', 'ff98c0 c0a8ff ffd0b0', 'Romántica'],
  ['amor pareja cita novia novio polola pololo romantico romantica beso abrazo corazon sexy sensual aniversario', 'f07090 ffb090 a070d8', 'Romántica'],
  ['relajo relajar relajada tranquilo tranquila calma paz dormir descansar leer meditar yoga suave chill siesta', 'ffb080 a090e0 70a8d8', 'Relajo'],
  ['amigo amigos amigas previa junta cumple cumpleanos asado brindis conversar', 'ff7050 e040a0 ffc058', 'Amigos'],
  ['fiesta carrete disco loco loca perreo reggaeton bailar baile rave electronica techno', 'ff2890 4040f0 ffb030', 'Loca'],
  ['gamer juego jugar videojuego play consola setup stream', 'ff2880 20d0f0 7030ff', 'Gamer'], ['soledad solo sola lampara vela triste', 'ffb468 4868ff 9050f0', 'Una luz'],
  ['fijo fija quieto quieta', '', 'Fija'], ['lento lenta', '', 'Relajo'], ['rapido rapida fuerte energia', '', 'Loca'],
].map(([p, c, a]) => [new Set(p.split(' ')), c ? c.split(' ') : [], a]);
let PEDIDO = '', DICE = '';
function entender(txt) {
  const ps = plano(txt).split(/[^a-z0-9]+/).filter(p => p.length > 2), hay = SABE.filter(x => ps.some(p => x[0].has(p) || x[0].has(p.replace(/(e?s)$/, ''))));
  const animo = (hay.filter(x => x[2]).pop() || [])[2], soloColor = hay.filter(x => SABE.indexOf(x) < 15), mandan = soloColor.length ? soloColor : hay.filter(x => x[1].length);
  const pal = []; for (let j = 0; j < 3; j++) for (const x of mandan) if (pal.length < 4 && x[1][j]) pal.push(x[1][j]);
  return { hay: hay.length > 0, animo, pal };
}
function inventar(dejar) {                 // dejar: 'colores' o 'mov' = se queda con eso y cambia lo otro
  const antes = INV && INV.base ? INV : null, e = PEDIDO ? entender(PEDIDO) : {};
  DICE = PEDIDO && !e.hay ? 'Esas palabras no las conozco, así que improvisé. Prueba con colores, lugares o momentos.' : '';
  let animo = ESTILO !== 'Sorpresa' ? ESTILO : e.animo || uno(['Romántica', 'Relajo', 'Amigos', 'Loca', 'Fija', 'Gamer', 'Noche', 'Una luz']);
  if (dejar && antes) animo = antes.animo;
  const base = dejar === 'colores' && antes ? antes.base : (e.pal && e.pal.length ? e.pal : uno(PALETAS[animo].filter(p => !antes || p !== antes.de)).split(' ')).map(variar);
  let cols, mov = 'Fijo';
  if (animo === 'Una luz') {               // un solo foco prendido, cada vez en otra parte
    const k = Math.floor(Math.random() * 6);
    cols = [0, 1, 2, 3, 4, 5].map(j => j === k ? FOCO(uno(base)).map(Math.round) : [0, 0, 0]);
  } else if (animo === 'Fija') {                  // cada foco con su color y su fuerza: el fondo más hondo, un acento
    const dib = uno(['012102', '001120', '010012', '021120', '011022', '012210', '100021']), f = uno([[1, .9, .75, .75, .9, 1], [.75, .9, 1, 1, .9, .75], [1, .8, .7, .7, .8, 1], [.7, .75, .8, .9, 1, 1]]);
    cols = [...dib].map((j, i) => fuerza(FOCO(base[+j % base.length]), f[i]));
  } else {
    cols = base.map((h, i) => fuerza(FOCO(h), i === 0 && (animo === 'Romántica' || animo === 'Relajo') ? .8 : animo === 'Romántica' || animo === 'Relajo' ? .93 : 1));
    mov = dejar === 'mov' && antes ? antes.mov : uno(D.vivos[animo].filter(m => !INV || m !== INV.mov));
  }
  const calma = ['Romántica', 'Relajo', 'Noche', 'Una luz'].includes(animo);
  usarInvento({ nombre: uno(calma ? SUAVES : COSA) + ' ' + uno(calma ? COMO2 : COMO), cols, mov, base, animo });
}
function usarInvento(g) { INV = g; guardar('invento', g); tocado = 0; tFoto = 0; Motor.mio(g.cols, g.mov); if (S.actual === 'mi_efecto') onEstado({}); }
function tarjetaInvento(g, i) {
  return `<div class="card" data-k="inv:${i}"><button class="ir"><canvas class="luz" width="36" height="46"></canvas><span class="txt"><span class="nm">${esc(g.nombre)}</span><span class="ds">${esc(g.mov === 'Fijo' && !g.dice ? 'Quieta' : dice(g))}</span></span></button>` +
    `<button class="fav" aria-pressed="true" aria-label="Borrar ${esc(g.nombre)}">${ESTRELLA}</button></div>`;
}
function guardarInvento(g, b) {
  if (g) { GUARDADOS = [g, ...GUARDADOS.filter(x => x.nombre !== g.nombre)].slice(0, 60); guardar('inventos', GUARDADOS); if (TAB === 'Favoritos') pintaLista(); }
  b.textContent = 'Guardada en Favoritos'; setTimeout(() => { if (b.isConnected) b.textContent = 'Guardar'; }, 1800);
}
$('jInventar').onclick = () => { if (JUEGO) salirJuego(); inventar(); PANEL = 'inventar'; pintaPanel(); scrollTo({ top: 0, behavior: 'smooth' }); };
// ---- Pintar y Tocar: la pared de arriba responde a los dedos ----
let PANEL = null, CINTA = null, vuelta = null;         // CINTA: ritmo grabado [[ms, foco, color]]
function pintaPanel() {
  const p = $('panel'); p.hidden = !PANEL; $('jPintar').setAttribute('aria-pressed', JUEGO === 'pintar'); $('jTocar').setAttribute('aria-pressed', JUEGO === 'tocar');
  document.body.classList.toggle('jugando', !!JUEGO); document.body.classList.toggle('con-panel', !!PANEL);
  for (const [id, t] of [['jPerf', 'perf'], ['jMezcla', 'mezcla'], ['jFoto', 'foto'], ['jDos', 'dos'], ['jNoche', 'noche']]) $(id).setAttribute('aria-pressed', PANEL === t);
  if (!PANEL) return;
  if (TALLER[PANEL]) { p.innerHTML = TALLER[PANEL].html(); if (TALLER[PANEL].listo) TALLER[PANEL].listo(); return; }
  const b = (a, t, si) => `<button data-a="${a}"${si === undefined ? '' : ` aria-pressed="${si}"`}>${t}</button>`;
  if (PANEL === 'inventar') {
    p.innerHTML = `<form id="pedido"><label for="idea">¿Qué quieres ver?</label><div><input id="idea" type="text" maxlength="80" autocomplete="off" enterkeyhint="go" placeholder="noche en la playa con mi pareja" value="${esc(PEDIDO)}"><button>Crear</button></div></form>` +
      (DICE ? `<p role="status">${DICE}</p>` : '') + '<div class="accs tres">' + ['Sorpresa', 'Romántica', 'Relajo', 'Amigos', 'Loca', 'Gamer', 'Noche', 'Una luz', 'Fija'].map(x => b('estilo:' + x, x, x === ESTILO)).join('') + '</div><div class="accs">' +
      b('inv:mov', 'Otros colores') + (INV && INV.mov !== 'Fijo' ? b('inv:colores', 'Otro movimiento') : '') + b('guardar', 'Guardar') + '</div>';
    $('pedido').onsubmit = e => { e.preventDefault(); PEDIDO = $('idea').value.trim(); $('idea').blur(); ESTILO = 'Sorpresa'; inventar(); pintaPanel(); };
    return;
  }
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
function salirJuego() { dejarDeElegir(); if (!JUEGO && !PANEL) return; pararCinta(); JUEGO = PANEL = null; pintaPanel(); }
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
  const b = e.target.closest('button'); if (!b || b.closest('form')) return;
  if (TALLER[PANEL]) { const a = b.dataset.a || '', i = a.indexOf(':'); return TALLER[PANEL].clic(i < 0 ? a : a.slice(0, i), i < 0 ? '' : a.slice(i + 1), b); }
  if (b.dataset.c) { TINTA = b.dataset.c; pintaPanel(); return; }
  const [a, x] = b.dataset.a.split(':');
  if (a === 'estilo') { ESTILO = x; inventar(); }
  else if (a === 'inv') inventar(x);
  else if (a === 'guardar') return guardarInvento(JUEGO === 'pintar' ? { nombre: uno(COSA) + ' ' + uno(COMO), cols: PINT.map(c => [...c]), mov: 'Fijo' } : INV, b);
  else if (a === 'todas') { const c = colorTinta(); PINT = PINT.map(() => [...c]); Motor.pintar(PINT); }
  else if (a === 'revolver') { const p = uno(PALETAS.Fija).split(' ').map(h => FOCO(variar(h)).map(Math.round)); PINT = PINT.map(() => uno(p)); Motor.pintar(PINT); }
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
