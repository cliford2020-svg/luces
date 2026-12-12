"use strict";
// La página. No sabe cómo se manejan las luces: eso lo hace motor.js (celu por Bluetooth, o Mac por WiFi).
const VERSION = '13';
const $ = id => document.getElementById(id);
const guardado = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } };
const guardar = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { } };
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const plano = s => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const ESTRELLA = '<svg viewBox="0 0 24 24"><path d="m12 3.500 2.600 5.400 5.900.8-4.300 4.100 1 5.900-5.200-2.800-5.200 2.800 1-5.900-4.300-4.100 5.900-.8z"/></svg>';
const CORTE = 10;

let D = null;                                   // datos.json
let S = { actual: null, auto: null, temp: 0, dj: null, brillo: 100, velocidad: 100, quieto: false };
let FAV = guardado('fav', []), TAB = guardado('pestana12', 'Música'), ABIERTOS = new Set(), tocado = 0;

// ---------- lista de efectos ----------
function tarjeta(k) {
  const e = D.efectos[k], fav = FAV.includes(k);
  return `<div class="card${k === S.actual ? ' act' : ''}" data-k="${k}"><button class="ir"><canvas class="luz" width="40" height="48"></canvas>` +
    `<span class="nm">${esc(e[0].split(' · ')[0])}</span><span class="ds">${esc((e[0].split(' · ')[1] ? e[0].split(' · ')[1] + '. ' : '') + e[3])}</span></button>` +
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
  const n = PREV.cuadros, q = t * PREV.fps % n, a = Math.floor(q), f = q - a;
  const lee = (c, i, m) => { const z = (LUGAR[k] * n + c) * 18 + i * 3 + m, b = PREV.b[z >> 1]; return (z & 1 ? b & 15 : b >> 4) * 17; };
  return [0, 1, 2, 3, 4, 5].map(i => [0, 1, 2].map(m => lee(a, i, m) * (1 - f) + lee((a + 1) % n, i, m) * f));
}
const APAGADOS = Array(6).fill([0, 0, 0]);
async function cargarPrevias() {
  const j = await (await fetch('previas.json?v=' + VERSION)).json(), x = atob(j.d);
  j.b = Uint8Array.from(x, c => c.charCodeAt(0)); j.claves.forEach((k, i) => LUGAR[k] = i); PREV = j;
}
const rgba = (c, a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
const PARADO = matchMedia('(prefers-reduced-motion:reduce)').matches;

// ---------- tarjeta: los 6 focos como manchas de luz sobre el techo ----------
const SITIO = [[.27, .84], [.27, .5], [.27, .16], [.73, .16], [.73, .5], [.73, .84]];
function pintaTarjeta(cv, cols) {
  const g = cv.getContext('2d'), w = cv.width, h = cv.height;
  g.globalCompositeOperation = 'source-over'; g.fillStyle = '#08080a'; g.fillRect(0, 0, w, h); g.globalCompositeOperation = 'lighter';
  cols.forEach((c, i) => {
    if (c[0] + c[1] + c[2] < 12) return;
    const x = SITIO[i][0] * w, y = SITIO[i][1] * h, gr = g.createRadialGradient(x, y, 0, x, y, w * .62);
    gr.addColorStop(0, rgba(c.map(v => v * .75 + 64 * Math.max(...c) / 255), 1)); gr.addColorStop(.2, rgba(c, .85)); gr.addColorStop(.55, rgba(c, .26)); gr.addColorStop(1, rgba(c, 0));
    g.fillStyle = gr; g.fillRect(0, 0, w, h);
  });
}

// ---------- escenario: la pieza mirada desde la cama, con los haces cayendo del riel ----------
// cada foco: x y alto del techo, x y alto del piso (0..1), tamaño.  La 1 y la 6 están cerca; la 3 y la 4, al fondo
const PIEZA = [[.10, .12, -.02, .86, 1], [.235, .215, .165, .745, .72], [.325, .28, .285, .67, .52], [.675, .28, .715, .67, .52], [.765, .215, .835, .745, .72], [.90, .12, 1.02, .86, 1]];
let suaves = APAGADOS.map(c => [...c]);
function pintaEscenario(cols) {
  const cv = $('escenario'), dpr = Math.min(1.5, devicePixelRatio || 1), W = cv.clientWidth, H = cv.clientHeight;
  if (cv.width !== Math.round(W * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
  const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0);
  // en el computador la pieza se queda al centro
  const an = Math.min(W, 860), x0 = (W - an) / 2, X = v => x0 + v * an, Y = v => v * H;
  g.globalCompositeOperation = 'source-over'; g.fillStyle = '#000'; g.fillRect(0, 0, W, H); g.globalCompositeOperation = 'lighter';
  for (const i of [2, 3, 1, 4, 0, 5]) {
    const c = cols[i], [a, b, p, q, s] = PIEZA[i], lum = Math.max(...c) / 255; if (lum < .02) continue;
    const x = X(a), y = Y(b), px = X(p), py = Y(q), ancho = s * an * .27;
    for (const [k, al] of [[1, .10], [.68, .13], [.38, .16]]) {              // el haz, en tres capas para que el borde sea blando
      const gr = g.createLinearGradient(x, y, px, py);
      gr.addColorStop(0, rgba(c, al * 3.2)); gr.addColorStop(.35, rgba(c, al * 1.5)); gr.addColorStop(1, rgba(c, al * .35));
      g.fillStyle = gr; g.beginPath(); g.moveTo(x - 5 * s, y); g.lineTo(x + 5 * s, y); g.lineTo(px + ancho * k, py); g.lineTo(px - ancho * k, py); g.fill();
    }
    g.save(); g.translate(px, py); g.scale(1, .27);                          // la poza de luz en el piso
    const po = g.createRadialGradient(0, 0, 0, 0, 0, ancho * 1.35);
    po.addColorStop(0, rgba(c, .75)); po.addColorStop(.45, rgba(c, .3)); po.addColorStop(1, rgba(c, 0));
    g.fillStyle = po; g.fillRect(-ancho * 1.4, -ancho * 1.4, ancho * 2.8, ancho * 2.8); g.restore();
    const ha = g.createRadialGradient(x, y, 0, x, y, 62 * s);                // el foco
    ha.addColorStop(0, rgba([255, 255, 255], lum)); ha.addColorStop(.09, rgba(c.map(v => v * .5 + 127 * lum), .95)); ha.addColorStop(.28, rgba(c, .42)); ha.addColorStop(1, rgba(c, 0));
    g.fillStyle = ha; g.fillRect(x - 64 * s, y - 64 * s, 128 * s, 128 * s);
  }
  g.globalCompositeOperation = 'source-over'; g.lineWidth = 2; g.strokeStyle = 'rgba(255,255,255,.2)';   // el riel
  g.beginPath(); [0, 2, 3, 5].forEach((i, n) => g[n ? 'lineTo' : 'moveTo'](X(PIEZA[i][0]), Y(PIEZA[i][1]))); g.closePath(); g.stroke();
  g.fillStyle = '#54525a'; PIEZA.forEach(([a, b, , , s], i) => { if (Math.max(...cols[i]) < 30) { g.beginPath(); g.arc(X(a), Y(b), 5 * s, 0, 7); g.fill(); } });
  const f = g.createLinearGradient(0, H * .72, 0, H); f.addColorStop(0, 'rgba(0,0,0,0)'); f.addColorStop(1, '#000'); g.fillStyle = f; g.fillRect(0, H * .72, W, H * .28);
}
let tEsc = 0, antes = 0, nCuadro = 0;
function cuadro(ahora) {
  requestAnimationFrame(cuadro);
  if (!D || document.hidden || ahora - antes < 30) return;
  const dt = Math.min(.1, (ahora - antes) / 1000); antes = ahora; nCuadro++;
  const e = S.actual && D.efectos[S.actual];
  if (!PARADO && !S.quieto) tEsc += dt * (!e ? 1 : e[5] ? (S.dj && S.dj.bpm || 100) / 112 : S.velocidad / e[7]);
  const k = e ? S.actual : primero(), fuerza = e ? Math.pow(S.brillo / 100, .6) : .45;
  const vivo = e && Motor.vivo && Motor.vivo();
  const cols = vivo ? [0, 1, 2, 3, 4, 5].map(i => [vivo[i * 3], vivo[i * 3 + 1], vivo[i * 3 + 2]]) : focosDe(k, tEsc).map(c => c.map(x => x * fuerza));
  suaves = suaves.map((c, i) => c.map((v, m) => cols[i][m] > v ? cols[i][m] : v + (cols[i][m] - v) * .45));
  if (scrollY < $('escenario').clientHeight) pintaEscenario(suaves);
  if (nCuadro % 2) return;
  const t = PARADO ? 0 : ahora / 1000;
  VISTAS.forEach(cv => { if (cv.isConnected) pintaTarjeta(cv, focosDe(cv.closest('.card').dataset.k, t)); else VISTAS.delete(cv); });
  [...$('tira').children].forEach((x, i) => x.style.background = rgba(e ? suaves[i] : [0, 0, 0], 1));
  if (nCuadro % 10 === 0) { const m = e ? suaves.reduce((a, b) => Math.max(...b) > Math.max(...a) ? b : a) : [245, 243, 239]; $('dock').style.setProperty('--viva', Math.max(...m) > 60 ? rgba(m, 1) : '#f5f3ef'); }
}
requestAnimationFrame(cuadro);
const VISTAS = new Set(), ojo = new IntersectionObserver(es => es.forEach(x => x.isIntersecting ? VISTAS.add(x.target) : VISTAS.delete(x.target)), { rootMargin: '60px' });
const mirar = raiz => raiz.querySelectorAll('.luz').forEach(c => ojo.observe(c));
function primero() {                  // con las luces apagadas, la pieza muestra a media luz el primero de la pestaña
  const c = D.categorias.find(c => c[0] === TAB) || D.categorias[0], g = c[1][0];
  return primero[g] = primero[g] || Object.keys(D.efectos).find(k => D.efectos[k][2] === g);
}

function variados(ks) {            // muestra primero uno de cada movimiento, no diez iguales
  const por = {};
  ks.forEach(k => { const m = D.efectos[k][0].split(' · ')[1] || ''; (por[m] = por[m] || []).push(k); });
  const filas = Object.values(por), r = [];
  for (let n = 0; r.length < ks.length; n++) filas.forEach((f, j) => { const c = f.length; if (n < c) r.push(f[(n + j * 2) % c]); });
  return r;
}
function bloque(titulo, sub, ks) {
  const todo = ABIERTOS.has(titulo) || ks.length <= CORTE + 2;
  const boton = ks.length > CORTE + 2 ? `<button class="mas">${todo ? 'Ver menos' : 'Ver los ' + ks.length}</button>` : '';
  return `<section data-g="${esc(titulo)}"><div class="cab"><h2>${esc(titulo)}</h2>${boton}</div><p class="sub">${esc(sub)}</p>` +
    `<div class="${ABIERTOS.has(titulo) ? 'grid' : 'fila'}">${(todo ? ks : ks.slice(0, CORTE)).map(tarjeta).join('')}</div></section>`;
}
function pintaLista() {
  const q = plano($('buscar').value.trim());
  $('crear').hidden = TAB !== 'Crear' || !!q;
  let h = '';
  if (q) {
    const pals = q.split(/\s+/);
    const ks = Object.keys(D.efectos).filter(k => { const e = D.efectos[k], t = plano(e[0] + ' ' + e[2] + ' ' + e[3]); return k !== 'mi_efecto' && pals.every(p => t.includes(p)); });
    h = ks.length ? `<section><h2>${ks.length} ${ks.length === 1 ? 'efecto' : 'efectos'}</h2><p class="sub">${ks.length > 60 ? 'Van los primeros 60. Escribe otra palabra para achicar la lista.' : 'Buscando en todos los ambientes'}</p><div class="grid">${ks.slice(0, 60).map(tarjeta).join('')}</div></section>`
      : '<p class="vacio">No hay efectos con esas palabras. Prueba con un color, un lugar o un movimiento, como «ola» o «vela».</p>';
  } else if (TAB === 'Favoritos') {
    const ks = FAV.filter(k => D.efectos[k]);
    h = ks.length ? `<section><h2>Favoritos</h2><p class="sub">Los que guardaste con la estrella</p><div class="grid">${ks.map(tarjeta).join('')}</div></section>`
      : '<p class="vacio">Todavía no guardas ninguno. Toca la estrella de un efecto y aparece aquí.</p>';
  } else if (TAB !== 'Crear') {
    for (const g of D.categorias.find(c => c[0] === TAB)[1])
      h += bloque(g, D.sub[g], variados(Object.keys(D.efectos).filter(k => D.efectos[k][2] === g)));
  }
  $('lista').innerHTML = h; mirar($('lista'));
  pintaOreja();
}
function pintaPestanas() {
  $('pestanas').innerHTML = [...D.categorias.map(c => c[0]), 'Favoritos', 'Crear'].map(t => `<button aria-current="${t === TAB}" data-t="${t}">${t}</button>`).join('');
}
$('pestanas').onclick = e => {
  const b = e.target.closest('button'); if (!b) return;
  TAB = b.dataset.t; guardar('pestana12', TAB); $('buscar').value = '';
  $('pestanas').querySelectorAll('button').forEach(x => x.setAttribute('aria-current', x === b));
  pintaLista();
  const p = $('pestanas'); p.scrollTo({ left: b.offsetLeft - 60, behavior: 'smooth' });
  const tope = $('buscador').offsetTop - p.offsetHeight - 6;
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
    if (e.target.closest('.fav')) {
      FAV = FAV.includes(k) ? FAV.filter(x => x !== k) : [...FAV, k]; guardar('fav', FAV);
      if (TAB === 'Favoritos' && !$('buscar').value) pintaLista(); else { const b = card.querySelector('.fav'), si = FAV.includes(k); b.setAttribute('aria-pressed', si); b.setAttribute('aria-label', (si ? 'Quitar de' : 'Guardar en') + ' favoritos: ' + D.efectos[k][0]); }
    } else { tocado = 0; Motor.prender(k); }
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
  const [nom, resto] = e ? e[0].split(' · ') : ['Elige un efecto'];
  if ($('ahora').textContent !== nom) $('ahora').textContent = nom;
  $('detalle').textContent = e ? (resto ? resto + '. ' : '') + e[3] : 'Las luces están apagadas';
  $('bQuieto').classList.toggle('on', !!S.quieto); $('bAuto').classList.toggle('on', !!S.auto); $('bTemp').classList.toggle('on', S.temp > 0);
  $('filaVel').classList.toggle('fija', !!(e && e[9])); $('velocidad').disabled = !!(e && e[9]);
  pintaBarras(); pintaModos(); pintaOreja();
  if (!MIO_LISTO && S.mio) { MIO_LISTO = true; SEL = S.mio.colores.map(aHex); MOV = S.mio.mov; pintaCrear(); }
}
function pintaBarras() {
  const e = S.actual && D.efectos[S.actual];
  for (const [id, out, v] of [['brillo', 'vb', S.brillo], ['velocidad', 'vv', S.velocidad]]) {
    const el = $(id); if (+el.value !== v) el.value = v;
    el.parentElement.style.setProperty('--p', (v - el.min) / (el.max - el.min) * 100 + '%');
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
$('stop').onclick = () => Motor.parar();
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
$('prenderMio').onclick = () => Motor.mio(SEL.map(deHex), MOV);

async function arrancar() {
  try { D = await (await fetch('datos.json?v=' + VERSION)).json(); }
  catch (e) { $('aviso').hidden = false; $('aviso').textContent = 'No se pudieron cargar los efectos. Recarga la página.'; return; }
  if (![...D.categorias.map(c => c[0]), 'Favoritos', 'Crear'].includes(TAB)) TAB = 'Música';
  pintaPestanas(); pintaLista(); pintaCrear(); pintaBarras(); cargarPrevias();
  document.querySelector('#pestanas [aria-current=true]').scrollIntoView({ inline: 'center', block: 'nearest' });
  Motor.iniciar();
}
