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

// las luces se conectan DE A UNA (si se conectan varias a la vez el Bluetooth se enreda)
let colaConexion = Promise.resolve();
const conTiempo = (p, ms) => Promise.race([p, new Promise((_, no) => setTimeout(() => no(new Error('no responde')), ms))]);
const nombreLuz = i => i === 6 ? 'Tele' : 'Luz ' + (i + 1);

class Luz {
  constructor(i) { this.i = i; this.dev = null; this.ch = null; this.ultimo = null; this.ocupada = false; this.tActivo = 0; this.ajena = false; this.tAjena = 0; this.gracia = 0; this.tEnvio = 0; this.espera = 2000; }
  get ok() { return !!this.ch }
  async conectar(dev) {
    if (this.dev !== dev) {
      this.dev = dev;
      dev.addEventListener('gattserverdisconnected', () => { if (this.dev === dev) this.perdida(); });
    }
    await this.reconectar();
  }
  perdida() {
    this.ch = null; this.ocupada = false; pintaFocos();
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.reconectar(), this.espera);
    this.espera = Math.min(15000, this.espera * 1.5);
  }
  reconectar() {
    if (!this.dev || this.ch || this.enCola) return colaConexion;
    this.enCola = true;
    colaConexion = colaConexion.then(async () => {
      try {
        const srv = await conTiempo(this.dev.gatt.connect(), 15000);
        const s = await conTiempo(srv.getPrimaryService(SERVICIO), 8000);
        this.ch = await conTiempo(s.getCharacteristic(CARACT), 8000);
        this.ultimo = null; this.nivel = 0; this.espera = 2000;
        try {                                  // por aquí la ampolleta contesta si está prendida o apagada
          const a = await conTiempo(s.getCharacteristic(AVISOS), 4000);
          if (this.oye !== a) { this.oye = a; a.addEventListener('characteristicvaluechanged', ev => this.aviso(ev.target.value)); }
          await conTiempo(a.startNotifications(), 4000);
        } catch (e) { }
        if (ACT && !this.ajena) await this.prender();     // conectarse no prende nada, solo un efecto
      } catch (e) {
        this.ch = null;
        mostrarError(`${nombreLuz(this.i)}: no conecta (${e.message}), reintento solo`);
        try { this.dev.gatt.disconnect(); } catch (x) { }
        this.enCola = false; this.perdida(); pintaFocos(); return;
      }
      this.enCola = false; pintaFocos();
    });
    return colaConexion;
  }
  escribir(p) { return this.ch.writeValueWithoutResponse ? this.ch.writeValueWithoutResponse(p) : this.ch.writeValue(p); }
  async mandar(lista) {  // manda paquetes sin pisarse; si la luz no contesta, la reconecta
    if (!this.ch || this.ocupada) return false;
    this.ocupada = true;
    try {
      for (const p of lista) await conTiempo(this.escribir(p), 2500);
      this.tActivo = performance.now(); this.ocupada = false; return true;
    } catch (e) {
      this.ocupada = false;
      try { this.dev.gatt.disconnect(); } catch (x) { }
      this.perdida(); return false;
    }
  }
  async prender() { this.ajena = false; this.ultimo = null; this.gracia = performance.now() + 1500; this.nivel = 0; await this.mandar([ENCENDER, BRILLO_MAX]); }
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
    const ahora = performance.now(), clave = [r, g, b, grados].join(), lista = [], otro = this.i < 6 && nivel !== this.nivel;
    if (this.ajena) { if (ahora - this.tActivo > 1000) await this.mandar([VIVO]); return; }
    if (clave !== this.ultimo || otro) lista.push(VIVO, ...(otro ? [paqueteBrillo(nivel)] : []), ...(this.i === 6 ? paquetesTele(r, g, b) : [grados ? paqueteBlanco(grados) : paqueteColor(r, g, b)]));   // pregunta y después manda el color
    else if (ahora - this.tActivo > 800) lista.push(VIVO);
    if (!lista.length) return;
    if (await this.mandar(lista) && lista.length > 1) { this.ultimo = clave; if (this.i < 6) this.nivel = nivel; }
  }
}
const LUCES = [0, 1, 2, 3, 4, 5, 6].map(i => new Luz(i));

function lugarDe(dev) {
  const n = (dev.name || '').toUpperCase();
  for (const [fin, i] of Object.entries(NOMBRES)) if (n.endsWith(fin)) return i;
  return -1;
}
async function conectarLuces() {
  if (!navigator.bluetooth) { avisoSinBluetooth(); return; }
  // pide las que faltan, una por una (el navegador muestra una lista para elegir)
  for (let vuelta = 0; vuelta < 7; vuelta++) {
    const faltan = LUCES.filter(l => !l.ok).map(l => NOMBRE_COMPLETO[l.i]);
    if (!faltan.length) break;
    let dev;
    try {
      dev = await navigator.bluetooth.requestDevice({
        filters: faltan.map(n => ({ name: n })).concat([{ namePrefix: 'GVH600D' }, { namePrefix: 'Govee_H605A' }]),
        optionalServices: [SERVICIO]
      });
    } catch (e) {  // la persona cerró la lista (o el navegador no encontró nada)
      if (e.name !== 'NotFoundError' || !/cancel/i.test(e.message)) mostrarError('Buscar: ' + e.name + ' — ' + e.message);
      break;
    }
    const i = lugarDe(dev);
    mostrarError(`Elegiste "${dev.name}" → ${i < 0 ? 'no la reconozco' : (i === 6 ? 'Tele' : 'Luz ' + (i + 1))}. Conectando…`);
    if (i >= 0) await LUCES[i].conectar(dev);
  }
}
async function reconectarRecordadas() {
  if (!navigator.bluetooth || !navigator.bluetooth.getDevices) return;
  try {
    const devs = await navigator.bluetooth.getDevices();
    for (const d of devs) { const i = lugarDe(d); if (i >= 0) await LUCES[i].conectar(d); }
  } catch (e) { }
}
function pintaFocos() {
  $('focos').innerHTML = LUCES.map(l => `<span class="foco ${l.ok ? 'ok' : ''}">${l.i === 6 ? 'TV' : l.i + 1}</span>`).join('');
  const n = LUCES.filter(l => l.ok).length;
  $('bConectar').textContent = n === 7 ? 'Listas' : 'Conectar';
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
  for (const n of ['pulso', 'pintar', 'tocar', 'cuadro', 'pieza', 'rapidez', 'mas_luz', 'poner_mio', 'alimentar', 'dj']) py[n] = pyodide.globals.get(n);
  PY = pyodide; py.mas_luz(LUZ); py.pulso(PULSO_M);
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
let ACT = null, AUTO = null, FIN_TEMP = 0, TEMP_SUYO = false, DJ = null, PULSO_M = +guardado('pulso', 1);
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
    for (const l of LUCES) if (l.ok) { l.ultimo = null; await l.mandar([APAGAR]); }
    await new Promise(r => setTimeout(r, 400));
  }
}
let VELA = null;                          // con una luz en movimiento, el celular no se duerme: él es quien las mueve
async function despierto() {
  try { if (ACT && !document.hidden && navigator.wakeLock) { if (!VELA || VELA.released) VELA = await navigator.wakeLock.request('screen'); } else if (VELA && !ACT) { await VELA.release(); VELA = null; } } catch (e) { }
}
function avisar() {
  despierto();
  let mic = null;
  if (ACT && D.efectos[ACT][5]) mic = !audio ? 'Micrófono apagado' : audio.ctx.state !== 'running' ? 'Micrófono pausado: toca el efecto otra vez'
    : null;
  onEstado({ actual: ACT, auto: AUTO, temp: FIN_TEMP ? Math.max(1, Math.round((FIN_TEMP - Date.now()) / 1000)) : 0,
    dj: DJ, mic, brillo: BRILLO, velocidad: VEL, quieto: QUIETO, luz: LUZ, pulso: PULSO_M, mio: MIO });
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
    if (!l.ok || l.ocupada || (l.i === 6 && ahora - l.tEnvio < 250)) continue;
    l.tEnvio = ahora;
    l.poner(cols[l.i * 3], cols[l.i * 3 + 1], cols[l.i * 3 + 2], cols[21 + l.i * 2], cols[22 + l.i * 2]);
  }
}, 60);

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
