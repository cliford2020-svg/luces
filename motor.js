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
  onEstado({ actual: ACT, auto: AUTO, temp: FIN_TEMP ? Math.max(1, Math.round((FIN_TEMP - Date.now()) / 1000)) : 0,
    dj: DJ, mic, brillo: BRILLO, velocidad: VEL, quieto: QUIETO, luz: LUZ, pulso: PULSO_M, focos: FOCOS, mio: MIO });
}

// Un solo compás para todos: los colores se calculan en un mismo instante y salen juntos.
// Si una luz todavía está recibiendo lo anterior, se salta este cuadro en vez de atrasarse.
let nCompas = 0;
setInterval(() => {
  if (!PY || !ACT) return;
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
    encender(l[Math.floor(Math.random() * l.length)]);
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
