"use strict";
// Dormitorio: la página.  Cómo se manejan las luces lo sabe motor.js (celu por Bluetooth, o Mac por WiFi).
const VERSION = '42';
const $ = id => document.getElementById(id);
const guardado = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } };
const guardar = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { } };
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const plano = s => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const uno = l => l[Math.floor(Math.random() * l.length)], azarEntre = (a, b) => a + Math.random() * (b - a);
const aHex = c => c.map(x => Math.round(x).toString(16).padStart(2, '0')).join(''), deHex = h => [0, 2, 4].map(j => parseInt(h.slice(j, j + 2), 16));
const QUIETO_PAGINA = matchMedia('(prefers-reduced-motion:reduce)').matches;
const TRAZO = {
  foco: '<path d="M9 18h6M10 21h4M8.500 14.500A6 6 0 1 1 15.500 14.500c-.7.6-1 1.200-1 2h-5c0-.8-.3-1.400-1-2Z"/>', estrella: '<path d="m12 4 2.400 5 5.500.7-4 3.800 1 5.500-4.900-2.700L7.100 19l1-5.500-4-3.800 5.500-.7Z"/>',
  sol: '<path d="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 3v1.500M12 19.500V21M3 12h1.500M19.500 12H21M5.600 5.600l1.100 1.100M17.300 17.300l1.100 1.100M5.600 18.400l1.100-1.100M17.300 6.700l1.100-1.100"/>'
};
const trazo = n => `<svg viewBox="0 0 24 24" aria-hidden="true">${TRAZO[n]}</svg>`;

let D = null, S = { actual: null, auto: null, temp: 0, dj: null, brillo: 100, velocidad: 100, quieto: false }, tocado = 0;
let FAV = guardado('fav', []), MIAS = guardado('inventos', []), INV = guardado('invento', null), ULTIMA = guardado('ultima', 'cielo');
let CHIP = guardado('chip34', 'Atardecer'), ABIERTOS = new Set(), ESCONDIDOS = new Set(), PINT = null, HOJA = null, TAB = 'Ambientes', ABRE = {}, NOMBRE_YO = guardado('nombre', '');
const LUGARES = ['Foco 1, junto a la tele', 'Foco 2, en la ventana', 'Foco 3, cama lado ventana', 'Foco 4, cama lado puerta', 'Foco 5, en la puerta', 'Foco 6, en el clóset'];
// La pieza vista desde arriba, mirando la tele desde la cama: cada foco en su lugar del riel (en % del dibujo)
const PUESTOS = [[16, 20], [16, 62], [24, 84], [63, 84], [84, 66], [84, 20]], DESDE_PUERTA = [[4], [3, 5], [2, 0], [1]];
const RIEL = '<svg class="riel" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="M84 16V84H16V16H44"/></svg>';
const planoHTML = dato => `<div class="plano"><span class="m tele">Tele</span><span class="m closet">Clóset</span><span class="m ventana">Ventana</span><span class="m cama">Cama</span><span class="m puerta">Puerta</span>${RIEL}${PUESTOS.map(([x, y], i) => `<button data-${dato}="${i}" aria-label="${LUGARES[i]}" style="left:${x}%;top:${y}%"><i>${i + 1}</i></button>`).join('')}</div>`;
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
function tono(h, s = 1, v = 1) {
  const f = n => { const k = (n + h * 6) % 6; return Math.round(255 * v * (1 - s * Math.max(0, Math.min(k, 4 - k, 1)))); };
  return [f(5), f(3), f(1)];
}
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
function entender(txt) {
  const ps = plano(txt).split(/[^a-z0-9]+/).filter(p => p.length > 2), hay = SABE.filter(x => ps.some(p => x[0].has(p) || x[0].has(p.replace(/(e?s)$/, ''))));
  const animo = (hay.filter(x => x[2]).pop() || [])[2], soloColor = hay.filter(x => SABE.indexOf(x) < 15), mandan = soloColor.length ? soloColor : hay.filter(x => x[1].length);
  const va = x => ps.findIndex(p => x[0].has(p) || x[0].has(p.replace(/(e?s)$/, ''))); mandan.sort((x, y) => va(x) - va(y));      // lo primero que dices es lo que manda
  const pal = mandan.length ? [...mandan[0][1], ...mandan.slice(1, 3).map(x => x[1][0])].slice(0, 4) : [];
  return { hay: hay.length > 0, animo, pal };
}

// ======================= La hora =======================
let AHORA_ES = () => new Date();
const EN_CHILE = /Santiago/.test(Intl.DateTimeFormat().resolvedOptions().timeZone);
function sol(f) {                          // sale y se pone, en minutos (igual que sol_de_hoy en efectos.py)
  if (!EN_CHILE) return [390, 1200];
  const n = Math.floor((f - new Date(f.getFullYear(), 0, 0)) / 864e5), g = 2 * Math.PI * (n - 81) / 365, dec = .4093 * Math.sin(g), eq = 9.87 * Math.sin(2 * g) - 7.53 * Math.cos(g) - 1.5 * Math.sin(g);
  const medio = 720 + 4 * 70.66 - eq - f.getTimezoneOffset(), a = Math.acos(Math.max(-1, Math.min(1, (-.01454 - Math.sin(-.5838) * Math.sin(dec)) / (Math.cos(.5838) * Math.cos(dec))))) * 720 / Math.PI;
  return [medio - a, medio + a];
}
const minutos = () => { const f = AHORA_ES(); return f.getHours() * 60 + f.getMinutes(); }, enReloj = m => Math.floor(m / 60) + ':' + String(Math.round(m) % 60).padStart(2, '0');
function parteDelDia() { const m = minutos(), [a, b] = sol(AHORA_ES()); return m < a - 45 || m > b + 50 ? 'Noche' : m < a + 50 ? 'Amanecer' : m < b - 80 ? 'Día' : 'Atardecer'; }
const puntosCielo = () => { const [a, b] = sol(AHORA_ES()); return D.cielo.map(([d, x, n, ...c]) => ({ m: (d === 'sale' ? a : d === 'pone' ? b : 0) + x, n, c })); };
function nombreCielo() { const ps = puntosCielo(), m = minutos(); return ps.reduce((p, q) => Math.abs(q.m - m) < Math.abs(p.m - m) ? q : p).n; }
const lapso = n => n < 60 ? (n === 1 ? '1 minuto' : n + ' minutos') : Math.round(n / 60) === 1 ? '1 hora' : Math.round(n / 60) + ' horas';
const saludoDe = h => h < 5 || h >= 20 ? 'Buenas noches' : h < 12 ? 'Buenos días' : 'Buenas tardes';
const saludar = () => saludoDe(AHORA_ES().getHours()) + (NOMBRE_YO ? ', ' + NOMBRE_YO : '');
function pintaHora() {
  if (!D) return;
  const m = minutos(), [a, b] = sol(AHORA_ES()), ps = puntosCielo(), falta = Math.round(b - m);
  $('franja').style.background = `linear-gradient(90deg,${ps.map(p => `#${p.c[1]} ${(p.m / 14.4).toFixed(1)}%`).join(',')})`;
  $('marca').style.left = m / 14.4 + '%';
  $('hola').textContent = $('holaGrande').textContent = saludar(); if (!$('fNombre').hidden) $('holaGrande').textContent = '¿Cómo te llamas?';
  $('resumen').textContent = `Son las ${enReloj(m)}. ` + (m < a ? `El sol sale a las ${enReloj(a)}.` : falta > 90 ? `Quedan ${lapso(falta)} de sol.` : falta > 1 ? `El sol se pone en ${lapso(falta)}.` : falta > -70 ? 'El sol se acaba de poner.' : 'Ya es de noche.');
  $('cieloTxt').textContent = S.actual === 'cielo' ? nombreCielo() : 'Los colores del cielo de ahora';
  const k = m >= 300 && m < 660 ? 'md_buenos' : m >= 660 && m < 1290 ? 'md_llegue' : 'md_dormir';
  $('momento').dataset.k = k; $('momNom').textContent = D.efectos[k][0]; $('momTxt').textContent = S.actual === k ? 'En eso estamos' : D.efectos[k][3]; $('momento').setAttribute('aria-pressed', S.actual === k);
  const p = parteDelDia(); if (p !== pintaHora.p) { pintaHora.p = p; Fondo.pensar(); }
}
setInterval(pintaHora, 10000);
// ======================= La bienvenida: se prende la luz de la puerta y la pieza te recibe =======================
const TE_ESPERA = { Amanecer: 'alba primera cordillera f19243', 'Día': 'bora f7194 f50566 f44974', Atardecer: 'mar tropical f28844 f2168', Noche: 'miami f4148 aurora f4038 rosado marnoche' };
let LLEGA = null;
function bienvenida() {
  const hace = Date.now() - guardado('visto', 0), cuerpo = document.body, sigue = () => { cuerpo.classList.remove('saluda', 'entra'); $('entrar').hidden = true; }; guardar('visto', Date.now());
  const ks = TE_ESPERA[parteDelDia()].split(' ').map(x => 'ob_' + x).filter(x => D.efectos[x] && x !== ULTIMA); LLEGA = uno(ks);
  const puerta = () => {                   // pantalla oscura y un solo foco prendido: el de la puerta
    $('techo').innerHTML = RIEL + PUESTOS.map(([x, y], i) => { const c = D.obras[LLEGA][1]; return `<i style="left:${x}%;top:${y}%;--l:#${c[i % c.length]}"${i === 4 ? ' class="si"' : ''}></i>`; }).join('');
    $('espera').textContent = `Te espera ${D.efectos[LLEGA][0]}`; $('entrar').hidden = false; $('bEntrar').focus({ preventScroll: true });
  };
  $('bEntrar').onclick = () => {
    const f = $('techo').querySelectorAll('i'), ya = QUIETO_PAGINA ? 0 : 620; cuerpo.classList.add('entra');
    hablar(`${saludar()}. ${uno(['Qué bueno que llegaste.', 'Tu pieza te estaba esperando.', 'Bienvenida la calma.', 'Todo listo para ti.'])}`);
    if (Motor.recibir) Motor.recibir(LLEGA); else prender(LLEGA); tocado = 0;
    DESDE_PUERTA.forEach((l, n) => setTimeout(() => l.forEach(i => f[i].classList.add('si', 'llega')), n * ya)); setTimeout(sigue, ya * 4 + 1500);
  };
  $('bMirar').onclick = sigue;
  if (!NOMBRE_YO && !Motor.despertar) {    // primera vez en un celular: pregunta cómo te llamas (queda solo en ese aparato)
    $('fNombre').hidden = false; $('fNombre').onsubmit = e => { e.preventDefault(); NOMBRE_YO = $('suNombre').value.trim(); guardar('nombre', NOMBRE_YO); $('fNombre').hidden = true; pintaHora(); puerta(); }; return;
  }
  if (hace < 20 * 60000) return sigue(); puerta();
}
setInterval(() => { if (!document.hidden) guardar('visto', Date.now()); }, 30000);
document.addEventListener('visibilitychange', () => { if (!document.hidden && D && Date.now() - guardado('visto', 0) > 20 * 60000) { document.body.classList.add('saluda'); pintaHora(); bienvenida(); } });
function hablar(t) {                       // la voz la pone este aparato
  if (!guardado('voz', true) || !window.speechSynthesis) return;
  const v = speechSynthesis.getVoices().filter(x => /^es/i.test(x.lang)), u = new SpeechSynthesisUtterance(t);
  u.voice = ['es-CL', 'es-MX', 'es-US', 'es-419', 'es-ES'].map(l => v.find(x => x.lang.replace('_', '-') === l)).find(Boolean) || v[0] || null; u.lang = u.voice ? u.voice.lang : 'es-MX'; u.rate = .96;
  speechSynthesis.cancel(); speechSynthesis.speak(u);
}
const enVoz = m => { const h = Math.floor(m / 60) % 12 || 12, n = m % 60; return (h === 1 ? 'Es la una' : 'Son las ' + h) + (n ? ' y ' + (n === 15 ? 'cuarto' : n === 30 ? 'media' : n) : ''); };
function frase(k) {
  const yo = NOMBRE_YO ? ', ' + NOMBRE_YO : '', m = minutos();
  return { md_buenos: `Buenos días${yo}. ${enVoz(m)}.`, md_llegue: `${saludoDe(Math.floor(m / 60))}${yo}. Qué bueno que llegaste.`, md_dormir: `Buenas noches${yo}. Que descanses.` }[k];
}
$('momento').onclick = () => { const k = $('momento').dataset.k; if (S.actual === k) return apagar(); prender(k); };

// ======================= El fondo: tomas de dron de verdad (Mixkit, licencia gratuita) =======================
const TOMAS = { laguna: ['Laguna turquesa', 2890, 1080], isla: ['Isla con arrecife', 2888, 1080], arena: ['Banco de arena', 1575, 720], malibu: ['Malibú, California', 31699, 720], venice: ['Venice, California', 27052, 720], rosado: ['Mar al atardecer', 1568, 720], angeles: ['Los Ángeles de noche', 31695, 720] };
const FOTO = { llamas: 20425, mar: 4119, rosado: 1568, cordillera: 30976, tropical: 2168, soltormenta: 26532, ipanema: 44499, alba: 6850, angeles: 27052, rayoverde: 6734, solrojo: 4477, primera: 1086, desierto: 50134,
  electrica: '4059', bosque: 50847, granizo: 28087, tbosque: 22728, bosquealba: 529, tormenta: 29354, volcan: 49570, huracan: 44981, escampa: 21576, cascada: 2213, nevazon: 3350, niebla: '28342', aurora: 4037, selva: '5039', fogata: 22730, luciernagas: 34742, lava: 4426,
  bora: 2890, surf: 48525, arrecife: 44868, fondo: 35659, beachclub: 2888, marnoche: 1280, hielo: 4039, miami: 41160, estrellas: 46101, tokio: 4447, medianoche: 31695, ruta: '42037', galaxia: 30889, lluvia: 48004, eclipse: 46119,
  whisky: 52407, orquidea: 17850, duelo: 4067, rosas: 38386, velas: 17426, amatista: 17853 };
const FOTO_VIEJA = {};                     // las luces de antes toman prestada la foto que más se les parece en color
const fotoDe = k => FOTO[(k || '').replace(/^ob_/, '')] || (D && D.fotos[k]) || FOTO_VIEJA[k], idFoto = f => Array.isArray(f) ? f[0] : +f;
const urlFoto = f => `https://assets.mixkit.co/videos/${idFoto(f)}/${idFoto(f)}-thumb-360-${Array.isArray(f) ? f[1] : typeof f === 'string' ? 2 : 0}.jpg`;
const huella = cs => { let x = 0, y = 0, v = 0; for (const c of cs) { const M = Math.max(...c), d = M - Math.min(...c) || 1e-6, h = (M === c[0] ? (c[1] - c[2]) / d + 6 : M === c[1] ? (c[2] - c[0]) / d + 2 : (c[0] - c[1]) / d + 4) * Math.PI / 3, w = d / (M || 1); x += Math.cos(h) * w; y += Math.sin(h) * w; v += w; } const n = cs.length || 1; return [x / n, y / n, v / n]; };
const deCss = t => (String(t).match(/rgb\([^)]+\)/g) || []).map(x => x.match(/[\d.]+/g).map(Number));
const ALBUMES = {}; function prestaFotos(ks, g) {
  const ALBUM = ALBUMES[g] = ALBUMES[g] || (D.grupos.find(x => x[0] === g) || D.grupos.find(x => x[0] === 'Noche y ciudad'))[1].filter(k => fotoDe(k)).map(k => ({ k, f: fotoDe(k), h: huella(D.obras[k][1].map(deHex)), n: 0 }));
  for (const k of ks) if (!fotoDe(k)) { const h = huella(deCss(D.efectos[k][4])), m = ALBUM.reduce((a, b) => { const q = Math.hypot(...b.h.map((v, j) => v - h[j])) + b.n * .16; return q < a[0] ? [q, b] : a; }, [9, ALBUM[0]])[1]; m.n++; FOTO_VIEJA[k] = m.f; }
}      // los que parten oscuros usan otro cuadro
const POR_HORA = { Amanecer: ['malibu', 'rosado'], 'Día': ['laguna', 'isla', 'arena'], Atardecer: ['venice', 'rosado'], Noche: ['angeles'] };
const Fondo = {
  elegido: guardado('fondo', ''), lista: [], i: 0, cual: 0,
  pensar() {                               // si la luz prendida es un lugar, la pantalla te lleva ahí; si no, el cielo de la hora
    const k = S.actual === 'mi_efecto' && INV ? INV.mov.replace(/^=/, '') : S.actual, id = !this.elegido && k && fotoDe(k), l = this.elegido && TOMAS[this.elegido] ? [this.elegido] : id ? [idFoto(id)] : POR_HORA[parteDelDia()];
    if (l.join() === this.lista.join()) return; this.lista = l; this.i = 0; this.pone();
  },
  elegir(k) { this.elegido = k; guardar('fondo', k); this.pensar(); },
  pone() {                                 // dos videos que se van fundiendo: nunca se ve el corte
    const v = $('v' + (this.cual ^ 1)), otro = $('v' + this.cual), x = this.lista[this.i], [, id, alto] = TOMAS[x] || Object.values(TOMAS).find(y => y[1] === x) || [0, x, 720], alt = innerWidth > 800 ? alto : 720;
    const entra = () => { if (v.dataset.turno !== t) return; this.cual ^= 1; v.classList.add('ve'); otro.classList.remove('ve'); if (QUIETO_PAGINA) v.pause(); setTimeout(() => { if (!otro.classList.contains('ve')) otro.pause(); }, 2200); };
    const t = v.dataset.turno = String(Math.random()); v.onplaying = null; v.ontimeupdate = null;
    v.src = `https://assets.mixkit.co/videos/${id}/${id}-${alt}.mp4`; v.playbackRate = .8;
    v.onplaying = () => { v.onplaying = null; v.playbackRate = .8; entra(); };
    v.ontimeupdate = () => { if (v.duration && v.currentTime > v.duration - 2.2) { v.ontimeupdate = null; this.i = (this.i + 1) % this.lista.length; this.pone(); } };
    v.play().catch(() => { });
  }
};
document.addEventListener('visibilitychange', () => { const v = $('v' + Fondo.cual); if (document.hidden) v.pause(); else if (!QUIETO_PAGINA) v.play().catch(() => { }); });
addEventListener('scroll', () => { document.documentElement.style.setProperty('--baja', Math.min(1, scrollY / (innerHeight * .55)).toFixed(3)); }, { passive: true });

// ======================= Escenas y efectos =======================
const NO_VAN = /juego de la|juegos y|ruleta|pinball|billar/i, limpia = g => g.replace(/ ·$/, '');
const deGrupo = g => Object.keys(D.efectos).filter(k => D.efectos[k][2] === g && !ESCONDIDOS.has(k) && !NO_VAN.test(D.efectos[k][0]));
const de = t => { const c = D.categorias.find(c => c[0] === t); return c ? c[1].filter(g => !NO_VAN.test(g)).map(g => [limpia(g), deGrupo(g)]) : []; };
const gruposMomento = t => D.momentos[t].map(m => [m[0], m[3].filter(k => D.efectos[k])]);
function muestra(k) {                      // el color de los seis focos, en un círculo
  const e = D.efectos[k]; if (!PREV && !e[10]) return e[4];
  const m = focosDe(k, 2.5), v = m.map(c => { const x = Math.max(...c); return x < 25 ? null : c.map(y => 255 * Math.pow(Math.max(0, y) / x, .8) * (.55 + .45 * x / 255)); }).filter(Boolean); return v.length ? colores3([0, 1, 2, 3, 4, 5].filter(i => v[i]).map(i => v[i])) : e[4];
}
const colores3 = cs => { const v = cs.filter(c => Math.max(...c) > 20).map(c => `rgb(${c.map(Math.round)})`); return v.length > 1 ? `linear-gradient(160deg,${v.join(',')})` : v[0] || '#333'; };
const tarjeta = (k, nom, txt, cols, grande) => {
  const si = k.startsWith('mia:') ? S.actual === 'mi_efecto' && INV && INV.nombre === nom : S.actual === k, id = fotoDe(k);
  return `<button class="esc${si ? ' on' : ''}${grande ? ' grande' : ''}${id ? ' lugar' : ''}" data-k="${esc(k)}" aria-pressed="${si}"${cols ? ` style="${cols.map((c, i) => `--c${i}:rgb(${c.map(Math.round)})`).join(';')}"` : ''}>${id ? `<img src="${urlFoto(id)}" alt="" loading="lazy" onerror="this.parentNode.classList.remove('lugar');this.remove()"><i></i>` : ''}<b>${esc(nom)}</b>${txt ? `<small>${esc(txt)}</small>` : ''}</button>`;
};
const deColeccion = (k, conTexto, grande) => tarjeta(k, D.efectos[k][0], conTexto ? D.efectos[k][3] : '', null, grande);
const sinMic = ks => ks.filter(k => !D.efectos[k][5]), junta = (...l) => sinMic([...new Set(l.flat().flatMap(g => g[1]))]);
const DE_ANTES = {                         // las demás luces, cada una en la familia que le toca
  'Atardeceres y amaneceres': () => junta(de('Atardecer'), gruposMomento('Atardecer')), 'Bosques y tormentas': () => [...deGrupo('Lluvia y truenos'), ...deGrupo('Naturaleza'), ...deGrupo('Océano y bosque')],
  'Playa y mar': () => junta(de('Playa')), 'Noche y ciudad': () => junta(de('Noche'), gruposMomento('Noche')), Elegantes: () => junta(de('Pololeo'), de('Cómodas'), de('Fijas'), de('Los dos'), de('Tranquilas')), 'Con energía': () => junta(de('Gamer'), de('Bacán'), de('Locas'), de('Amigos'))
};
const memo = {}; function familia(g) {
  if (memo[g]) return memo[g]; const nuevas = (D.grupos.find(x => x[0] === g) || [, []])[1], ya = new Set(nuevas.map(k => D.efectos[k][0]));
  const resto = DE_ANTES[g]().filter(k => { const n = D.efectos[k][0].split(' · ')[0]; return ya.has(n) ? false : ya.add(n); }); return memo[g] = { nuevas, resto, todas: [...nuevas, ...resto] };
}
function pintaTab() {
  if (!D) return;
  document.querySelectorAll('#tabs button').forEach(b => { if (Motor.nube && b.dataset.v === 'Música') b.textContent = 'Tele'; b.setAttribute('aria-selected', b.dataset.v === TAB); });
  let h = '';
  if (TAB === 'Ambientes') {
    const tuyas = MIAS.map((g, i) => tarjeta('mia:' + i, g.nombre, '', [0, 1, 2, 3, 4, 5].map(j => g.cols[j % g.cols.length]))).join('') + FAV.filter(k => D.efectos[k]).map(k => tarjeta(k, D.efectos[k][0].split(' · ')[0])).join('');
    h = `<div id="saltos">${Object.keys(DE_ANTES).map(g => `<button data-ir="${g}">${g}</button>`).join('')}</div>` + (tuyas ? `<h2>Tuyas</h2><div class="grilla" id="mias">${tuyas}</div>` : '') + Object.keys(DE_ANTES).map(g => {
      const { nuevas, todas } = familia(g), n = ABRE[g] || 13, van = todas.slice(0, n), falta = todas.length - n; prestaFotos(van, g);
      return `<h2 data-f="${g}">${g}</h2><div class="grilla">${van.map((k, j) => j < nuevas.length ? deColeccion(k, !j, !j) : tarjeta(k, D.efectos[k][0].split(' · ')[0], '', null, !j)).join('')}</div>${falta > 0 ? `<button class="vermas" data-g="${g}">Ver más</button>` : ''}`;
    }).join('') + (Motor.nube && Object.keys(Motor.nube.vivas).length ? `<h2>Siguen con el celular cerrado</h2>${vivasFocos()}` : '');
  } else if (TAB === 'Música' && Motor.nube) {
    h = hacerTele();
  } else if (TAB === 'Música') {
    h = `<div class="fila pulso"><span>Movimiento</span><div class="seg" id="pulso">${[[1, 'Apenas'], [2, 'Con ritmo'], [3, 'Fiesta']].map(([v, t]) => `<button data-v="${v}" aria-pressed="${v === (+S.pulso || 1)}">${t}</button>`).join('')}</div></div><div class="grilla">${D.coleccion['Música'].map((k, j) => deColeccion(k, true, !j)).join('')}</div><p class="nada" id="oigo"></p>`;
  } else if (TAB === 'Mi día') {
    const d = S.agenda && S.agenda.despertar;
    h = `<div class="caja" id="estudio"><h2>Estudiar</h2><div class="seg" data-e="luz">${[['poca', 'Poca luz'], ['media', 'Media'], ['harta', 'Harta luz']].map(([v, t]) => `<button data-v="${v}" aria-pressed="${v === EST[0]}">${t}</button>`).join('')}</div>
      <div class="fondos" data-e="col">${[['blanco', 'Todo blanco', 'ffe4c8'], ['azul', 'Azul', '1a6bff'], ['verde', 'Verde', '20d98a'], ['violeta', 'Violeta', '8a35ff'], ['ambar', 'Ámbar', 'ff9a20'], ['rosado', 'Rosado', 'ff3d8b']].map(([v, t, c]) => `<button data-v="${v}" aria-pressed="${v === EST[1]}"><i style="background:#${c}"></i>${t}</button>`).join('')}</div>
      <button class="lleno" id="bEst">${/^est_/.test(S.actual || '') ? 'Estudiando' : 'Prender para estudiar'}</button></div>
      <div class="grilla">${D.coleccion['Mi día'].filter(k => k !== 'md_foco').map(k => deColeccion(k, true)).join('')}</div>` + (Motor.despertar ? `<div class="fila alarma"><div><b>Despertarme con luz</b><small>Parte 10 minutos antes. Necesita el Mac prendido.</small></div><input type="time" id="hDesp" aria-label="Hora de despertar" value="${d || '07:30'}"><button id="bDesp" role="switch" aria-checked="${!!d}" aria-label="Despertarme con luz"></button></div>` : '');
  } else h = hacerGusto();
  $('panel').innerHTML = h; $('panel').querySelectorAll('.esc[data-k]').forEach(x => { MIRA.observe(x); colorea(x); }); pintaOigo(); if (TAB === 'A mi gusto') armarGusto();
}
// Las animaciones que traen los focos por dentro (Govee). Vienen en inglés: las que conozco van en español.
const EN_ES = { sunrise: 'Amanecer', sunset: 'Atardecer', 'sunset glow': 'Cielo de atardecer', forest: 'Bosque', aurora: 'Aurora', thunderstorm: 'Tormenta eléctrica', lightning: 'Relámpagos', 'lightning a': 'Relámpagos', storm: 'Tormenta', rain: 'Lluvia', raining: 'Lluvia', snow: 'Nieve', snowing: 'Nevando', snowflake: 'Copos de nieve', hail: 'Granizo', ocean: 'Océano', sea: 'Mar', wave: 'Olas', waves: 'Olas', lake: 'Lago', river: 'Río', waterfall: 'Cascada', beach: 'Playa', desert: 'Desierto', volcano: 'Volcán', fire: 'Fuego', flame: 'Llama', bonfire: 'Fogata', campfire: 'Fogata', fireplace: 'Chimenea', candlelight: 'Luz de vela', candle: 'Vela', moonlight: 'Luz de luna', 'starry sky': 'Cielo estrellado', stars: 'Estrellas', meteor: 'Meteoro', 'meteor shower': 'Lluvia de estrellas', galaxy: 'Galaxia', universe: 'Universo', rainbow: 'Arcoíris', spring: 'Primavera', summer: 'Verano', fall: 'Otoño', autumn: 'Otoño', winter: 'Invierno', 'cherry blossoms': 'Cerezos', 'cherry blossom festival': 'Cerezos', firefly: 'Luciérnagas', fireflies: 'Luciérnagas', romantic: 'Romántica', romance: 'Romántica', dating: 'Cita', movie: 'Película', reading: 'Leer', study: 'Estudiar', studying: 'Estudiar', work: 'Trabajar', night: 'Noche', 'night light': 'Luz de noche', sleep: 'Dormir', asleep: 'Dormir', morning: 'Mañana', afternoon: 'Tarde', party: 'Fiesta', breathe: 'Respirar', breath: 'Respirar', cheerful: 'Alegre', quiet: 'Tranquila', sweet: 'Dulce', dreamland: 'Sueño', dream: 'Sueño', warm: 'Cálida', healing: 'Relajo', profound: 'Profunda', energetic: 'Con energía', leisure: 'Descanso', meditation: 'Meditar', gobi: 'Desierto', gameplay: 'Jugar', game: 'Jugar', gradient: 'Degradado', christmas: 'Navidad', halloween: 'Halloween', cloudy: 'Nublado', sunny: 'Soleado', sky: 'Cielo', 'ghost town': 'Pueblo fantasma', neon: 'Neón', city: 'Ciudad', grassland: 'Pradera', flower: 'Flores', tide: 'Marea', siren: 'Sirena', twinkle: 'Titilar', crossing: 'Cruce', illumination: 'Iluminar' };
const enEspanol = n => EN_ES[n.toLowerCase().trim()] || n, FUERTES = /aurora|sunset|sunrise|forest|thunder|lightn|storm|rain|snow|ocean|sea|wave|beach|fire|flame|candle|star|meteor/i;
const ordenVivas = o => Object.keys(o).sort((a, b) => FUERTES.test(b) - FUERTES.test(a));
// ======================= La tele: la tira de atrás, con sus propios efectos =======================
let BARRA = { paso: 0, marca: new Set() };
const ficha = (k, nom, txt, foto, si, grande) => `<button class="esc lugar${si ? ' on' : ''}${grande ? ' grande' : ''}" data-tele="${esc(k)}" aria-pressed="${si}"><img src="${urlFoto(foto)}" alt="" loading="lazy"><i></i><b>${esc(nom)}</b>${txt ? `<small>${esc(txt)}</small>` : ''}</button>`;
function hacerTele() {
  const N = Motor.nube, f = N.tele, sigue = S.actual && fotoDe(S.actual) || 1568, propias = Object.keys(N.teleVivas);
  return `${f || !N.listo ? cajaBarras() : '<p class="nada">No encontré la luz de la tele en tu cuenta de Govee.</p>'}<h2>Detrás de la tele</h2><div class="grilla">${ficha('', 'Junto con los focos', 'La tira sigue la luz que pongas en la pieza', sigue, !S.tele, true)}${Object.entries(TELES).map(([k, [n, d, foto]]) => ficha(k, n, d, foto, S.tele === k)).join('')}</div>` +
    (N.barrasFuera && propias.length ? `<h2>Las que trae Govee</h2><div class="grilla">${ordenVivas(N.teleVivas).map(n => { const g = Object.entries(TELE_ES).find(([, re]) => re.test(n)); return ficha(n, enEspanol(n), '', fotoDe(g ? g[0] : 'ob_galaxia'), S.tele === n); }).join('')}</div>` : '');
}
function cajaBarras() {
  const N = Motor.nube, f = N.tele, caja = (t, p, b) => `<div class="caja barras"><h2>${t}</h2><p>${p}</p>${b}</div>`;
  if (BARRA.paso) return caja('¿De qué color ves las barras?', 'Marca todos los colores que aparezcan en las dos barras. La tira de atrás no importa.', `<div class="fondos">${N.prueba.map((g, j) => `<button data-bc="${j}" aria-pressed="${BARRA.marca.has(j)}"><i style="background:#${COLOR_PRUEBA[j][0]}"></i>${COLOR_PRUEBA[j][1]}</button>`).join('')}</div><div class="pares"><button data-b="fin">Cancelar</button><button class="lleno" data-b="sigue">${BARRA.marca.size ? 'Seguir' : 'Están apagadas'}</button></div>`);
  if (N.barrasFuera) return caja('Las 2 barras', 'Dijiste que las desenchufaste, así que toda la luz queda detrás de la tele.', '<button class="pastilla" data-b="volver">Las volví a enchufar</button>');
  if (f && !f.tramos) return caja('Las 2 barras', 'Govee no deja manejar tu tira por partes. Para que las barras no prendan, desenchúfalas de la cajita de la tele.', '<button class="pastilla" data-b="fuera">Ya las desenchufé</button>');
  if (N.barras) return caja('Las 2 barras quedan apagadas', 'Todos los efectos se ven solo detrás de la tele.', '<button class="pastilla" data-b="buscar">Buscarlas de nuevo</button>');
  return caja('Deja las 2 barras apagadas', 'Comparten la cajita con la tira, así que tengo que saber cuáles son. Las pinto de colores y tú me dices cuál ves. Es una sola vez.', `<div class="pares"><button class="lleno" data-b="buscar"${f ? '' : ' disabled'}>Buscar las barras</button><button data-b="fuera">Las desenchufé</button></div>`);
}
async function barras(que) {
  const N = Motor.nube;
  if (que === 'buscar') { BARRA = { paso: 1, marca: new Set() }; const p = N.probarBarras(null); pintaTab(); await p; }
  else if (que === 'sigue') { const l = [...BARRA.marca].flatMap(j => N.prueba[j]), listo = !l.length || N.prueba.every(g => g.length < 2); BARRA.marca = new Set(); if (listo) { BARRA.paso = 0; N.guardarBarras(l); } else N.probarBarras(l); }
  else if (que === 'fin') { BARRA.paso = 0; N.guardarBarras(); }
  else N.sinBarras(que === 'fuera');
  pintaTab();
}
function vivasFocos() {
  const l = Object.keys(Motor.nube.vivas).sort((a, b) => FUERTES.test(b) - FUERTES.test(a)); if (!l.length) return `<p class="nada">${Motor.nube.listo ? 'Govee no mostró animaciones para estos focos.' : 'Conecta tus luces y aquí aparecen las animaciones que traen tus focos.'}</p>`;
  return `<p class="nada">Estas las mueve cada foco por dentro. Siguen andando aunque cierres la página o bloquees el celular.</p><div class="fondos vivas">${l.map(n => `<button data-viva="${esc(n)}" aria-pressed="${S.viva === n}">${esc(enEspanol(n))}</button>`).join('')}</div>`;
}
let EST = guardado('estudio', ['media', 'azul']);
function estudiar() { guardar('estudio', EST); prender('est_' + EST.join('_')); }
$('tabs').onclick = e => { const b = e.target.closest('button'); if (!b) return; TAB = b.dataset.v; pintaTab(); };
const SE_VEN = new Set(), MIRA = new IntersectionObserver(l => l.forEach(x => { x.isIntersecting ? SE_VEN.add(x.target) : SE_VEN.delete(x.target); }));
function colorea(x) {                      // cada tarjeta es la pieza en chico: los seis focos en su lugar, haciendo lo que hacen de verdad
  const k = x.dataset.k; if (k.startsWith('mia:') || !D.efectos[k]) return;
  const m = focosDe(k, performance.now() / 1000 * (D.efectos[k][7] / 100)); if (m === APAGADOS) { x.style.background = D.efectos[k][4]; return; } x.style.background = '';
  m.forEach((c, i) => x.style.setProperty('--c' + i, `rgb(${c.map(y => Math.min(255, 255 * Math.pow(Math.max(0, y) / 255, .45)) | 0)})`));
}
setInterval(() => { if (document.hidden || !D || !PREV) return; for (const x of SE_VEN) x.isConnected ? colorea(x) : (SE_VEN.delete(x), MIRA.unobserve(x)); }, QUIETO_PAGINA ? 4000 : 320);
$('panel').addEventListener('click', e => {
  const c = e.target.closest('.esc[data-k]'), p = e.target.closest('#pulso button');
  if (c) { if (c.dataset.k.startsWith('mia:')) return usar(MIAS[+c.dataset.k.slice(4)]); return prender(c.dataset.k); }
  if (p) { S.pulso = +p.dataset.v; Motor.pulso(S.pulso); return pintaTab(); }
  const ir = e.target.closest('[data-ir]'); if (ir) return [...document.querySelectorAll('#panel h2[data-f]')].find(x => x.dataset.f === ir.dataset.ir).scrollIntoView({ behavior: QUIETO_PAGINA ? 'auto' : 'smooth' });
  const bc = e.target.closest('[data-bc]'), bb = e.target.closest('[data-b]'); if (bc) { const j = +bc.dataset.bc; BARRA.marca.has(j) ? BARRA.marca.delete(j) : BARRA.marca.add(j); return pintaTab(); } if (bb) return barras(bb.dataset.b);
  const vt = e.target.closest('[data-tele]'); if (vt) return Motor.nube.animarTele(vt.dataset.tele);
  const vv = e.target.closest('[data-viva]'); if (vv) return Motor.nube.animar(vv.dataset.viva);
  const v = e.target.closest('.vermas'), s = e.target.closest('#estudio [data-e] button');
  if (v) { const g = v.dataset.g, y = scrollY; ABRE[g] = (ABRE[g] || 13) + 24; pintaTab(); scrollTo(0, y); return; }
  if (s) { EST[s.parentNode.dataset.e === 'luz' ? 0 : 1] = s.dataset.v; s.parentNode.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b === s)); return estudiar(); }
  if (e.target.closest('#bEst')) return estudiar();
  if (e.target.closest('#bDesp')) { const no = $('bDesp').getAttribute('aria-checked') === 'true'; S.agenda = { despertar: no ? null : $('hDesp').value }; Motor.despertar(S.agenda.despertar); $('bDesp').setAttribute('aria-checked', !no); }
});
$('panel').addEventListener('change', e => { if (e.target.id === 'hDesp' && e.target.value && $('bDesp').getAttribute('aria-checked') === 'true') { S.agenda = { despertar: e.target.value }; Motor.despertar(e.target.value); } });
function pintaOigo() {
  const x = $('oigo'); if (!x) return; const e = S.actual && D.efectos[S.actual], d = S.dj;
  x.textContent = !e || !e[5] ? 'Al tocar un DJ se prende el micrófono. El sonido no se graba ni sale de aquí.' : S.mic ? S.mic : !d ? 'Preparando el micrófono.' : d.animo === 'silencio' ? 'Estoy escuchando. Pon música cuando quieras.' : d.a_tiempo ? `Voy con tu canción a ${d.bpm} golpes por minuto${d.elige ? `. Elegí el estilo de DJ ${d.elige}` : ''}.` : 'Estoy buscando el ritmo.';
}

// ======================= Pídele algo a tu pieza =======================
const RELLENO = new Set('algo quiero pon ponme poner pone dame para una uno con las los del que luz luces como mas muy por favor pieza haz hazme quisiera tipo modo ambiente efecto color colores'.split(' '));
const raiz = p => p.length > 4 ? p.replace(/(es|s)$/, '') : p;
function buscaEscena(txt) {
  const ps = plano(txt).split(/[^a-z0-9]+/).filter(p => p.length > 2 && !RELLENO.has(p)).map(raiz); let mejor = [0, null];
  if (!ps.length) return null;
  for (const [k, w] of Object.entries(D.palabras)) {
    const n = plano(D.efectos[k][0]).split(/[^a-z0-9]+/).map(raiz), l = w.split(' ').map(raiz), d = plano(D.efectos[k][3]).split(/[^a-z0-9]+/).map(raiz);
    let pts = ps.reduce((t, p, i) => t + (n.includes(p) ? 5 : l.includes(p) ? 4 - Math.min(2, l.indexOf(p) * .15) : d.includes(p) ? 1 : 0) * (1 - i * .04), 0) + Math.random() * .01;
    if (Motor.nube && D.efectos[k][5]) continue;
    if (D.coleccion['Música'].includes(k) && !/dj|music|cancion|escuch/.test(plano(txt))) pts -= 1.2;      // el micrófono solo si va en serio
    if (n.length === ps.length && ps.every(p => n.includes(p))) pts += 2;      // pidió justo esa
    if (pts > mejor[0] && pts >= 1.5) mejor = [pts, k];
  }
  return mejor[1];
}
function pedir(txt) {
  const zp = plano(txt), zm = /\b(solo|solamente|nomas)\b/.test(zp) && zp.match(/\b(cama|ventana|closet|puerta|tele)\b/), zt = /\btod[oa]s l[oa]s (focos|luces|ampolletas)\b/.test(zp);
  if (zm || zt) {                          // "bosque solo en la cama", "todos los focos"
    const z = zm && zm[1]; ponFocos(zt ? '1111111' : z === 'tele' ? '0000001' : deZona(z === 'closet' ? 'Clóset' : z[0].toUpperCase() + z.slice(1)) + '0');
    txt = zp.replace(/\b(solo|solamente|nomas|cama|ventana|closet|puerta|tele|tod[oa]s|focos?|luz|luces|ampolletas?|prende|prender|deja|pon|en|el|la|las|los|al|a|de|del|lado|y|con)\b/g, ' ').trim();
    if (!txt) { $('respuesta').textContent = zt ? 'Listo: todos los focos.' : `Listo: solo ${z === 'closet' ? 'el clóset' : 'la ' + z}.`; return S.actual || prender('est_poca_blanco'); }
  }
  if (/estudi|tarea|concentr/.test(plano(txt))) { const t = plano(txt), c = ['azul', 'verde', 'violeta', 'ambar', 'rosado', 'blanco'].find(x => t.includes(x)) || (/morad/.test(t) ? 'violeta' : EST[1]); EST = [/poca|baja|suave|tenue|poquita/.test(t) ? 'poca' : /harta|alta|fuerte|mucha|full/.test(t) ? 'harta' : 'media', c]; estudiar(); $('respuesta').textContent = 'Listo: ' + D.efectos['est_' + EST.join('_')][3].toLowerCase() + '.'; return TAB === 'Mi día' && pintaTab(); }
  const t = plano(txt).trim(), dice = x => { $('respuesta').textContent = x; }, dos = (t.match(/\b(\d{1,3})\s*(%|por ?ciento)/) || [])[1]; if (!t) return;
  const brillo = v => { S.brillo = Math.max(3, Math.min(100, v)); tocado = Date.now(); pintaBrillo(); Motor.ajustar('brillo', S.brillo); dice(`Listo. La intensidad quedó en ${S.brillo} %.`); };
  if (/\b(apaga|apagar|apagate|apaguen)/.test(t)) { apagar(); return dice('Listo, todo apagado.'); }
  if (dos) return brillo(+dos);
  if (/al maximo|a tope|a full/.test(t)) return brillo(100);
  if (/\b(sube|subele|mas fuerte|mas luz|mas intens)/.test(t)) return brillo(S.brillo + 25);
  if (/\b(baja|bajale|mas suave|menos luz|mas baj)/.test(t)) return brillo(S.brillo - 25);
  if (/mas (lent|rapid)/.test(t) && S.actual) { const v = Math.max(20, Math.min(300, Math.round(S.velocidad * (/lent/.test(t) ? .6 : 1.6)))); S.velocidad = v; tocado = Date.now(); Motor.ajustar('velocidad', v); return dice(/lent/.test(t) ? 'Listo, más lento.' : 'Listo, más rápido.'); }
  if (/sorprende|otra cosa|^otra|cambia|lo que quieras/.test(t)) { const k = uno(D.coleccion.Ambientes.filter(x => x !== S.actual)); prender(k); return dice(`Te puse ${D.efectos[k][0]}.`); }
  const k = buscaEscena(txt), ps = t.split(/[^a-z0-9]+/).map(raiz), tonos = SABE.slice(0, 14).filter(x => ps.some(p => [...x[0]].some(w => raiz(w) === p))), cols = [...new Set(tonos.flatMap(x => tonos.length > 1 ? x[1].slice(0, 2) : x[1]))].slice(0, 5).map(h => FOCO(h));
  const pide = cols.length && (!k || !tonos.some(x => ps.some(p => D.palabras[k].split(' ').map(raiz).includes(p) && [...x[0]].some(w => raiz(w) === p))));
  const nom = txt.trim()[0].toUpperCase() + txt.trim().slice(1, 28);
  if (k && pide && D.efectos[k][2] === 'Ambientes') { usar({ nombre: nom, cols, mov: '=' + k }); return dice(`${D.efectos[k][0]}, con los colores que pediste. Toca la estrella para guardarla.`); }
  if (k && !(pide && !D.coleccion.Ambientes.includes(k))) { prender(k); return dice(`Listo: ${D.efectos[k][0]}.`); }
  if (cols.length) { usar({ nombre: nom, cols, mov: '=' + uno(['ob_orquidea', 'ob_whisky', 'ob_bora', 'ob_amatista', 'ob_aurora']) }); return dice('La armé con esos colores. Toca la estrella para guardarla.'); }
  const viejas = ps.filter(p => p.length > 2 && !RELLENO.has(p)), ks = viejas.length ? Object.keys(D.efectos).filter(x => { const e = D.efectos[x], y = plano(e[0] + ' ' + e[3]); return e[2] !== 'Creado por ti' && !NO_VAN.test(e[0]) && viejas.every(p => y.includes(p)); }) : [];
  if (ks.length) { const x = uno(ks.slice(0, 12)); prender(x); return dice(`Encontré ${D.efectos[x][0].split(' · ')[0]}.`); }
  const x = entender(txt); if (x.pal.length) { usar({ nombre: nom, cols: x.pal.map(FOCO), mov: '=ob_orquidea' }); return dice('La armé con colores de eso. Toca la estrella para guardarla.'); }
  dice(`No conozco «${txt.trim().slice(0, 40)}». Prueba con un lugar, un color o un momento del día.`);
}
$('fPide').onsubmit = e => { e.preventDefault(); pedir($('pide').value); $('pide').value = ''; $('pide').blur(); };

function prender(k) { tocado = 0; PINT = null; Motor.prender(k); const f = frase(k); if (f) { hablar(f); $('respuesta').textContent = f; } else $('respuesta').textContent = ''; }
function usar(g) { INV = g; guardar('invento', g); tocado = 0; PINT = null; Motor.mio(g.cols.map(c => c.map(Math.round)), g.mov); }
function apagar() { PINT = null; Motor.parar(); }
$('cielo').onclick = () => S.actual === 'cielo' ? apagar() : prender('cielo');

// ======================= Los seis focos =======================
let vistos = Array(6).fill([0, 0, 0]);
function cuadro() {
  if (!D || document.hidden) return;
  const v = Motor.vivo && Motor.vivo(), sube = 100 / Math.max(3, S.brillo);
  vistos = !S.actual ? APAGADOS : v ? [0, 1, 2, 3, 4, 5].map(i => [0, 1, 2].map(j => v[i * 3 + j] * sube)) : S.actual === 'pintar' && PINT ? PINT : S.actual === 'mi_efecto' && INV ? [0, 1, 2, 3, 4, 5].map(i => INV.cols[i % INV.cols.length]) : D.efectos[S.actual] ? focosDe(S.actual, performance.now() / 1000) : APAGADOS;
  const v3 = vistos.filter(c => Math.max(...c) > 14); $('punto').style.background = v3.length ? colores3(v3) : '#ffffff40';
}
setInterval(cuadro, 120);
// ======================= Lo que cuenta el motor =======================
function onEstado(n) {
  if (!D) return;
  if (Date.now() - tocado < 1500) { n.brillo = S.brillo; n.velocidad = S.velocidad; }
  const antes = onEstado.k, antesNom = onEstado.nom; if (n.focos && Date.now() - tFocos < 2500) n = { ...n, focos: S.focos }; S = { ...S, ...n }; onEstado.k = S.actual;
  if (n.nombre && !NOMBRE_YO && guardado('nombre', null) === null) { NOMBRE_YO = n.nombre; guardar('nombre', NOMBRE_YO); pintaHora(); }
  const e = S.actual && D.efectos[S.actual], nom = !e ? (S.vivaK ? D.efectos[S.vivaK][0] : S.viva ? enEspanol(S.viva) : S.teleSola && TELES[S.tele] ? 'Tele: ' + TELES[S.tele][0] : 'Todo apagado') : S.actual === 'mi_efecto' ? (INV ? INV.nombre : 'Tu escena') : S.actual === 'pintar' ? 'Tus colores' : e[0].split(' · ')[0];
  if (S.actual && S.actual !== 'pintar' && S.actual !== 'mi_efecto') { ULTIMA = S.actual; guardar('ultima', ULTIMA); }
  $('ahora').textContent = nom; onEstado.nom = nom;
  $('sub').textContent = S.temp > 0 ? `Se apaga en ${Math.ceil(S.temp / 60)} min` : S.auto ? `Cambia sola cada ${S.auto.cada} min` : !e ? (S.viva ? 'Se mueve sola' : 'Toca una escena para partir') : S.actual === 'cielo' ? nombreCielo() : S.actual === 'mi_efecto' ? 'Creada por ti' : e[3].split(/[.;]/)[0];
  if (antes !== S.actual || antesNom !== nom) { document.querySelectorAll('#panel .esc[data-k]').forEach(x => { const k = x.dataset.k, si = k.startsWith('mia:') ? S.actual === 'mi_efecto' && INV && (MIAS[+k.slice(4)] || {}).nombre === INV.nombre : k === S.actual; x.classList.toggle('on', si); x.setAttribute('aria-pressed', si); }); pintaHora(); Fondo.pensar(); const be = $('bEst'); if (be) be.textContent = /^est_/.test(S.actual || '') ? 'Estudiando' : 'Prender para estudiar'; }
  $('cielo').setAttribute('aria-pressed', S.actual === 'cielo');
  const prendido = !!(S.actual || S.viva || S.teleSola); document.querySelectorAll('[data-viva]').forEach(b => b.setAttribute('aria-pressed', b.dataset.viva === S.viva)); document.querySelectorAll('[data-tele]').forEach(b => { const si = b.dataset.tele === (S.tele || ''); b.setAttribute('aria-pressed', si); b.classList.toggle('on', si); });
  $('energia').setAttribute('aria-pressed', prendido); $('energia').setAttribute('aria-label', prendido ? 'Apagar todo' : 'Prender');
  const ed = e && e[2] !== 'Creado por ti' && S.actual !== 'cielo' && S.actual !== 'pintar' && e[2] !== 'Mi día', mia = S.actual === 'mi_efecto' && INV; $('fav').hidden = !ed && !mia; $('fav').setAttribute('aria-pressed', mia ? MIAS.some(x => x.nombre === INV.nombre) : FAV.includes(S.actual));
  pintaFocosOn();
  pintaVel();
  if (antes !== S.actual && TAB === 'Música' && $('pulso') && n.pulso) $('pulso').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', +b.dataset.v === S.pulso)); pintaOigo();
  pintaBrillo(); if (HOJA === 'ajustes' && Date.now() - tocado > 1500 && antes !== S.actual) hojaAjustes();
}
function pintaBrillo() { const b = $('brillo'); if (+b.value !== S.brillo) b.value = S.brillo; b.style.setProperty('--p', S.brillo + '%'); $('vb').textContent = S.brillo + ' %'; }
$('brillo').oninput = () => { tocado = Date.now(); S.brillo = +$('brillo').value; pintaBrillo(); Motor.ajustar('brillo', S.brillo); };
$('energia').onclick = () => S.actual || S.viva || S.teleSola ? apagar() : prender(D.efectos[ULTIMA] ? ULTIMA : 'cielo');
// ======================= Qué focos se prenden: vale para cualquier luz, hasta que lo cambies =======================
const ZONAS = { 'Los seis': [0, 1, 2, 3, 4, 5], Cama: [2, 3], Ventana: [0, 1], 'Lado tele': [0, 5], Puerta: [4], Clóset: [5], 'Puerta y clóset': [4, 5] };
const focosOn = () => S.focos || '1111111', deZona = z => [0, 1, 2, 3, 4, 5].map(i => +ZONAS[z].includes(i)).join('');
function ponFocos(x) { if (!x.includes('1')) return; S.focos = x; tFocos = Date.now(); Motor.focos(x); pintaFocosOn(); }
let tFocos = 0;
function pintaFocosOn() {
  const x = focosOn(), n = [...x.slice(0, 6)].filter(v => v === '1').length;
  $('mini').querySelectorAll('i').forEach((e, j) => e.classList.toggle('on', x[j] === '1')); $('cuantos').textContent = n === 6 ? 'Focos' : n === 1 ? '1 foco' : n ? n + ' focos' : 'Tele'; $('bFocos').classList.toggle('on', n < 6);
  if (HOJA !== 'focos') return;
  document.querySelectorAll('#hCuerpo .plano button').forEach(b => b.setAttribute('aria-pressed', x[+b.dataset.o] === '1'));
  document.querySelectorAll('#hCuerpo [data-z]').forEach(b => b.setAttribute('aria-pressed', deZona(b.dataset.z) === x.slice(0, 6))); $('fTele').setAttribute('aria-checked', x[6] === '1');
}
$('bFocos').onclick = () => {
  abrir('focos', 'Qué focos prender', `<p>Toca un foco para prenderlo o apagarlo. Sirve con cualquier luz que pongas.</p>${planoHTML('o')}
    <div class="fondos zonas">${Object.keys(ZONAS).map(z => `<button data-z="${z}">${z}</button>`).join('')}</div><div class="fila alarma"><b>Luz de la tele</b><button id="fTele" role="switch" aria-label="Luz de la tele"></button></div><p class="nada" id="fDice" role="status"></p>
    <h3>Luz blanca extra</h3><div class="seg" id="fLuz">${[[0, 'Solo color'], [1, '3 y 4'], [2, '2, 3, 4 y 5']].map(([v, t]) => `<button data-luz="${v}" aria-pressed="${v === (+S.luz || 0)}">${t}</button>`).join('')}</div>${Motor.nube && Motor.nube.listo ? '<button class="vermas" id="fCalza">¿Se prende otro foco? Calzarlos con el dibujo</button>' : ''}`);
  $('hCuerpo').onclick = e => {
    const b = e.target.closest('button'); if (!b) return; if (b.id === 'fCalza') return calzar(); if (b.dataset.luz) { S.luz = +b.dataset.luz; Motor.luz(S.luz); return $('fLuz').querySelectorAll('button').forEach(q => q.setAttribute('aria-pressed', q === b)); } const x = [...focosOn()]; let y;
    if (b.dataset.o) { x[b.dataset.o] = x[b.dataset.o] === '1' ? '0' : '1'; y = x.join(''); } else if (b.dataset.z) y = deZona(b.dataset.z) + (b.dataset.z === 'Los seis' ? 1 : 0); else if (b.id === 'fTele') { x[6] = x[6] === '1' ? '0' : '1'; y = x.join(''); } else return;
    $('fDice').textContent = y.includes('1') ? '' : 'Deja al menos uno. Para apagar todo, usa el botón de apagar.'; ponFocos(y);
  };
  const pinta = () => { if (HOJA !== 'focos') return; const v = Motor.vivo(); document.querySelectorAll('#hCuerpo .plano button').forEach(b => { const i = +b.dataset.o, c = v && [0, 1, 2].map(j => v[i * 3 + j]), m = c && Math.max(...c); b.style.setProperty('--l', focosOn()[i] !== '1' ? '#2b3237' : m > 8 ? `rgb(${c.map(q => Math.round(255 * Math.pow(q / 255, .55)))})` : '#ffe2bd'); }); setTimeout(pinta, 120); };
  pintaFocosOn(); pinta();
};
// ======================= La velocidad, siempre a mano =======================
const VELS = [[0, 'Quieto'], [45, 'Lento'], [100, 'Normal'], [180, 'Rápido'], [300, 'Full']];
const velHoy = () => S.quieto ? 0 : VELS.slice(1).reduce((a, b) => Math.abs(b[0] - S.velocidad) < Math.abs(a[0] - S.velocidad) ? b : a)[0];
function pintaVel() {
  const e = S.actual && D.efectos[S.actual], va = !!(S.vivaK || S.teleSola || (e && !e[9] && !['pintar', 'cielo'].includes(S.actual) && !/^est_/.test(S.actual))), v = velHoy();
  $('bVel').hidden = !va; if (!va) { $('velos').hidden = true; $('bVel').setAttribute('aria-expanded', false); } $('cualVel').textContent = VELS.find(x => x[0] === v)[1]; $('velos').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', +b.dataset.v === v));
}
$('velos').innerHTML = VELS.map(([v, t]) => `<button data-v="${v}">${t}</button>`).join('');
$('bVel').onclick = () => { const x = $('velos').hidden; $('velos').hidden = !x; $('bVel').setAttribute('aria-expanded', x); };
$('velos').onclick = e => { const b = e.target.closest('button'); if (!b) return; const v = +b.dataset.v; tocado = Date.now(); if (!v) { S.quieto = true; Motor.quieto(true); } else { if (S.quieto) Motor.quieto(false); S.quieto = false; S.velocidad = v; Motor.ajustar('velocidad', v); } pintaVel(); };
async function calzar() {                  // prende uno por uno y tú tocas en el dibujo cuál fue
  const N = Motor.nube, l = N.focos.filter(f => f.i < 6), puesto = {}; abrir('calzar', 'Calzar los focos', `<p id="cDice" role="status"></p>${planoHTML('c')}`); Motor.parar();
  for (const [n, f] of l.entries()) {
    if (HOJA !== 'calzar') return; $('cDice').textContent = 'Prendiendo un foco…'; await N.solo(f); if (HOJA !== 'calzar') return;
    $('cDice').textContent = `Foco ${n + 1} de ${l.length}. Mira el techo y toca en el dibujo el que está azul.`;
    const i = await new Promise(si => { $('hCuerpo').onclick = e => { const b = e.target.closest('[data-c]'); if (b && !b.disabled) si(+b.dataset.c); }; }), b = document.querySelector(`#hCuerpo [data-c="${i}"]`); puesto[f.id] = i; b.disabled = true; b.setAttribute('aria-pressed', true); b.style.setProperty('--l', '#2f6bff');
  }
  guardar('lugares', puesto); $('cDice').textContent = 'Listo. Ahora el dibujo y el techo son lo mismo.'; N.conectar();
}
$('fav').onclick = () => { const k = S.actual; if (k === 'mi_efecto') { const g = INV; MIAS = MIAS.some(x => x.nombre === g.nombre) ? MIAS.filter(x => x.nombre !== g.nombre) : [g, ...MIAS].slice(0, 60); guardar('inventos', MIAS); onEstado({}); return pintaTab(); } FAV = FAV.includes(k) ? FAV.filter(x => x !== k) : [k, ...FAV]; guardar('fav', FAV); onEstado({}); pintaTab(); };

// ======================= Las hojas que suben desde abajo =======================
let alCerrar = null;
function abrir(nombre, titulo, html) {
  HOJA = nombre; $('hTit').textContent = titulo; $('hCuerpo').innerHTML = html; if ($('hoja').hidden) { $('hoja').hidden = false; alCerrar = document.activeElement; $('hListo').focus({ preventScroll: true }); document.body.classList.add('con-hoja'); }
}
function cerrar() { if ($('hoja').hidden) return; $('hoja').hidden = true; HOJA = null; document.body.classList.remove('con-hoja'); if (alCerrar && alCerrar.isConnected) alCerrar.focus({ preventScroll: true }); }
$('hListo').onclick = cerrar; $('hoja').onclick = e => { if (e.target.id === 'hoja') cerrar(); }; document.addEventListener('keydown', e => { if (e.key === 'Escape') cerrar(); });
const TINTAS = ['ff0000', 'ff3c00', 'ff7800', 'ffaa00', 'ffe000', '9dff00', '00ff3c', '00ffa0', '00e6ff', '0096ff', '0028ff', '5a00ff', '9600ff', 'd200ff', 'ff00b4', 'ff0064'], BLANCAS = [['ff9357', 'Vela'], ['ffc489', 'Cálida'], ['ffd1a3', 'Suave'], ['ffece0', 'De día']];
const NOMBRE = ['Rojo', 'Bermellón', 'Naranjo', 'Ámbar', 'Amarillo', 'Lima', 'Verde', 'Menta', 'Celeste', 'Azul cielo', 'Azul', 'Añil', 'Violeta', 'Púrpura', 'Fucsia', 'Frambuesa'];
function hojaAjustes() {
  const seg = (d, v, l) => `<div class="seg" data-d="${d}">${l.map(([x, t]) => `<button data-v="${x}" aria-pressed="${String(x) === String(v)}">${t}</button>`).join('')}</div>`;
  abrir('ajustes', 'Ajustes', `<h3>Luz blanca extra</h3><p>El blanco es lo que más alumbra. Pone focos en blanco y deja el color en los demás.</p>${seg('luz', +S.luz || 0, [[0, 'Solo color'], [1, '2 focos'], [2, '4 focos']])}` +
    `<h3>Apagar sola</h3>${seg('temp', S.temp > 0 ? 'x' : 0, [[0, 'Nunca'], [15, '15 min'], [30, '30 min'], [60, '1 hora'], [120, '2 horas']])}` +
    `<h3>Cambiar de escena sola</h3>${seg('auto', S.auto ? S.auto.cada : 0, [[0, 'No'], [3, '3 min'], [5, '5 min'], [10, '10 min'], [30, '30 min']])}` +
    `<h3>Que me salude por mi nombre</h3><div class="campo"><input id="yo" type="text" maxlength="20" autocomplete="off" aria-label="Tu nombre" value="${esc(NOMBRE_YO)}"></div><h3>Voz en los saludos</h3>${seg('voz', guardado('voz', true) ? 1 : 0, [[1, 'Con voz'], [0, 'Solo en pantalla']])}` +
    `<h3>Fondo de la pantalla</h3><div class="fondos">${[['', 'Sigue a la luz'], ...Object.entries(TOMAS).map(([k, v]) => [k, v[0]])].map(([k, t]) => `<button data-f="${k}" aria-pressed="${k === Fondo.elegido}">${t}</button>`).join('')}</div>` +
    (Motor.nube && Motor.nube.si ? '<h3>Conexión</h3><div class="fondos"><button id="aRevisar">Revisar focos</button><button id="aLlave">Cambiar llave</button></div>' : '') +
    (Motor.celular ? `<h3>Usarlas desde el iPhone</h3><p>El Mac suelta las luces y el iPhone se puede conectar. Si prendes una aquí, vuelven al Mac.</p>${seg('cel', S.celular ? 1 : 0, [[1, 'Soltar las luces']])}` : '') +
    (Motor.oreja ? `<h3>Micrófono para la música</h3>${seg('mic', S.oreja, [['mac', 'Mac'], ['iphone', 'iPhone']])}` : ''));
  $('yo').oninput = () => { NOMBRE_YO = $('yo').value.trim(); guardar('nombre', NOMBRE_YO); pintaHora(); };
  $('hCuerpo').onclick = ev => {
    const b = ev.target.closest('button'); if (!b) return; if (b.id === 'aRevisar' || b.id === 'aLlave') { cerrar(); scrollTo(0, 0); return b.id === 'aLlave' ? Motor.nube.otraLlave() : Motor.nube.examen(); } if (b.dataset.f !== undefined) Fondo.elegir(b.dataset.f);
    else {
      const d = b.parentElement.dataset.d, v = b.dataset.v;
      if (d === 'luz') { S.luz = +v; Motor.luz(+v); } else if (d === 'temp') { S.temp = +v * 60; Motor.temporizador(+v); } else if (d === 'voz') { guardar('voz', v === '1'); if (v === '1') hablar(saludar()); } else if (d === 'cel') Motor.celular(); else if (d === 'mic') { S.oreja = v; Motor.oreja(v); }
      else if (d === 'auto') { S.auto = +v ? { tipo: 'nueva', cada: +v } : null; Motor.aleatorio(+v ? 'nueva' : null, +v); }
    }
    const y = $('hCuerpo').scrollTop; b.parentElement.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b)); $('hCuerpo').scrollTop = y;
  };
}

// ======================= A mi gusto: tocas un foco, tocas un color, listo =======================
const MOVS = [['Quieta', ''], ...[['Respira', 'whisky'], ['Olas', 'surf'], ['Seda', 'orquidea'], ['Agua', 'bora'], ['Atardecer', 'mar'], ['Aurora', 'aurora'], ['Fuego', 'fogata'], ['Giro', 'amatista'], ['Dos lados', 'duelo'], ['Tormenta', 'electrica'], ['Lluvia', 'lluvia']].map(([t, k]) => [t, '=ob_' + k])];
const COMBOS = ['ff7a1a ff2d55 8a2be2', 'ff1a1a 1a3cff', 'ff2d9b 7a2bff 1a6bff', '17d9a0 12b5ff 1a4bff', 'ffb02e ff5a1f ff1a1a', '2bd94f 12c9a0 ffb02e', 'ff2d9b 19c9ff', 'ffb02e ff7a1a 19d3c5'].map(x => x.split(' '));
let G = { c: Array(6).fill('ff7a1a'), f: Array(6).fill(1), sel: -1, mov: '', nombre: '', dice: '' }, tGusto = 0;
const aFoco = (h, f) => (BLANCAS.some(b => b[0] === h) ? deHex(h) : FOCO(h)).map(v => Math.round(v * f * f));
const enPantalla = (h, f) => `rgb(${deHex(h).map(v => Math.round(28 + (v - 28) * (.25 + .75 * f)))})`;
function hacerGusto() {
  return `<div class="gusto"><div class="caja"><div class="fila"><h2>Tu pieza</h2><button class="pastilla" id="gTodas">Las seis</button></div>${planoHTML('n')}</div>
    <div class="caja"><div class="rueda" id="rueda" role="slider" tabindex="0" aria-label="Color" aria-valuemin="0" aria-valuemax="360" aria-valuenow="0"><i></i></div><div class="blancas">${BLANCAS.map(([c, t]) => `<button data-t="${c}"><i style="background:#${c}"></i>${t}</button>`).join('')}</div>
    <label class="cuanta">Cuánta luz<input type="range" id="gF" min="0" max="100"></label></div></div>
    <h2>Combinaciones</h2><div class="combos">${COMBOS.map((c, i) => `<button data-c="${i}" aria-label="Combinación ${i + 1}" style="background:linear-gradient(135deg,${c.map(x => '#' + x).join(',')})"></button>`).join('')}<label class="foto">Desde una foto<input id="foto" type="file" accept="image/*"></label></div><p class="nada" role="status">${G.dice}</p>
    <h2>Movimiento</h2><div class="fondos" id="gMov">${MOVS.map(([t, m]) => `<button data-m="${m}" aria-pressed="${m === G.mov}">${t}</button>`).join('')}</div>
    <h2><label for="nom">Guardarla</label></h2><div class="campo"><input id="nom" type="text" maxlength="28" autocomplete="off" placeholder="Ponle un nombre" value="${esc(G.nombre)}"><button id="gGuarda">Guardar</button></div>`;
}
function verGusto() {
  if (!$('rueda')) return; const s = G.sel, j = s < 0 ? 0 : s;
  document.querySelectorAll('.plano button').forEach(b => { const i = +b.dataset.n; b.style.setProperty('--l', G.f[i] < .04 || focosOn()[i] !== '1' ? '#2b3237' : enPantalla(G.c[i], G.f[i])); b.setAttribute('aria-pressed', s < 0 || s === i); });
  $('gTodas').setAttribute('aria-pressed', s < 0); $('gF').value = Math.round(G.f[j] * 100); $('gF').style.setProperty('--p', G.f[j] * 100 + '%');
  const [r, g, b] = deHex(G.c[j]).map(v => v / 255), M = Math.max(r, g, b), d = M - Math.min(r, g, b), h = !d ? 0 : (M === r ? (g - b) / d + 6 : M === g ? (b - r) / d + 2 : (r - g) / d + 4) % 6 / 6, a = h * 2 * Math.PI, q = (M ? d / M : 0) * 44, p = $('rueda').firstElementChild;
  p.style.left = 50 + q * Math.sin(a) + '%'; p.style.top = 50 - q * Math.cos(a) + '%'; p.style.background = '#' + G.c[j]; $('rueda').setAttribute('aria-valuenow', Math.round(h * 360));
  document.querySelectorAll('.blancas button').forEach(x => x.setAttribute('aria-pressed', x.dataset.t === G.c[j]));
}
function mandaGusto() {
  verGusto(); const cols = G.c.map((h, i) => aFoco(h, G.f[i]));
  if (!G.mov) { PINT = cols; S.actual = 'pintar'; return Motor.pintar(cols); }
  clearTimeout(tGusto); tGusto = setTimeout(() => usar({ nombre: G.nombre || 'A mi gusto', cols: [...new Set(G.c.filter((h, i) => G.f[i] > .04))].map(h => aFoco(h, 1)), mov: G.mov }), 180);
}
function ponGusto(k, v) { if (G.sel >= 0 && focosOn()[G.sel] !== '1') { const x = [...focosOn()]; x[G.sel] = '1'; ponFocos(x.join('')); } if (G.sel < 0) G[k] = G[k].map(() => v); else G[k][G.sel] = v; if (k === 'c') { const i = G.sel; if (i < 0) G.f = G.f.map(x => x < .04 ? 1 : x); else if (G.f[i] < .04) G.f[i] = 1; } mandaGusto(); }
function armarGusto() {
  const R = $('rueda'), toma = e => { const b = R.getBoundingClientRect(), x = e.clientX - b.left - b.width / 2, y = e.clientY - b.top - b.height / 2, s = Math.min(1, Math.hypot(x, y) / (b.width * .44)); ponGusto('c', aHex(tono((Math.atan2(x, -y) / 2 / Math.PI + 1) % 1, s < .12 ? 0 : s, 1))); };
  R.onpointerdown = e => { e.preventDefault(); R.setPointerCapture(e.pointerId); R.onpointermove = toma; toma(e); }; R.onpointerup = R.onpointercancel = () => { R.onpointermove = null; };
  R.onkeydown = e => { const d = { ArrowRight: 10, ArrowUp: 10, ArrowLeft: -10, ArrowDown: -10 }[e.key]; if (d) { e.preventDefault(); ponGusto('c', aHex(tono(((+R.getAttribute('aria-valuenow') + d + 360) % 360) / 360, 1, 1))); } };
  $('gF').oninput = () => ponGusto('f', +$('gF').value / 100);
  $('nom').oninput = () => { G.nombre = $('nom').value.trim(); };
  $('foto').onchange = async e => { const f = e.target.files[0]; if (!f) return; try { const c = await coloresDeFoto(f); G.c = G.c.map((_, i) => c[[0, 1, 2, 2, 1, 0][i] % c.length]); G.f = G.f.map(() => 1); G.sel = -1; G.dice = 'Listo, esos son los colores de tu foto.'; mandaGusto(); } catch (x) { G.dice = 'No pude abrir esa foto. Prueba con otra.'; } pintaTab(); };
  $('gGuarda').onclick = () => {
    const g = { nombre: G.nombre || 'Mi luz ' + (MIAS.length + 1), cols: G.mov ? [...new Set(G.c)].map(h => aFoco(h, 1)) : G.c.map((h, i) => aFoco(h, G.f[i])), mov: G.mov || 'Fijo' };
    MIAS = [g, ...MIAS.filter(x => x.nombre !== g.nombre)].slice(0, 60); guardar('inventos', MIAS); usar(g); G.nombre = ''; TAB = 'Ambientes'; pintaTab(); $('tabs').scrollIntoView({ behavior: 'smooth' }); $('respuesta').textContent = `Guardé «${g.nombre}» en Tuyas.`;
  };
  verGusto();
}
$('panel').addEventListener('click', e => {
  if (TAB !== 'A mi gusto') return; const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.n !== undefined) { G.sel = +b.dataset.n; verGusto(); } else if (b.id === 'gTodas') { G.sel = -1; verGusto(); }
  else if (b.dataset.t) ponGusto('c', b.dataset.t);
  else if (b.dataset.c) { const c = COMBOS[+b.dataset.c], l = c.length === 2 ? [0, 0, 0, 1, 1, 1] : [0, 1, 2, 2, 1, 0]; G.c = l.map(j => c[j]); G.f = G.f.map(() => 1); G.sel = -1; mandaGusto(); }
  else if (b.dataset.m !== undefined) { G.mov = b.dataset.m; $('gMov').querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', x === b)); mandaGusto(); }
});
async function coloresDeFoto(f) {          // los colores más vivos de la foto.  La foto no sale de este aparato
  const im = await createImageBitmap(f), c = document.createElement('canvas'); c.width = c.height = 48; const x = c.getContext('2d'); x.drawImage(im, 0, 0, 48, 48);
  const p = x.getImageData(0, 0, 48, 48).data, cajas = {};
  for (let i = 0; i < p.length; i += 4) { const q = [p[i], p[i + 1], p[i + 2]], M = Math.max(...q), d = M - Math.min(...q); if (M < 40) continue; const h = M === d + 0 && !d ? 0 : (M === q[0] ? (q[1] - q[2]) / (d || 1) + 6 : M === q[1] ? (q[2] - q[0]) / (d || 1) + 2 : (q[0] - q[1]) / (d || 1) + 4) % 6, k = d / M < .15 ? 'b' : Math.round(h * 3) % 18, w = .15 + (d / M) ** 2; const a = cajas[k] = cajas[k] || [0, 0, 0, 0]; q.forEach((v, j) => { a[j] += v * w; }); a[3] += w; }
  return Object.values(cajas).sort((a, b) => b[3] - a[3]).slice(0, 4).map(a => { const c = a.slice(0, 3).map(v => v / a[3]), m = Math.max(...c), n = Math.min(...c); return aHex(c.map(v => m - n < m * .15 ? 255 * v / m : 255 * (v - n * .7) / (m - n * .7))); });
}
$('bAjustes').onclick = hojaAjustes;
// borrar una escena propia: mantener apretado
let tMant; const miaDe = e => { const c = e.target.closest('[data-k^="mia:"]'); return c && +c.dataset.k.slice(4); };
$('panel').addEventListener('pointerdown', e => { const i = miaDe(e); if (i !== null) tMant = setTimeout(() => hojaMia(i), 600); });
for (const x of ['pointerup', 'pointerleave', 'pointercancel', 'pointermove']) $('panel').addEventListener(x, e => { if (x !== 'pointermove' || Math.abs(e.movementY) > 2) clearTimeout(tMant); });
$('panel').addEventListener('contextmenu', e => { const i = miaDe(e); if (i !== null) { e.preventDefault(); hojaMia(i); } });
function hojaMia(i) { const g = MIAS[i]; if (!g) return; abrir('mia', g.nombre, '<div class="pares"><button data-a="usar">Prender</button><button data-a="borrar">Eliminar escena</button></div>'); $('hCuerpo').onclick = e => { const a = (e.target.closest('button') || { dataset: {} }).dataset.a; if (a === 'usar') usar(g); else if (a === 'borrar') { MIAS = MIAS.filter(x => x !== g); guardar('inventos', MIAS); pintaTab(); } else return; cerrar(); }; }

async function arrancar() {
  try { D = await (await fetch('datos.json?v=' + VERSION)).json(); }
  catch (e) { $('aviso').hidden = false; $('aviso').textContent = 'No se pudieron cargar los efectos. Recarga la página.'; return; }
  ESCONDIDOS = new Set(D.ocultos);

  pintaHora(); bienvenida(); pintaBrillo(); pintaTab(); cargarPrevias().then(pintaTab); Motor.iniciar();
}
