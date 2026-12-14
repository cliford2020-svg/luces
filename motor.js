"use strict";
// Motor para el celu / Chrome: habla directo con las luces por Bluetooth, sin el Mac.
// ======================= Bluetooth (Govee) =======================
const SERVICIO = '00010203-0405-0607-0809-0a0b0c0d1910';
const CARACT = '00010203-0405-0607-0809-0a0b0c0d2b11', AVISOS = '00010203-0405-0607-0809-0a0b0c0d2b10';
// final del nombre Bluetooth -> lugar en el riel (0..5 = Luz 1..6, 6 = tele)
const NOMBRES = { 'D3BA': 0, '1972': 1, '333E': 2, 'A886': 3, '407E': 4, '72CA': 5, '2642': 6 };
const NOMBRE_COMPLETO = ['GVH600DD3BA', 'GVH600D1972', 'GVH600D333E', 'GVH600DA886', 'GVH600D407E', 'GVH600D72CA', 'Govee_H605A_2642'];
function paquete(datos) {
  const p = new Uint8Array(20); p.set(datos);
  let x = 0; for (let i = 0; i < 19; i++) x ^= p[i]; p[19] = x; return p;
}
const ENCENDER = paquete([0x33, 0x01, 0x01]), APAGAR = paquete([0x33, 0x01, 0x00]);
const VIVO = paquete([0xAA, 0x01]), BRILLO_MAX = paquete([0x33, 0x04, 0x64]);
const paqueteColor = (r, g, b) => paquete([0x33, 0x05, 0x0D, r, g, b]);   // el único formato que entienden las ampolletas (medido)
const paqueteBlanco = k => paquete([0x33, 0x05, 0x0D, 255, 255, 255, k >> 8, k & 255, 255, 255, 255]);   // la luz blanca propia, más potente
const paqueteBrillo = n => paquete([0x33, 0x04, n]);
const paquetesTele = (r, g, b) => [paquete([0x33, 0x05, 0x02, r, g, b]), paquete([0x33, 0x05, 0x0D, r, g, b]),
  paquete([0x33, 0x05, 0x15, 0x01, r, g, b, 0, 0, 0, 0, 0, 0xFF, 0x7F])];

// ----- Conexión -----
// Las luces se conectan de a una (varias a la vez enredan el Bluetooth). Un solo encargado decide a cuál le toca:
// primero los focos, al final la tele, y la que falla espera su turno sin frenar a las demás.
const conTiempo = (p, ms) => Promise.race([p, new Promise((_, no) => setTimeout(() => no(new Error('no responde')), ms))]);
const dormir = ms => new Promise(r => setTimeout(r, ms)), nombreLuz = i => i === 6 ? 'Tele' : 'Luz ' + (i + 1);
const CUADRO = 100, LATIDO = 700;         // cada cuánto van los colores, y cada cuánto va el "sigo aquí"
let CERRANDO = false, trabajando = false;
class Luz {
  constructor(i) { this.i = i; this.dev = null; this.ch = null; this.ultimo = null; this.ocupada = false; this.tActivo = 0; this.tInicio = 0; this.ajena = false; this.tAjena = 0; this.gracia = 0; this.tEnvio = 0; this.fallas = 0; this.turno = 0; this.malos = 0; this.ronda = 0; }
  get ok() { return !!this.ch }
  conocer(dev) {
    if (this.dev !== dev) {
      this.dev = dev; dev.addEventListener('gattserverdisconnected', () => { if (this.dev === dev && this.ch) this.perdida(); });
      const ids = guardado('luces_ids', {}); if (dev.id) { ids[dev.id] = this.i; guardar('luces_ids', ids); }
    }
    this.fallas = 0; this.turno = 0; pintaFocos(); conectarPendientes();
  }
  perdida() {                              // se cortó: vuelve a la fila, cada vez un poco más espaciado
    this.ch = null; this.ocupada = false; this.malos = 0; this.ronda++;
    this.turno = performance.now() + Math.min(12000, 400 * 2 ** this.fallas++); pintaFocos(); conectarPendientes();
  }
  soltar() { try { this.dev.gatt.disconnect(); } catch (e) { } }
  async conectar() {
    const ronda = ++this.ronda;
    try {
      const srv = await conTiempo(this.dev.gatt.connect(), 9000), s = await conTiempo(srv.getPrimaryService(SERVICIO), 7000), ch = await conTiempo(s.getCharacteristic(CARACT), 7000);
      if (ronda !== this.ronda) return;
      this.ch = ch; this.ultimo = null; this.nivel = 0; this.ocupada = false; this.malos = 0; this.tConecto = performance.now(); pintaFocos();
      await this.mandar([VIVO]);             // de inmediato: si el foco no oye nada, corta
      this.escuchar(s, ronda);
      if (ACT && !this.ajena) await this.prender();     // conectarse no prende nada, solo un efecto
    } catch (e) { this.soltar(); this.perdida(); if (this.fallas === 4) mostrarError(`${nombreLuz(this.i)} no contesta. Sigo intentando. Revisa que esté con corriente y que el Mac no la esté usando.`); }
  }
  async escuchar(s, ronda) {               // por aquí el foco contesta si está prendido o apagado
    try {
      const a = await conTiempo(s.getCharacteristic(AVISOS), 5000); if (ronda !== this.ronda) return;
      if (this.oye !== a) { this.oye = a; a.addEventListener('characteristicvaluechanged', ev => this.aviso(ev.target.value)); }
      await conTiempo(a.startNotifications(), 5000);
    } catch (e) { }
  }
  escribir(p) { return this.ch.writeValueWithoutResponse ? this.ch.writeValueWithoutResponse(p) : this.ch.writeValue(p); }
  async mandar(lista) {                    // nunca dos envíos a la vez al mismo foco
    if (!this.ch || this.ocupada) return false;
    const ronda = this.ronda; this.ocupada = true; this.tInicio = performance.now();
    try {
      for (const p of lista) { await this.escribir(p); if (ronda !== this.ronda) return false; }
      this.tActivo = performance.now(); this.malos = 0; this.ocupada = false;
      if (this.fallas && this.tActivo - this.tConecto > 20000) this.fallas = 0;
      return true;
    } catch (e) {                          // un tropiezo no es motivo para cortar: solo si falla varias veces seguidas
      if (ronda !== this.ronda) return false;
      this.ocupada = false;
      if (++this.malos >= 5 || this.dev.gatt.connected === false) { this.soltar(); if (this.ch) this.perdida(); }
      return false;
    }
  }
  async latir(ahora) {                     // "sigo aquí", con o sin efecto. Y si quedó pegada de verdad, la reconecta
    if (!this.ch) return;
    if (this.ocupada) { if (ahora - this.tInicio > 8000) { this.soltar(); if (this.ch) this.perdida(); } return; }
    if (ahora - (this.tLatido || 0) < LATIDO) return;
    this.tLatido = ahora; await this.mandar([VIVO]);
  }
  async prender() {
    this.ajena = false; this.ultimo = null; this.gracia = performance.now() + 2500; this.nivel = 0;
    for (let n = 0; n < 12 && this.ch; n++) { if (await this.mandar([ENCENDER, BRILLO_MAX])) return; await dormir(60); }      // si estaba ocupada, insiste
  }
  aviso(v) {
    if (v.byteLength < 3 || v.getUint8(0) !== 0xAA || v.getUint8(1) !== 1) return;
    const prendida = v.getUint8(2) === 1, ahora = performance.now();
    if (!ACT || ahora < this.gracia) return;
    if (!prendida && !this.ajena) {            // la apagaron desde el HomePod, Casa o el interruptor: se respeta
      this.ajena = true; this.tAjena = ahora;
      const focos = LUCES.filter(l => l.ok && l.i < 6);
      if (focos.filter(l => l.ajena && ahora - l.tAjena < 4000).length >= 2 || focos.every(l => l.ajena)) { apagarTodo(); avisar(); }
    } else if (prendida && this.ajena && ahora - this.tAjena > 3000) { this.ajena = false; this.ultimo = null; }
  }
  async poner(r, g, b, grados = 0, nivel = 100) {
    const ahora = performance.now(), clave = [r, g, b, grados].join(), otro = this.i < 6 && nivel !== this.nivel;
    if (this.ajena || (clave === this.ultimo && !otro && ahora - this.tColor < 1500)) return;       // quieta: igual repasa el color cada tanto, por si uno se perdió
    if (await this.mandar([...(otro ? [paqueteBrillo(nivel)] : []), ...(this.i === 6 ? paquetesTele(r, g, b) : [grados ? paqueteBlanco(grados) : paqueteColor(r, g, b)])])) { this.ultimo = clave; this.tColor = ahora; if (this.i < 6) this.nivel = nivel; }
  }
}
const LUCES = [0, 1, 2, 3, 4, 5, 6].map(i => new Luz(i));
async function conectarPendientes() {
  if (trabajando) return; trabajando = true;
  while (!CERRANDO) {
    const faltan = LUCES.filter(l => l.dev && !l.ch); if (!faltan.length) break;
    const ahora = performance.now(), l = faltan.filter(x => x.turno <= ahora).sort((a, b) => (a.i === 6) - (b.i === 6) || a.fallas - b.fallas)[0];
    if (l) { l.probando = true; pintaFocos(); await l.conectar(); l.probando = false; pintaFocos(); } else await dormir(200);
  }
  trabajando = false;
}
setInterval(() => { const ahora = performance.now(); for (const l of LUCES) l.latir(ahora); }, 200);
function lugarDe(dev) {
  const n = (dev.name || '').toUpperCase();
  for (const [fin, i] of Object.entries(NOMBRES)) if (n.endsWith(fin)) return i;
  const i = guardado('luces_ids', {})[dev.id]; return i === undefined ? -1 : i;
}
async function conectarLuces() {
  if (!navigator.bluetooth) { avisoSinBluetooth(); return; }
  $('aviso').hidden = true; $('aviso').dataset.log = '';
  if (!LUCES.some(l => l.dev)) await recordadas();
  for (const l of LUCES) if (l.dev && !l.ch) { l.turno = 0; }
  conectarPendientes();
  for (let v = 0; v < 8; v++) {            // muestra solo las que falta elegir; mientras eliges la siguiente, la anterior se va conectando
    const faltan = LUCES.filter(l => !l.dev).map(l => NOMBRE_COMPLETO[l.i]); if (!faltan.length) break;
    let dev;
    try { dev = await navigator.bluetooth.requestDevice({ filters: faltan.map(n => ({ namePrefix: n })), optionalServices: [SERVICIO] }); }
    catch (e) { if (e.name === 'SecurityError') mostrarError('Toca Conectar otra vez para elegir la siguiente.'); else if (e.name !== 'NotFoundError') mostrarError('No pude buscar las luces: ' + e.message); break; }
    const i = lugarDe(dev); if (i >= 0) LUCES[i].conocer(dev); else mostrarError(`«${dev.name || 'Sin nombre'}» no es una de tus luces.`);
  }
}
async function recordadas() {              // las que ya elegiste otra vez se conectan solas, si la app las recuerda
  try { for (const d of await navigator.bluetooth.getDevices()) { const i = lugarDe(d); if (i >= 0 && !LUCES[i].dev) LUCES[i].conocer(d); } } catch (e) { }
  return LUCES.some(l => l.dev);
}
async function reconectarRecordadas() {
  if (!navigator.bluetooth || !navigator.bluetooth.getDevices) return;
  for (const ms of [0, 1500, 4000]) { await dormir(ms); if (await recordadas()) return; }
}
function volver() { if (document.hidden) return; CERRANDO = false; for (const l of LUCES) { l.turno = 0; if (l.ch && l.dev.gatt.connected === false) l.perdida(); } despierto(); conectarPendientes(); }
document.addEventListener('visibilitychange', volver); addEventListener('pageshow', volver);
addEventListener('pagehide', () => { CERRANDO = true; for (const l of LUCES) if (l.ch) { l.soltar(); l.ch = null; l.ronda++; } });      // al salir las suelta bien, para que la próxima vez conecten altiro
function pintaFocos() {
  $('focos').innerHTML = LUCES.map(l => `<span class="foco ${l.ok ? 'ok' : l.dev ? 'busca' : ''}">${l.i === 6 ? 'TV' : l.i + 1}</span>`).join('');
  const sin = LUCES.filter(l => !l.dev).length, n = LUCES.filter(l => l.ok).length;
  $('bConectar').textContent = n === 7 ? 'Listas' : !sin ? 'Conectando' : sin < 7 ? `Faltan ${sin}` : 'Conectar';
}
function mostrarError(t) {
  const a = $('aviso'); a.hidden = false;
  a.innerHTML = (a.dataset.log = ((a.dataset.log || '') + '<div>' + esc(t) + '</div>').split('</div>').slice(-7).join('</div>'));
}
function avisoSinBluetooth() {
  const ios = /iPhone|iPad/.test(navigator.userAgent);
  $('aviso').hidden = false;
  $('aviso').innerHTML = ios
    ? 'Safari no deja usar Bluetooth. Abre esta página en la app <b>Bluefy</b> (gratis en la App Store) para manejar las luces desde el celu.'
    : 'Este navegador no tiene Bluetooth. Abre esta página en <b>Google Chrome</b>.';
}

// ======================= Motor (los mismos efectos de Python) =======================
let PY = null, py = {};
async function cargarMotor() {
  if (!window.loadPyodide) await new Promise((si, no) => {
    const j = document.createElement('script');
    j.src = 'https://cdn.jsdelivr.net/pyodide/v0.26.4/full/pyodide.js';
    j.onload = si; j.onerror = () => no(new Error('sin conexión')); document.head.appendChild(j);
  });
  const pyodide = await loadPyodide();
  await pyodide.loadPackage('numpy');
  const codigo = await (await fetch('efectos.py?v=' + VERSION)).text();
  pyodide.FS.writeFile('/home/pyodide/efectos.py', codigo);
  await pyodide.runPythonAsync(`
import sys, json
sys.path.insert(0, '/home/pyodide')
import numpy as np
import efectos as E
O = E.Oido(en_vivo=False)
E.OIDO = O

def cuadro(modo, t, brillo):
    fn = E.EFECTOS[modo][5]
    out = []
    for i in range(7):
        try:
            c = fn(i, t)
        except Exception:
            c = (0, 0, 0)
        c = E.escala(c, brillo)
        out.extend(int(max(0, min(255, x))) for x in c)
    return out

def pieza(modo, t, brillo):
    cols = E.colores_pieza(modo, t, brillo)
    return [v for c in cols for v in c] + [v for c in cols for v in E.grados_blanco(modo, c)]

def mas_luz(n):
    E.LUZ['si'] = int(n)

def focos(x):
    E.poner_focos(x)
def pulso(n):
    E.PULSO['n'] = int(n)

def rapidez(m):
    return E.rapidez_modo(m)

def poner_mio(cols_json, mov):
    cols = [tuple(c) for c in json.loads(cols_json)]
    E.MIO['firma'] = None
    E.poner_mio(cols, mov)

def pintar(cols_json):
    E.poner_pintura(json.loads(cols_json))

def tocar(k, r, g, b):
    E.tocar(k, (r, g, b))

def alimentar(a):
    O.alimentar(a.to_py())

def dj():
    return json.dumps(E.estado_dj())
`);
  for (const n of ['focos', 'pulso', 'pintar', 'tocar', 'cuadro', 'pieza', 'rapidez', 'mas_luz', 'poner_mio', 'alimentar', 'dj']) py[n] = pyodide.globals.get(n);
  PY = pyodide; py.mas_luz(LUZ); py.pulso(PULSO_M); py.focos(FOCOS);
  py.poner_mio(JSON.stringify(MIO.colores), MIO.mov);
  $('cargando').hidden = true;
}

// ======================= Micrófono =======================
let audio = null;
let ctxAudio = null;
function despertarAudio() {  // se llama directo desde el toque
  if (!ctxAudio) ctxAudio = new (window.AudioContext || window.webkitAudioContext)();
  if (ctxAudio.state !== 'running') ctxAudio.resume();
}
async function encenderMic() {
  if (audio) { if (audio.ctx.state !== 'running') audio.ctx.resume(); return; }
  try {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw new Error('este navegador no deja usar el micrófono');
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
    const ctx = ctxAudio || new (window.AudioContext || window.webkitAudioContext)();
    if (ctx.state !== 'running') await ctx.resume();
    const fuente = ctx.createMediaStreamSource(stream);
    const proc = ctx.createScriptProcessor(2048, 1, 1);
    const paso = Math.max(1, Math.round(ctx.sampleRate / 22050));
    let buf = new Float32Array(512), n = 0;
    proc.onaudioprocess = ev => {
      const x = ev.inputBuffer.getChannelData(0);
      for (let i = 0; i < x.length; i += paso) {
        buf[n++] = x[i];
        if (n === 512) { if (py.alimentar) py.alimentar(buf); buf = new Float32Array(512); n = 0; }
      }
    };
    fuente.connect(proc); proc.connect(ctx.destination);
    audio = { ctx, stream, proc };
  } catch (e) {
    mostrarError('No pude usar el micrófono (' + e.name + ': ' + e.message + '). Revisa Configuración → Bluefy → Micrófono.');
  }
}

// ======================= Estado y bucle de luces =======================
let ACT = null, AUTO = null, FIN_TEMP = 0, TEMP_SUYO = false, DJ = null, PULSO_M = +guardado('pulso', 1), FOCOS = guardado('focos', '1111111');
let BRILLO = guardado('brillo', 100), VEL = 100, QUIETO = guardado('quieto', false), LUZ = +guardado('luz', 0);
let MIO = guardado('mio', { colores: [[255, 80, 150], [120, 80, 255], [255, 150, 60]], mov: 'Ola' });
let POR = guardado('porEfecto', {});          // lo que la persona eligió para cada efecto: {clave: [vel, brillo]}
let tBase = 0, tRef = performance.now();
function tiempo() {
  if (QUIETO) return tBase;
  const rap = PY && ACT ? py.rapidez(ACT) : 1;
  return tBase + (performance.now() - tRef) / 1000 * VEL / 100 * rap;
}
function rebase() { tBase = tiempo(); tRef = performance.now(); }
function encender(k) {
  if (D.se_apaga[k]) { FIN_TEMP = Date.now() + D.se_apaga[k] * 60000; TEMP_SUYO = true; } else if (TEMP_SUYO) { FIN_TEMP = 0; TEMP_SUYO = false; }
  ACT = k; tBase = 0; tRef = performance.now();
  QUIETO = false; guardar('quieto', false);      // un efecto nuevo siempre parte moviéndose
  VEL = (POR[k] || [D.efectos[k][7]])[0];       // la intensidad es una sola para todo
  if (D.efectos[k][5]) { despertarAudio(); encenderMic(); }
  for (const l of LUCES) if (l.ok) l.prender();
}
async function apagarTodo() {
  ACT = null; AUTO = null;
  if (POR_NUBE) return Nube.apagar();
  for (let n = 0; n < 4 && !ACT; n++) {          // varias veces, por si quedó un color en camino
    for (const l of LUCES) if (l.ok) { l.ultimo = null; for (let v = 0; v < 12 && !await l.mandar([APAGAR]) && l.ok && !ACT; v++) await dormir(60); }
    await new Promise(r => setTimeout(r, 400));
  }
}
let VELA = null;                          // con una luz en movimiento, el celular no se duerme: él es quien las mueve
async function despierto() {
  if (!navigator.wakeLock && navigator.bluetooth && navigator.bluetooth.setScreenDimEnabled) { try { navigator.bluetooth.setScreenDimEnabled(!!ACT); } catch (e) { } return; }      // así lo hace Bluefy
  try { if (ACT && !document.hidden && navigator.wakeLock) { if (!VELA || VELA.released) VELA = await navigator.wakeLock.request('screen'); } else if (VELA && !ACT) { await VELA.release(); VELA = null; } } catch (e) { }
}
function avisar() {
  despierto();
  let mic = null;
  if (ACT && D.efectos[ACT][5]) mic = !audio ? 'Micrófono apagado' : audio.ctx.state !== 'running' ? 'Micrófono pausado: toca el efecto otra vez'
    : null;
  onEstado({ viva: POR_NUBE ? Nube.viva : null, tele: POR_NUBE ? Nube.teleFija : '', actual: ACT, auto: AUTO, temp: FIN_TEMP ? Math.max(1, Math.round((FIN_TEMP - Date.now()) / 1000)) : 0,
    dj: DJ, mic, brillo: BRILLO, velocidad: VEL, quieto: QUIETO, luz: LUZ, pulso: PULSO_M, focos: FOCOS, mio: MIO });
}

// Un solo compás para todos: los colores se calculan en un mismo instante y salen juntos.
// Si una luz todavía está recibiendo lo anterior, se salta este cuadro en vez de atrasarse.
let nCompas = 0;
setInterval(() => {
  if (POR_NUBE || !PY || !ACT) return;
  const ahora = performance.now(), p = py.pieza(ACT, tiempo(), BRILLO / 100), cols = p.toJs(); p.destroy();
  nCompas++;
  for (let j = 0; j < 7; j++) {
    const l = LUCES[(j + nCompas) % 7];          // parte cada vez por otra
    if (!l.ok || l.ocupada || (l.i === 6 && ahora - l.tEnvio < 800)) continue;
    l.tEnvio = ahora;
    l.poner(cols[l.i * 3], cols[l.i * 3 + 1], cols[l.i * 3 + 2], cols[21 + l.i * 2], cols[22 + l.i * 2]);
  }
}, CUADRO);

setInterval(() => {
  if (!D) return;
  const ahora = Date.now();
  if (FIN_TEMP && ahora >= FIN_TEMP) { FIN_TEMP = 0; apagarTodo(); }
  if (AUTO && ahora >= AUTO.prox) {
    const l = D.tipos[AUTO.tipo][1].filter(k => k !== ACT);
    encender(l[Math.floor(Math.random() * l.length)]); if (POR_NUBE) Nube.todos();
    AUTO.prox = ahora + AUTO.cada * 60000;
  }
  DJ = PY && ACT && D.efectos[ACT][5] ? JSON.parse(py.dj()) : null;
  avisar();
}, 1000);

const Motor = {
  async iniciar() {
    $('conexion').hidden = false; $('cargando').hidden = false;
    $('bConectar').onclick = conectarLuces;
    pintaFocos(); avisar();
    if (!navigator.bluetooth) avisoSinBluetooth();
    $('aviso').insertAdjacentHTML('afterend', '<button id="porNube">Conectar por internet, sin Bluetooth</button>'); $('porNube').onclick = () => { localStorage.removeItem('por_bt'); location.reload(); };
    reconectarRecordadas();
    try { await cargarMotor(); } catch (e) { $('cargando').textContent = 'No se pudo cargar el motor de efectos. Revisa tu internet y recarga la página. (' + e + ')'; }
  },
  prender(k) { AUTO = null; encender(k); avisar(); },
  pintar(cols) { if (PY) py.pintar(JSON.stringify(cols)); if (ACT !== 'pintar') this.prender('pintar'); },
  tocar(k, c) { if (PY) py.tocar(k, c[0], c[1], c[2]); },
  vivo() {                               // lo que están haciendo las luces en este instante, para dibujarlo
    if (!PY || !ACT) return null;
    const p = py.pieza(ACT, tiempo(), BRILLO / 100), v = p.toJs(); p.destroy(); return v;
  },
  parar() { apagarTodo(); avisar(); },
  ajustar(que, v) {
    if (que === 'velocidad') { rebase(); VEL = v; } else { BRILLO = v; guardar('brillo', v); }
    if (ACT) { POR[ACT] = [VEL, BRILLO]; guardar('porEfecto', POR); }
  },
  restablecer() {
    if (!ACT) return;
    delete POR[ACT]; guardar('porEfecto', POR);
    rebase(); VEL = D.efectos[ACT][7]; BRILLO = 100; guardar('brillo', 100); avisar();
  },
  quieto(si) { rebase(); QUIETO = si; tRef = performance.now(); guardar('quieto', si); avisar(); },
  focos(x) { FOCOS = x; guardar('focos', x); if (PY) py.focos(x); avisar(); },
  pulso(n) { PULSO_M = n; guardar('pulso', n); if (PY) py.pulso(n); avisar(); },
  luz(n) { LUZ = n; guardar('luz', n); if (PY) py.mas_luz(n); avisar(); },
  aleatorio(tipo, min) { AUTO = tipo ? { tipo, cada: min, prox: 0 } : null; avisar(); },
  temporizador(min) { TEMP_SUYO = false; FIN_TEMP = min ? Date.now() + min * 60000 : 0; avisar(); },
  mio(colores, mov) {
    MIO = { colores, mov }; guardar('mio', MIO);
    if (PY) py.poner_mio(JSON.stringify(colores), mov);
    this.prender('mi_efecto');
  }
};

// ======================= Por internet (Govee): sirve en Safari, sin Bluetooth y sin el Mac =======================
// La página le habla al servidor de Govee y los focos reciben la orden por el WiFi.
// La llave es de la persona: se guarda solo en este aparato y solo se le manda a Govee.
const GOVEE = 'https://openapi.api.govee.com/router/api/v1/', CAP = 'devices.capabilities.';
const Nube = {
  llave: guardado('govee_llave', ''), focos: [], vivas: {}, viva: null, teleVivas: {}, teleFija: guardado('tele_viva', ''), listo: false, pausa: 0, rapido: 0, brilloMandado: 0, pend: 0, dice: '',
  get si() { return !!this.llave },
  async pedir(ruta, cuerpo) {
    const r = await fetch(GOVEE + ruta, { method: cuerpo ? 'POST' : 'GET', headers: { 'Govee-API-Key': this.llave, 'Content-Type': 'application/json' }, body: cuerpo && JSON.stringify({ requestId: String(Date.now()) + Math.random().toString(36).slice(2, 7), payload: cuerpo }) });
    this.cuenta();
    if (r.status === 429) { this.pausa = Date.now() + 30000; throw new Error('muchas'); }
    if (r.status === 401 || r.status === 403) throw new Error('llave');
    const j = await r.json().catch(() => ({})); if (!r.ok || (j.code && j.code !== 200)) throw new Error(j.code === 401 ? 'llave' : j.code === 429 ? 'muchas' : j.msg || j.message || 'Govee ' + r.status);
    return j;
  },
  cuenta() { const h = new Date().toDateString(), c = guardado('govee_dia', [h, 0]); this.hoy = c[0] === h ? c[1] + 1 : 1; guardar('govee_dia', [h, this.hoy]); },
  async conectar() {
    this.dice = 'Buscando tus focos…'; this.pinta();
    try {
      const l = (await this.pedir('user/devices')).data || [], luces = l.filter(d => (d.capabilities || []).some(c => c.instance === 'colorRgb'));
      const libres = [0, 1, 2, 3, 4, 5], resto = [];
      this.focos = [];
      for (const d of luces) {              // cada foco a su lugar en la pieza: por su número de serie y, si no calza, por orden
        const id = String(d.device).replace(/\W/g, '').toUpperCase(), q = Object.entries(NOMBRES).find(([f]) => id.endsWith(f) || (d.deviceName || '').toUpperCase().replace(/\W/g, '').endsWith(f));
        const lugar = q ? q[1] : d.sku === 'H605A' ? 6 : -1, f = { sku: d.sku, id: d.device, caps: d.capabilities || [], i: lugar, nombre: d.deviceName, on: null, col: null, t: 0, ocupado: false };
        if (lugar < 0) resto.push(f); else if (lugar < 6) libres.splice(libres.indexOf(lugar), 1); this.focos.push(f);
      }
      for (const f of resto.sort((a, b) => String(a.nombre).localeCompare(String(b.nombre), 'es', { numeric: true }))) f.i = f.sku === 'H600D' && libres.length ? libres.shift() : -1;
      this.focos = this.focos.filter(f => f.i >= 0);
      const n = this.focos.filter(f => f.i < 6).length; this.listo = n > 0;
      this.dice = n ? '' : luces.length ? 'Encontré luces Govee, pero no tus focos del techo. Agrégalos en la app Govee Home.' : 'La llave funciona, pero no hay focos en esa cuenta. Agrégalos en la app Govee Home y conéctalos al WiFi.';
      this.n = n; this.pinta(); if (n) { await this.revisar(); await Promise.all([this.leerVivas(), this.leerTele()]); if (ACT) this.todos(); }
    } catch (e) { this.dice = this.motivo(e); this.listo = false; this.pinta(); }
  },
  motivo(e) { return e.message === 'llave' ? 'Govee no aceptó esa llave. Cópiala entera, sin espacios.' : e.message === 'muchas' ? 'Govee pidió una pausa por muchas órdenes seguidas. Sigo solo en medio minuto.' : e instanceof TypeError ? 'No hay internet, o Govee no contesta. Prueba de nuevo.' : 'Govee contestó: ' + e.message; },
  // ¿cuáles ve Govee? Cada foco por separado: uno desconectado no frena a los demás, y la página dice cuál es
  async revisar() {
    await Promise.all(this.focos.map(async f => {
      try { const c = (await this.pedir('device/state', { sku: f.sku, device: f.id })).payload.capabilities || [], o = c.find(x => x.instance === 'online'); this.marca(f, !!(o && o.state && o.state.value === false)); }
      catch (e) { if (/offline/i.test(e.message)) this.marca(f, true); }
    })); this.pinta();
  },
  marca(f, fuera) { if (!!f.fuera === fuera) return; f.fuera = fuera; f.on = null; f.col = null; this.pinta(); if (!fuera && (ACT || this.viva)) setTimeout(() => this.viva ? this.animar(this.viva) : this.todos(), 300); },
  falla(f, e) { if (/offline/i.test(e.message)) this.marca(f, true); else this.error(this.motivo(e)); },
  resumen() {
    const mal = this.focos.filter(f => f.fuera && f.i < 6).sort((a, b) => a.i - b.i), tele = this.focos.some(f => f.fuera && f.i === 6), bien = this.n - mal.length;
    if (!mal.length) return (this.n === 6 ? 'Tus seis focos están conectados' : `Encontré ${this.n} de 6 focos`) + (tele ? '. La luz de la tele está sin internet' : '');
    return (bien ? `${bien} de ${this.n} focos funcionando. Govee ve sin internet: ` + mal.map(f => LUGARES[f.i].toLowerCase()).join('; ') : 'Tu llave está bien, pero Govee ve tus focos sin internet') + '. Corta la luz en el interruptor 10 segundos y vuelve a prenderla. Los sigo buscando solo.';
  },
  async leerTele() {                       // la tira de la tele trae sus propias animaciones y se pinta por tramos
    const f = this.tele; if (!f) return; const s = f.caps.find(c => c.instance === 'segmentedColorRgb'), campo = s && s.parameters && (s.parameters.fields || []).find(x => x.fieldName === 'segment');
    f.tramos = campo ? ((campo.elementRange && campo.elementRange.max) || 14) + 1 : 0;
    try { const c = (await this.pedir('device/scenes', { sku: f.sku, device: f.id })).payload.capabilities || []; this.teleVivas = {}; for (const x of c.flatMap(y => (y.parameters && y.parameters.options) || [])) if (x.name && x.value) this.teleVivas[x.name] = x.value; pintaTab(); } catch (e) { }
  },
  get tele() { return this.focos.find(f => f.i === 6); },
  async leerVivas() {                      // las animaciones que Govee trae dentro de cada foco: siguen aunque cierres la página
    const f = this.focos.find(x => x.i < 6); if (!f) return;
    try { const c = (await this.pedir('device/scenes', { sku: f.sku, device: f.id })).payload.capabilities || [], o = c.flatMap(x => (x.parameters && x.parameters.options) || []); this.vivas = {}; for (const x of o) if (x.name && x.value) this.vivas[x.name] = x.value; pintaTab(); } catch (e) { }
  },
  orden(f, tipo, instancia, value) { return this.pedir('device/control', { sku: f.sku, device: f.id, capability: { type: CAP + tipo, instance: instancia, value } }); },
  deseo() { const p = py.pieza(ACT, tiempo(), 1), v = p.toJs(); p.destroy(); return i => ({ c: [v[i * 3], v[i * 3 + 1], v[i * 3 + 2]], k: v[21 + i * 2] }); },
  async poner(f, w) {                      // deja un foco como corresponde, con las menos órdenes posibles
    if (f.ocupado) return; f.ocupado = true; f.t = Date.now();
    try {
      if (Math.max(...w.c) < 8) { if (f.on !== false) { await this.orden(f, 'on_off', 'powerSwitch', 0); f.on = false; f.col = null; } }
      else {
        if (f.on !== true) { await this.orden(f, 'on_off', 'powerSwitch', 1); f.on = true; f.br = null; }
        if (f.br !== BRILLO) { const b = Math.max(1, Math.round(BRILLO)); await this.orden(f, 'range', 'brightness', b); f.br = BRILLO; }
        if (w.k) await this.orden(f, 'color_setting', 'colorTemperatureK', Math.max(2000, Math.min(9000, w.k))); else await this.orden(f, 'color_setting', 'colorRgb', w.c[0] * 65536 + w.c[1] * 256 + w.c[2]);
        f.col = w.c;
      }
      this.error();
      this.marca(f, false);
    } catch (e) { this.falla(f, e); }
    f.ocupado = false;
  },
  error(t) { if (this.dice !== (t || '')) { this.dice = t || ''; this.pinta(); } },
  // La tele: si trae una animación del mismo lugar, usa esa. Si no, reparte los colores de la pieza a lo largo de la tira
  async ponerTele(w, entera) {
    const f = this.tele; if (!f || f.ocupado) return; f.ocupado = true; f.t = Date.now();
    try {
      const prop = this.teleFija && this.teleVivas[this.teleFija] ? this.teleFija : (re => re && Object.keys(this.teleVivas).find(n => re.test(n)))(TELE_ES[ACT]);
      if (FOCOS[6] !== '1') { if (f.on !== false) { await this.orden(f, 'on_off', 'powerSwitch', 0); f.on = false; f.puesta = null; } }
      else {
        if (f.on !== true) { await this.orden(f, 'on_off', 'powerSwitch', 1); f.on = true; f.br = null; f.puesta = null; }
        if (f.br !== BRILLO) { await this.orden(f, 'range', 'brightness', Math.max(1, Math.round(BRILLO))); f.br = BRILLO; }
        if (prop) { if (f.puesta !== prop || entera) { await this.orden(f, 'dynamic_scene', 'lightScene', this.teleVivas[prop]); f.puesta = prop; } }
        else if (f.tramos > 3) {
          const cols = [0, 1, 2, 3, 4, 5].map(i => w(i).c).filter(c => Math.max(...c) > 12), g = cols.length < 2 ? [w(6).c] : cols.length > 4 ? [cols[0], cols[1], cols[2], cols[3], cols[5] || cols[4]] : cols, paso = f.tramos / g.length;
          const grupos = g.map((c, j) => [c, [...Array(f.tramos).keys()].filter(t => Math.floor(t / paso) === j)]);
          const van = entera || f.puesta !== 'tramos' ? grupos : [grupos[this.giraTele = ((this.giraTele || 0) + 1) % grupos.length]];
          for (const [c, segment] of van) await this.orden(f, 'segment_color_setting', 'segmentedColorRgb', { segment, rgb: c[0] * 65536 + c[1] * 256 + c[2] });
          f.puesta = 'tramos';
        } else { const c = w(6).c; if (Math.max(...c) > 7) await this.orden(f, 'color_setting', 'colorRgb', c[0] * 65536 + c[1] * 256 + c[2]); f.puesta = 'color'; }
      }
      this.marca(f, false);
    } catch (e) { this.falla(f, e); } finally { f.ocupado = false; }
  },
  async animarTele(nombre) {               // la persona elige qué hace la tira, sin tocar los focos
    this.teleFija = nombre; guardar('tele_viva', nombre); const f = this.tele; if (!f) return avisar(); f.puesta = null;
    if (nombre && FOCOS[6] !== '1') { const x = FOCOS.slice(0, 6) + '1'; antesFocos(x); }
    for (let n = 0; f.ocupado && n < 40; n++) await dormir(100);
    if (nombre) await this.ponerTele(() => ({ c: [0, 0, 0] }), true); else if (ACT && PY) await this.ponerTele(this.deseo(), true); avisar();
  },
  // Revisor: le habla a un foco a la vez y le pregunta a Govee cómo quedó
  async examen() {
    const out = []; this.examina = 'Revisando…'; this.pinta();
    for (const f of [...this.focos].sort((a, b) => a.i - b.i)) {
      const nom = f.i === 6 ? 'Tele' : LUGARES[f.i]; let l = '';
      const ver = async () => { const c = (await this.pedir('device/state', { sku: f.sku, device: f.id })).payload.capabilities || [], g = n => { const x = c.find(y => y.instance === n); return x && x.state ? x.state.value : undefined; }; return { linea: g('online'), on: g('powerSwitch'), col: g('colorRgb') }; };
      try {
        const a = await ver(); l += a.linea === false ? 'sin internet' : 'en línea';
        for (const [t, i, v] of [['on_off', 'powerSwitch', 1], ['color_setting', 'colorRgb', 255]]) { try { await this.orden(f, t, i, v); l += i === 'colorRgb' ? ', color aceptado' : ', prender aceptado'; } catch (e) { l += `, ${i === 'colorRgb' ? 'color' : 'prender'} rechazado (${e.message})`; } }
        await dormir(2500); const b = await ver(); l += b.col === 255 ? ', quedó azul' : `, no cambió (${b.col})`;
      } catch (e) { l += ' error: ' + e.message; }
      f.on = null; f.col = null; f.puesta = null; out.push(`${nom}: ${l}`); this.examina = out.join('\n') + (out.length < this.focos.length ? '\nRevisando…' : ''); this.pinta();
    }
    return out;
  },
  todos() {                                // la persona tocó algo: todos los focos altiro, y un rato con cambios más seguidos
    clearTimeout(this.pend); this.pend = setTimeout(async () => {
      if (!this.listo || !PY || !ACT) return; this.viva = null; this.rapido = Date.now() + 120000; const w = this.deseo(), vuelta = this.vuelta = (this.vuelta || 0) + 1;
      await Promise.all(this.focos.map(async f => { for (let n = 0; f.ocupado && n < 40; n++) await dormir(100); if (vuelta === this.vuelta && ACT) await (f.i === 6 ? this.ponerTele(w, true) : this.poner(f, w(f.i))); }));
    }, 250);
  },
  async apagar() { clearTimeout(this.pend); this.vuelta = (this.vuelta || 0) + 1; this.viva = null; await Promise.all(this.focos.map(async f => { for (let n = 0; f.ocupado && n < 40; n++) await dormir(100); if (ACT || this.viva) return; try { await this.orden(f, 'on_off', 'powerSwitch', 0); f.on = false; f.col = null; } catch (e) { this.falla(f, e); } })); },
  async animar(nombre) {                   // una animación de Govee en los focos elegidos
    const v = this.vivas[nombre]; if (!v) return; ACT = null; AUTO = null; clearTimeout(this.pend); this.vuelta = (this.vuelta || 0) + 1; this.viva = nombre; avisar();
    await Promise.all(this.focos.map(async f => {
      for (let n = 0; f.ocupado && n < 40; n++) await dormir(100); if (this.viva !== nombre) return;
      try { if (FOCOS[f.i] !== '1') { await this.orden(f, 'on_off', 'powerSwitch', 0); f.on = false; } else { if (f.on !== true) await this.orden(f, 'on_off', 'powerSwitch', 1); f.on = true; f.col = null; f.br = null; if (f.i < 6) await this.orden(f, 'dynamic_scene', 'lightScene', v); else { const q = this.teleFija && this.teleVivas[this.teleFija] ? this.teleFija : this.teleVivas[nombre] ? nombre : ''; if (q) { await this.orden(f, 'dynamic_scene', 'lightScene', this.teleVivas[q]); f.puesta = q; } } } this.error(); } catch (e) { this.falla(f, e); }
    })); avisar();
  },
  brillo() { clearTimeout(this.pb); this.pb = setTimeout(() => { for (const f of this.focos) if (f.on && !f.fuera) this.orden(f, 'range', 'brightness', Math.max(1, Math.round(BRILLO))).then(() => { f.br = BRILLO; }, e => this.falla(f, e)); }, 350); },
  latir() {                                // movimiento: de a un foco, el que más se quedó atrás. Govee deja unas 10.000 órdenes al día
    if (!this.listo || !PY || !ACT || document.hidden || QUIETO) return; const ahora = Date.now(); if (ahora < this.pausa) return;
    const cada = this.hoy > 9000 ? 20000 : ahora < this.rapido ? 900 : 3000; if (ahora - (this.tMov || 0) < cada) return;
    const w = this.deseo(), dif = f => { const c = w(f.i).c; return f.on === false && Math.max(...c) < 8 ? 0 : !f.col ? 200 : Math.hypot(...c.map((v, j) => Math.sqrt(v * 255) - Math.sqrt(f.col[j] * 255))); };
    const f = this.focos.filter(x => x.i < 6 && !x.fuera && !x.ocupado && ahora - x.t > 1500).map(x => [dif(x), x]).sort((a, b) => b[0] - a[0])[0];
    this.nMov = (this.nMov || 0) + 1; const tl = this.tele;
    if (this.nMov % 4 === 0 && tl && !tl.fuera && tl.on && tl.puesta === 'tramos') { this.tMov = ahora; return void this.ponerTele(w); }
    if (f && f[0] > 9) { this.tMov = ahora; this.poner(f[1], w(f[1].i)); }
  },
  async mirar() {                          // si la apagaron desde el HomePod, Casa o el interruptor, se respeta
    if (!this.listo || !(ACT || this.viva) || document.hidden) return; const l = this.focos.filter(f => f.i < 6 && f.on && !f.fuera && !f.ocupado); if (!l.length) return; const f = l[this.gira = ((this.gira || 0) + 1) % l.length];
    try { const s = (await this.pedir('device/state', { sku: f.sku, device: f.id })).payload.capabilities.find(c => c.instance === 'powerSwitch'); if (s && s.state && s.state.value === 0 && f.on && Date.now() - f.t > 8000) { for (const x of this.focos) { x.on = null; x.col = null; } ACT = null; AUTO = null; this.viva = null; avisar(); } } catch (e) { }
  },
  pinta() {
    const c = $('conexion'); c.hidden = false; c.className = 'nube';
    if (!this.si) c.innerHTML = `<div><b>Conecta tus luces por internet</b><p>Sirve en Safari, sin Bluetooth y sin el computador. Pide tu llave en la app Govee Home: Perfil, Configuración, Solicitar clave API. Después pégala aquí.</p><form id="fLlave"><input id="llave" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Llave de Govee" placeholder="Pega tu llave de Govee"><button>Conectar</button></form><small>Queda guardada solo en este aparato.</small>${this.dice ? `<p role="alert">${esc(this.dice)}</p>` : ''}${navigator.bluetooth ? '<button id="porBt">Prefiero usar Bluetooth</button>' : ''}</div>`;
    else c.innerHTML = `<div class="fila"><span role="status">${esc(this.dice || (this.listo ? this.resumen() : 'Conectando…'))}</span>${this.listo && this.n === 6 && !this.dice && !this.focos.some(f => f.fuera) ? '' : '<button id="otraVez">Buscar de nuevo</button>'}<button id="examen">Revisar focos</button><button id="otraLlave">Cambiar llave</button></div>${this.examina ? `<pre id="informe">${esc(this.examina)}</pre>` : ''}`;
    if ($('examen')) $('examen').onclick = () => { if (!/Revisando/.test(this.examina || '')) this.examen(); };
    const f = $('fLlave'); if (f) f.onsubmit = e => { e.preventDefault(); const k = $('llave').value.trim(); if (!k) return; this.llave = k; this.conectar().then(() => { if (/no aceptó/.test(this.dice)) { this.llave = ''; this.pinta(); } else guardar('govee_llave', k); }); };
    if ($('otraVez')) $('otraVez').onclick = () => this.conectar(); if ($('otraLlave')) $('otraLlave').onclick = () => { this.llave = ''; localStorage.removeItem('govee_llave'); this.listo = false; this.focos = []; this.dice = ''; this.pinta(); };
    if ($('porBt')) $('porBt').onclick = () => { guardar('por_bt', true); location.reload(); };
  }
};
// por internet no alcanza a mandar relámpagos ni gotas: si el foco trae esa animación por dentro, usa esa
const TELE_ES = { ob_mar: /sunset/i, ob_llamas: /sunset|flame|fire/i, ob_rosado: /sunset|cherry/i, ob_tropical: /sunset|beach/i, ob_solrojo: /sunset/i, ob_ipanema: /sunset|beach/i, ob_alba: /sunrise/i, ob_primera: /sunrise|morning/i, ob_cordillera: /sunrise/i, ob_bosquealba: /forest|sunrise/i, ob_bosque: /forest/i, ob_selva: /forest|jungle|rainforest/i, ob_tbosque: /thunder|lightn|storm|forest/i, ob_electrica: /thunder|lightn|storm/i, ob_tormenta: /thunder|lightn|storm/i, ob_huracan: /storm|thunder|tornado|lightn/i, ob_granizo: /hail|snow|meteor/i, ob_nevazon: /snow/i, ob_lluvia: /rain(?!bow)/i, ob_volcan: /volcan|lava|fire|flame/i, ob_lava: /lava|volcan|flame/i, ob_fogata: /fire$|flame|bonfire|campfire/i, ob_velas: /candle/i, ob_aurora: /aurora/i, ob_cascada: /waterfall|river|stream/i, ob_bora: /ocean|sea|wave|lake/i, ob_surf: /wave|ocean|sea/i, ob_arrecife: /ocean|sea|underwater|fish/i, ob_fondo: /deep|ocean|sea|underwater/i, ob_marnoche: /ocean|sea|moon/i, ob_estrellas: /star|meteor/i, ob_galaxia: /galaxy|universe|star/i, ob_luciernagas: /firefl/i, ob_miami: /neon|city|party/i, ob_tokio: /neon|city/i, ob_hielo: /ice|snow|winter/i };
const antesFocos = x => { FOCOS = x; guardar('focos', x); if (PY) py.focos(x); };
const RAPIDAS = { ob_electrica: /thunder|lightn|storm/i, ob_tormenta: /thunder|lightn|storm/i, ob_tbosque: /thunder|lightn|storm/i, ob_huracan: /hurricane|typhoon|storm/i, ob_granizo: /hail/i, ob_lluvia: /^rain(ing|y)?$/i, ob_nevazon: /^snow(ing)?$/i, ob_fogata: /fire$|flame/i, ob_velas: /candle/i };
const POR_NUBE = !guardado('por_bt', false) || !navigator.bluetooth;
if (POR_NUBE) {
  const antes = { ...Motor };
  Object.assign(Motor, {
    nube: Nube,
    async iniciar() { $('cargando').hidden = false; Nube.hoy = guardado('govee_dia', ['', 0])[0] === new Date().toDateString() ? guardado('govee_dia', ['', 0])[1] : 0; Nube.pinta(); if (Nube.si) Nube.conectar(); avisar(); try { await cargarMotor(); if (ACT) Nube.todos(); } catch (e) { $('cargando').textContent = 'No se pudo preparar la página. Revisa tu internet y recárgala.'; } setInterval(() => Nube.latir(), 300); setInterval(() => Nube.mirar(), 60000); setInterval(() => { if (Nube.listo && !document.hidden && Nube.focos.some(f => f.fuera && f.i < 6)) Nube.revisar(); }, 20000); },
    prender(k) { const r = RAPIDAS[k], n = r && Object.keys(Nube.vivas).find(x => r.test(x)); if (n) return Nube.animar(n); AUTO = null; Nube.viva = null; encender(k); Nube.todos(); avisar(); },
    pintar(cols) { if (PY) py.pintar(JSON.stringify(cols)); if (ACT !== 'pintar') this.prender('pintar'); else Nube.todos(); },
    ajustar(q, v) { antes.ajustar.call(this, q, v); if (q === 'brillo') Nube.brillo(); },
    focos(x) { antes.focos.call(this, x); if (Nube.viva) Nube.animar(Nube.viva); else if (ACT) Nube.todos(); },
    luz(n) { antes.luz.call(this, n); if (ACT) Nube.todos(); }
  });
}
