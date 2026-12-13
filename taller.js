"use strict";
// El taller: perfeccionar una luz, mezclar dos, sacar una de una foto, la de los dos y armar la noche.
// Todas terminan en una "receta" (ver PERFECCIONAR Y MEZCLAR en efectos.py).
const enPantalla = c => c.map(v => Math.round(255 * Math.pow(Math.max(0, Math.min(255, v)) / 255, 1 / 2.2)));
const hexPantalla = c => '#' + aHex(enPantalla(c));
const editable = k => !!D.efectos[k] && !D.efectos[k][5] && D.efectos[k][2] !== 'Creado por ti';
const nombreDe = k => k === '_' ? 'Apagada' : k[0] === '@' ? k.slice(1) : D.efectos[k] ? D.efectos[k][0].split(' · ').join(', ') : '';
function paletaDe(k) {                    // los mismos colores que paleta_de en efectos.py
  const e = D.efectos[k];
  if (e[10]) return e[10][1] ? e[10][3].map(c => [...c]) : [...e[10][0]].map(x => [...e[10][3][+x]]);
  return [...e[4].matchAll(/rgb\((\d+), (\d+), (\d+)\)/g)].map(m => [+m[1], +m[2], +m[3]]).slice(0, 8);
}
const todasMenos = k => D.tipos.todo[1].filter(x => x !== k && editable(x));
const inventoFijo = g => !!g && (g.mov === 'Fijo' || g.mov === '=@Fijo' || g.mov.startsWith('=@Fijo;') || g.mov[0] === '=' && !!(D.efectos[g.mov.slice(1).split(';')[0]] || [])[9]);
const esNoche = g => !!g && g.mov.startsWith('turnos|0|');
function dice(g) {                        // qué es esta luz, en palabras
  const m = g.mov;
  if (g.dice) return g.dice;
  if (m[0] === '=') return 'Tu versión de ' + nombreDe(m.slice(1).split(';')[0]);
  if (m.startsWith('mitad|')) { const [, a, b] = m.split('|'); return nombreDe(a) + ' a la izquierda y ' + nombreDe(b) + ' a la derecha'; }
  if (esNoche(g)) return 'Va pasando sola de una luz a otra';
  if (m.startsWith('turnos|')) return 'Se van turnando';
  return m === 'Fijo' ? 'Inventada, se queda quieta' : 'Inventada, se mueve como ' + m;
}
function coloresInvento(g) {              // los 6 focos, para la tarjeta de Favoritos
  const x = (g.mov.match(/;x([01]{6})/) || [])[1];
  return [0, 1, 2, 3, 4, 5].map(i => x && x[i] === '0' ? [0, 0, 0] : g.cols[i % g.cols.length]);
}
const boton = (a, t, si, mas) => `<button data-a="${a}"${si === undefined ? '' : ` aria-pressed="${!!si}"`}${mas || ''}>${t}</button>`;
const fila = (...b) => '<div class="accs">' + b.join('') + '</div>';

// ---------- elegir una luz de la lista ----------
let ELIGE = null;
function elegir(titulo, hacer) { ELIGE = hacer; $('eligeTxt').textContent = titulo; $('eligiendo').hidden = false; scrollTo({ top: $('pestanas').offsetTop - 8, behavior: QUIETO_PAGINA ? 'auto' : 'smooth' }); }
function dejarDeElegir() { ELIGE = null; $('eligiendo').hidden = true; }
function elegida(k) {
  if (!editable(k)) { $('eligeTxt').textContent = 'Las de música no sirven para esto. Elige otra.'; return; }
  const f = ELIGE; dejarDeElegir(); f(k); pintaPanel(); scrollTo({ top: 0, behavior: QUIETO_PAGINA ? 'auto' : 'smooth' });
}
$('eligeNo').onclick = () => { dejarDeElegir(); scrollTo({ top: 0 }); };

const TALLER = {};
function abrirTaller(t) {
  if (PANEL === t) { salirJuego(); return; }
  if (JUEGO) salirJuego();
  dejarDeElegir(); PANEL = t; TALLER[t].abrir(); pintaPanel(); scrollTo({ top: 0, behavior: QUIETO_PAGINA ? 'auto' : 'smooth' });
}

// ---------- perfeccionar ----------
let AF = null, tAF = 0;
const VIVOS_TINTA = ['ff0000', 'ff5000', 'ffb000', 'ffe800', '80ff00', '00ff30', '00ffb0', '00d0ff', '0070ff', '2010ff', '7000ff', 'ff00c0', 'ff0060', 'ff9cc0', 'c4a0ff', 'fff0e0'];
function partirDe(k) {
  const cols = paletaDe(k);
  AF = { k, cols, orig: cols.map(c => [...c]), r: 0, f: 1, x: '111111', sel: 0, nombre: nombreDe(k) + ' a mi manera' };
}
function aplicarAF() {
  clearTimeout(tAF);
  tAF = setTimeout(() => usarInvento({ nombre: AF.nombre, cols: AF.cols.map(c => c.map(Math.round)), mov: `=${AF.k};r${AF.r};f${AF.f};x${AF.x}`, animo: 'perf', orig: AF.orig }), 90);
}
TALLER.perf = {
  abrir() {
    AF = null; const k = S.actual;
    if (JUEGO === 'pintar' || k === 'pintar') { AF = { k: '@Fijo', cols: PINT.map(c => [...c]), orig: PINT.map(c => [...c]), r: 0, f: 1, x: '111111', sel: 0, nombre: 'Mi pintura' }; return; }
    if (k === 'mi_efecto' && INV) {
      if (INV.mov[0] === '=') {
        const [b, ...o] = INV.mov.slice(1).split(';'), v = q => (o.find(x => x[0] === q) || '').slice(1);
        AF = { k: b, cols: INV.cols.map(c => [...c]), orig: (INV.orig || INV.cols).map(c => [...c]), r: +v('r') || 0, f: +v('f') || 1, x: v('x') || '111111', sel: 0, nombre: INV.nombre };
      } else if (!INV.mov.includes('|')) AF = { k: '@' + INV.mov, cols: INV.cols.map(c => [...c]), orig: INV.cols.map(c => [...c]), r: 0, f: 1, x: '111111', sel: 0, nombre: INV.nombre };
    } else if (k && editable(k)) partirDe(k);
  },
  html() {
    if (!AF) return `<p>${S.actual && D.efectos[S.actual][5] ? 'Las de música sacan los colores de la canción, así que no se editan.' : 'Elige la luz que quieres dejar a tu gusto.'}</p>` + fila(boton('elegir', 'Elegir una luz'), boton('salir', 'Cerrar'));
    const fijo = inventoFijo({ mov: '=' + AF.k }), c = AF.cols[AF.sel];
    return `<p>${fijo ? 'Un color por foco. Toca uno y cámbialo.' : 'Toca un color y cámbialo.'} Lo ves al tiro en las luces.</p>` +
      `<div class="muestras">${AF.cols.map((x, i) => `<button data-a="sel:${i}" aria-pressed="${i === AF.sel}" aria-label="Color ${i + 1}" style="background:${hexPantalla(x)}"></button>`).join('')}</div>` +
      `<div class="tintas">${VIVOS_TINTA.map(h => `<button data-a="tinta:${h}" aria-label="Color ${h}" style="background:#${h}"></button>`).join('')}</div>` +
      `<div class="accs"><label class="otro">Otro color<input type="color" id="colorLibre" value="${hexPantalla(c.map(v => v * 255 / Math.max(1, ...c)))}"></label>${boton('nivel:0.6', 'Más suave')}${boton('nivel:1.7', 'Más fuerte')}</div>` +
      `<h3>Toda la luz</h3>` + fila(boton('azar', 'Otros colores'), boton('poquito', 'Un poquito distinta'), boton('girar', 'Correr los colores')) +
      fila(boton('f:0.6', 'Sin sombras', AF.f === .6), boton('f:1', 'Normal', AF.f === 1), boton('f:1.8', 'Con sombras', AF.f === 1.8), boton('r', 'Al revés', AF.r)) +
      `<h3>Focos prendidos</h3><div class="accs seis">${[0, 1, 2, 3, 4, 5].map(i => boton('foco:' + i, i + 1, AF.x[i] === '1', ` aria-label="Foco ${i + 1}"`)).join('')}</div>` +
      `<label class="campo">Nombre<input id="nombreAF" type="text" maxlength="40" autocomplete="off" value="${esc(AF.nombre)}"></label>` +
      fila(boton('guardar', 'Guardar en Favoritos'), boton('volver', 'Volver al original'), boton('salir', 'Listo'));
  },
  listo() {
    const l = $('colorLibre'), n = $('nombreAF'); if (!l) return;
    l.oninput = () => { const c = AF.cols[AF.sel], m = Math.max(...c, 20); AF.cols[AF.sel] = FOCO(l.value.slice(1)).map(v => v * m / 255); document.querySelectorAll('.muestras button')[AF.sel].style.background = hexPantalla(AF.cols[AF.sel]); aplicarAF(); };
    n.oninput = () => { AF.nombre = n.value.trim() || 'Mi luz'; }; n.onchange = aplicarAF;
  },
  clic(a, x, b) {
    if (a === 'elegir') return elegir('Elige la luz que quieres perfeccionar', k => { Motor.prender(k); partirDe(k); });
    if (a === 'salir') return salirJuego();
    if (a === 'guardar') { clearTimeout(tAF); const g = { nombre: AF.nombre, cols: AF.cols.map(c => c.map(Math.round)), mov: `=${AF.k};r${AF.r};f${AF.f};x${AF.x}`, animo: 'perf', orig: AF.orig }; usarInvento(g); return guardarInvento(g, b); }
    if (a === 'sel') { AF.sel = +x; return pintaPanel(); }
    const c = AF.cols[AF.sel];
    if (a === 'tinta') { const m = Math.max(...c, 20); AF.cols[AF.sel] = FOCO(x).map(v => v * m / 255); }
    else if (a === 'nivel') { const m = Math.max(...c), q = Math.max(6, Math.min(255, m * x)); AF.cols[AF.sel] = c.map(v => v * q / Math.max(1, m)); }
    else if (a === 'azar') { const p = uno(Object.values(PALETAS).flat().filter(y => y.includes(' '))).split(' ').map(variar).map(FOCO); AF.cols = AF.cols.map((y, i) => { const m = Math.max(...y); return p[i % p.length].map(v => v * m / 255); }); }
    else if (a === 'poquito') AF.cols = AF.cols.map(y => { const m = Math.max(...y); return m < 3 ? y : FOCO(variar(aHex(enPantalla(y.map(v => v * 255 / m))))).map(v => v * Math.min(255, m * azarEntre(.85, 1.15)) / 255); });
    else if (a === 'girar') AF.cols = [...AF.cols.slice(1), AF.cols[0]];
    else if (a === 'f') AF.f = +x;
    else if (a === 'r') AF.r = 1 - AF.r;
    else if (a === 'foco') { const l = [...AF.x]; l[x] = l[x] === '1' ? '0' : '1'; if (!l.includes('1')) return; AF.x = l.join(''); }
    else if (a === 'volver') { AF.cols = AF.orig.map(y => [...y]); AF.r = 0; AF.f = 1; AF.x = '111111'; }
    aplicarAF(); pintaPanel();
  }
};

// ---------- mezclar dos ----------
let MZ = null;
function aplicarMZ() {
  const { a, b, como } = MZ, pa = paletaDe(a), pb = paletaDe(b), tres = p => [0, 1, 2].map(i => p[i % p.length]);
  if (como === 'colores') usarInvento({ nombre: 'Mezcla de dos', cols: pa.map((_, i) => pb[i % pb.length]), mov: '=' + a, orig: pa, dice: `Se mueve como ${nombreDe(a)}, con los colores de ${nombreDe(b)}` });
  else usarInvento({ nombre: 'Mezcla de dos', cols: [...tres(pa), ...tres(pb)], mov: como === 'mitad' ? `mitad|${a}|${b}` : `turnos|1|${a}:0.2|${b}:0.2`, dice: como === 'turnos' ? `${nombreDe(a)} y ${nombreDe(b)} se turnan cada 12 segundos` : '' });
}
TALLER.mezcla = {
  abrir() { if (!MZ) MZ = { como: 'mitad' }; if (S.actual && editable(S.actual)) MZ.a = S.actual; if (!MZ.a) MZ.a = uno(todasMenos()); if (!MZ.b || MZ.b === MZ.a) MZ.b = uno(todasMenos(MZ.a)); aplicarMZ(); },
  html: () => '<p>Junta dos luces en una. Toca un nombre para cambiarla.</p><div class="pasos">' +
    `<button data-a="cual:a"><small>Primera</small>${esc(nombreDe(MZ.a))}</button><button data-a="cual:b"><small>Segunda</small>${esc(nombreDe(MZ.b))}</button></div>` +
    '<h3>Cómo se juntan</h3>' + fila(boton('como:mitad', 'Mitad y mitad', MZ.como === 'mitad'), boton('como:turnos', 'Se van turnando', MZ.como === 'turnos'), boton('como:colores', 'Movimiento de la primera, colores de la segunda', MZ.como === 'colores')) +
    fila(boton('azar', 'Otra segunda al azar'), boton('dar', 'Cambiar el orden')) + fila(boton('guardar', 'Guardar en Favoritos'), boton('salir', 'Listo')),
  clic(a, x, b) {
    if (a === 'salir') return salirJuego();
    if (a === 'guardar') return guardarInvento({ ...INV, nombre: (nombreDe(MZ.a) + ' con ' + nombreDe(MZ.b)).slice(0, 60) }, b);
    if (a === 'cual') return elegir(x === 'a' ? 'Elige la primera luz' : 'Elige la segunda luz', k => { MZ[x] = k; aplicarMZ(); });
    if (a === 'como') MZ.como = x; else if (a === 'azar') MZ.b = uno(todasMenos(MZ.a)); else if (a === 'dar') [MZ.a, MZ.b] = [MZ.b, MZ.a];
    aplicarMZ(); pintaPanel();
  }
};

// ---------- desde una foto (no sale del teléfono) ----------
let FT = null;
function leerFoto(archivo) {
  const url = URL.createObjectURL(archivo), im = new Image();
  im.onload = () => {
    const w = 60, h = Math.max(12, Math.min(120, Math.round(60 * im.height / im.width))), cv = document.createElement('canvas'); cv.width = w; cv.height = h;
    const g = cv.getContext('2d'); g.drawImage(im, 0, 0, w, h); const d = g.getImageData(0, 0, w, h).data;
    const manda = (x0, x1, n) => {        // los colores que más pesan en ese pedazo de la foto
      const t = {};
      for (let y = 0; y < h; y++) for (let x = x0; x < x1; x++) {
        const p = (y * w + x) * 4, [r, v, b] = [d[p] / 255, d[p + 1] / 255, d[p + 2] / 255], M = Math.max(r, v, b), m = Math.min(r, v, b), c = M - m; if (M < .12) continue;
        const tono = c < .07 ? 99 : Math.floor(((M === r ? (v - b) / c + 6 : M === v ? (b - r) / c + 2 : (r - v) / c + 4) % 6) * 3), peso = c < .07 ? .12 * M : c * (.4 + M);
        const q = t[tono] || (t[tono] = [0, 0, 0, 0]); q[0] += peso; q[1] += r * peso; q[2] += v * peso; q[3] += b * peso;
      }
      return Object.values(t).sort((a, b) => b[0] - a[0]).slice(0, n).map(q => aHex([q[1], q[2], q[3]].map(v => Math.round(255 * v / q[0]))));
    };
    const todos = manda(0, w, 5), seis = [0, 1, 2, 3, 4, 5].map(i => manda(i * 10, i * 10 + 10, 1)[0] || todos[0] || 'fff0e0');
    if (FT && FT.url) URL.revokeObjectURL(FT.url);
    FT = { url, seis, todos: todos.length > 1 ? todos.slice(0, 4) : [todos[0] || 'fff0e0', 'ffd0a0', 'c0a0ff'], quieta: true, mov: uno(D.vivos.Relajo) }; aplicarFT(); pintaPanel();
  };
  im.onerror = () => { URL.revokeObjectURL(url); FT = { error: true }; pintaPanel(); };
  im.src = url;
}
function aplicarFT() { usarInvento({ nombre: 'Luz de una foto', cols: (FT.quieta ? FT.seis : FT.todos).map(h => FOCO(h).map(Math.round)), mov: FT.quieta ? 'Fijo' : FT.mov, dice: FT.quieta ? 'Los colores de tu foto, de izquierda a derecha' : 'Los colores de tu foto, y se mueve como ' + FT.mov }); }
TALLER.foto = {
  abrir() { },
  html: () => (FT && FT.url ? `<div class="conFoto"><img src="${FT.url}" alt="Tu foto"><div class="muestras">${(FT.quieta ? FT.seis : FT.todos).map(h => `<i style="background:#${h}"></i>`).join('')}</div></div>` +
      fila(boton('quieta', 'Quieta', FT.quieta), boton('mueve', 'Con movimiento', !FT.quieta)) + fila(FT.quieta ? boton('dar', 'Dar vuelta los lados') : boton('otro', 'Otro movimiento'), boton('guardar', 'Guardar en Favoritos'), boton('salir', 'Listo'))
    : `<p>${FT && FT.error ? 'Esa foto no se pudo abrir. Prueba con otra.' : 'Un atardecer, los dos, una portada: la pieza toma sus colores. La foto no sale de tu teléfono.'}</p>`) +
    `<div class="accs"><label class="otro blanco">${FT && FT.url ? 'Cambiar la foto' : 'Elegir una foto'}<input type="file" id="archivo" accept="image/*"></label></div>`,
  listo() { $('archivo').onchange = e => { if (e.target.files[0]) leerFoto(e.target.files[0]); }; },
  clic(a, x, b) {
    if (a === 'salir') return salirJuego();
    if (a === 'guardar') return guardarInvento({ ...INV, nombre: 'Foto del ' + new Date().toLocaleDateString('es-CL', { day: 'numeric', month: 'long' }) + ', ' + new Date().toLocaleTimeString('es-CL', { hour: '2-digit', minute: '2-digit' }) }, b);
    if (a === 'quieta') FT.quieta = true; else if (a === 'mueve') FT.quieta = false;
    else if (a === 'otro') FT.mov = uno([...D.vivos.Relajo, ...D.vivos['Romántica'], ...D.vivos.Noche].filter(m => m !== FT.mov)); else if (a === 'dar') FT.seis.reverse();
    aplicarFT(); pintaPanel();
  }
};

// ---------- la luz de los dos ----------
let NS = guardado('nosotros', { a: '', b: '', f: '', n: 0, quieta: false });
const BASES_DOS = ['n_primer_beso', 'n_tomarse_la_mano', 'n_te_elijo_de_nuevo', 'n_corazones_al_mismo_ritmo', 'n_mirarse_de_lejos', 'n_cucharita', 'n_sin_soltarse', 'n_polos_opuestos', 'n_lento', 'n_bajo_el_plumon', 'n_piernas_enredadas', 'n_acercate'];
const numero = t => { let h = 2166136261; for (const c of t) h = Math.imul(h ^ c.charCodeAt(0), 16777619); h ^= h >>> 15; h = Math.imul(h, 2246822507); return (h ^ h >>> 13) >>> 0; };
function aplicarNS() {
  guardar('nosotros', NS);
  const A = plano(NS.a).trim(), B = plano(NS.b).trim(), ta = numero(A + '#' + NS.n) % 1000 / 1000; let tb = numero(B + '*' + NS.n) % 1000 / 1000;
  const lejos = Math.abs(((tb - ta + 1.5) % 1) - .5); if (lejos < .17) tb = (ta + .17 + numero(A + B) % 300 / 1000) % 1;      // que se distingan
  const tc = NS.f ? numero(NS.f + NS.n) % 1000 / 1000 : (ta + tb) / 2, c = (t, s, v) => FOCO(aHex(tono(t, s, 1))).map(x => Math.round(x * (v || 1)));
  const a = c(ta, .78), b = c(tb, .78), m = c(tc, .45);
  const g = NS.quieta ? { cols: [a, a.map(v => Math.round(v * .7)), m, m, b.map(v => Math.round(v * .7)), b], mov: 'Fijo' } : { cols: [a, b, m], mov: '=' + BASES_DOS[numero(A + '&' + B + NS.f + NS.n) % BASES_DOS.length] };
  usarInvento({ nombre: NS.a.trim() + ' y ' + NS.b.trim(), ...g, dice: NS.quieta ? 'Un color para cada uno, y el de los dos al fondo' : 'Un color para cada uno, que se encuentran' });
}
function diasJuntos() {
  if (!NS.f) return ''; const [y, m, d] = NS.f.split('-').map(Number), hoy = new Date(), n = Math.round((Date.UTC(hoy.getFullYear(), hoy.getMonth(), hoy.getDate()) - Date.UTC(y, m - 1, d)) / 864e5);
  return n > 0 ? `Llevan ${n.toLocaleString('es-CL')} ${n === 1 ? 'día' : 'días'}.` : n === 0 ? 'Parten hoy.' : '';
}
TALLER.dos = {
  abrir() { },
  html: () => `<form id="formDos"><p>Con sus nombres y su fecha sale una luz que es solo de ustedes. Queda guardada en este teléfono. ${diasJuntos()}</p>` +
    `<label class="campo">Tu nombre<input id="nA" type="text" maxlength="18" autocomplete="off" value="${esc(NS.a)}"></label><label class="campo">Su nombre<input id="nB" type="text" maxlength="18" autocomplete="off" value="${esc(NS.b)}"></label>` +
    `<label class="campo">Su fecha, si quieres<input id="nF" type="date" value="${esc(NS.f)}"></label><button class="grande">Crear nuestra luz</button></form>` +
    (NS.a && NS.b ? fila(boton('quieta', 'Quieta', NS.quieta), boton('mueve', 'Con movimiento', !NS.quieta)) + fila(boton('otra', 'Otra versión'), boton('guardar', 'Guardar en Favoritos'), boton('salir', 'Listo')) : fila(boton('salir', 'Cerrar'))),
  listo() { $('formDos').onsubmit = e => { e.preventDefault(); const a = $('nA').value.trim(), b = $('nB').value.trim(); if (!a || !b) { (a ? $('nB') : $('nA')).focus(); return; } NS = { ...NS, a, b, f: $('nF').value, n: 0 }; aplicarNS(); pintaPanel(); }; },
  clic(a, x, b) {
    if (a === 'salir') return salirJuego();
    if (a === 'guardar') { aplicarNS(); return guardarInvento({ ...INV, nombre: INV.nombre + (NS.n ? ' ' + (NS.n + 1) : '') + (NS.quieta ? ', quieta' : '') }, b); }
    if (a === 'otra') NS.n++; else NS.quieta = a === 'quieta';
    aplicarNS(); pintaPanel();
  }
};

// ---------- mi noche: una luz después de otra, con su tiempo ----------
const NOCHES = {
  'Cita en la pieza': [['n_mesa_junto_a_la_ventana', 30], ['n_segunda_botella', 30], ['n_baile_lento', 20], ['n_cucharita', 30], ['n_dormir_con_luz_rosada', 30]],
  'Estudiar y dormir': [['n_escritorio_y_mar', 45], ['n_pausa_azul', 10], ['n_escritorio_y_mar', 45], ['n_te_mientras_llueve', 20], ['n_dormir_en_violeta', 20]],
  'Película y a la cama': [['es_peli_f', 120], ['n_bajo_el_plumon', 15], ['n_dormir_en_15_minutos', 15]],
  'Del atardecer al sueño': [['es_tarde_entera', 30], ['n_polvo_de_estrellas', 40], ['n_cuerda_de_guitarra', 30], ['n_dormir_en_30_minutos', 30]],
};
let NO = guardado('noche', { pasos: NOCHES['Cita en la pieza'], apaga: true });
const horas = m => m >= 60 ? Math.floor(m / 60) + ' h' + (m % 60 ? ' ' + m % 60 + ' min' : '') : m + ' min';
const sigMin = (m, d) => { const l = [1, 2, 5, 10, 15, 20, 30, 40, 45, 60, 75, 90, 120, 150, 180, 240]; return d > 0 ? l.find(x => x > m) || 240 : [...l].reverse().find(x => x < m) || 1; };
TALLER.noche = {
  abrir() { NO.pasos = NO.pasos.filter(([k]) => D.efectos[k]); },
  html() {
    const t = NO.pasos.reduce((a, p) => a + p[1], 0);
    return '<p>Las luces van cambiando solas, en este orden. Toca un nombre para cambiar la luz.</p>' + fila(...Object.keys(NOCHES).map((n, i) => boton('lista:' + i, n))) +
      `<ol class="pasos">${NO.pasos.map(([k, m], i) => `<li><button data-a="cual:${i}">${esc(nombreDe(k))}</button><span>${boton('menos:' + i, '−', undefined, ' aria-label="Menos tiempo"')}<b>${horas(m)}</b>${boton('mas:' + i, '+', undefined, ' aria-label="Más tiempo"')}${NO.pasos.length > 1 ? boton('quitar:' + i, 'Quitar') : ''}</span></li>`).join('')}</ol>` +
      fila(NO.pasos.length < 11 ? boton('sumar', 'Sumar otra luz') : '', boton('apaga', 'Apagar al final', NO.apaga)) +
      `<button class="grande" data-a="partir">Partir, dura ${horas(t)}</button>` + (Motor.oreja ? '' : '<p class="nota">Deja esta página abierta mientras dura: las luces las va cambiando el teléfono.</p>') + fila(boton('guardar', 'Guardar en Favoritos'), boton('salir', 'Cerrar'));
  },
  receta() {
    const p = NO.pasos.map(([k, m]) => k + ':' + m); p.push(NO.apaga ? '_:1' : NO.pasos[NO.pasos.length - 1][0] + ':1');
    return { nombre: 'Mi noche', cols: NO.pasos.slice(0, 6).map(([k]) => paletaDe(k).find(c => Math.max(...c) > 40) || [255, 120, 40]), mov: 'turnos|0|' + p.join('|'), dice: NO.pasos.map(([k, m]) => nombreDe(k) + ' ' + horas(m)).join(', después ') };
  },
  clic(a, x, b) {
    if (a === 'salir') return salirJuego();
    if (a === 'partir') { usarInvento(this.receta()); Motor.ajustar('velocidad', 100); return salirJuego(); }
    if (a === 'guardar') return guardarInvento({ ...this.receta(), nombre: 'Mi noche: ' + nombreDe(NO.pasos[0][0]).toLowerCase() }, b);
    if (a === 'cual') return elegir('Elige la luz para ese momento', k => { NO.pasos[x] = [k, NO.pasos[x][1]]; guardar('noche', NO); });
    if (a === 'sumar') return elegir('Elige la luz que viene después', k => { NO.pasos.push([k, 20]); guardar('noche', NO); });
    if (a === 'lista') NO.pasos = Object.values(NOCHES)[x].map(p => [...p]); else if (a === 'menos' || a === 'mas') NO.pasos[x] = [NO.pasos[x][0], sigMin(NO.pasos[x][1], a === 'mas' ? 1 : -1)];
    else if (a === 'quitar') NO.pasos.splice(x, 1); else if (a === 'apaga') NO.apaga = !NO.apaga;
    guardar('noche', NO); pintaPanel();
  }
};
for (const [id, t] of [['jPerf', 'perf'], ['jMezcla', 'mezcla'], ['jFoto', 'foto'], ['jDos', 'dos'], ['jNoche', 'noche']]) $(id).onclick = () => abrirTaller(t);
