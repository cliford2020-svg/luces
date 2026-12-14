"""Motor de efectos para las 6 luces del círculo + la luz de la tele (Bluetooth Govee).

Queda SIEMPRE conectado a las luces y cambia de efecto al instante leyendo modo.txt
(lo escribe control_luces.py, la página del celular).
Uso directo:  python3 efectos.py <efecto>"""
import asyncio, builtins, colorsys, math, os, random, re, sys, time

AQUI = os.path.dirname(os.path.abspath(__file__))
ARCHIVO_MODO = os.path.join(AQUI, "modo.txt")
_LOG = open(os.path.join(AQUI, "efectos.log"), "w")


def print(*a, **k):  # también guarda todo en efectos.log
    builtins.print(*a, **k)
    _LOG.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    _LOG.flush()


CHAR = "00010203-0405-0607-0809-0a0b0c0d2b11"
SERVICIO = "00010203-0405-0607-0809-0a0b0c0d1910"

# Luces en el orden del círculo (Luz 1..6 de la app Casa) y la tele
CIRCULO = [
    ("Luz 1", "CB627D97-8F0D-5002-86E8-C52577DB9071"),  # GVH600DD3BA
    ("Luz 2", "A1F5FD76-5C5B-29E6-0B47-A6A1FC9B4B7D"),  # GVH600D1972
    ("Luz 3", "C8B484D4-8F80-99FE-9DD0-336435FD3F40"),  # GVH600D333E
    ("Luz 4", "78BE060E-17BE-6151-8C36-1397B208B086"),  # GVH600DA886
    ("Luz 5", "5215E15F-3FE5-DF20-22DC-C02480C33301"),  # GVH600D407E
    ("Luz 6", "82CEA9A7-4BAC-6295-354F-51040BE9A84D"),  # GVH600D72CA
]
TELE = ("Tele", "7D78F303-E4B3-715D-198B-25DA2E1B5D96")  # Govee_H605A_2642
N = 6
TV = 6  # "lugar" de la tele

# ---------- colores ----------
NEGRO, BLANCO = (0, 0, 0), (255, 255, 255)
ROJO, ROSADO, MAGENTA = (255, 0, 0), (255, 0, 120), (255, 0, 200)
AZUL, CELESTE, VIOLETA, MORADO = (0, 40, 255), (0, 220, 255), (150, 0, 255), (110, 0, 255)
NARANJO, AMBAR, CORAL, DORADO = (255, 80, 0), (255, 120, 10), (255, 70, 50), (255, 150, 0)
TURQUESA, VERDE_AGUA, VERDE, LIMA = (0, 220, 190), (0, 255, 150), (0, 255, 40), (140, 255, 0)
ATARDECER = [NARANJO, (255, 20, 110), (140, 0, 255)]
VIVOS = [ROJO, ROSADO, MAGENTA, VIOLETA, AZUL, CELESTE, TURQUESA, VERDE, LIMA, DORADO, NARANJO]


def suave(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def mezcla(pos, paleta):
    n = len(paleta)
    x = (pos % 1.0) * n
    i = int(x)
    f = suave(x - i)
    a, b = paleta[i % n], paleta[(i + 1) % n]
    return tuple(int(a[k] + (b[k] - a[k]) * f) for k in range(3))


def entre(a, b, f):
    f = max(0.0, min(1.0, f))
    return tuple(int(a[k] + (b[k] - a[k]) * f) for k in range(3))


def escala(c, b):
    b = max(0.0, min(1.0, b))
    return tuple(int(x * b) for x in c)


def hsv(h, s=1.0, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return (int(r * 255), int(g * 255), int(b * 255))


def onda(t, periodo, i, desfase=1 / 6):
    """0..1, una ola que da la vuelta al círculo."""
    return 0.5 + 0.5 * math.sin(2 * math.pi * (t / periodo - i * desfase))


def azar(*semilla):
    return random.Random(hash(semilla) & 0xFFFFFFFF)


def k_(i):
    """La tele se comporta como la luz del frente (4)."""
    return 3 if i == TV else i


# ---------- micrófono (para los efectos con música) ----------
class Oido:
    def __init__(self, en_vivo=True, aparato=None):
        """en_vivo=False: no abre el micrófono; el navegador le pasa el sonido con alimentar()."""
        import numpy as np
        self.np = np
        self.energia = 0.0    # 0..1 rápida (sigue cada golpe)
        self.lenta = 0.0      # 0..1 suavizada
        self.pico = 0.01
        self.piso = 0.002
        self.prom = 1e-4
        self.golpes = 0
        self.t_golpe = 0.0
        self.historia = []    # horas de los últimos golpes
        self.ventana = np.hanning(512)
        self.bajo = 0.0
        self.b_piso, self.b_pico, self.b_prom = 1e-3, 1e-2, 1e-3
        # para el DJ: ritmo (BPM), agudos, qué tan "brillante" suena y el ánimo de la canción
        self.largo = 0.0          # energía promedio de los últimos ~10 s
        self.agudo = 0.0          # platillos / hi-hats (0..1)
        self.a_piso, self.a_pico = 1e-3, 1e-2
        self.centro = 0.3         # 0 = sonido grave/oscuro, 1 = brillante
        self.golpes_largos = []   # horas de los últimos 32 golpes, para calcular el BPM
        self.t_drop = 0.0
        # seguidor de beat: adivina cuándo viene el próximo golpe (aunque el bombo no suene)
        self.beat_n = 0
        self.t_ult = 0.0          # hora del último beat (adivinado)
        self.t_prox = 0.0         # hora del próximo beat (adivinado)
        self.confianza = 0.0      # 0..1, qué tan seguro está del ritmo
        self.acentos = [0.0] * 4  # fuerza del bajo en cada tiempo del compás (para saber cuál es el "1")
        # tonalidad: mayor (alegre) o menor (triste/intensa)
        self.buf = np.zeros(4096, dtype=np.float32)
        self.ventana_g = np.hanning(4096)
        f = np.arange(2049) * 22050 / 4096
        ok = (f > 80) & (f < 2000)
        self.notas_bins = np.where(ok)[0]
        self.notas_pc = (np.round(12 * np.log2(f[ok] / 440.0)).astype(int) + 9) % 12   # 0 = Do
        self.croma = np.ones(12) / 12
        self.modo = 0.0           # -1 menor ... +1 mayor
        self.n_cb = 0
        may = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
        men = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
        self.perfiles = [(np.roll((may - may.mean()) / may.std(), k), 1) for k in range(12)] + \
                        [(np.roll((men - men.mean()) / men.std(), k), -1) for k in range(12)]
        self.bajo_lento = 0.0
        self.agudo_lento = 0.0
        # 7 zonas del sonido (grave -> agudo): de cada una se guardan los "golpes" de los últimos ~12 s
        self.zonas = [(1, 3), (3, 6), (6, 12), (12, 24), (24, 48), (48, 96), (96, 186)]
        self.z_med = np.full(7, 1e-6)
        self.z_ant = np.zeros(7)
        self.env = np.zeros((512, 7))
        self.env_t = np.zeros(512)
        self.z_sirve = np.ones(7) / 7   # qué zonas están marcando el ritmo en esta canción
        self.otra_fase = 0
        self.candidato = [0.0, 0]       # otro tempo que está pidiendo entrar, y cuántas veces seguidas
        # golpes sueltos: bombo, caja (o palmas) y platillos
        self.umbral = {c: [0.3, 0.1] for c in ("bombo", "caja", "plat")}
        self.cuenta = {"bombo": 0, "caja": 0, "plat": 0}
        self.t_de = {"bombo": 0.0, "caja": 0.0, "plat": 0.0}
        self.bajo_corto = self.bajo_base = 0.0
        self.P = 0.0                  # duración del beat (s)
        self.e_ant, self.e_med, self.golpeado = 0.0, 1e-4, 0.3   # qué tan "golpeada" es la música (0 suave, 1 muy pegada)
        self.b_ant, self.b_med = 0.0, 1e-4
        # para entender la canción: volumen de ~0,4 s, reparto grave/medio/agudo y la nota que manda ahora
        self.bombo_lento = 1e-9               # fuerza del bombo (43 a 130 Hz) en ~1 s
        self.vol, self.reparto, self.notas = 0.0, np.ones(3) / 3, np.ones(12) / 12
        if en_vivo:
            import sounddevice as sd
            self.stream = sd.InputStream(device=aparato, channels=1, samplerate=22050, blocksize=512, callback=self._cb)
            self.stream.start()

    def cerrar(self):
        try:
            self.stream.abort()
            self.stream.close()
        except Exception:
            pass

    def alimentar(self, muestras):
        x = self.np.asarray(muestras, dtype=self.np.float32).reshape(-1, 1)
        self._cb(x, len(x), None, None)

    def _cb(self, datos, frames, t, status):
        np = self.np
        x = datos[:, 0]
        e = float(np.sqrt(np.mean(x ** 2)))
        # volumen general (para el brillo)
        self.piso = e if e < self.piso else self.piso + (e - self.piso) * 0.0008
        self.pico = max(e, self.pico * 0.9994, self.piso * 2 + 0.003)
        n = (e - self.piso) / max(1e-6, self.pico - self.piso)
        n = max(0.0, min(1.0, n)) ** 0.7
        self.energia = max(n, self.energia * 0.85)
        self.lenta = 0.96 * self.lenta + 0.04 * n
        # bajo (40-170 Hz): es lo que marca el ritmo
        espectro = np.abs(np.fft.rfft(x * self.ventana))
        b = float(espectro[1:5].sum())
        self.b_piso = b if b < self.b_piso else self.b_piso + (b - self.b_piso) * 0.0008
        self.b_pico = max(b, self.b_pico * 0.9993, self.b_piso * 2 + 1e-3)
        nb = max(0.0, min(1.0, (b - self.b_piso) / max(1e-6, self.b_pico - self.b_piso)))
        self.bajo = max(nb, self.bajo * 0.82)
        ahora = time.time()
        # cada zona se mide contra su propio promedio: así da lo mismo si la música llega fuerte o bajita
        z = np.array([float((espectro[p:q] ** 2).sum()) for p, q in self.zonas])
        self.z_med = np.where(self.n_cb < 40, 0.8 * self.z_med + 0.2 * z, 0.99 * self.z_med + 0.01 * z) + 1e-12
        zl = np.log1p(3 * z / self.z_med)
        salto = np.maximum(0, zl - self.z_ant) if self.n_cb else zl * 0
        self.z_ant = 0.35 * self.z_ant + 0.65 * zl
        self.env = np.roll(self.env, -1, axis=0)
        self.env_t = np.roll(self.env_t, -1)
        self.env[-1] = salto
        self.env_t[-1] = ahora
        for cual, v, pausa in (("bombo", salto[:3].mean() + 0.4 * salto[3:].mean(), 0.2), ("caja", salto[3:6].mean(), 0.2), ("plat", salto[5:].mean(), 0.09)):
            m, d = self.umbral[cual]
            if v > m + 2.6 * d and v > 0.45 and n > 0.04 and ahora - self.t_de[cual] > pausa:
                self.cuenta[cual] += 1
                self.t_de[cual] = ahora
                if cual == "bombo":
                    self.golpes += 1
                    self.t_golpe = ahora
                    self.historia = (self.historia + [ahora])[-10:]
                    self.golpes_largos = (self.golpes_largos + [ahora])[-32:]
                    if self.P:
                        n_b = self.beat_n + (1 if abs(ahora - self.t_prox) < abs(ahora - self.t_ult) else 0)
                        self.acentos[n_b % 4] = 0.9 * self.acentos[n_b % 4] + 0.1 * min(1.0, v)
            v = min(v, m + 4 * d)
            self.umbral[cual] = [m + 0.015 * (v - m), d + 0.015 * (abs(v - m) * 1.25 - d)]
        self.vol += 0.055 * (e - self.vol)
        self.bombo_lento += 0.025 * (float(z[0]) - self.bombo_lento)
        tot3 = np.array([z[:3].sum(), z[3:5].sum(), z[5:].sum()])
        self.reparto = 0.95 * self.reparto + 0.05 * tot3 / (tot3.sum() + 1e-12)
        self.bajo_corto += 0.02 * (nb - self.bajo_corto)      # ~1 s y ~20 s: para saber si la canción soltó el bajo
        self.bajo_base += 0.0012 * (nb - self.bajo_base)
        if self.n_cb % 20 == 0 and self.n_cb > 200:
            self._buscar_tempo(ahora)
        self._avanzar_beats(ahora)
        self.bajo_lento = 0.995 * self.bajo_lento + 0.005 * nb
        # golpeado: cuánto salta el volumen y el bajo de un momento a otro (no depende de qué tan fuerte esté)
        self.e_med = 0.995 * self.e_med + 0.005 * e
        self.b_med = 0.995 * self.b_med + 0.005 * b
        if self.e_med > 1e-4:
            fl = 0.5 * abs(e - self.e_ant) / self.e_med + 0.5 * max(0.0, b - self.b_ant) / max(1e-9, self.b_med)
            self.golpeado = 0.997 * self.golpeado + 0.003 * min(1.0, fl / 1.2)
        self.e_ant, self.b_ant = e, b
        # tonalidad (cada ~0.2 s, con una ventana larga para distinguir notas)
        self.buf = np.concatenate([self.buf[len(x):], x.astype(np.float32)])[-4096:]
        self.n_cb += 1
        if self.n_cb % 8 == 0 and n > 0.08:
            g = np.abs(np.fft.rfft(self.buf * self.ventana_g))
            c = np.bincount(self.notas_pc, weights=g[self.notas_bins] ** 2, minlength=12)
            if c.sum() > 1e-9:
                c = c / c.sum()
                self.notas = 0.55 * self.notas + 0.45 * c      # rápido (~0,4 s): para seguir la melodía
                self.croma = 0.97 * self.croma + 0.03 * c
                z = (self.croma - self.croma.mean()) / (self.croma.std() + 1e-9)
                puntajes = [(float((z * pf).mean()), m) for pf, m in self.perfiles]
                mejor_may = max(v for v, m in puntajes if m == 1)
                mejor_men = max(v for v, m in puntajes if m == -1)
                d = max(-1.0, min(1.0, (mejor_may - mejor_men) * 4))
                self.modo = 0.985 * self.modo + 0.015 * d   # ~12 s: el color no salta con cada acorde
        # agudos (3-8 kHz) y brillo del sonido
        a = float(espectro[70:186].sum())
        self.a_piso = a if a < self.a_piso else self.a_piso + (a - self.a_piso) * 0.0008
        self.a_pico = max(a, self.a_pico * 0.9993, self.a_piso * 2 + 1e-3)
        na = max(0.0, min(1.0, (a - self.a_piso) / max(1e-6, self.a_pico - self.a_piso)))
        self.agudo = max(na, self.agudo * 0.75)
        self.agudo_lento = 0.995 * self.agudo_lento + 0.005 * na
        tot = float(espectro[1:200].sum())
        if tot > 1e-6 and n > 0.05:
            c = float((espectro[1:200] * np.arange(1, 200)).sum() / tot) / 60.0
            self.centro = 0.995 * self.centro + 0.005 * max(0.0, min(1.0, c))
        antes = self.largo
        self.largo = 0.997 * self.largo + 0.003 * n
        # "drop": de repente suena mucho más fuerte que el promedio
        if self.lenta > 0.6 and antes < 0.35 and ahora - self.t_drop > 8:
            self.t_drop = ahora

    def _buscar_tempo(self, ahora):
        """Compara los últimos ~12 s consigo mismos: el tempo es la distancia a la que todo se repite.
        Cada zona vota según qué tan clarito repite, así sirve aunque el micrófono casi no escuche los bajos."""
        np = self.np
        ok = self.env_t > 0
        X = self.env[ok]
        n = len(X)
        dt = (self.env_t[-1] - self.env_t[ok][0]) / max(1, n - 1)
        if n < 190 or not 0.005 < dt < 0.1:
            return
        ker, lado = np.ones(17) / 17, np.array([0.25, 0.5, 0.25])
        Y = np.empty_like(X)
        for c in range(7):
            x = np.maximum(0, X[:, c] - np.convolve(X[:, c], ker, "same"))
            Y[:, c] = np.convolve(np.minimum(x, np.percentile(x, 98) + 1e-9), lado, "same")
        Z = Y - Y.mean(0)
        var = (Z * Z).mean(0) + 1e-9
        F = np.fft.rfft(Z, 2 * n, axis=0)
        AC = np.fft.irfft(F * np.conj(F), axis=0)[:n] / (np.arange(n, 0, -1)[:, None] * var)
        Ps = 60.0 / np.arange(66, 176, 0.5)
        ej = np.arange(n)
        V = np.array([sum(w * np.interp(Ps * m / dt, ej, AC[:, c]) for m, w in ((1, 0.4), (2, 0.3), (3, 0.1), (4, 0.2))) for c in range(7)])
        peso = np.exp(-0.5 * (np.log2(60.0 / Ps / 112) / 0.75) ** 2)
        if self.P:    # prefiere seguir con el tempo que ya tenía
            peso = peso * (1 + 0.25 * np.exp(-0.5 * ((Ps / self.P - 1) / 0.03) ** 2) * self.confianza)
        sirve = np.maximum(0.02, V.max(1) - 0.06) ** 2
        self.z_sirve = 0.7 * self.z_sirve + 0.3 * sirve / sirve.sum()
        punt = self.z_sirve @ V
        j = int(np.argmax(punt * peso))
        c = max(0.0, min(1.0, (float(punt[j]) - 0.14) / 0.2))
        # se engancha rápido y se suelta lento: un pedazo sin batería no bota el ritmo
        self.confianza += (0.3 if c > self.confianza else 0.06) * (c - self.confianza)
        P = float(Ps[j])
        fino = P * np.linspace(0.988, 1.012, 49)       # afina el tempo mirando 4 y 8 beats más atrás
        acz = AC @ self.z_sirve
        P = float(fino[int(np.argmax(sum(np.interp(fino * m / dt, ej, acz) for m in ((4, 8) if 8.2 * P / dt < n * 0.8 else (2, 4)))))])
        igual = self.P and abs(P / self.P - 1) < 0.04
        if not igual and self.P:     # cambió la canción: tiene que insistir varias veces seguidas
            self.candidato = [P, self.candidato[1] + 1] if abs(P / (self.candidato[0] or 1) - 1) < 0.04 else [P, 1]
            if self.confianza > 0.35 and (self.candidato[1] < 5 or c < 0.3):
                return
        self.candidato = [0.0, 0]
        self.P = 0.7 * self.P + 0.3 * P if igual else P
        # fase: en qué momento caen los golpes (mandan los graves; si no se escuchan, la caja)
        P = self.P
        fases = np.arange(0, P, dt / 2)
        pk = np.arange(int((n - 2) * dt / P))
        w = np.sqrt(self.z_sirve) * np.array([1, 1, 0.8, 0.22, 0.12, 0.02, 0.01])
        x = (Y / (Y.std(0) + 1e-9)) @ w
        suma = np.interp((n - 1) - (fases[:, None] + pk[None, :] * P) / dt, ej, x) @ (0.94 ** pk)
        # el golpecito que cae justo antes del beat (el "tumpa" del reggaetón) apoya al beat que viene, no le quita el puesto
        suma = suma - suma.min()
        suma = suma + 0.6 * np.interp((fases + P / 4) % P, fases, suma)
        mejor = int(np.argmax(suma))
        if igual and self.t_prox:      # se queda con el golpe que ya seguía, salvo que otro gane claro y varias veces
            yo = (ahora - self.t_ult) % P
            cerca = np.abs((fases - yo + P / 2) % P - P / 2) < 0.12 * P
            mia = int(np.argmax(np.where(cerca, suma, -1e9)))
            if mia != mejor and suma[mejor] > 1.2 * suma[mia]:
                self.otra_fase += 1
            else:
                self.otra_fase = 0
            if self.otra_fase < 6:
                mejor = mia
            else:
                self.t_ult = ahora - float(fases[mejor])
        ult = ahora - float(fases[mejor])
        if not igual or not self.t_prox:
            self.beat_n += 1
            self.t_ult, self.t_prox = ult, ult + P
        else:         # corrige el reloj de a poquito, sin saltos
            err = (ult - self.t_ult + P / 2) % P - P / 2
            self.t_ult += 0.5 * err
            self.t_prox = self.t_ult + P

    def _avanzar_beats(self, ahora):
        if not self.P or not self.t_prox:
            return
        if ahora - self.t_prox > 4 * self.P:
            self.t_prox = ahora
        while ahora >= self.t_prox:
            self.beat_n += 1
            self.t_ult, self.t_prox = self.t_prox, self.t_prox + self.P

    def pulso(self):
        """(número de beat, segundos desde ese beat, duración del beat). Usa el ritmo adivinado si está seguro."""
        P = self.P
        if P and self.confianza > 0.35:
            # adelanto de 120 ms: lo que se demora en llegar a la ampolleta (medido: entre 60 y 200 ms)
            d = max(0.0, time.time() + 0.12 - self.t_ult)
            extra = int(d // P)
            return self.beat_n + extra, d - extra * P, P
        return self.golpes, self.desde_golpe(), 60.0 / (self.bpm() or 100)

    def compas(self):
        """0 = el primer tiempo del compás (el más fuerte), 1, 2, 3."""
        uno = max(range(4), key=lambda k: self.acentos[k])
        return (self.pulso()[0] - uno) % 4

    def vibra(self):
        """(alegria 0..1, energia 0..1): de qué color "suena" la canción."""
        bpm = self.bpm() or 100
        alegria = 0.5 + 0.38 * self.modo + 0.45 * (self.centro - 0.3) + 0.15 * (self.agudo_lento - 0.25)
        # si el ritmo no es parejo (gente hablando, ruido) no cuenta como energía
        energia = 0.05 + ((self.golpeado - 0.04) * 5 + 0.25 * (bpm - 100) / 40) * (0.25 + 0.75 * self.confianza)
        return max(0.0, min(1.0, alegria)), max(0.0, min(1.0, energia))

    def bpm(self):
        if self.P and self.confianza > 0.35:
            return int(round(60 / self.P))
        g = [x for x in self.golpes_largos if time.time() - x < 12]
        if len(g) < 6:
            return 0
        d = sorted(b - a for a, b in zip(g, g[1:]))
        m = d[len(d) // 2]
        if m <= 0:
            return 0
        v = 60 / m
        while v < 70:
            v *= 2
        while v > 180:
            v /= 2
        if v > 135 and getattr(self, "golpeado", 1) < 0.3:   # música suave: seguro es la mitad
            v /= 2
        return int(v)

    def animo(self):
        """tranquila / buena onda / fiesta, según qué tan pegada y rápida es la canción."""
        if self.largo < 0.06:
            return "silencio"
        en = self.vibra()[1]
        if en < 0.35:
            return "tranquila"
        if en < 0.65:
            return "buena onda"
        return "fiesta"

    def desde_golpe(self):
        return time.time() - self.t_golpe


class SinOido:  # por si el micrófono no está disponible
    energia = lenta = bajo = largo = agudo = modo = confianza = 0.0
    centro = 0.3
    golpes = 0
    t_drop = 0.0
    historia = []
    bajo_corto = bajo_base = 0.0
    cuenta = {"bombo": 0, "caja": 0, "plat": 0}
    P = vol = t_ult = 0.0
    beat_n, golpeado, piso, bombo_lento, reparto, notas = 0, 0.2, 0.0, 0.0, (.33, .33, .33), (1 / 12,) * 12

    def bpm(self):
        return 0

    def animo(self):
        return "silencio"

    def desde_golpe(self):
        return 99.0

    def pulso(self):
        return 0, 99.0, 0.6

    def compas(self):
        return 0

    def vibra(self):
        return 0.5, 0.3


OIDO = SinOido()

# ======================================================================
#  EFECTOS:  f(i, t) -> (r, g, b)     i = 0..5 luces del círculo, 6 = tele
# ======================================================================


# ---------------- Chill ----------------
def e_noche(i, t):
    pal = [VIOLETA, MAGENTA, (255, 0, 40), AZUL]
    if i == TV:
        return mezcla(t / 60 + 0.5, pal)
    return escala(mezcla(t / 60 + i * 0.1, pal), 0.7 + 0.3 * onda(t, 14, i))


def e_viola(i, t):
    return (255, 0, 90) if i == TV else (VIOLETA if i % 2 == 0 else (255, 0, 170))


def e_lofi(i, t):
    return mezcla(t / 120 + k_(i) * 0.08, [(255, 60, 160), (160, 40, 255), (60, 80, 255), (255, 90, 120)])


def e_lava(i, t):
    k = k_(i)
    pos = 0.5 + 0.25 * math.sin(t * 0.13 + k * 1.7) + 0.25 * math.sin(t * 0.07 + k * 0.9)
    return escala(mezcla(pos, [(255, 60, 0), (255, 0, 120), (140, 0, 255), (255, 0, 60)]), 0.75 + 0.25 * math.sin(t * 0.3 + k))


def e_galaxia(i, t):
    k = k_(i)
    base = mezcla(t / 70 + k * 0.13, [(40, 0, 160), (120, 0, 255), (0, 30, 200), (200, 0, 160)])
    chispa = azar("gal", int(t / 0.25), k).random() < 0.04
    return BLANCO if chispa else escala(base, 0.55 + 0.35 * onda(t, 11, k))


# ---------------- Pololo ----------------
def e_romantico(i, t):
    k = k_(i)
    return escala(mezcla(t / 40 + k * 0.12, [(255, 0, 30), (255, 0, 110), (200, 0, 60)]), 0.35 + 0.25 * onda(t, 10, k))


def e_velas(i, t):
    k = k_(i) + 0.37
    v = 0.4 + 0.12 * math.sin(t * 6.1 + k * 2.3) + 0.08 * math.sin(t * 11.7 + k * 4.1) + 0.05 * math.sin(t * 23 + k)
    return escala(entre((255, 60, 0), (255, 120, 20), 0.5 + 0.5 * math.sin(t * 0.9 + k)), v)


def e_corazon(i, t):
    f = (t % 1.1) / 1.1
    lat = max(math.exp(-((f - 0.0) / 0.06) ** 2), 0.75 * math.exp(-((f - 0.22) / 0.06) ** 2))
    c = (255, 0, 40) if k_(i) % 2 == 0 else (255, 0, 120)
    return escala(c, 0.18 + 0.82 * lat)


def e_algodon(i, t):
    return mezcla(t / 50 + k_(i) * 0.1, [(255, 120, 200), (190, 140, 255), (120, 190, 255), (255, 160, 220)])


def e_rosa_oro(i, t):
    return escala(mezcla(t / 60 + k_(i) * 0.1, [(255, 90, 120), (255, 150, 60), (255, 60, 150)]), 0.55 + 0.25 * onda(t, 12, k_(i)))


# ---------------- Amigos ----------------
def e_arcoiris(i, t):
    return hsv(t / 40 + k_(i) / 6)


def e_previa(i, t):
    return mezcla(t / 8 + k_(i) / 6, [(255, 0, 150), (255, 110, 0), (0, 220, 200), (140, 0, 255), (255, 210, 0)])


def e_confeti(i, t):
    k = k_(i)
    dur = 2.2 + 0.4 * k
    seg = int((t + k * 0.7) / dur)
    f = ((t + k * 0.7) % dur) / dur
    a = azar("conf", seg, k).choice(VIVOS)
    b = azar("conf", seg + 1, k).choice(VIVOS)
    return entre(a, b, (f - 0.7) / 0.3)


def e_carnaval(i, t):
    pal = [(255, 0, 100), (255, 200, 0), (0, 200, 255), (0, 255, 80), (170, 0, 255)]
    paso = int(t / 1.2)
    f = (t % 1.2) / 1.2
    return entre(pal[(paso + k_(i)) % 5], pal[(paso + 1 + k_(i)) % 5], (f - 0.6) / 0.4)


# ---------------- Naturaleza ----------------
def e_bosque(i, t):
    k = k_(i)
    hoja = mezcla(t / 45 + k * 0.15, [(0, 120, 20), (40, 200, 0), (0, 160, 60), (90, 210, 0)])
    sol = max(0.0, math.sin(t * 0.37 + k * 2.2) * math.sin(t * 0.21 + k * 1.3))
    return entre(hoja, (255, 200, 60), sol * 0.7)


def e_lluvia(i, t):
    k = k_(i)
    base = (0, 20, 90)
    paso = 0.15
    s = int(t / paso)
    b = 0.0
    for atras in range(6):
        if azar("lluvia", s - atras, k).random() < 0.09:
            b = max(b, 1.0 - (t - (s - atras) * paso) / 0.9)
    return entre(base, (150, 200, 255), b)


def e_tormenta(i, t):
    k = k_(i)
    base = escala(mezcla(t / 30 + k * 0.1, [(0, 10, 70), (30, 0, 90), (0, 30, 110)]), 0.7)
    ventana = int(t / 7)
    r = azar("rayo", ventana)
    inicio = ventana * 7 + r.uniform(0.5, 5.5)
    d = t - inicio
    if 0 <= d < 0.6 and r.random() < 0.9:
        toca = azar("rayo", ventana, k).random() < 0.75
        if toca:
            if d < 0.07 or 0.14 < d < 0.22:
                return BLANCO
            if d >= 0.22:
                return entre((200, 210, 255), base, (d - 0.22) / 0.38)
    return base


def e_aurora(i, t):
    k = k_(i)
    b = 0.55 + 0.45 * (0.5 + 0.5 * math.sin(t * 0.5 + k * 1.3)) * (0.6 + 0.4 * math.sin(t * 0.23 + k))
    return escala(mezcla(t / 40 + k * 0.12, [(0, 255, 120), (0, 180, 255), (140, 0, 255), (0, 255, 190)]), b)


def e_fogata(i, t):
    k = 3.5 if i == TV else i
    v = 0.55 + 0.25 * math.sin(t * 7.3 + k * 2.1) + 0.15 * math.sin(t * 13.1 + k * 5.7) + 0.05 * math.sin(t * 29 + k)
    return escala(entre((255, 40, 0), (255, 130, 15), 0.5 + 0.5 * math.sin(t * 1.7 + k * 3.1)), v)


def e_oceano(i, t):
    k = k_(i)
    return escala(mezcla(t / 60 + k * 0.08, [(0, 30, 160), (0, 120, 200), (0, 60, 255), (0, 170, 170)]), 0.5 + 0.4 * suave(onda(t, 12, k)))


# ---------------- Playa ----------------
def e_playa(i, t):
    pal = [TURQUESA, (0, 110, 255), TURQUESA, VERDE_AGUA]
    if i == TV:
        return mezcla(t / 50, pal)
    return escala(mezcla(t / 50 + i * 0.05, pal), 0.45 + 0.55 * suave(onda(t, 7, i)))


def e_playa_atardecer(i, t):
    pal = [CORAL, (255, 20, 120), NARANJO, (0, 170, 255)]
    if i == TV:
        return mezcla(t / 45 + 0.5, pal)
    return escala(mezcla(t / 45 + i * 0.09, pal), 0.6 + 0.4 * suave(onda(t, 9, i)))


def e_tropical(i, t):
    return mezcla(t / 25 + k_(i) / 6, [(255, 0, 150), (255, 120, 0), (0, 230, 200), (255, 220, 0)])


# ---------------- Atardecer ----------------
def e_ola(i, t):
    return mezcla(-t / 6 + (0.5 if i == TV else i / N), ATARDECER)


def e_cometa(i, t):
    paso_s, apagado = 0.35, 0.9
    if i == TV:
        return escala(ATARDECER[(int(t / paso_s) // N) % 3], 0.5)
    paso = int(t / paso_s)
    ultimo = paso - ((paso - i) % N)
    b = max(0.0, 1.0 - (t - ultimo * paso_s) / apagado)
    return escala(ATARDECER[(ultimo // N) % 3], b * b)


def e_golden(i, t):
    return mezcla(t / 80 + k_(i) * 0.07, [(255, 120, 0), (255, 70, 40), (255, 150, 30), (255, 50, 90)])


def e_atardecer_fijo(i, t):
    return (255, 30, 90) if i == TV else mezcla(i / N * 0.67, ATARDECER)


# ---------------- Fiesta ----------------
def e_rave(i, t):
    golpe = int(t / 0.22)
    patron = random.Random(golpe // 16 * 31).randrange(7)
    g = golpe % 16
    k = k_(i)
    if patron == 0:
        return BLANCO if k == g % N else NEGRO
    if patron == 1:
        return ROJO if (k + g) % 2 else BLANCO
    if patron == 2:
        return (BLANCO, NEGRO, ROJO, NEGRO)[g % 4]
    if patron == 3:
        return random.Random(golpe * 97 + k).choice([ROJO, BLANCO, ROSADO, AZUL, NEGRO, NEGRO])
    if patron == 4:
        return ROJO if (k + g) % N < 3 else AZUL
    if patron == 5:
        return (ROSADO, BLANCO, AZUL, ROJO)[g // 4 % 4] if (k - g) % 3 == 0 else NEGRO
    lleno = g % (N + 2)
    if lleno >= N:
        return BLANCO if lleno == N else MORADO
    return ROJO if k <= lleno else NEGRO


def e_locura(i, t):
    """Apagón → desordenadas → 1,2,3,4,5,6 → desordenadas → flashes → se llena → apagón → estrobo."""
    k = k_(i)
    ciclo = int(t / 12)
    f = t % 12
    col = azar("loc", ciclo).choice([ROJO, MAGENTA, AZUL, VIOLETA, CELESTE])
    if f < 0.6 or 9.8 <= f < 10.4:
        return NEGRO
    if f < 3.0:
        s = int(t / 0.12)
        r = azar("loc1", s, k)
        return r.choice([col, BLANCO, ROSADO, AZUL]) if r.random() < 0.45 else NEGRO
    if f < 4.8:
        return BLANCO if k == int((f - 3.0) / 0.3) else NEGRO
    if f < 7.0:
        s = int(t / 0.08)
        r = azar("loc2", s, k)
        return r.choice([col, BLANCO, ROJO, CELESTE]) if r.random() < 0.4 else NEGRO
    if f < 8.0:
        return (col, BLANCO, NEGRO)[int(f / 0.12) % 3]
    if f < 9.8:
        return col if k <= int((f - 8.0) / 0.3) else NEGRO
    return BLANCO if int(f / 0.07) % 2 == 0 else NEGRO


def e_neon_club(i, t):
    golpe = t / (60 / 124)
    g, fr = int(golpe), golpe - int(golpe)
    return escala(MAGENTA if (k_(i) + g) % N < 3 else CELESTE, 1.0 - 0.65 * fr)


def e_sicodelico(i, t):
    tt = t + 2.5 * math.sin(t * 0.25)
    m = int(t / 9) % 4
    j = k_(i)
    a = j / 6
    if m == 0:
        return hsv(tt * 0.45 + a)
    if m == 1:
        return hsv(tt * 0.3 + a * (1 + 1.5 * math.sin(t * 0.8)))
    if m == 2:
        d = min(j, 6 - j)
        return hsv(tt * 0.35 + d * 0.22, 1, 0.65 + 0.35 * math.sin(t * 5 + d * 2))
    return hsv(tt * 0.15 + (j % 2) * 0.5, 1, 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 3.5 + j * 1.05)))


def e_laser(i, t):
    s = int(t / 0.09)
    k = k_(i)
    if k == s % N:
        return (0, 255, 60)
    if k == (-s) % N:
        return MAGENTA
    return NEGRO


def e_estrobo(i, t):
    s = int(t / 0.1)
    if t % 0.1 < 0.035:
        return azar("est", s // 8).choice([ROJO, AZUL, MAGENTA]) if s % 8 == 7 else BLANCO
    return NEGRO


# ---------------- Disco ----------------
def e_disco70(i, t):
    k = k_(i)
    base = escala(mezcla(t / 6 + k / 6, [DORADO, (255, 0, 150), (0, 120, 255), (160, 0, 255)]), 0.6)
    return BLANCO if azar("bola", int(t / 0.1), k).random() < 0.22 else base


def e_sexy(i, t):
    k = k_(i)
    golpe = t / (60 / 90)
    fr = golpe - int(golpe)
    c = mezcla(t / 30 + k * 0.1, [(255, 0, 30), (220, 0, 120), (120, 0, 200), (255, 0, 60)])
    return escala(c, 0.3 + 0.55 * math.exp(-fr * 3.2) * (0.6 + 0.4 * onda(t, 8, k)))


def e_discoteca(i, t):
    """Cada golpe (120 bpm) prende un grupo distinto de luces en colores de discoteca."""
    k = k_(i)
    g = int(t / 0.5)
    fr = (t % 0.5) / 0.5
    r = azar("disc", g)
    patron = g // 8 % 4
    col = r.choice([MAGENTA, CELESTE, VIOLETA, (255, 0, 40), AZUL])
    if patron == 0:
        on = (k + g) % 2 == 0
    elif patron == 1:
        on = k in r.sample(range(N), 3)
    elif patron == 2:
        on = k == g % N or k == (g + 3) % N
    else:
        on = True
    return escala(col, 1 - 0.8 * fr) if on else escala(col, 0.08)


def e_disco_bola(i, t):
    k = k_(i)
    c = hsv(t / 10 + k / 6, 0.85, 0.35)
    spot = (int(t / 0.18) + k * 2) % 7 == 0
    return BLANCO if spot else c


# ---------------- Música (micrófono del Mac) ----------------
def e_musica(i, t):
    o = OIDO
    c = [ROSADO, AZUL, ROJO][(o.golpes + k_(i) // 2) % 3]
    return escala(c, 0.12 + 0.88 * o.energia)


def e_musica_pulso(i, t):
    o = OIDO
    c = [MAGENTA, CELESTE, VIOLETA, (255, 0, 40)][o.golpes % 4]
    flash = max(0.0, 1.0 - o.desde_golpe() / 0.35)
    return escala(c, 0.1 + 0.55 * o.energia + 0.45 * flash)


def e_musica_carrera(i, t):
    o = OIDO
    if i == TV:
        return escala(hsv(o.golpes * 0.11), 0.2 + 0.8 * o.energia)
    dist = (o.golpes % N - i) % N
    b = {0: 1.0, 1: 0.45, 2: 0.15}.get(dist, 0.0)
    return escala(hsv(o.golpes * 0.11 + dist * 0.04), b * (0.35 + 0.65 * o.energia))


def e_musica_arcoiris(i, t):
    o = OIDO
    return hsv(o.golpes * 0.07 + t * 0.03 + k_(i) / 6, 1, 0.15 + 0.85 * o.energia)


def e_musica_disco(i, t):
    o = OIDO
    r = azar("mdisc", o.golpes)
    elegidas = r.sample(range(N), 2)
    col = r.choice([MAGENTA, CELESTE, VIOLETA, ROJO, AZUL, BLANCO])
    flash = max(0.0, 1.0 - o.desde_golpe() / 0.4)
    if k_(i) in elegidas:
        return escala(col, 0.25 + 0.75 * flash)
    return hsv(t / 12 + k_(i) / 6, 1, 0.06 + 0.2 * o.lenta)


def e_musica_ola(i, t):
    """Cada golpe lanza una ola que recorre el círculo 1 -> 6."""
    o = OIDO
    if i == TV:
        return escala(hsv(o.golpes * 0.09), 0.15 + 0.85 * o.energia)
    ahora = time.time()
    mejor, col = 0.0, NEGRO
    for n, tg in enumerate(o.historia[-6:]):
        pos = (ahora - tg) / 0.09
        d = pos - i
        if 0 <= d < 2.5:
            b = 1 - d / 2.5
            if b > mejor:
                mejor, col = b, hsv((o.golpes - len(o.historia[-6:]) + n) * 0.13)
    return escala(col, mejor)


def e_musica_fuego(i, t):
    o = OIDO
    base = e_fogata(i, t * (0.6 + o.energia))
    return escala(entre((255, 20, 0), base, 0.5 + 0.5 * o.energia), 0.15 + 0.85 * o.energia)


def e_musica_suave(i, t):
    o = OIDO
    return escala(mezcla(t / 30 + k_(i) * 0.1, [(255, 0, 120), (140, 0, 255), (0, 90, 255), (255, 60, 60)]), 0.2 + 0.8 * o.lenta ** 0.8)


def e_musica_romantico(i, t):
    o = OIDO
    return escala(mezcla(t / 40 + k_(i) * 0.12, [(255, 0, 30), (255, 0, 110)]), 0.15 + 0.6 * o.lenta)


# ---------------- Para grabar (fijos) ----------------
def e_tt_rosa_azul(i, t):
    return VIOLETA if i == TV else ((255, 0, 150) if i % 2 == 0 else (0, 60, 255))


def e_tt_neon(i, t):
    return VIOLETA if i == TV else (MAGENTA if i < 3 else CELESTE)


def e_tt_sunset(i, t):
    return (255, 30, 90) if i == TV else mezcla(i / N * 0.5, [NARANJO, (255, 20, 110), (255, 0, 60)])


def e_tt_rojo(i, t):
    return (0, 30, 255) if i == TV else ROJO


def e_tt_y2k(i, t):
    return [(255, 80, 200), (0, 230, 255), (180, 120, 255)][k_(i) % 3]


def e_tt_verde_rosa(i, t):
    return (0, 255, 90) if k_(i) % 2 == 0 else (255, 0, 140)


def e_tt_morado_naranjo(i, t):
    return (140, 0, 255) if k_(i) < 3 else (255, 90, 0)


def e_tt_azul_noche(i, t):
    return (0, 40, 200) if k_(i) % 3 else (90, 0, 255)


def e_luz_cara(i, t):
    return (255, 170, 90)


def e_luz_fria(i, t):
    return (200, 220, 255)


# clave: (nombre, emoji, grupo, descripción, colores de muestra, función, cada cuánto actualiza, usa micrófono)
EFECTOS = {
    # Chill
    "noche":           ("Noche viola", "🌙", "Chill", "Violeta, magenta y azul vibrantes, respirando lento", [VIOLETA, MAGENTA, AZUL], e_noche, 0.25, False),
    "viola":           ("Viola fijo", "💜", "Chill", "Violeta y rosa intensos, sin movimiento", [VIOLETA, (255, 0, 170)], e_viola, 1.0, False),
    "lofi":            ("Lo-fi", "🎧", "Chill", "Rosa, lila y azul que se derriten muy lento", [(255, 60, 160), (160, 40, 255), (60, 80, 255)], e_lofi, 0.5, False),
    "lava":            ("Lámpara de lava", "🫧", "Chill", "Naranjo, fucsia y morado flotando", [(255, 60, 0), (255, 0, 120), (140, 0, 255)], e_lava, 0.25, False),
    "galaxia":         ("Galaxia", "🪐", "Chill", "Morados y azules con estrellitas que brillan", [(40, 0, 160), (120, 0, 255), (200, 0, 160)], e_galaxia, 0.2, False),
    # Pololo
    "romantico":       ("Romántico", "🌹", "Pololo", "Rojo y rosa bajito, respirando", [(255, 0, 30), (255, 0, 110)], e_romantico, 0.25, False),
    "velas":           ("Velas", "🕯️", "Pololo", "Luz de velas cálida y tenue", [(255, 60, 0), (255, 120, 20)], e_velas, 0.12, False),
    "corazon":         ("Latido", "💗", "Pololo", "Las luces laten como un corazón", [(255, 0, 40), (255, 0, 120)], e_corazon, 0.06, False),
    "algodon":         ("Algodón de azúcar", "🍬", "Pololo", "Pasteles rosados, lilas y celestes", [(255, 120, 200), (190, 140, 255), (120, 190, 255)], e_algodon, 0.4, False),
    "rosa_oro":        ("Rosa dorado", "🥂", "Pololo", "Durazno, oro y rosa elegante", [(255, 90, 120), (255, 150, 60)], e_rosa_oro, 0.3, False),
    # Amigos
    "previa":          ("La previa", "🍻", "Amigos", "Muchos colores girando, buena onda", [(255, 0, 150), (255, 110, 0), (0, 220, 200), (140, 0, 255)], e_previa, 0.15, False),
    "confeti":         ("Confeti", "🎉", "Amigos", "Cada luz cambia sola a colores vivos", [(255, 0, 120), (0, 255, 80), (255, 200, 0), (0, 120, 255)], e_confeti, 0.12, False),
    "arcoiris":        ("Arcoíris suave", "🌈", "Amigos", "Todo el arcoíris dando vueltas lento", [(255, 0, 0), (255, 200, 0), (0, 255, 0), (0, 0, 255)], e_arcoiris, 0.25, False),
    "carnaval":        ("Carnaval", "🎊", "Amigos", "Colores que saltan de luz en luz", [(255, 0, 100), (255, 200, 0), (0, 200, 255), (0, 255, 80)], e_carnaval, 0.1, False),
    # Naturaleza
    "bosque":          ("Bosque", "🌲", "Naturaleza", "Verdes con rayitos de sol entre las hojas", [(0, 120, 20), (90, 210, 0), (255, 200, 60)], e_bosque, 0.2, False),
    "lluvia":          ("Lluvia", "🌧️", "Naturaleza", "Gotas de luz cayendo sobre azul", [(0, 20, 90), (150, 200, 255)], e_lluvia, 0.08, False),
    "tormenta":        ("Tormenta", "⛈️", "Naturaleza", "Noche azul con relámpagos de verdad", [(0, 10, 70), (30, 0, 90), (220, 230, 255)], e_tormenta, 0.04, False),
    "aurora":          ("Aurora boreal", "🌌", "Naturaleza", "Verdes, celestes y morados flotando", [(0, 255, 120), (0, 180, 255), (140, 0, 255)], e_aurora, 0.25, False),
    "fogata":          ("Fogata", "🔥", "Naturaleza", "Fuego cálido que titila suave", [(255, 40, 0), (255, 130, 15)], e_fogata, 0.12, False),
    "oceano":          ("Océano profundo", "🐋", "Naturaleza", "Azules del fondo del mar", [(0, 30, 160), (0, 120, 200), (0, 170, 170)], e_oceano, 0.25, False),
    # Playa
    "playa":           ("Mar", "🌊", "Playa", "Olas turquesa que van y vienen", [TURQUESA, (0, 110, 255), VERDE_AGUA], e_playa, 0.2, False),
    "playa_atardecer": ("Atardecer en la playa", "🏖️", "Playa", "Coral, rosado y celeste de verano", [CORAL, (255, 20, 120), (0, 170, 255)], e_playa_atardecer, 0.2, False),
    "tropical":        ("Tropical", "🍹", "Playa", "Fucsia, mango y turquesa girando", [(255, 0, 150), (255, 120, 0), (0, 230, 200)], e_tropical, 0.2, False),
    # Atardecer
    "ola":             ("Ola atardecer", "🌅", "Atardecer", "Naranjo, rosado y morado dando vueltas", ATARDECER, e_ola, 0.25, False),
    "cometa":          ("Cometa", "☄️", "Atardecer", "Una luz recorre el círculo y se apaga de a poco", ATARDECER, e_cometa, 0.08, False),
    "golden":          ("Golden hour", "🌞", "Atardecer", "Naranjos y rosados dorados, muy lento", [(255, 120, 0), (255, 70, 40), (255, 50, 90)], e_golden, 0.4, False),
    "atardecer_fijo":  ("Atardecer fijo", "🌆", "Atardecer", "Degradado del atardecer, sin movimiento", ATARDECER, e_atardecer_fijo, 1.0, False),
    # Fiesta
    "rave":            ("Rave", "⚡", "Fiesta", "Flashes rojo, blanco y azul desordenados", [ROJO, BLANCO, AZUL], e_rave, 0.08, False),
    "locura":          ("Locura total", "🤯", "Fiesta", "Apagón, desorden, 1→6, desorden, estrobo… brígido", [BLANCO, MAGENTA, AZUL], e_locura, 0.04, False),
    "laser":           ("Láser", "🟢", "Fiesta", "Verde y magenta cruzándose rapidísimo", [(0, 255, 60), MAGENTA], e_laser, 0.04, False),
    "estrobo":         ("Estrobo", "📸", "Fiesta", "Flash blanco con golpes de color (intenso)", [BLANCO, ROJO, AZUL], e_estrobo, 0.03, False),
    "sicodelico":      ("Sicodélico", "🌀", "Fiesta", "Arcoíris en espirales y caleidoscopio", [(255, 0, 0), (0, 255, 0), (0, 0, 255)], e_sicodelico, 0.12, False),
    # Disco
    "discoteca":       ("Discoteca", "🪩", "Disco", "Grupos de luces que golpean a 120 bpm", [MAGENTA, CELESTE, VIOLETA], e_discoteca, 0.05, False),
    "sexy":            ("Disco sexy", "💋", "Disco", "Rojos y magentas lentos y sensuales", [(255, 0, 30), (220, 0, 120), (120, 0, 200)], e_sexy, 0.06, False),
    "neon_club":       ("Neón club", "💠", "Disco", "Magenta y celeste al ritmo de 124 bpm", [MAGENTA, CELESTE], e_neon_club, 0.06, False),
    "disco70":         ("Disco 70s", "🕺", "Disco", "Dorado, rosa y azul con brillos de bola disco", [DORADO, (255, 0, 150), (0, 120, 255)], e_disco70, 0.08, False),
    "disco_bola":      ("Bola disco", "✨", "Disco", "Destellos blancos sobre colores suaves", [BLANCO, (150, 60, 255)], e_disco_bola, 0.06, False),
    # Música
    "musica":          ("Rosado · Azul · Rojo", "🎵", "Con la música", "Cambia de color con cada golpe", [ROSADO, AZUL, ROJO], e_musica, 0.05, True),
    "musica_disco":    ("Disco musical", "🪩", "Con la música", "Cada golpe enciende luces al azar", [MAGENTA, CELESTE, BLANCO], e_musica_disco, 0.05, True),
    "musica_ola":      ("Ola musical", "🌊", "Con la música", "Cada golpe lanza una ola por el círculo", [(255, 0, 80), (0, 200, 255), (255, 200, 0)], e_musica_ola, 0.04, True),
    "musica_pulso":    ("Pulso", "💓", "Con la música", "Todas juntas laten con el bajo", [MAGENTA, CELESTE, VIOLETA], e_musica_pulso, 0.05, True),
    "musica_carrera":  ("Carrera", "🏁", "Con la música", "Cada golpe empuja la luz a la siguiente", [(255, 0, 80), (255, 200, 0), (0, 200, 255)], e_musica_carrera, 0.05, True),
    "musica_arcoiris": ("Arcoíris musical", "🌈", "Con la música", "Arcoíris que se enciende con el volumen", [(255, 0, 0), (0, 255, 0), (0, 0, 255)], e_musica_arcoiris, 0.06, True),
    "musica_fuego":    ("Fuego musical", "🔥", "Con la música", "Llamas que crecen con la música", [(255, 20, 0), (255, 130, 15)], e_musica_fuego, 0.08, True),
    "musica_suave":    ("Suave musical", "🎶", "Con la música", "Colores lindos que respiran con la canción", [(255, 0, 120), (140, 0, 255), (0, 90, 255)], e_musica_suave, 0.1, True),
    "musica_romantico": ("Romántico musical", "💞", "Con la música", "Rojo y rosa al ritmo, suavecito", [(255, 0, 30), (255, 0, 110)], e_musica_romantico, 0.1, True),
    # Para grabar
    "tt_rosa_azul":    ("Rosa + Azul", "📱", "Para grabar", "El clásico de TikTok", [(255, 0, 150), (0, 60, 255)], e_tt_rosa_azul, 1.0, False),
    "tt_neon":         ("Neón mitad y mitad", "🎬", "Para grabar", "Magenta de un lado, celeste del otro", [MAGENTA, CELESTE], e_tt_neon, 1.0, False),
    "tt_sunset":       ("Sunset lamp", "🌇", "Para grabar", "Degradado naranjo-rosado", [NARANJO, (255, 20, 110)], e_tt_sunset, 1.0, False),
    "tt_y2k":          ("Y2K", "🦋", "Para grabar", "Rosa chicle, celeste y lila", [(255, 80, 200), (0, 230, 255), (180, 120, 255)], e_tt_y2k, 1.0, False),
    "tt_verde_rosa":   ("Verde + Rosa", "🍉", "Para grabar", "Contraste que se ve brutal en cámara", [(0, 255, 90), (255, 0, 140)], e_tt_verde_rosa, 1.0, False),
    "tt_morado_naranjo": ("Morado + Naranjo", "🍊", "Para grabar", "Mitad morado, mitad naranjo", [(140, 0, 255), (255, 90, 0)], e_tt_morado_naranjo, 1.0, False),
    "tt_azul_noche":   ("Azul noche", "🌃", "Para grabar", "Azules profundos tipo película", [(0, 40, 200), (90, 0, 255)], e_tt_azul_noche, 1.0, False),
    "tt_rojo":         ("Rojo cine", "🎥", "Para grabar", "Todo rojo con la tele azul", [ROJO, (0, 30, 255)], e_tt_rojo, 1.0, False),
    "luz_cara":        ("Luz cálida", "💡", "Para grabar", "Blanco cálido que favorece la cara", [(255, 170, 90), (255, 200, 140)], e_luz_cara, 1.0, False),
    "luz_fria":        ("Luz blanca", "🤍", "Para grabar", "Blanco frío y limpio", [(200, 220, 255), BLANCO], e_luz_fria, 1.0, False),
}


# ======================================================================
#  EFECTOS NUEVOS (tanda 2)
# ======================================================================
MEZCLA4 = [(0, 255, 90), (0, 70, 255), (255, 0, 140), (255, 100, 0)]   # verde, azul, rosado, naranjo
PARES = [(0, 3), (1, 4), (2, 5)]  # luces opuestas del círculo (1-4, 2-5, 3-6)


def par_de(k):
    return k % 3


# ---- Chill ----
def e_azul_profundo(i, t):
    return escala(mezcla(t / 50 + k_(i) * 0.1, [(0, 40, 255), (0, 150, 255), (40, 0, 220), (0, 200, 200)]), 0.65 + 0.35 * onda(t, 13, k_(i)))


def e_mezcla4(i, t):
    return mezcla(t / 35 + k_(i) / 6, MEZCLA4)


def e_mezcla4_lenta(i, t):
    return escala(mezcla(t / 90 + k_(i) * 0.09, MEZCLA4), 0.75 + 0.25 * onda(t, 15, k_(i)))


def e_nubes(i, t):
    k = k_(i)
    return mezcla(0.5 + 0.5 * math.sin(t * 0.05 + k * 0.8), [(255, 170, 220), (170, 200, 255), (210, 170, 255), (255, 200, 180)])


def e_respiro(i, t):
    return hsv(t / 120, 0.9, 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 2 * math.pi / 8)))


def e_menta(i, t):
    return mezcla(t / 60 + k_(i) * 0.1, [(0, 255, 160), (0, 200, 255), (120, 255, 200), (0, 150, 220)])


# ---- Pololo ----
def e_cine(i, t):
    return (0, 20, 120) if i == TV else escala((255, 90, 20), 0.25 + 0.05 * math.sin(t * 0.4 + i))


def e_champagne(i, t):
    k = k_(i)
    base = escala(entre((255, 150, 40), (255, 190, 110), onda(t, 20, k)), 0.5)
    return (255, 230, 170) if azar("champ", int(t / 0.3), k).random() < 0.06 else base


def e_amor(i, t):
    """Rosado y morado que nacen en la luz 1 y se juntan en la 4 (espejo)."""
    k = k_(i)
    d = min(k, 6 - k) / 3
    return escala(mezcla(t / 12 - d * 0.5, [(255, 0, 120), (150, 0, 255), (255, 0, 60)]), 0.5 + 0.3 * math.sin(t * 1.2 - d * 3))


def e_atardecer_pololo(i, t):
    return escala(mezcla(t / 70 + k_(i) * 0.08, [(255, 60, 30), (255, 0, 90), (180, 0, 160)]), 0.45)


# ---- Amigos ----
def e_parejas(i, t):
    """Se prenden de a parejas opuestas: 1-4, después 2-5, después 3-6, cambiando color."""
    paso = int(t / 0.6)
    fr = (t % 0.6) / 0.6
    col = MEZCLA4[(paso // 3) % 4]
    return escala(col, 1 - 0.7 * fr) if par_de(k_(i)) == paso % 3 else escala(col, 0.1)


def e_ruleta(i, t):
    """Una luz gira, frena y 'cae' en una; todas se pintan de ese color."""
    ciclo, f = int(t / 7), t % 7
    r = azar("rul", ciclo)
    destino = r.randrange(N)
    col = r.choice(VIVOS)
    if f < 4:
        # posición que va frenando
        pos = int(6 * 4 * (1 - (1 - f / 4) ** 2.2)) + destino - 24
        return col if k_(i) == pos % N else escala(col, 0.08)
    if f < 5.5:
        return col if k_(i) == destino or int(f / 0.15) % 2 else escala(col, 0.25)
    return col


def e_ping_pong(i, t):
    k = k_(i)
    s = t / 0.25
    p = int(s) % 10
    pos = p if p < 6 else 10 - p
    col = MEZCLA4[(int(s) // 10) % 4]
    return col if k == pos else escala(col, 0.06)


def e_fiesta_casa(i, t):
    paso = int(t / 0.9)
    pal = [(255, 0, 140), (0, 200, 255), (255, 200, 0), (0, 255, 90), (160, 0, 255), (255, 80, 0)]
    return pal[(paso + k_(i) * 2) % 6]


def e_dos_colores(i, t):
    """Dos colores se persiguen a distinta velocidad."""
    k = k_(i)
    a = int(t / 0.3) % N
    b = int(t / 0.47) % N
    if k == a and k == b:
        return BLANCO
    if k == a:
        return (255, 0, 140)
    if k == b:
        return (0, 220, 255)
    return (20, 0, 40)


# ---- Atardecer ----
def e_atardecer_lento(i, t):
    return mezcla(-t / 30 + (0.5 if i == TV else i / N), ATARDECER)


def e_atardecer_rapido(i, t):
    return mezcla(-t / 2.5 + (0.5 if i == TV else i / N), ATARDECER)


def e_puesta_sol(i, t):
    """Un atardecer completo en 3 minutos: naranjo → rosado → morado → azul noche → vuelve."""
    f = (t / 180) % 1
    etapa = [NARANJO, (255, 40, 90), (150, 0, 200), (20, 0, 90), (255, 120, 0)]
    c = mezcla(f * 0.8 + k_(i) * 0.015, etapa[:4] + [NARANJO])
    return escala(c, 0.85 + 0.15 * onda(t, 10, k_(i)))


def e_atardecer_respira(i, t):
    return escala(mezcla(k_(i) / N * 0.67, ATARDECER), 0.3 + 0.7 * (0.5 + 0.5 * math.sin(t * 2 * math.pi / 6)))


def e_atardecer_pares(i, t):
    paso = int(t / 1.2)
    f = (t % 1.2) / 1.2
    if par_de(k_(i)) == paso % 3:
        return entre(ATARDECER[paso % 3], BLANCO, 0.15 * (1 - f))
    return escala(ATARDECER[(paso + 1) % 3], 0.35)


# ---- Fiesta / Disco brígidos ----
def e_espejo(i, t):
    """Parejas opuestas (1-4, 2-5, 3-6) flashean en secuencia rápida."""
    s = int(t / 0.15)
    col = azar("esp", s // 12).choice([ROJO, MAGENTA, CELESTE, BLANCO, AZUL])
    return col if par_de(k_(i)) == s % 3 else NEGRO


def e_explosion(i, t):
    """Nace en la luz 1 y explota hacia los dos lados hasta la 4."""
    k = k_(i)
    d = min(k, 6 - k)            # distancia a la luz 1 por el círculo
    ciclo = int(t / 1.2)
    f = (t % 1.2) / 1.2
    frente = f * 4.5
    col = azar("exp", ciclo).choice([ROJO, MAGENTA, CELESTE, VIOLETA, DORADO])
    if d <= frente < d + 1:
        return BLANCO
    if frente >= d + 1:
        return escala(col, max(0.0, 1 - (frente - d - 1) / 2.5))
    return NEGRO


def e_rayos(i, t):
    s = int(t / 0.11)
    r = azar("rayos", s)
    elegidas = r.sample(range(N), r.choice([1, 2, 2, 3]))
    return BLANCO if k_(i) in elegidas else NEGRO


def e_club_rojo(i, t):
    s = int(t / 0.2)
    g = s // 10 % 3
    k = k_(i)
    if g == 0:
        on = (k + s) % 2 == 0
    elif g == 1:
        on = par_de(k) == s % 3
    else:
        on = k < 3 if s % 2 else k >= 3
    return ROJO if on else (25, 0, 0)


def e_bloques(i, t):
    s = int(t / 0.25)
    col = [MAGENTA, CELESTE, (255, 0, 40), VIOLETA, DORADO][s // 4 % 5]
    mitad = (k_(i) + (s // 8)) % N < 3
    return col if mitad == (s % 2 == 0) else NEGRO


def e_tren(i, t):
    """Tres luces seguidas corren como tren con los 4 colores."""
    s = int(t / 0.14)
    k = k_(i)
    d = (s - k) % N
    return MEZCLA4[(s // N) % 4] if d < 3 else NEGRO


def e_gemelas(i, t):
    """La 2 y la 5 juntas, después la 1 y la 4, después la 3 y la 6, cada vez más rápido."""
    f = t % 8
    vel = 0.5 if f < 3 else 0.25 if f < 5.5 else 0.1
    s = int(t / vel)
    col = [MAGENTA, CELESTE, BLANCO][s // 6 % 3]
    orden = [1, 0, 2]  # 2-5, 1-4, 3-6
    return col if par_de(k_(i)) == orden[s % 3] else NEGRO


def e_chispas(i, t):
    k = k_(i)
    base = hsv(t / 15 + k / 6, 1, 0.25)
    r = azar("chis", int(t / 0.06), k)
    return BLANCO if r.random() < 0.12 else base


def e_policia_fiesta(i, t):
    s = int(t / 0.1)
    lado = k_(i) < 3
    fase = s % 8
    if fase < 4:
        return ROJO if lado and fase % 2 == 0 else NEGRO
    return AZUL if (not lado) and fase % 2 == 0 else NEGRO


# ---- Con la música (ritmo del bajo) ----
def _flash(o, dur=0.3):
    return max(0.0, 1.0 - o.desde_golpe() / dur)


def e_m_pares(i, t):
    o = OIDO
    col = MEZCLA4[(o.golpes // 3) % 4]
    if par_de(k_(i)) == o.golpes % 3:
        return escala(col, 0.3 + 0.7 * _flash(o, 0.45))
    return escala(col, 0.06)


def e_m_explosion(i, t):
    o = OIDO
    k = k_(i)
    d = min(k, 6 - k)
    frente = o.desde_golpe() / 0.07
    col = [MAGENTA, CELESTE, ROJO, VIOLETA][o.golpes % 4]
    if d <= frente < d + 1:
        return BLANCO
    if frente >= d + 1:
        return escala(col, max(0.0, 1 - (frente - d - 1) / 4))
    return NEGRO


def e_m_estrobo(i, t):
    o = OIDO
    return BLANCO if o.desde_golpe() < 0.07 else escala([MAGENTA, AZUL, ROJO][o.golpes % 3], 0.15 * o.bajo)


def e_m_paso(i, t):
    o = OIDO
    pos = o.golpes % N
    col = hsv(o.golpes * 0.13)
    return escala(col, 0.4 + 0.6 * _flash(o, 0.4)) if k_(i) == pos else escala(col, 0.05)


def e_m_bajo(i, t):
    o = OIDO
    return escala(entre((0, 40, 255), (255, 0, 140), o.bajo), 0.1 + 0.9 * o.bajo)


def e_m_mitades(i, t):
    o = OIDO
    lado = (k_(i) < 3) == (o.golpes % 2 == 0)
    col = [(255, 0, 140), (0, 200, 255), (255, 60, 0), (140, 0, 255)][(o.golpes // 2) % 4]
    return escala(col, 0.25 + 0.75 * _flash(o, 0.5)) if lado else escala(col, 0.05)


def e_m_atardecer(i, t):
    o = OIDO
    return escala(mezcla(-t / 8 + k_(i) / N + o.golpes * 0.05, ATARDECER), 0.2 + 0.8 * max(o.bajo, 0.6 * o.energia))


def e_m_mezcla4(i, t):
    o = OIDO
    return escala(MEZCLA4[(o.golpes + k_(i)) % 4], 0.15 + 0.85 * max(o.bajo, _flash(o, 0.35)))


def e_m_gemelas(i, t):
    o = OIDO
    orden = [1, 0, 2]
    col = [MAGENTA, CELESTE, BLANCO, ROJO][(o.golpes // 3) % 4]
    return escala(col, 0.2 + 0.8 * _flash(o, 0.4)) if par_de(k_(i)) == orden[o.golpes % 3] else NEGRO


def e_m_tren(i, t):
    o = OIDO
    d = (o.golpes - k_(i)) % N
    return escala(MEZCLA4[(o.golpes // N) % 4], (0.35 + 0.65 * o.energia) * (1 - d * 0.3)) if d < 3 else NEGRO


# ---- Para grabar ----
def e_tt_mezcla4(i, t):
    return MEZCLA4[k_(i) % 4] if i != TV else (160, 0, 255)


def e_tt_sunset_mov(i, t):
    return mezcla(-t / 40 + k_(i) / N * 0.67, ATARDECER)


def e_tt_neon_lento(i, t):
    return mezcla(t / 30 + k_(i) / N, [MAGENTA, CELESTE])


def e_tt_rosa(i, t):
    return (255, 0, 130)


def e_tt_morado(i, t):
    return (130, 0, 255)


def e_tt_azul_naranjo(i, t):
    return (0, 60, 255) if k_(i) % 2 == 0 else (255, 90, 0)


def e_tt_glitch(i, t):
    k = k_(i)
    base = (255, 0, 140) if k % 2 == 0 else (0, 200, 255)
    s = int(t / 0.05)
    if azar("gl", s // 3).random() < 0.07:
        return azar("gl2", s, k).choice([BLANCO, NEGRO, (0, 255, 90), base])
    return base


def e_tt_verde_azul(i, t):
    return (0, 255, 110) if k_(i) < 3 else (0, 60, 255)


EFECTOS.update({
    # Chill
    "azul_profundo":   ("Azul profundo", "🧊", "Chill", "Azules, celestes y turquesa respirando", [(0, 40, 255), (0, 150, 255), (0, 200, 200)], e_azul_profundo, 0.25, False),
    "mezcla4":         ("Mezcla de colores", "🎨", "Chill", "Verde, azul, rosado y naranjo girando", MEZCLA4, e_mezcla4, 0.2, False),
    "mezcla4_lenta":   ("Mezcla lenta", "🫶", "Chill", "Verde, azul, rosado y naranjo casi quietos", MEZCLA4, e_mezcla4_lenta, 0.4, False),
    "nubes":           ("Nubes", "☁️", "Chill", "Pasteles flotando muy despacio", [(255, 170, 220), (170, 200, 255), (210, 170, 255)], e_nubes, 0.4, False),
    "respiro":         ("Respiro", "🫁", "Chill", "Todas juntas respiran y cambian de color", [(255, 0, 120), (0, 150, 255), (0, 255, 120)], e_respiro, 0.15, False),
    "menta":           ("Menta", "🌿", "Chill", "Verde menta, celeste y aqua fresquitos", [(0, 255, 160), (0, 200, 255)], e_menta, 0.3, False),
    # Pololo
    "cine":            ("Noche de peli", "🍿", "Pololo", "Luz tenue y cálida, la tele azul", [(255, 90, 20), (0, 20, 120)], e_cine, 1.0, False),
    "champagne":       ("Champagne", "🍾", "Pololo", "Dorado suave con burbujitas de luz", [(255, 150, 40), (255, 230, 170)], e_champagne, 0.15, False),
    "amor":            ("Amor", "💞", "Pololo", "Rosa y morado que se encuentran en el medio", [(255, 0, 120), (150, 0, 255)], e_amor, 0.12, False),
    "atardecer_pololo": ("Atardecer íntimo", "🌄", "Pololo", "Atardecer bajito y cálido", [(255, 60, 30), (255, 0, 90), (180, 0, 160)], e_atardecer_pololo, 0.4, False),
    # Amigos
    "parejas":         ("Parejas", "👯", "Amigos", "1-4, 2-5, 3-6: las opuestas se prenden juntas", MEZCLA4, e_parejas, 0.06, False),
    "ruleta":          ("Ruleta", "🎰", "Amigos", "Gira, frena y cae en una luz… ¿a quién le toca?", [(255, 0, 140), (255, 200, 0), (0, 200, 255)], e_ruleta, 0.05, False),
    "ping_pong":       ("Ping pong", "🏓", "Amigos", "Una luz rebota de la 1 a la 6 y vuelve", MEZCLA4, e_ping_pong, 0.06, False),
    "fiesta_casa":     ("Fiesta en casa", "🏠", "Amigos", "Seis colores saltando de luz en luz", [(255, 0, 140), (0, 200, 255), (255, 200, 0), (0, 255, 90)], e_fiesta_casa, 0.15, False),
    "dos_colores":     ("Persecución", "🏃", "Amigos", "Rosa y celeste se persiguen y chocan", [(255, 0, 140), (0, 220, 255)], e_dos_colores, 0.05, False),
    # Atardecer
    "atardecer_lento": ("Atardecer lento", "🐢", "Atardecer", "La ola del atardecer, muy suave", ATARDECER, e_atardecer_lento, 0.3, False),
    "atardecer_rapido": ("Atardecer rápido", "💨", "Atardecer", "La ola del atardecer, rapidito", ATARDECER, e_atardecer_rapido, 0.1, False),
    "puesta_sol":      ("Puesta de sol", "🌇", "Atardecer", "Un atardecer completo que llega a la noche", [NARANJO, (255, 40, 90), (150, 0, 200), (20, 0, 90)], e_puesta_sol, 0.4, False),
    "atardecer_respira": ("Atardecer respirando", "😮‍💨", "Atardecer", "Degradado fijo que sube y baja", ATARDECER, e_atardecer_respira, 0.15, False),
    "atardecer_pares": ("Atardecer en parejas", "🌅", "Atardecer", "Parejas opuestas se encienden en naranjo, rosa y morado", ATARDECER, e_atardecer_pares, 0.1, False),
    # Fiesta
    "espejo":          ("Espejo", "🪞", "Fiesta", "Las opuestas flashean juntas en secuencia", [ROJO, MAGENTA, CELESTE], e_espejo, 0.04, False),
    "explosion":       ("Explosión", "💥", "Fiesta", "Nace en la 1 y explota hacia los dos lados", [BLANCO, MAGENTA, DORADO], e_explosion, 0.04, False),
    "rayos":           ("Rayos", "⚡", "Fiesta", "Flashes blancos saltando por todos lados", [BLANCO, (80, 80, 120)], e_rayos, 0.04, False),
    "gemelas":         ("Gemelas", "♊", "Fiesta", "La 2 y la 5 juntas, la 1 y la 4, la 3 y la 6… cada vez más rápido", [MAGENTA, CELESTE, BLANCO], e_gemelas, 0.04, False),
    "tren":            ("Tren de luces", "🚄", "Fiesta", "Tres luces corren juntas cambiando de color", MEZCLA4, e_tren, 0.05, False),
    "policia_fiesta":  ("Sirena", "🚨", "Fiesta", "Rojo de un lado, azul del otro, rapidísimo", [ROJO, AZUL], e_policia_fiesta, 0.04, False),
    # Disco
    "club_rojo":       ("Club rojo", "🟥", "Disco", "Todo rojo golpeando en grupos", [ROJO, (60, 0, 0)], e_club_rojo, 0.05, False),
    "bloques":         ("Bloques", "🧱", "Disco", "Mitades que se turnan y cambian de color", [MAGENTA, CELESTE, DORADO], e_bloques, 0.05, False),
    "chispas":         ("Chispas", "🎆", "Disco", "Colores que giran con chispazos blancos", [BLANCO, (255, 0, 140), (0, 150, 255)], e_chispas, 0.05, False),
    # Música
    "m_pares":         ("Parejas al ritmo", "👯", "Con la música", "Cada golpe prende una pareja opuesta", MEZCLA4, e_m_pares, 0.04, True),
    "m_gemelas":       ("Gemelas al ritmo", "♊", "Con la música", "2-5, 1-4, 3-6 con cada golpe", [MAGENTA, CELESTE, BLANCO], e_m_gemelas, 0.04, True),
    "m_explosion":     ("Explosión al ritmo", "💥", "Con la música", "Cada golpe explota desde la luz 1", [BLANCO, MAGENTA, CELESTE], e_m_explosion, 0.04, True),
    "m_estrobo":       ("Estrobo al ritmo", "📸", "Con la música", "Flash blanco justo en cada golpe", [BLANCO, MAGENTA], e_m_estrobo, 0.03, True),
    "m_paso":          ("Paso a paso", "👣", "Con la música", "Cada golpe avanza una luz", [(255, 0, 80), (0, 200, 255)], e_m_paso, 0.04, True),
    "m_bajo":          ("Bajo", "🔊", "Con la música", "Azul en silencio, rosa cuando pega el bajo", [(0, 40, 255), (255, 0, 140)], e_m_bajo, 0.04, True),
    "m_mitades":       ("Mitades al ritmo", "🌓", "Con la música", "Las mitades se turnan con cada golpe", [(255, 0, 140), (0, 200, 255), (255, 60, 0)], e_m_mitades, 0.04, True),
    "m_tren":          ("Tren al ritmo", "🚄", "Con la música", "Tres luces avanzan con cada golpe", MEZCLA4, e_m_tren, 0.04, True),
    "m_mezcla4":       ("Mezcla al ritmo", "🎨", "Con la música", "Verde, azul, rosado y naranjo saltando con el bajo", MEZCLA4, e_m_mezcla4, 0.04, True),
    "m_atardecer":     ("Atardecer al ritmo", "🌅", "Con la música", "Colores del atardecer latiendo con el bajo", ATARDECER, e_m_atardecer, 0.05, True),
    # Para grabar
    "tt_mezcla4":      ("Cuatro colores", "🎨", "Para grabar", "Verde, azul, rosado y naranjo fijos", MEZCLA4, e_tt_mezcla4, 1.0, False),
    "tt_sunset_mov":   ("Sunset en movimiento", "🎞️", "Para grabar", "Atardecer que se mueve suavecito", ATARDECER, e_tt_sunset_mov, 0.3, False),
    "tt_neon_lento":   ("Neón suave", "🌐", "Para grabar", "Magenta y celeste girando muy lento", [MAGENTA, CELESTE], e_tt_neon_lento, 0.3, False),
    "tt_glitch":       ("Glitch", "📺", "Para grabar", "Rosa y celeste con fallas tipo glitch", [(255, 0, 140), (0, 200, 255), BLANCO], e_tt_glitch, 0.05, False),
    "tt_azul_naranjo": ("Azul + Naranjo", "🔵", "Para grabar", "Alternadas, contraste cinematográfico", [(0, 60, 255), (255, 90, 0)], e_tt_azul_naranjo, 1.0, False),
    "tt_verde_azul":   ("Verde + Azul", "🟢", "Para grabar", "Mitad verde, mitad azul", [(0, 255, 110), (0, 60, 255)], e_tt_verde_azul, 1.0, False),
    "tt_rosa":         ("Todo rosa", "🩷", "Para grabar", "Rosa intenso en todas", [(255, 0, 130)], e_tt_rosa, 1.0, False),
    "tt_morado":       ("Todo morado", "🟣", "Para grabar", "Morado intenso en todas", [(130, 0, 255)], e_tt_morado, 1.0, False),
})


# ======================================================================
#  MI PIEZA: tiernos y tranquilos, para el día a día
# ======================================================================
def e_p_atardecer(i, t):
    """Atardecer suave que casi no se mueve."""
    return mezcla(-t / 90 + (0.4 if i == TV else k_(i) / N * 0.8), [(255, 110, 30), (255, 60, 90), (190, 40, 170), (255, 90, 60)])


def e_p_cielo_noche(i, t):
    """Azul y morado de noche con estrellitas que se prenden despacito."""
    k = k_(i)
    base = mezcla(t / 100 + k * 0.1, [(10, 10, 90), (40, 0, 110), (0, 30, 120)])
    ciclo = int((t + k * 3.1) / 9)
    f = ((t + k * 3.1) % 9) / 9
    if azar("estrella", ciclo, k).random() < 0.35:
        return entre(base, (190, 190, 255), math.sin(math.pi * f) ** 2 * 0.8)
    return base


def e_p_luna(i, t):
    return escala(mezcla(t / 120 + k_(i) * 0.08, [(150, 170, 255), (120, 110, 255), (170, 150, 255)]), 0.55 + 0.1 * onda(t, 20, k_(i)))


def e_p_peli(i, t):
    """Para ver películas: las luces muy tenues y cálidas, la tele morada suave."""
    if i == TV:
        return (90, 0, 160)
    return (90, 30, 50) if k_(i) % 2 else (110, 40, 10)


def e_p_rosado(i, t):
    return mezcla(t / 80 + k_(i) * 0.1, [(255, 120, 150), (255, 150, 120), (255, 100, 180)])


def e_p_lavanda(i, t):
    return mezcla(t / 90 + k_(i) * 0.1, [(180, 130, 255), (210, 150, 255), (150, 120, 255), (230, 160, 240)])


def e_p_durazno(i, t):
    return escala(mezcla(t / 80 + k_(i) * 0.1, [(255, 130, 80), (255, 100, 100), (255, 150, 90)]), 0.8)


def e_p_crepusculo(i, t):
    return mezcla(-t / 60 + (0.5 if i == TV else k_(i) / N), [(120, 0, 200), (40, 40, 220), (220, 40, 150)])


def e_p_luciernagas(i, t):
    k = k_(i)
    base = (0, 25, 30)
    ciclo = int((t + k * 2.3) / 5)
    f = ((t + k * 2.3) % 5) / 5
    if azar("luci", ciclo, k).random() < 0.5:
        return entre(base, (255, 210, 60), math.sin(math.pi * f) ** 3)
    return base


def e_p_hora_azul(i, t):
    return mezcla(t / 70 + k_(i) * 0.12, [(0, 50, 200), (40, 70, 230), (200, 90, 170), (0, 50, 200)])


def e_p_sal(i, t):
    """Como una lámpara de sal: naranjo rosado que respira lento."""
    return escala(entre((255, 70, 20), (255, 90, 70), onda(t, 30, k_(i))), 0.45 + 0.2 * math.sin(t * 2 * math.pi / 12))


def e_p_buenas_noches(i, t):
    """Atardecer que se va apagando solito en 30 minutos (para dormirse)."""
    f = min(1.0, t / 1800)
    c = mezcla(k_(i) / N * 0.6 + f * 0.5, [(255, 100, 30), (255, 40, 100), (110, 0, 180), (20, 0, 80)])
    return escala(c, (1 - f) ** 1.5 * 0.8)


def e_p_arcoiris_pastel(i, t):
    return hsv(t / 90 + k_(i) / 6, 0.45, 1.0)


def e_p_despertar(i, t):
    """Amanecer: de oscuro a cálido y luminoso en 15 minutos."""
    f = min(1.0, t / 900)
    c = mezcla(0.6 - f * 0.6 + k_(i) * 0.01, [(255, 200, 120), (255, 120, 40), (200, 40, 80), (40, 0, 80)])
    return escala(c, 0.05 + 0.95 * f)


EFECTOS.update({
    "p_atardecer":     ("Atardecer en la pieza", "🌅", "Mi pieza", "Naranjo, rosa y lila casi quietos", [(255, 110, 30), (255, 60, 90), (190, 40, 170)], e_p_atardecer, 0.5, False),
    "p_cielo_noche":   ("Cielo de noche", "🌌", "Mi pieza", "Azul y morado con estrellitas suaves", [(10, 10, 90), (40, 0, 110), (190, 190, 255)], e_p_cielo_noche, 0.2, False),
    "p_peli":          ("Ver películas", "🎬", "Mi pieza", "Luces tenues y cálidas, la tele morada", [(110, 40, 10), (90, 30, 50), (90, 0, 160)], e_p_peli, 1.0, False),
    "p_rosado":        ("Rosado tierno", "🌸", "Mi pieza", "Rosados y durazno suavecitos", [(255, 120, 150), (255, 150, 120)], e_p_rosado, 0.5, False),
    "p_lavanda":       ("Lavanda", "💐", "Mi pieza", "Lilas y lavanda tranquilos", [(180, 130, 255), (230, 160, 240)], e_p_lavanda, 0.5, False),
    "p_durazno":       ("Durazno", "🍑", "Mi pieza", "Cálido y acogedor", [(255, 130, 80), (255, 100, 100)], e_p_durazno, 0.5, False),
    "p_crepusculo":    ("Crepúsculo", "🌆", "Mi pieza", "Morado, azul y rosa girando lento", [(120, 0, 200), (40, 40, 220), (220, 40, 150)], e_p_crepusculo, 0.3, False),
    "p_hora_azul":     ("Hora azul", "🫐", "Mi pieza", "El azul justo después del atardecer", [(0, 50, 200), (200, 90, 170)], e_p_hora_azul, 0.4, False),
    "p_luna":          ("Luz de luna", "🌙", "Mi pieza", "Blanco azulado y lila muy suave", [(150, 170, 255), (120, 110, 255)], e_p_luna, 0.5, False),
    "p_luciernagas":   ("Luciérnagas", "✨", "Mi pieza", "Lucecitas amarillas que aparecen y se van", [(0, 25, 30), (255, 210, 60)], e_p_luciernagas, 0.15, False),
    "p_sal":           ("Lámpara de sal", "🧂", "Mi pieza", "Naranjo rosado que respira lento", [(255, 70, 20), (255, 90, 70)], e_p_sal, 0.25, False),
    "p_pastel":        ("Arcoíris pastel", "🦄", "Mi pieza", "Todos los colores, pero suaves", [(255, 140, 140), (140, 255, 170), (140, 170, 255)], e_p_arcoiris_pastel, 0.4, False),
    "p_buenas_noches": ("Buenas noches", "😴", "Mi pieza", "Atardecer que se apaga solo en 30 minutos", [(255, 100, 30), (110, 0, 180), (20, 0, 80)], e_p_buenas_noches, 1.0, False),
    "p_despertar":     ("Despertar", "☀️", "Mi pieza", "Amanecer que se enciende en 15 minutos", [(40, 0, 80), (255, 120, 40), (255, 200, 120)], e_p_despertar, 1.0, False),
})


# ======================================================================
#  INVENTADOS: paletas × movimientos suaves (todos tranquilos)
# ======================================================================
def ruido(semilla, x):
    """Número 0..1 que cambia suavecito con x."""
    i = math.floor(x)
    a, b = azar(semilla, i).random(), azar(semilla, i + 1).random()
    return a + (b - a) * suave(x - i)


PALETAS = {
    "Atardeceres suaves": [
        ("Santorini al atardecer", "🌇", [(255, 120, 40), (255, 70, 90), (200, 50, 160)]),
        ("Durazno y lila", "🍑", [(255, 140, 90), (230, 110, 170), (170, 110, 255)]),
        ("Mango", "🥭", [(255, 150, 20), (255, 100, 40), (255, 190, 60)]),
        ("Cielo en llamas", "🔥", [(255, 60, 20), (255, 30, 80), (150, 0, 120)]),
        ("Oro rosa", "🌷", [(255, 150, 90), (255, 110, 130), (220, 120, 160)]),
        ("Fin de verano", "🌞", [(255, 140, 0), (255, 90, 60), (120, 40, 200)]),
        ("Desierto florido", "🌵", [(255, 90, 20), (220, 40, 90), (110, 20, 140)]),
        ("Pomelo", "🍊", [(255, 100, 80), (255, 160, 100), (255, 80, 120)]),
    ],
    "Noches tranquilas": [
        ("Medianoche", "🌑", [(10, 10, 90), (40, 0, 120), (0, 40, 140)]),
        ("Aurora austral", "🌌", [(0, 180, 120), (40, 60, 200), (140, 0, 200)]),
        ("Nebulosa", "🔮", [(90, 0, 160), (200, 0, 140), (20, 20, 120)]),
        ("Neón suave", "💜", [(200, 0, 120), (70, 0, 220), (0, 100, 220)]),
        ("Luna lila", "🌙", [(150, 130, 255), (110, 90, 220), (190, 160, 255)]),
        ("Tormenta lejana", "⛈️", [(20, 20, 100), (70, 40, 150), (10, 70, 130)]),
        ("Galaxia rosa", "🪐", [(150, 20, 180), (255, 60, 160), (40, 10, 120)]),
        ("Azul profundo", "🌊", [(0, 20, 120), (0, 60, 180), (30, 0, 150)]),
    ],
    "Pastel": [
        ("Algodón de azúcar", "🍭", [(255, 150, 200), (160, 180, 255), (255, 180, 220)]),
        ("Heladería", "🍨", [(255, 180, 150), (170, 255, 200), (200, 170, 255)]),
        ("Sirena", "🧜", [(120, 255, 220), (150, 150, 255), (255, 150, 220)]),
        ("Lavanda y menta", "🌿", [(190, 150, 255), (150, 255, 200), (220, 180, 255)]),
        ("Nube rosa", "☁️", [(255, 170, 200), (255, 200, 210), (240, 150, 220)]),
        ("Melón", "🍈", [(255, 170, 120), (160, 255, 150), (255, 200, 140)]),
        ("Duraznito", "🍑", [(255, 170, 130), (255, 140, 150), (255, 200, 160)]),
        ("Unicornio", "🦄", [(255, 150, 220), (150, 200, 255), (200, 150, 255), (150, 255, 220)]),
    ],
    "Océano y bosque": [
        ("Laguna", "🏝️", [(0, 180, 200), (0, 100, 220), (0, 220, 160)]),
        ("Bosque", "🌲", [(20, 140, 40), (80, 200, 60), (0, 100, 80)]),
        ("Musgo y oro", "🍃", [(60, 140, 20), (200, 160, 20), (30, 110, 40)]),
        ("Isla de Pascua", "🗿", [(0, 160, 255), (0, 220, 180), (255, 140, 60)]),
        ("Bioluminiscencia", "🪼", [(0, 40, 90), (0, 200, 255), (0, 255, 180)]),
        ("Jardín", "🌼", [(255, 100, 150), (80, 200, 80), (255, 180, 60)]),
        ("Lago del sur", "🏔️", [(0, 90, 160), (40, 160, 140), (140, 180, 255)]),
        ("Selva", "🦜", [(0, 120, 60), (0, 200, 120), (160, 220, 0)]),
    ],
    "Cálido y acogedor": [
        ("Chimenea", "🪵", [(255, 80, 0), (255, 40, 0), (255, 130, 20)]),
        ("Vela", "🕯️", [(255, 120, 30), (255, 90, 10), (255, 150, 50)]),
        ("Canela", "🥐", [(220, 90, 30), (255, 130, 60), (180, 60, 40)]),
        ("Té chai", "🍵", [(230, 120, 60), (200, 90, 70), (255, 160, 90)]),
        ("Ámbar", "🧡", [(255, 110, 0), (255, 150, 30), (230, 80, 10)]),
        ("Miel", "🍯", [(255, 170, 20), (255, 130, 0), (255, 200, 80)]),
        ("Otoño", "🍂", [(255, 90, 0), (200, 40, 20), (255, 160, 0)]),
        ("Cobre", "🪙", [(230, 100, 50), (180, 70, 60), (255, 140, 80)]),
    ],
}

SUB_INVENTADOS = {
    "Atardeceres suaves": "Naranjos, rosas y lilas que se mueven lento",
    "Noches tranquilas": "Azules y morados para la noche",
    "Pastel": "Colores suavecitos y tiernos",
    "Océano y bosque": "Verdes y turquesas relajantes",
    "Cálido y acogedor": "Como una velita o una chimenea",
}

MOVIMIENTOS = [
    # (sufijo, descripción, fábrica)
    ("Ola", "Los colores giran por el círculo, lento"),
    ("Respira", "Cada luz con su color, respirando suave"),
    ("Deriva", "Cada luz va cambiando de color a su ritmo"),
    ("Destellos", "De vez en cuando una luz brilla un poquito más"),
    ("Marea", "Una mitad y la otra se van turnando los colores"),
    ("Quieto", "Casi inmóvil, cambia tan lento que ni se nota"),
]


def hacer_efecto(nombre, pal, mov):
    luminoso = max(pal, key=sum)
    sem = nombre

    if mov == "Ola":
        def f(i, t):
            return mezcla(-t / 75 + (0.5 if i == TV else k_(i) / N), pal)
    elif mov == "Respira":
        def f(i, t):
            k = k_(i)
            return escala(mezcla(k / N + t / 400, pal), 0.62 + 0.38 * (0.5 + 0.5 * math.sin(2 * math.pi * t / 14 - k * 0.5)))
    elif mov == "Deriva":
        def f(i, t):
            return mezcla(ruido((sem, k_(i)), t / 18) * 1.5, pal)
    elif mov == "Destellos":
        def f(i, t):
            k = k_(i)
            base = mezcla(t / 150 + k / N, pal)
            ciclo, fr = divmod(t + k * 2.7, 8)
            if azar(sem, int(ciclo), k).random() < 0.3:
                brillo = entre(luminoso, (255, 255, 255), 0.25)
                return entre(base, brillo, math.sin(math.pi * fr / 8) ** 2 * 0.7)
            return escala(base, 0.85)
    elif mov == "Marea":
        def f(i, t):
            mitad = 0 if k_(i) < 3 else 0.5
            return mezcla(t / 80 + mitad + 0.08 * math.sin(k_(i)), pal)
    else:  # Quieto
        def f(i, t):
            return mezcla(t / 600 + k_(i) * 0.07, pal)
    return f


def e_sorprendeme(i, t):
    """Inventa una paleta nueva cada 2,5 minutos y se pasa a ella suavecito. Nunca se repite."""
    def paleta(n):
        r = azar("sorpresa", n)
        h = r.random()
        return [hsv(h + r.uniform(-0.12, 0.12), r.uniform(0.55, 0.95), r.uniform(0.75, 1.0)) for _ in range(3)]
    n, fr = divmod(t, 150)
    pos = -t / 80 + (0.5 if i == TV else k_(i) / N)
    a = mezcla(pos, paleta(int(n)))
    b = mezcla(pos, paleta(int(n) + 1))
    return entre(a, b, suave((fr - 125) / 25))


_inventados = {"p_sorpresa": ("Sorpréndeme", "🎲", "Mi pieza", "Inventa colores nuevos cada 2 minutos, infinitos",
                              [(255, 120, 150), (120, 160, 255), (150, 255, 180)], e_sorprendeme, 0.3, False)}
for _grupo, _lista in PALETAS.items():
    for _suf, _desc in MOVIMIENTOS:
        for _n, (_nom, _em, _pal) in enumerate(_lista):
            _clave = f"inv_{list(PALETAS).index(_grupo)}_{_n}_{_suf.lower()}"
            _inventados[_clave] = (f"{_nom} · {_suf}", _em, _grupo, _desc, _pal,
                                   hacer_efecto(_nom + _suf, _pal, _suf), 0.3, False)
EFECTOS.update(_inventados)


# ---------- acentos de luz blanca, muy rara vez y despacito ----------
def _evento(sem, t, cada, dur, prob=1.0):
    """Segundos desde que empezó el evento en curso, o None. Pasa ~1 vez cada `cada` s."""
    n = int(t // cada)
    r = azar(sem, "ev", n)
    if r.random() > prob:
        return None
    inicio = n * cada + r.uniform(0, cada - dur)
    return t - inicio if 0 <= t - inicio <= dur else None


def _campana(x, centro, ancho):
    return math.exp(-((x - centro) / ancho) ** 2)


def _base_de(nombre):
    for _l in PALETAS.values():
        for _nom, _em, _pal in _l:
            if _nom == nombre:
                return _pal
    raise KeyError(nombre)


_PAL_TORM, _PAL_AZUL = _base_de("Tormenta lejana"), _base_de("Azul profundo")
_PAL_MEDIA, _PAL_CHIM = _base_de("Medianoche"), _base_de("Chimenea")
_base_torm = hacer_efecto("Tormenta lejanaOla", _PAL_TORM, "Ola")
_base_azul = hacer_efecto("Azul profundoOla", _PAL_AZUL, "Ola")
_base_media = hacer_efecto("MedianocheOla", _PAL_MEDIA, "Ola")
_base_chim = hacer_efecto("ChimeneaDeriva", _PAL_CHIM, "Deriva")
BLANCO_LUNA = (200, 210, 255)


def e_relampago(i, t):
    """Tormenta lejana: un destello blanco fuerte que salta 1 → 4 → 6 → 3 → 5."""
    c = _base_torm(i, t)
    e = _evento("relampago", t, 55, 11, 0.7)
    if e is None:
        return c
    k = k_(i)
    f = 0.0
    for paso, luz in enumerate((0, 3, 5, 2, 4)):
        if k == luz:
            x = e - paso * 1.7
            if 0 <= x <= 2.0:
                f = max(f, math.sin(math.pi * x / 2.0) ** 2)
    return entre(c, (235, 240, 255), f * 0.92)


def e_ola_luz(i, t):
    """Azul profundo: una luz blanca suave que recorre de la 1 a la 6."""
    c = _base_azul(i, t)
    e = _evento("ola_luz", t, 45, 9)
    if e is None:
        return c
    return entre(c, BLANCO_LUNA, _campana(e, 1.2 + k_(i) * 1.1, 0.9) * 0.6)


def e_fugaz(i, t):
    """Medianoche: una estrella fugaz blanca que cruza de la 6 a la 1."""
    c = _base_media(i, t)
    e = _evento("fugaz", t, 70, 5, 0.8)
    if e is None:
        return c
    return entre(c, BLANCO_LUNA, _campana(e, 0.8 + (5 - k_(i)) * 0.45, 0.4) * 0.55)


def e_chispa(i, t):
    """Chimenea: de vez en cuando una luz suelta una chispa amarilla suavecita."""
    c = _base_chim(i, t)
    e = _evento("chispa", t, 20, 2.5, 0.8)
    if e is None or k_(i) != azar("chispa", "luz", int(t // 20)).randrange(6):
        return c
    return entre(c, (255, 200, 80), math.sin(math.pi * e / 2.5) ** 2 * 0.6)


_ACENTOS = {
    "Noches tranquilas": {
        "acc_relampago": ("Tormenta lejana · Relámpago", "⛈️", "Noches tranquilas", "Muy rara vez, un destello blanco salta 1 → 4 → 6 → 3 → 5", _PAL_TORM + [BLANCO_LUNA], e_relampago, 0.2, False),
        "acc_ola_luz": ("Azul profundo · Ola de luz", "🌊", "Noches tranquilas", "Cada tanto, una luz blanca recorre despacito de la 1 a la 6", _PAL_AZUL + [BLANCO_LUNA], e_ola_luz, 0.2, False),
        "acc_fugaz": ("Medianoche · Estrella fugaz", "🌠", "Noches tranquilas", "Rara vez, una estrella blanca cruza de la 6 a la 1", _PAL_MEDIA + [BLANCO_LUNA], e_fugaz, 0.15, False),
    },
    "Cálido y acogedor": {
        "acc_chispa": ("Chimenea · Chispas", "🪵", "Cálido y acogedor", "Fuego suave que de vez en cuando suelta una chispita", _PAL_CHIM + [(255, 200, 80)], e_chispa, 0.2, False),
    },
}
# los pongo primero en su sección
_orden = {}
for _k, _v in EFECTOS.items():
    if _v[2] in _ACENTOS and not any(_v[2] == _x[2] for _x in _orden.values() if _x[2] == _v[2]):
        _orden.update(_ACENTOS[_v[2]])
    _orden[_k] = _v
EFECTOS.clear()
EFECTOS.update(_orden)


# ======================================================================
#  BRÍGIDO: efectos fuertes
# ======================================================================
B = (255, 255, 255)
R, A, V, M, AM, CI, NAR = (255, 0, 0), (0, 40, 255), (0, 255, 40), (255, 0, 200), (255, 200, 0), (0, 230, 255), (255, 90, 0)


def _k(i):
    return k_(i)


def b_estrobo_blanco(i, t):
    # ráfagas de estrobo: 1,5 s de flashes rápidos y 0,5 s de negro
    f = t % 2.0
    return B if f < 1.5 and int(t * 16) % 2 == 0 else NEGRO


def b_estrobo_color(i, t):
    n = int(t * 10)
    if n % 2:
        return NEGRO
    return hsv(azar("estc", n // 2).random())


def b_policia(i, t):
    lado = _k(i) < 3
    fase = int(t * 2) % 2  # medio segundo por lado
    if lado != (fase == 0):
        return NEGRO
    sub = (t * 2) % 1
    flash = (sub < 0.15) or (0.25 < sub < 0.4)
    return (R if lado else A) if flash else NEGRO


def b_persecucion(i, t):
    pos = (t * 9) % N
    d = (pos - _k(i)) % N
    return escala(R, max(0, 1 - d / 1.6)) if d < 1.6 else NEGRO


def b_doble(i, t):
    k = _k(i)
    d1, d2 = (t * 7 - k) % N, (-t * 7 - k) % N
    a = max(0, 1 - d1 / 1.3)
    b = max(0, 1 - ((k - (-t * 7)) % N) / 1.3)
    return tuple(min(255, int(x)) for x in (255 * a, 40 * b, 120 * a + 255 * b))


def b_pingpong(i, t):
    x = (t * 6) % 10
    pos = x if x < 5 else 10 - x
    return entre(NEGRO, CI, max(0, 1 - abs(_k(i) - pos) * 1.2))


def b_explosion(i, t):
    f = t % 2.2
    n = int(t // 2.2)
    color = hsv(azar("expl", n).random())
    if f < 0.12:
        return B
    return escala(entre(B, color, f / 0.5), max(0, 1 - (f - 0.12) / 1.8) ** 1.4)


def b_tormenta(i, t):
    base = (5, 5, 40)
    n = int(t * 8)
    r = azar("tormF", n)
    if r.random() < 0.18 and r.randrange(6) == _k(i) or (r.random() < 0.04):
        return B
    return base


def b_ruleta(i, t):
    ciclo, f = divmod(t, 6)
    elegida = azar("rul", int(ciclo)).randrange(N)
    if f < 4:
        # gira cada vez más lento
        vueltas = 4 * f - 0.35 * f * f
        pos = int(vueltas * 3) % N
        return M if _k(i) == pos else NEGRO
    return (B if int(f * 10) % 2 else M) if _k(i) == elegida else NEGRO


def b_cruzado(i, t):
    par = int(t * 5) % 3
    on = int(t * 10) % 2 == 0
    return (AM if par == 0 else M if par == 1 else CI) if on and _k(i) % 3 == par else NEGRO


def b_sirena(i, t):
    pos = (t * 3) % N
    d = min((pos - _k(i)) % N, (_k(i) - pos) % N)
    return escala(R, max(0.05, 1 - d / 1.5))


def b_caos_rgb(i, t):
    n = int(t * 8)
    return (R, V, A, B, NEGRO)[azar("rgb", n, _k(i)).randrange(5)]


def b_fuego(i, t):
    r = azar("fuego", int(t * 12), _k(i)).random()
    return entre((255, 30, 0), (255, 170, 0), r) if r > 0.1 else (120, 10, 0)


def b_acido(i, t):
    n = int(t * 12)
    if n % 3 == 2:
        return NEGRO
    return V if (n + _k(i)) % 2 else M


def b_cuenta(i, t):
    f = t % 7
    if f < 6:
        return R if _k(i) >= int(f) else NEGRO
    return B if int(f * 14) % 2 else NEGRO


def b_laser(i, t):
    pos = (t * 14) % N
    d = (pos - _k(i)) % N
    return entre(NEGRO, (180, 255, 255), max(0, 1 - d / 2.5)) if d < 2.5 else NEGRO


def b_bomba(i, t):
    f = t % 5
    if f < 4:
        rate = 2 + f * 3
        return R if (f * rate) % 1 < 0.35 else NEGRO
    return escala(B, 1 - (f - 4))


def b_corazon(i, t):
    f = (t * 1.6) % 1
    v = max(0, 1 - f / 0.15) if f < 0.15 else (max(0, 1 - (f - 0.25) / 0.2) if 0.25 < f < 0.45 else 0)
    return escala((255, 0, 60), v)


def b_tsunami(i, t):
    f = (t / 3) % 1
    frente = f * (N + 3)
    d = frente - _k(i)
    if 0 <= d < 1:
        return B
    if 1 <= d < 4:
        return escala(A, 1 - (d - 1) / 3)
    return (0, 0, 20)


def b_glitch(i, t):
    n = int(t * 15)
    r = azar("glitch", n, _k(i))
    if r.random() < 0.08:
        return (B, V, M, CI)[r.randrange(4)]
    return (90, 0, 255)


def b_drop(i, t):
    """Sube la tensión 8 s y explota 4 s."""
    f = t % 12
    if f < 8:
        rate = 1 + f
        return escala((150, 0, 255), 0.25 + 0.75 * ((f * rate) % 1 < 0.3))
    n = int(t * 10)
    return (hsv(azar("drop", n, _k(i)).random()) if n % 2 else B)


# Combinaciones fuertes: paleta × movimiento
PALETAS_FUERTES = [
    ("Rojo y negro", "🟥", [(255, 0, 0), (120, 0, 0)]),
    ("Neón", "💗", [(255, 0, 160), (0, 220, 255), (140, 0, 255)]),
    ("Fuego", "🔥", [(255, 40, 0), (255, 140, 0), (255, 220, 0)]),
    ("Hielo", "🧊", [(255, 255, 255), (0, 200, 255), (0, 60, 255)]),
    ("Tóxico", "☢️", [(0, 255, 40), (200, 255, 0), (0, 255, 160)]),
    ("Chile", "🇨🇱", [(255, 0, 0), (255, 255, 255), (0, 40, 255)]),
    ("Vaporwave", "🌴", [(255, 0, 200), (0, 255, 230), (255, 120, 0)]),
    ("Oro y blanco", "👑", [(255, 170, 0), (255, 255, 255)]),
]
MOV_FUERTES = [
    ("Estrobo", "Flashes fuertes intercalando los colores", 0.06),
    ("Persecución", "Una luz corre rapidísimo por el círculo", 0.06),
    ("Choque", "Dos luces chocan en el medio y explotan", 0.06),
    ("Martillo", "Golpes de todas juntas al ritmo de 128", 0.06),
]


def hacer_fuerte(nombre, pal, mov):
    if mov == "Estrobo":
        def f(i, t):
            n = int(t * 12)
            return pal[(n // 2) % len(pal)] if n % 2 == 0 else NEGRO
    elif mov == "Persecución":
        def f(i, t):
            pos = (t * 10) % N
            d = (pos - k_(i)) % N
            c = pal[int(t * 10 / N) % len(pal)]
            return escala(c, 1 - d / 2) if d < 2 else NEGRO
    elif mov == "Choque":
        def f(i, t):
            fr = (t * 1.2) % 1
            k = k_(i)
            if fr < 0.6:  # vienen de 1 y 6 hacia el centro
                p = fr / 0.6 * 2.5
                return pal[0] if abs(k - p) < 0.6 or abs((5 - k) - p) < 0.6 else NEGRO
            return escala(B if fr < 0.68 else pal[-1], 1 - (fr - 0.6) / 0.4)
    else:  # Martillo
        def f(i, t):
            beat = t * 128 / 60
            n, fr = int(beat), beat % 1
            return escala(pal[n % len(pal)], max(0, 1 - fr * 2.2))
    return f


_br = {
    "b_estrobo": ("Estrobo blanco", "⚡", "Brígido", "Ráfagas de flashes blancos a todo", [B, (60, 60, 60)], b_estrobo_blanco, 0.05, False),
    "b_estrobo_c": ("Estrobo de colores", "🌈", "Brígido", "Flashes rapidísimos, cada uno de otro color", [R, V, A, M], b_estrobo_color, 0.05, False),
    "b_drop": ("El drop", "💣", "Brígido", "Sube la tensión 8 segundos y explota", [(150, 0, 255), B, M], b_drop, 0.05, False),
    "b_policia": ("Policía", "🚨", "Brígido", "Rojo y azul con doble destello", [R, A], b_policia, 0.05, False),
    "b_explosion": ("Explosión", "💥", "Brígido", "Estallido blanco que se apaga en un color", [B, (255, 120, 0), M], b_explosion, 0.05, False),
    "b_persecucion": ("Persecución roja", "🏎️", "Brígido", "Una luz roja corre a mil por el círculo", [R, NEGRO], b_persecucion, 0.05, False),
    "b_doble": ("Doble persecución", "🔄", "Brígido", "Dos luces corren en sentido contrario", [(255, 0, 120), (0, 40, 255)], b_doble, 0.05, False),
    "b_laser": ("Láser", "🔫", "Brígido", "Un punto cian rapidísimo con cola", [(180, 255, 255), NEGRO], b_laser, 0.05, False),
    "b_pingpong": ("Ping pong", "🏓", "Brígido", "Rebota de la 1 a la 6 y de vuelta", [CI, NEGRO], b_pingpong, 0.05, False),
    "b_tormenta": ("Tormenta eléctrica", "🌩️", "Brígido", "Rayos blancos de verdad sobre azul oscuro", [(5, 5, 40), B], b_tormenta, 0.05, False),
    "b_ruleta": ("Ruleta", "🎰", "Brígido", "Gira, frena y la ganadora parpadea", [M, B], b_ruleta, 0.05, False),
    "b_cruzado": ("Rayos cruzados", "✖️", "Brígido", "Las parejas de enfrente se prenden en secuencia", [AM, M, CI], b_cruzado, 0.05, False),
    "b_sirena": ("Sirena", "🔴", "Brígido", "Rojo girando como baliza", [R, (60, 0, 0)], b_sirena, 0.05, False),
    "b_caos": ("Caos RGB", "🎲", "Brígido", "Rojo, verde, azul y blanco al azar", [R, V, A, B], b_caos_rgb, 0.05, False),
    "b_fuego": ("Incendio", "🔥", "Brígido", "Fuego intenso que parpadea", [(255, 30, 0), (255, 170, 0)], b_fuego, 0.05, False),
    "b_acido": ("Ácido", "🧪", "Brígido", "Verde y magenta estroboscópicos", [V, M], b_acido, 0.05, False),
    "b_cuenta": ("Cuenta regresiva", "⏳", "Brígido", "Se apagan de a una y explota en blanco", [R, B], b_cuenta, 0.05, False),
    "b_bomba": ("Bomba", "🧨", "Brígido", "Pitido rojo cada vez más rápido y ¡boom!", [R, B], b_bomba, 0.05, False),
    "b_corazon": ("Corazón a mil", "❤️‍🔥", "Brígido", "Latido doble rojo intenso", [(255, 0, 60), NEGRO], b_corazon, 0.05, False),
    "b_tsunami": ("Tsunami", "🌊", "Brígido", "Una ola blanca barre todo y deja azul", [B, A], b_tsunami, 0.05, False),
    "b_glitch": ("Glitch", "👾", "Brígido", "Morado con fallas de colores al azar", [(90, 0, 255), V, M], b_glitch, 0.05, False),
}
for _mov, _desc, _cuadro in MOV_FUERTES:
    for _n, (_nom, _em, _pal) in enumerate(PALETAS_FUERTES):
        _br[f"bf_{_n}_{_mov[:4].lower()}"] = (f"{_nom} · {_mov}", _em, "Brígido combinado", _desc, _pal,
                                              hacer_fuerte(_nom, _pal, _mov), _cuadro, False)
EFECTOS.update(_br)
SUB_BRIGIDO = {"Brígido": "Fuertes, rápidos y con todo", "Brígido combinado": "Colores fuertes × 4 movimientos"}


# ======================================================================
#  MÁS: vivos, tiernos y disco
# ======================================================================
PALETAS_EXTRA = {
    "Vivos y alegres": [
        ("Tutti frutti", "🍹", [(255, 40, 120), (255, 170, 0), (0, 220, 160), (140, 60, 255)]),
        ("Arcoíris", "🌈", [(255, 0, 0), (255, 140, 0), (255, 230, 0), (0, 220, 60), (0, 120, 255), (160, 0, 255)]),
        ("Caribe", "🏖️", [(0, 220, 255), (255, 120, 60), (0, 255, 170)]),
        ("Flamenco", "💃", [(255, 0, 60), (255, 60, 160), (255, 110, 0)]),
        ("Limonada rosa", "🍋", [(255, 220, 0), (255, 80, 160), (255, 150, 40)]),
        ("Candy", "🍬", [(255, 60, 180), (0, 230, 230), (255, 230, 40)]),
        ("Sandía", "🍉", [(255, 30, 70), (255, 110, 140), (40, 220, 80)]),
        ("Primavera", "🌺", [(255, 80, 150), (120, 230, 60), (255, 200, 40), (170, 90, 255)]),
    ],
    "Tiernos": [
        ("Algodón bebé", "🍼", [(255, 170, 200), (170, 200, 255)]),
        ("Frutilla con crema", "🍓", [(255, 80, 110), (255, 190, 200), (255, 140, 160)]),
        ("Durazno y menta", "🌱", [(255, 160, 120), (140, 255, 200)]),
        ("Lila y celeste", "🎐", [(200, 150, 255), (140, 210, 255)]),
        ("Malvavisco", "☁️", [(255, 200, 220), (230, 200, 255), (255, 220, 200)]),
        ("Osito", "🧸", [(255, 170, 110), (230, 130, 90), (255, 200, 150)]),
        ("Atardecer pastel", "🌤️", [(255, 170, 120), (255, 150, 190), (190, 160, 255)]),
        ("Burbujas", "🫧", [(150, 220, 255), (220, 170, 255), (170, 255, 230)]),
    ],
}
SUB_INVENTADOS.update({"Vivos y alegres": "Colores llenos de vida, que se mueven suave",
                       "Tiernos": "Suavecitos y dulces"})
for _grupo, _lista in PALETAS_EXTRA.items():
    PALETAS[_grupo] = _lista
    for _suf, _desc in MOVIMIENTOS:
        for _n, (_nom, _em, _pal) in enumerate(_lista):
            EFECTOS[f"inv_x{list(PALETAS_EXTRA).index(_grupo)}_{_n}_{_suf.lower()}"] = (
                f"{_nom} · {_suf}", _em, _grupo, _desc, _pal, hacer_efecto(_nom + _suf, _pal, _suf), 0.3, False)

PALETAS_DISCO = [
    ("Studio 54", "🪩", [(255, 190, 40), (255, 255, 255), (255, 0, 170)]),
    ("Miami", "🌴", [(255, 40, 170), (0, 230, 255)]),
    ("Berlín", "🖤", [(255, 0, 0), (255, 255, 255)]),
    ("Electro", "⚡", [(0, 60, 255), (150, 0, 255), (0, 230, 255)]),
    ("Tropical", "🍍", [(255, 120, 0), (255, 0, 140), (0, 230, 100)]),
    ("Arcoíris disco", "🌈", [(255, 0, 0), (255, 200, 0), (0, 220, 60), (0, 120, 255), (200, 0, 255)]),
    ("Barbie", "💖", [(255, 0, 150), (255, 120, 200), (255, 255, 255)]),
    ("Matrix", "💚", [(0, 255, 60), (0, 120, 30), (180, 255, 180)]),
]
MOV_DISCO = [
    ("Bola de espejos", "Destellos que saltan de luz en luz", 0.05),
    ("Pulso", "Todas laten juntas a 120 y cambian de color", 0.05),
    ("Barrido", "El color avanza de a una con cada golpe", 0.05),
    ("Par e impar", "Se turnan las pares y las impares", 0.05),
    ("Escalera", "Se van llenando de la 1 a la 6 y empieza de nuevo", 0.05),
    ("Giro", "Los colores giran rápido sin apagarse", 0.05),
]
BPM = 120


def hacer_disco(nombre, pal, mov):
    if mov == "Bola de espejos":
        def f(i, t):
            n, fr = divmod(t * 6, 1)
            r = azar(nombre, int(n), k_(i))
            base = escala(pal[k_(i) % len(pal)], 0.15)
            if r.random() < 0.3:
                return entre(base, pal[r.randrange(len(pal))], 1 - fr)
            return base
    elif mov == "Pulso":
        def f(i, t):
            b, fr = divmod(t * BPM / 60, 1)
            return escala(pal[int(b) % len(pal)], max(0.08, 1 - fr * 1.5))
    elif mov == "Barrido":
        def f(i, t):
            b = int(t * BPM / 60)
            vuelta, paso = divmod(b, N)
            return pal[(vuelta + (1 if k_(i) <= paso else 0)) % len(pal)]
    elif mov == "Par e impar":
        def f(i, t):
            b, fr = divmod(t * BPM / 60, 1)
            if (k_(i) + int(b)) % 2:
                return escala(pal[(int(b) // 2) % len(pal)], 0.05)
            return escala(pal[(int(b) // 2) % len(pal)], max(0.3, 1 - fr))
    elif mov == "Escalera":
        def f(i, t):
            b = int(t * BPM / 60)
            ciclo, paso = divmod(b, N + 1)
            return pal[ciclo % len(pal)] if k_(i) < paso else NEGRO
    else:  # Giro
        def f(i, t):
            return mezcla(t / 3 + k_(i) / N, pal)
    return f


SUB_BRIGIDO["Disco combinado"] = "Colores de disco × 6 movimientos al ritmo"
for _mov, _desc, _cuadro in MOV_DISCO:
    for _n, (_nom, _em, _pal) in enumerate(PALETAS_DISCO):
        EFECTOS[f"dc_{_n}_{MOV_DISCO.index((_mov, _desc, _cuadro))}"] = (
            f"{_nom} · {_mov}", _em, "Disco combinado", _desc, _pal, hacer_disco(_nom, _pal, _mov), _cuadro, False)


# ---------- 🎨 Crea tu efecto: el usuario elige colores y movimiento ----------
MOV_TRANQUILOS = [m for m, _ in MOVIMIENTOS]
MOVS_MIO = ["Fijo"] + MOV_TRANQUILOS + [m for m, _, _ in MOV_DISCO] + [m for m, _, _ in MOV_FUERTES]
ARCHIVO_MIO = os.path.join(AQUI, "mi_efecto.json")
MIO = {"colores": [(255, 80, 150), (120, 80, 255), (255, 150, 60)], "mov": "Ola", "fn": None, "firma": None}


def _fabricar_mio(colores, mov):
    receta = leer_receta(mov)
    if receta:
        return fabricar_receta(receta, colores)
    if mov == "Fijo" and len(colores) == N:
        return lambda i, t: tuple(colores[k_(i)])
    if mov in CLASE_VIVA:
        return CLASE_VIVA[mov](colores)
    if mov == "Fijo":
        return lambda i, t: mezcla((0.5 if i == TV else k_(i) / N), colores) if len(colores) > 1 else colores[0]
    if mov in MOV_TRANQUILOS:
        return hacer_efecto("mio" + mov, colores, mov)
    if mov in [m for m, _, _ in MOV_DISCO]:
        return hacer_disco("mio", colores, mov)
    return hacer_fuerte("mio", colores, mov)


def poner_mio(colores, mov):
    firma = (tuple(colores), mov)
    if firma != MIO["firma"]:
        receta = leer_receta(mov)
        MIO.update(colores=colores, mov=mov, firma=firma, receta=receta,
                   fn=fabricar_receta(receta, list(colores)) if receta else _fabricar_mio(list(colores), mov))


def leer_mio():
    import json
    try:
        d = json.load(open(ARCHIVO_MIO))
        colores = [tuple(int(x) for x in c) for c in d["colores"]][:8] or MIO["colores"]
        mov = d["mov"] if d.get("mov") in MOVS_MIO or leer_receta(d.get("mov", "")) else "Ola"
    except Exception:
        colores, mov = MIO["colores"], MIO["mov"]
    poner_mio(colores, mov)


def e_mio(i, t):
    if MIO["fn"] is None:
        leer_mio()
    return MIO["fn"](i, t)


EFECTOS["mi_efecto"] = ("Mi efecto", "🎨", "Creado por ti", "Los colores y el movimiento que tú elegiste",
                        [(255, 80, 150), (120, 80, 255)], e_mio, 0.05, False)


# ======================================================================
#  🎧 DJ INTELIGENTE: escucha la canción y elige colores y movimientos
# ======================================================================
# Cada "vibra" es un punto (alegría, energía) con su color. La canción cae entre medio y se mezcla.
VIBRAS = [
    # alegría, energía, tono (0..1), nombre
    (0.12, 0.85, 0.000, "🔴 Intensa"),
    (0.30, 0.95, 0.965, "❤️‍🔥 Fuego"),
    (0.55, 0.95, 0.880, "💖 Eléctrica"),
    (0.85, 0.85, 0.090, "🧡 Fiesta dorada"),
    (0.90, 0.55, 0.140, "💛 Feliz"),
    (0.80, 0.40, 0.460, "💚 Fresca"),
    (0.90, 0.15, 0.930, "💗 Tierna"),
    (0.60, 0.10, 0.770, "🪻 Soñadora"),
    (0.12, 0.15, 0.630, "💙 Melancólica"),
    (0.20, 0.50, 0.760, "💜 Misteriosa"),
    (0.50, 0.55, 0.540, "🩵 Relajada"),
]
VIBRA = {"tono": 0.93, "nombre": "💗 Tierna", "sat": 0.9, "t": 0.0, "ener": 0.3}


def _vibra_actualizar(o, forzado=None):
    ahora = time.time()
    dt = min(0.5, ahora - VIBRA["t"]) if VIBRA["t"] else 0.0
    VIBRA["t"] = ahora
    if o.largo < 0.05:     # silencio: me quedo con el color que había
        return
    al, en = o.vibra()
    if forzado == "tranquila":
        en = min(en, 0.35)
    elif forzado == "fiesta":
        en = max(en, 0.75)
    elif forzado == "buena onda":
        en = min(max(en, 0.4), 0.7)
    sx = sy = 0.0
    mejor, dmin = VIBRAS[0][3], 9.0
    for a, e, h, nom in VIBRAS:
        d = (a - al) ** 2 + (e - en) ** 2
        w = 1.0 / (d + 0.004) ** 2
        sx += w * math.cos(2 * math.pi * h)
        sy += w * math.sin(2 * math.pi * h)
        if d < dmin:
            mejor, dmin = nom, d
    meta = (math.atan2(sy, sx) / (2 * math.pi)) % 1.0
    dif = ((meta - VIBRA["tono"] + 0.5) % 1.0) - 0.5
    VIBRA["tono"] = (VIBRA["tono"] + dif * min(1.0, dt * 0.35)) % 1.0   # cambia de color despacito (~3 s)
    VIBRA["ener"] += (en - VIBRA["ener"]) * min(1.0, dt * 0.5)
    VIBRA["sat"] = 0.62 + 0.38 * min(1.0, VIBRA["ener"] * 1.6)          # tranquila = más pastel
    VIBRA["nombre"] = mejor


def paleta_vibra(variante=0):
    """Colores de la canción: el color principal en varios tonos, que se vea rico y no plano."""
    h, s = VIBRA["tono"], VIBRA["sat"]
    base = hsv(h, s, 1)
    caliente = hsv(h - 0.035, min(1.0, s + 0.1), 1)     # un poquito más cálido
    vecino = hsv(h + 0.07, s, 1)                         # el color del lado
    brillo = hsv(h, s * 0.4, 1)                          # casi blanco, del mismo color (para los golpes)
    profundo = hsv(h + 0.015, 1, 0.55)
    if variante == 1:   # con su color amigo (contraste suave)
        return [base, hsv(h + 0.14, s, 1), caliente, hsv(h + 0.14, s * 0.8, 1), brillo]
    if variante == 2:   # degradado profundo → brillante
        return [base, profundo, caliente, brillo, vecino]
    return [base, caliente, vecino, base, brillo, profundo]


PAL_DJ = {
    "tranquila": [p for g in ("Tiernos", "Atardeceres suaves", "Pastel", "Noches tranquilas") for _, _, p in PALETAS[g]],
    "buena onda": [p for g in ("Vivos y alegres", "Océano y bosque") for _, _, p in PALETAS[g]] + [p for _, _, p in PALETAS_DISCO[:4]],
    "fiesta": [p for _, _, p in PALETAS_DISCO] + [p for _, _, p in PALETAS_FUERTES],
}
ESTILOS_DJ = {
    "tranquila": ["Ola que respira", "Gotas", "Marea", "Abrazo", "Pares que respiran", "Velitas", "Latido", "Respiro al beat"],
    "buena onda": ["Paso a paso", "Parejas", "Ola con pulso", "Riel", "Escalera", "Ecualizador", "Mitades",
                   "Latido", "Compás", "Barrido exacto"],
    "fiesta": ["Flash", "Persecución", "Estrobo de agudos", "Explosión", "Riel ida y vuelta", "Lluvia", "Gemelas",
               "Compás", "Barrido exacto", "Contratiempo"],
}
# sorpresas: pasan rara vez, duran 8 golpes y vuelven al efecto normal
SORPRESAS = {
    "tranquila": ["Pares e impares", "Espejo", "Solista suave", "Cascada"],
    "buena onda": ["Pares e impares", "Espejo", "Opuestas", "Cascada", "Solista", "Ida y vuelta"],
    "fiesta": ["Pares e impares", "Apagón", "Opuestas", "Solista", "Ida y vuelta", "Color total", "Espejo"],
}
PROB_SORPRESA = {"tranquila": 0.12, "buena onda": 0.2, "fiesta": 0.3}
DJ = {"animo": "tranquila", "candidato": "tranquila", "desde": 0.0, "frase": -1, "pal": PAL_DJ["tranquila"][0],
      "estilo": "Ola que respira", "forzado": None, "t": 0.0, "sorpresa": None}


def _dj_actualizar(o, forzado):
    """Una vez por cuadro: decide el ánimo (con calma, para no saltar) y cambia paleta/estilo cada 16 golpes."""
    ahora = time.time()
    if ahora - DJ["t"] < 0.03 and DJ["forzado"] == forzado:
        return
    DJ["t"] = ahora
    an = o.animo()
    if forzado and forzado != "experimental":
        an = forzado
    elif an == "silencio":
        an = DJ["animo"]
    if an != DJ["candidato"]:
        DJ["candidato"], DJ["desde"] = an, ahora
    cambio = DJ["candidato"] != DJ["animo"] and (ahora - DJ["desde"] > 10 or (forzado and forzado != "experimental"))
    if cambio:
        DJ["animo"] = DJ["candidato"]
    loco = forzado == "experimental"
    frase = o.pulso()[0] // (8 if loco else 16)
    if cambio or frase != DJ["frase"] or DJ["forzado"] != forzado:
        DJ["frase"], DJ["forzado"] = frase, forzado
        r = random.Random(f"{frase}-{DJ['animo']}-{int(ahora // 600)}")
        if loco:
            DJ["pal"] = r.choice([p for l in PAL_DJ.values() for p in l])
            DJ["estilo"] = r.choice([e for l in ESTILOS_DJ.values() for e in l])
        else:
            DJ["variante"] = r.choice([0, 0, 1, 2])
            DJ["estilo"] = r.choice(ESTILOS_DJ[DJ["animo"]])
    _vibra_actualizar(o, forzado)
    if not loco:
        DJ["pal"] = paleta_vibra(DJ.get("variante", 0))
    # ¿toca sorpresa en este bloque de 8 golpes?
    bloque = o.pulso()[0] // 8
    r = azar("sorpresa", bloque, DJ["animo"])
    prob = 0.5 if loco else PROB_SORPRESA[DJ["animo"]]
    if bloque > 0 and r.random() < prob:
        DJ["sorpresa"] = r.choice(SORPRESAS["fiesta" if loco else DJ["animo"]])
    else:
        DJ["sorpresa"] = None


def _dj(i, t, forzado=None):
    o = OIDO
    _dj_actualizar(o, forzado)
    pal, est, k = DJ["pal"], DJ["estilo"], k_(i)
    g, dg, beat = o.pulso()
    col = pal[g % len(pal)]
    bpm = 60 / beat
    # drop: estallido blanco que barre del 1 al 6
    dd = time.time() - o.t_drop
    if dd < 1.2 and not forzado == "tranquila":
        frente = dd / 0.12
        if k <= frente < k + 1:
            return BLANCO
        if frente >= k + 1:
            return escala(col, max(0.2, 1 - (frente - k) / 6))
        return NEGRO
    sor = DJ["sorpresa"]
    if sor:
        return _sorpresa(sor, k, g, dg, beat, col, pal, t)
    fase = min(1.0, dg / beat)
    if est == "Latido":  # como un corazón: pum-pum en cada beat
        v = max(0.0, 1 - dg / 0.16) + 0.6 * max(0.0, 1 - abs(dg - 0.22) / 0.12)
        uno = o.compas() == 0
        return entre(escala(col, 0.22 + 0.78 * min(1.0, v)), BLANCO, 0.25 * v if uno else 0)
    if est == "Respiro al beat":  # se va encendiendo justo antes del beat, como tomando aire
        v = fase ** 2.5 if fase > 0.05 else 1 - fase / 0.05
        return escala(mezcla(t / 40 + k / N * 0.3, pal), 0.25 + 0.65 * v)
    if est == "Compás":  # el "1" del compás prende todo; los otros tiempos, las parejas 1y6, 2y5, 3y4
        c = o.compas()
        golpe = max(0.0, 1 - dg / (beat * 0.7))
        if c == 0:
            return entre(escala(col, 0.3 + 0.7 * golpe), pal[-1], golpe * 0.5)
        return escala(pal[c % len(pal)], 0.25 + 0.75 * golpe) if min(k, 5 - k) == c - 1 else escala(pal[0], 0.07)
    if est == "Barrido exacto":  # una luz cruza 1→6 justo en un beat, y vuelve en el siguiente
        pos = fase * 5 if g % 2 == 0 else 5 - fase * 5
        d = abs(pos - k)
        punta = BLANCO if o.compas() == 0 and d < 0.5 else col
        return escala(entre(col, punta, 1 - d), max(0.06, 1 - d / 1.4))
    if est == "Contratiempo":  # en el beat 1-3-5, en el medio del beat 2-4-6 (con otro color)
        medio = (dg + beat / 2) % beat
        if k % 2 == 0:
            return escala(col, max(0.08, 1 - dg / (beat * 0.45)))
        return escala(pal[(g + 2) % len(pal)], max(0.08, 1 - medio / (beat * 0.45)) if dg > beat * 0.4 else 0.08)
    if est == "Pares que respiran":  # 1-3-5 y 2-4-6 se turnan, suavecito
        fase = 0.5 + 0.5 * math.sin(math.pi * (g + min(1.0, dg / beat)) / 2)
        v = fase if k % 2 == 0 else 1 - fase
        return escala(mezcla(t / 30 + k / N, pal), 0.25 + 0.6 * v * (0.5 + 0.5 * o.lenta))
    if est == "Velitas":
        r = azar("vel", int(t * 6), k).random()
        return escala(mezcla(k / N + t / 60, pal), 0.35 + 0.25 * r + 0.3 * o.lenta)
    if est == "Escalera":
        return pal[(g // (N + 1)) % len(pal)] if k < g % (N + 1) else escala(pal[0], 0.05)
    if est == "Ecualizador":
        return mezcla(k / N, pal) if k < o.energia * N + 0.3 else NEGRO
    if est == "Mitades":
        lado = (k < 3) == (g % 2 == 0)
        return escala(col, 0.3 + 0.7 * max(0.0, 1 - dg / beat)) if lado else escala(pal[0], 0.1)
    if est == "Riel ida y vuelta":
        frente = dg / (beat * 0.7) * N
        pos = frente if g % 2 == 0 else 5 - frente
        return escala(col, max(0.05, 1 - abs(pos - k) / 1.3))
    if est == "Lluvia":
        acum = escala(pal[0], 0.05)
        for atras in range(3):
            if azar("lluvdj", g - atras).randrange(N) == k:
                acum = entre(acum, pal[(g - atras) % len(pal)], max(0.0, 1 - (dg + atras * beat) / (beat * 2.5)))
        return acum
    if est == "Gemelas":
        return escala(col, 0.15 + 0.85 * max(0.0, 1 - dg / (beat * 0.8))) if k % 3 == g % 3 else escala(col, 0.04)
    if est == "Ola que respira":
        return escala(mezcla(t / 25 + k / N, pal), 0.35 + 0.45 * o.lenta + 0.2 * max(0.0, 1 - dg / (beat * 1.5)))
    if est == "Gotas":
        base = escala(mezcla(t / 40 + k / N, pal), 0.25 + 0.2 * o.lenta)
        if azar("gota", g).randrange(N) == k:
            return entre(base, pal[-1], max(0.0, 1 - dg / (beat * 2)))
        return base
    if est == "Marea":
        lado = (k < 3) == (g % 2 == 0)
        return escala(mezcla(t / 30 + (0 if lado else 0.5), pal), (0.4 + 0.6 * o.lenta) if lado else 0.25)
    if est == "Abrazo":  # del centro hacia los lados (3-4 → 1-6), suave
        d = min(abs(k - 2.5), 3) / 3
        return escala(mezcla(t / 30 + d * 0.4, pal), max(0.2, 0.3 + 0.7 * o.lenta - d * 0.4))
    if est == "Paso a paso":
        return escala(pal[(g // N) % len(pal)], 1.0 if k == g % N else 0.15) if k != g % N else entre(pal[(g // N) % len(pal)], BLANCO, 0.2)
    if est == "Parejas":
        return escala(col, (0.35 + 0.65 * max(0.0, 1 - dg / beat)) if k % 3 == g % 3 else 0.1)
    if est == "Ola con pulso":
        return escala(mezcla(-t * bpm / 600 + k / N, pal), 0.4 + 0.6 * max(o.bajo, max(0.0, 1 - dg / beat)))
    if est == "Riel":  # cada golpe manda una luz que recorre del 1 al 6
        frente = dg / (beat * 0.8) * N
        return escala(col, max(0.08, 1 - abs(frente - k) / 1.5))
    if est == "Flash":
        return escala(col, max(0.08, 1 - dg / 0.25))
    if est == "Persecución":
        pos = (g * 2 + dg / beat * 2) % N
        d = (pos - k) % N
        return escala(col, max(0.0, 1 - d / 1.5)) if d < 1.5 else escala(pal[0], 0.05)
    if est == "Estrobo de agudos":
        if o.agudo > 0.6 and azar("ag", int(t * 20), k).random() < o.agudo * 0.5:
            return BLANCO
        return escala(col, 0.15 + 0.6 * o.bajo)
    # Explosión: desde el centro hacia el 1 y el 6 en cada golpe
    d = abs(k - 2.5) - 0.5
    frente = dg / 0.06
    if d <= frente < d + 1:
        return entre(col, BLANCO, 0.6)
    return escala(col, max(0.05, 1 - (frente - d) / 5)) if frente >= d + 1 else escala(col, 0.05)


def _sorpresa(nombre, k, g, dg, beat, col, pal, t):
    golpe = max(0.0, 1 - dg / beat)
    paso = g % 8
    if nombre == "Pares e impares":  # 2-4-6, después 1-3-5
        on = (k % 2 == 1) if g % 2 == 0 else (k % 2 == 0)
        return escala(col, 0.3 + 0.7 * golpe) if on else NEGRO
    if nombre == "Espejo":  # 1y6, 2y5, 3y4 (hacia adentro y hacia afuera)
        par = [0, 1, 2, 1][g % 4]
        return escala(col, 0.3 + 0.7 * golpe) if min(k, 5 - k) == par else NEGRO
    if nombre == "Opuestas":  # 1y4, 2y5, 3y6
        return escala(col, 0.3 + 0.7 * golpe) if k % 3 == g % 3 else NEGRO
    if nombre == "Apagón":  # un golpe todo negro, el siguiente explota en blanco
        if g % 2:
            return NEGRO
        return entre(col, BLANCO, golpe)
    if nombre == "Cascada":  # se van llenando del 1 al 6 durante la sorpresa
        lleno = (paso + min(1.0, dg / beat)) * 0.8
        return mezcla(k / N + t / 40, pal) if k < lleno else NEGRO
    if nombre in ("Solista", "Solista suave"):
        sola = azar("solo", g).randrange(N)
        if k == sola:
            return entre(col, BLANCO, 0.5 if nombre == "Solista" else 0.15)
        return escala(pal[0], 0.08 if nombre == "Solista" else 0.2)
    if nombre == "Ida y vuelta":
        pos = [0, 1, 2, 3, 4, 5, 4, 3, 2, 1][g % 10]
        return escala(col, 0.4 + 0.6 * golpe) if k == pos else NEGRO
    # Color total: todas juntas, un color nuevo por golpe
    return escala(hsv(azar("ct", g).random()), 0.2 + 0.8 * golpe)


def e_dj_experimental(i, t):
    return _dj(i, t, "experimental")


def e_sorpresas(i, t):
    """Sorpresas al ritmo: casi siempre una sorpresa distinta cada 8 golpes."""
    o = OIDO
    g, k = o.golpes, k_(i)
    beat = 60 / (o.bpm() or 100)
    nombre = azar("sor2", g // 8).choice([n for n in SORPRESAS["fiesta"]] + ["Cascada", "Solista suave"])
    pal = [p for _, _, p in PALETAS_DISCO][(g // 8) % len(PALETAS_DISCO)]
    return _sorpresa(nombre, k, g, o.desde_golpe(), beat, pal[g % len(pal)], pal, t)


def e_dj(i, t):
    return _dj(i, t)


def e_dj_tierno(i, t):
    return _dj(i, t, "tranquila")


def e_dj_onda(i, t):
    return _dj(i, t, "buena onda")


def e_dj_fiesta(i, t):
    return _dj(i, t, "fiesta")


def estado_dj():
    o = OIDO
    est = ("✨ " + DJ["sorpresa"]) if DJ["sorpresa"] else DJ["estilo"]
    r, g, b = hsv(VIBRA["tono"], VIBRA["sat"], 1)
    return {"animo": DJ["animo"], "estilo": est, "bpm": o.bpm(), "volumen": round(o.largo, 2),
            "vibra": VIBRA["nombre"], "color": "#%02x%02x%02x" % (r, g, b),
            "a_tiempo": o.confianza > 0.35, "elige": DJS[DJ_AUTO.cual][0] if ESTADO["modo"] in ("djx_auto", None) and DJ_AUTO.cual else "", "modo": round(o.modo, 2), **(MAESTRO.estado() if ESTADO["modo"] in ("dj", None) else {})}


# ---------- más efectos con la música (riel del 1 al 6) ----------
ATARDECER_M = [(255, 100, 20), (255, 40, 100), (170, 30, 200)]
PASTEL_M = [(255, 150, 200), (170, 190, 255), (255, 190, 150), (180, 255, 210)]


def m2_corazon(i, t):
    o = OIDO
    dg = o.desde_golpe()
    v = max(0.0, 1 - dg / 0.12) if dg < 0.12 else (max(0.0, 1 - (dg - 0.2) / 0.25) * 0.7 if 0.2 < dg < 0.45 else 0)
    return escala((255, 0, 70), 0.1 + 0.9 * v)


def m2_lluvia(i, t):
    o = OIDO
    acum = (0, 0, 10)
    for atras in range(4):  # las últimas 4 gotas se van apagando
        g = o.golpes - atras
        if azar("lluv", g).randrange(N) == k_(i):
            edad = o.desde_golpe() + atras * 0.4
            acum = entre(acum, hsv(azar("lluvc", g).random(), 0.8), max(0.0, 1 - edad / 1.5))
    return acum


def m2_riel(i, t):
    o = OIDO
    col = MEZCLA4[o.golpes % 4]
    frente = o.desde_golpe() / 0.06
    return escala(col, max(0.05, 1 - abs(frente - k_(i)) / 1.4))


def m2_riel_vuelta(i, t):
    o = OIDO
    col = [MAGENTA, CELESTE, (255, 120, 0)][o.golpes % 3]
    frente = o.desde_golpe() / 0.06
    pos = frente if o.golpes % 2 == 0 else 5 - frente
    return escala(col, max(0.05, 1 - abs(pos - k_(i)) / 1.4))


def m2_ecualizador(i, t):
    o = OIDO
    nivel = o.energia * N
    k = k_(i)
    if k < nivel:
        return mezcla(k / 8, [(0, 255, 60), (255, 220, 0), (255, 0, 0)])
    return (0, 0, 0)


def m2_ecualizador_centro(i, t):
    o = OIDO
    d = abs(k_(i) - 2.5) + 0.5
    if d <= o.energia * 3.2:
        return mezcla(d / 3.5, [(255, 0, 160), (120, 0, 255), (0, 200, 255)])
    return NEGRO


def m2_agudos(i, t):
    o = OIDO
    base = escala(mezcla(t / 20 + k_(i) / N, [(80, 0, 200), (0, 60, 200)]), 0.3 + 0.5 * o.bajo)
    if o.agudo > 0.5 and azar("agu", int(t * 15), k_(i)).random() < o.agudo * 0.6:
        return BLANCO
    return base


def m2_atardecer(i, t):
    o = OIDO
    return escala(mezcla(t / 30 + k_(i) / N, ATARDECER_M), 0.25 + 0.75 * o.energia)


def m2_tierno(i, t):
    o = OIDO
    return escala(mezcla(o.golpes / 8 + k_(i) / N, PASTEL_M), 0.35 + 0.4 * o.lenta + 0.25 * _flash(o, 0.8))


def m2_gemelas(i, t):
    o = OIDO
    par = o.golpes % 3
    col = [(255, 0, 140), (0, 220, 255), (255, 200, 0)][(o.golpes // 3) % 3]
    return escala(col, 0.2 + 0.8 * _flash(o, 0.4)) if k_(i) % 3 == par else escala(col, 0.04)


def m2_ola_bpm(i, t):
    o = OIDO
    bpm = o.bpm() or 100
    return escala(mezcla(-t * bpm / 240 + k_(i) / N, MEZCLA4), 0.4 + 0.6 * o.bajo)


def m2_color_golpe(i, t):
    o = OIDO
    a, b = hsv(azar("cg", o.golpes - 1).random()), hsv(azar("cg", o.golpes).random())
    return escala(entre(a, b, o.desde_golpe() / 0.3), 0.3 + 0.7 * o.lenta)


def m2_mitades(i, t):
    o = OIDO
    lado = (k_(i) < 3) == (o.golpes % 2 == 0)
    return escala((255, 0, 120) if lado else (0, 160, 255), 0.25 + 0.75 * _flash(o, 0.4) if lado else 0.15)


def m2_escalera(i, t):
    o = OIDO
    paso = o.golpes % (N + 1)
    col = MEZCLA4[(o.golpes // (N + 1)) % 4]
    return col if k_(i) < paso else NEGRO


def m2_neon(i, t):
    o = OIDO
    c = (255, 0, 200) if (k_(i) + o.golpes) % 2 else (0, 230, 255)
    return escala(c, 0.15 + 0.85 * max(o.bajo, _flash(o, 0.3)))


def m2_romantico(i, t):
    o = OIDO
    return escala(mezcla(t / 25 + k_(i) * 0.08, [(255, 0, 60), (255, 60, 140), (200, 0, 120)]), 0.2 + 0.6 * o.lenta + 0.2 * _flash(o, 0.6))


def m2_fuego(i, t):
    o = OIDO
    altura = o.energia * N + 0.5
    k = k_(i)
    if k < altura:
        r = azar("fm", int(t * 10), k).random()
        return entre((255, 30, 0), (255, 200, 0), r * (1 - k / N))
    return (40, 0, 0)


def m2_espejos(i, t):
    o = OIDO
    if azar("esp", int(t * 12), k_(i)).random() < 0.1 + 0.5 * o.energia:
        return hsv(azar("espc", int(t * 12), k_(i)).random(), 0.5)
    return (10, 0, 25)


def m2_arcoiris_vivo(i, t):
    o = OIDO
    return escala(hsv(t * (0.02 + 0.2 * o.lenta) + k_(i) / N), 0.3 + 0.7 * o.energia)


def m2_drop(i, t):
    """Suave mientras no pasa nada; cuando la canción explota, explosión del 1 al 6."""
    o = OIDO
    dd = time.time() - o.t_drop
    if dd < 2:
        frente = dd / 0.1
        if k_(i) <= frente < k_(i) + 1:
            return BLANCO
        return hsv(azar("dropc", int(dd * 8), k_(i)).random()) if frente >= k_(i) + 1 else NEGRO
    return escala((120, 0, 255), 0.2 + 0.5 * o.lenta + 0.3 * _flash(o, 0.3))


_mus2 = {
    "dj": ("DJ inteligente", "🎧", "DJ con IA", "Siente la vibra de la canción, elige su color y se adelanta al beat", [(255, 150, 200), (120, 0, 255), (0, 230, 255), (255, 200, 0)], e_dj, 0.04, True),
    "dj_tierno": ("DJ tierno", "🧸", "DJ con IA", "Sigue el ritmo pero siempre suave y con colores tiernos", PASTEL_M, e_dj_tierno, 0.04, True),
    "dj_onda": ("DJ buena onda", "😎", "DJ con IA", "Colores vivos que siguen cada golpe", [(255, 40, 120), (255, 170, 0), (0, 220, 160)], e_dj_onda, 0.04, True),
    "dj_fiesta": ("DJ fiesta", "🔥", "DJ con IA", "Flashes, persecuciones y explosiones con la música", [(255, 0, 170), (255, 255, 255), (0, 60, 255)], e_dj_fiesta, 0.04, True),
    "dj_experimental": ("DJ experimental", "🧪", "DJ con IA", "Mezcla todos los estilos cada 8 golpes y se tira hartas sorpresas", [(255, 0, 160), (0, 230, 255), (255, 200, 0), (120, 0, 255)], e_dj_experimental, 0.04, True),
    "m2_sorpresas": ("Sorpresas al ritmo", "🎁", "Con la música", "2-4-6 y después 1-3-5, espejos, apagones, cascadas… una distinta cada 8 golpes", [(255, 0, 170), (0, 230, 255), BLANCO], e_sorpresas, 0.04, True),
    "m2_corazon": ("Corazón al ritmo", "💓", "Con la música", "Late rojo con cada golpe", [(255, 0, 70), NEGRO], m2_corazon, 0.04, True),
    "m2_lluvia": ("Lluvia de golpes", "🌧️", "Con la música", "Cada golpe prende una luz al azar que se apaga lento", [(255, 0, 140), (0, 200, 255), (255, 200, 0)], m2_lluvia, 0.04, True),
    "m2_riel": ("Riel 1 → 6", "🚄", "Con la música", "Cada golpe manda una luz del 1 al 6", MEZCLA4, m2_riel, 0.03, True),
    "m2_riel_vuelta": ("Riel ida y vuelta", "↔️", "Con la música", "Un golpe va del 1 al 6, el siguiente vuelve", [MAGENTA, CELESTE, (255, 120, 0)], m2_riel_vuelta, 0.03, True),
    "m2_ecualizador": ("Ecualizador", "📊", "Con la música", "Más fuerte la música, más luces se prenden del 1 al 6", [(0, 255, 60), (255, 220, 0), (255, 0, 0)], m2_ecualizador, 0.04, True),
    "m2_ecualizador_c": ("Ecualizador del centro", "🎚️", "Con la música", "Crece desde la 3 y 4 hacia la 1 y la 6", [(255, 0, 160), (120, 0, 255), (0, 200, 255)], m2_ecualizador_centro, 0.04, True),
    "m2_agudos": ("Platillos", "✨", "Con la música", "Los platillos hacen destellos blancos", [(80, 0, 200), (0, 60, 200), BLANCO], m2_agudos, 0.04, True),
    "m2_atardecer": ("Atardecer que canta", "🌅", "Con la música", "Colores de atardecer que brillan con la música", ATARDECER_M, m2_atardecer, 0.05, True),
    "m2_tierno": ("Tierno al ritmo", "🧸", "Con la música", "Pasteles suaves que cambian con los golpes", PASTEL_M, m2_tierno, 0.05, True),
    "m2_gemelas": ("Gemelas que bailan", "👭", "Con la música", "Parejas 1-4, 2-5, 3-6 en cada golpe", [(255, 0, 140), (0, 220, 255), (255, 200, 0)], m2_gemelas, 0.04, True),
    "m2_ola_bpm": ("Ola al ritmo exacto", "🌊", "Con la música", "La ola gira a la velocidad de la canción", MEZCLA4, m2_ola_bpm, 0.05, True),
    "m2_color_golpe": ("Un color por golpe", "🎨", "Con la música", "Todas juntas cambian de color en cada golpe", [(255, 0, 0), (0, 255, 100), (0, 100, 255)], m2_color_golpe, 0.04, True),
    "m2_mitades": ("Mitades que se responden", "☯️", "Con la música", "1-2-3 y 4-5-6 se turnan con cada golpe", [(255, 0, 120), (0, 160, 255)], m2_mitades, 0.04, True),
    "m2_escalera": ("Escalera musical", "🪜", "Con la música", "Cada golpe prende la siguiente, de la 1 a la 6", MEZCLA4, m2_escalera, 0.04, True),
    "m2_neon": ("Neón que late", "💜", "Con la música", "Rosa y cian intercalados con el bajo", [(255, 0, 200), (0, 230, 255)], m2_neon, 0.04, True),
    "m2_romantico": ("Lento romántico", "🌹", "Con la música", "Rojos y rosas suaves para canciones lentas", [(255, 0, 60), (255, 60, 140)], m2_romantico, 0.05, True),
    "m2_fuego": ("Fuego que sube", "🔥", "Con la música", "Las llamas suben del 1 al 6 con el volumen", [(255, 30, 0), (255, 200, 0)], m2_fuego, 0.05, True),
    "m2_espejos": ("Espejos al ritmo", "🪩", "Con la música", "Más música, más destellos de colores", [(10, 0, 25), (255, 180, 255), (180, 255, 255)], m2_espejos, 0.04, True),
    "m2_arcoiris": ("Arcoíris vivo", "🌈", "Con la música", "El arcoíris se acelera cuando la canción sube", [(255, 0, 0), (0, 255, 0), (0, 0, 255)], m2_arcoiris_vivo, 0.05, True),
    "m2_drop": ("Espera el drop", "💣", "Con la música", "Tranquilo hasta que la canción explota", [(120, 0, 255), BLANCO], m2_drop, 0.04, True),
}
EFECTOS.update(_mus2)


# ======================================================================
#  500 COREOGRAFÍAS: los focos se prenden y se apagan en combinaciones
#  El riel de la pieza (visto desde abajo):      3 ---- 4
#                                                2      5
#                                                1      6
#  Filas: 1-6, 2-5, 3-4.  Lados: 1-2-3 y 4-5-6.  Diagonales: 1-4 y 3-6.  Triángulos: 1-3-5 y 2-4-6.
#
#  Cómo se escribe: "246 135" = primero 2-4-6, después 1-3-5.  "15/24" = a la vez, cada grupo de un color.
#  "*" todas, "_" ninguna, ":2" dura dos tiempos.  "|" separa las partes; cada parte se hace dos veces.
# ======================================================================
AJUSTE_REC = {}   # clave -> (velocidad %, brillo %) recomendados


def _compilar(txt):
    pasos, ini = [], 0.0
    for parte in txt.split("|"):
        for rep in range(2):
            for n, p in enumerate(parte.split()):
                quien, _, dur = p.partition(":")
                dur = float(dur or 1)
                if quien == "*":
                    grupos = ((0, 1, 2, 3, 4, 5),)
                elif quien == "_":
                    grupos = ()
                else:
                    grupos = tuple(tuple(int(c) - 1 for c in g) for g in quien.split("/"))
                pasos.append((ini, dur, grupos, n + rep))
                ini += dur
    return pasos, ini


# formas de prenderse:  corte = prende y apaga seco | golpe = entra fuerte y baja | cola = deja estela
#                       fondo = las demás quedan con otro color bajito | funde = cambio suave pero decidido
def hacer_coreo(txt, pal, tiempo, forma, piso):
    pasos, total = _compilar(txt)
    np_ = len(pal)

    def color(k, j, ciclo):
        """(color, None) del foco k en el paso j, o None si está apagado."""
        _, _, grupos, n = pasos[j]
        for g, quienes in enumerate(grupos):
            if k in quienes:
                return pal[(n + g + ciclo) % np_]
        return None

    def f(i, t):
        ciclo, b = divmod(t / tiempo, total)
        ciclo = int(ciclo)
        k = k_(i)
        if ciclo % 2:
            k = 5 - k                  # la vuelta siguiente va en espejo (izquierda <-> derecha)
        j = len(pasos) - 1
        while pasos[j][0] > b:
            j -= 1
        x = (b - pasos[j][0]) / pasos[j][1]
        seg = (b - pasos[j][0]) * tiempo
        c = color(k, j, ciclo)
        base = escala(pal[(ciclo + np_ - 1) % np_], piso) if piso else NEGRO
        if forma == "golpe":
            return entre(c, base, 0.75 * suave((x - 0.35) / 0.65)) if c else base
        if forma == "cola" and not c:
            a = color(k, j - 1, ciclo) if j else None
            return entre(a, base, min(1.0, seg / min(0.6, tiempo * pasos[j][1]))) if a else base
        if forma == "funde":
            a = (color(k, j - 1, ciclo) if j else None) or base
            return entre(a, c or base, suave(seg / min(0.7, tiempo * 0.6)))
        if forma == "corte" and c and x > 0.86 and pasos[j][1] * tiempo > 0.45:
            return base
        return c or base
    return f


# para los fijos: qué color de la paleta lleva cada foco (1 a 6)
def hacer_fijo(txt, pal):
    cols = [pal[int(c)] for c in txt]
    return lambda i, t: cols[k_(i)]


_R, _N, _AM, _V, _TQ, _CE, _AZ, _VI, _MG, _RS, _BL, _LI = ((255, 0, 20), (255, 85, 0), (255, 190, 0), (0, 255, 50), (0, 255, 170), (0, 200, 255),
                                                          (0, 40, 255), (130, 0, 255), (255, 0, 220), (255, 20, 120), (255, 255, 255), (150, 255, 0))

# ambiente: (subtítulo, intensidad, [(nombre, descripción, pasos, segundos por tiempo, forma, piso)], [(paleta, 4 colores)])
COREOS = {
    "En pareja": ("De a dos: se buscan, se cruzan y se contestan", 85, [
        ("Uno y cinco", "2-4-6, después 1-3-5, y al final 1 con 5", "246 135 246 135|15 24 15 36|15/3 24/6 15/3 246", .75, "corte", 0),
        ("Cara a cara", "Cada foco con el que tiene al frente", "16 25 34 25|16/25 25/34 34/16 _|1 6 2 5 3 4 *:2", .7, "corte", 0),
        ("Coqueteo", "La 1 llama, la 5 contesta, y se juntan", "1 5 1 5 15:2 _|2 4 2 4 24:2 _|3 6 36:2 14 36", .6, "golpe", 0),
        ("Beso", "Parten lejos y chocan en la misma fila", "3/6 2/5 1/6:2 _|3/1 2 13/46 25:2|16 25 34:2 1346/25", .65, "cola", 0),
        ("Te persigo", "Dos colores que se corretean por el riel", "1/2 2/3 3/4 4/5 5/6 6/1|1/4 2/5 3/6 4/1 5/2 6/3|135/246:2 246/135:2", .45, "cola", 0),
        ("Tango", "Pausa, dos rápidos, pausa: como bailando", "14:2 25 25 36:2 _|1 3 5 135:2 _|6 4 2 246:2 _", .5, "golpe", 0),
        ("Tu lado, mi lado", "Izquierda y derecha se cambian los colores", "123/456:2 456/123:2|123 456 123 456|12/45 23/56 13/46 25", .7, "fondo", .12),
        ("En secreto", "De a una, en la oscuridad, hasta encontrarse", "2 _ 5 _ 25:2|4 _ 1 _ 14:2|3 _ 6 _ 36:2", .55, "corte", 0),
        ("Química", "Los dos triángulos reaccionan y explotan", "135 246 135/246 _|15 24 36 *|135/246 246/135 15/24 *", .6, "golpe", 0),
        ("Tú primero", "Se van sumando de a uno y parte el otro", "1 15 135 _ 2 24 246 _|6 26 246 _ 5 35 135 _", .5, "corte", 0)], [
        ("Rojo y violeta", (_R, _VI, _RS, _AZ)), ("Fuego y hielo", (_R, _CE, _N, _AZ)), ("Cereza y oro", (_RS, _AM, _R, _N)),
        ("Fucsia y turquesa", (_MG, _TQ, _RS, _CE)), ("Luna roja", (_R, _BL, _MG, _VI)), ("Santorini", (_AZ, _BL, _RS, _CE)),
        ("París de noche", (_AM, _VI, _RS, _AZ)), ("Veneno dulce", (_V, _MG, _VI, _RS)), ("Tequila y rosas", (_AM, _RS, _LI, _R)),
        ("Verona", (_N, _VI, _R, _MG))]),
    "Sexy": ("Oscuro, con golpes de color en el momento justo", 75, [
        ("Striptease", "Va destapando la pieza foco por foco", "1 2 3 4 5 6 _|16 25 34 _|135:2 246:2", .6, "cola", 0),
        ("Tacones", "Pasos cortados que cruzan de lado a lado", "1 _ 6 _ 2 _ 5 _|3 4 3 4 34:2|16 25 34 25", .42, "corte", 0),
        ("Contraluz", "Una fila prendida y el resto en otro color", "16:2 25:2 34:2 25:2|14:2 36:2|135:2 246:2", .6, "fondo", .16),
        ("Mírame", "Todo se apaga menos una", "1:2 5:2 3:2 6:2 2:2 4:2|15 _ 24 _ 36 _", .5, "golpe", 0),
        ("Motel 24 horas", "Letrero de neón que cambia de tubo", "123/456 123 456 123/456|12/56 3/4 12/56 34|*:2 _ *", .55, "corte", 0),
        ("Espejo en el techo", "Los dos lados hacen lo mismo en otro color", "1/6 2/5 3/4 2/5|12/56 23/45|3/4 2/5 1/6 *", .6, "cola", 0),
        ("Cuerpo a cuerpo", "Dos focos pegados que avanzan juntos", "12 23 34 45 56 61|12/45 23/56 34/61|15 24 36 _", .55, "cola", 0),
        ("Provocación", "Amaga, amaga, y prende todo", "1 _ 1 _ 15 _ *:2|4 _ 4 _ 24 _ 246:2 _", .45, "corte", 0),
        ("Diablita", "Triángulo rojo contra triángulo oscuro", "135/246 135 246/135 246|1 3 5 246:2|2 4 6 135:2", .6, "golpe", .08),
        ("Cámara lenta", "Las figuras se cruzan sin apuro", "135:2 246:2 14:2 36:2|15:2 24:2 36:2|123:2 456:2", .7, "funde", 0)], [
        ("Infierno", (_R, _N, _MG, _R)), ("Neón rosa", (_MG, _CE, _RS, _VI)), ("Terciopelo rojo", (_R, _VI, _R, _MG)), ("Las Vegas", (_AM, _R, _MG, _CE)),
        ("Látex", (_VI, _R, _AZ, _MG)), ("Ámsterdam", (_R, _AZ, _RS, _VI)), ("Pecado", (_RS, _R, _N, _VI)), ("Ultravioleta", (_VI, _MG, _AZ, _TQ)),
        ("Miami de noche", (_RS, _TQ, _VI, _N)), ("Champaña y labial", (_AM, _R, _BL, _RS))]),
    "Islas y playas": ("Punta Cana, Bora Bora y todo el Caribe", 100, [
        ("Ola que revienta", "Entra por la 1-6, cruza y revienta en la 3-4", "16 25 34 1256/34 _|16/25 25/34 34/16|34 25 16 *", .5, "cola", .12),
        ("Palmera", "Los triángulos se mecen contra el mar", "135/246:2 246/135:2|15/36 24/36|13/5 46/2 135/246:2", .7, "fondo", .1),
        ("Tambores", "Ritmo de isla: pum, pum-pum", "123 456 456 123 456:2|16 25 25 34:2 _|1 3 5 2 4 6", .4, "golpe", .1),
        ("Moto de agua", "Da vueltas rápido y deja estela", "1 2 3 4 5 6|1/4 2/5 3/6 4/1 5/2 6/3|6 5 4 3 2 1", .3, "cola", .1),
        ("Arrecife", "Pececitos de colores por todos lados", "1/4/5 2/3/6 1/3/6 2/4/5|14/25 36/14 25/36|2/5 1/4 3/6", .6, "corte", .12),
        ("Atardecer en el muelle", "El sol cruza de un lado al otro", "123/456:2 23/45:2 3/4:2|34/16:2 25/34:2 16/25:2", .75, "funde", .15),
        ("Voleibol", "La pelota va y vuelve sobre la malla", "1 4 2 6 3 5|1 4 2 6 3 456:2|16 34 16 34", .45, "golpe", .1),
        ("Catamarán", "Se inclina para un lado y para el otro", "123 12/6 1/56 456 56/1 6/12|123/456:2 456/123:2", .5, "cola", .12),
        ("Beach club", "Fiesta de día con los pies en la arena", "246 135 246 135|15 24 36 *|135/246 246/135 135/246 _", .42, "corte", 0),
        ("Antorchas", "Se van prendiendo en fila por la orilla", "1 12 123 1234 12345 * _|6 5 4 3 2 1|16 25 34 *", .42, "cola", 0)], [
        ("Punta Cana", (_TQ, _N, _CE, _RS)), ("Bora Bora", (_CE, _TQ, _AZ, _AM)), ("Maldivas", (_CE, _BL, _TQ, _AZ)), ("Ibiza", (_MG, _AM, _CE, _VI)),
        ("Tulum", (_LI, _N, _TQ, _MG)), ("Cancún", (_AM, _CE, _RS, _TQ)), ("Hawái", (_R, _AM, _V, _CE)), ("Copacabana", (_V, _AM, _AZ, _N)),
        ("Bahamas", (_AZ, _RS, _TQ, _AM)), ("Mykonos", (_AZ, _BL, _CE, _MG))]),
    "Con amigos": ("Juegos de focos para reírse y conversar", 100, [
        ("Ping-pong", "De un lado al otro, cada vez más rápido", "1 6 2 5 3 4|123 456 123 456|1 4 1 4 3 6 3 6", .42, "corte", 0),
        ("Al seco", "Se llena foco por foco y explota", "1 12 123 1234 12345 *:2 _|16 1625 *:2 _", .42, "corte", 0),
        ("Verdad o reto", "Salta por la pieza hasta que cae en alguien", "1 4 2 6 3 5 1 _ 1:2|5 2 4 1 6 3 5 _ 5:2", .36, "corte", 0),
        ("Selfie", "Tres, dos, uno y el flash", "135 246 135 _ *:2|16 25 34 _ *:2", .6, "golpe", 0),
        ("La previa", "Los dos triángulos se turnan con las diagonales", "246 135 14 36|246/135 135/246 14/25 36/25|25 25 *:2", .52, "corte", 0),
        ("Dominó", "Cae uno y bota a los demás", "* 23456 3456 456 56 6 _|* 12345 1234 123 12 1 _", .4, "cola", 0),
        ("Equipos", "Izquierda contra derecha", "123 456 123 456|1/6 2/5 3/4 123/456|12/5 45/2 23/6 56/3", .5, "golpe", .1),
        ("Ruleta", "Dos bolitas giran para lados opuestos", "1/4 2/3 3/2 4/1 5/6 6/5|135/246 246/135 135/246 _", .4, "cola", 0),
        ("Carcajada", "Ja, ja, ja: tres golpes y contesta el otro", "135 135 135 246:2|246 246 246 135:2|15 24 15 24 36:2", .4, "golpe", 0),
        ("Cambio y fuera", "Las filas se cambian de color cruzadas", "16/25 25/34 34/16 *|16/34 25 16/34 25|14/36 25 14/36 *", .55, "corte", 0)], [
        ("Tropicola", (_N, _V, _MG, _AM)), ("Candy", (_RS, _CE, _AM, _VI)), ("Arcade", (_AZ, _R, _AM, _V)), ("Jagger", (_V, _N, _LI, _R)),
        ("Aperol", (_N, _RS, _AM, _TQ)), ("Festival", (_MG, _AM, _TQ, _N)), ("Uno", (_R, _AM, _V, _AZ)), ("Blue Lagoon", (_CE, _AM, _AZ, _LI)),
        ("Nueva York", (_AZ, _AM, _R, _BL)), ("Electro pop", (_VI, _LI, _MG, _CE))]),
    "Fiesta en la casa": ("Colores fuertes y figuras rápidas", 100, [
        ("Estrella", "Los dos triángulos a todo color", "135 246 135 246|135/246 246/135|1 3 5 2 4 6", .34, "corte", 0),
        ("Equis", "Las diagonales dibujan una X en el techo", "14 36 14 36|14/36 36/14 25 _|1 4 3 6 25 25", .36, "corte", 0),
        ("Látigo", "Cruza la pieza y golpea al final", "16 25 34:2|34 25 16:2|12 3 45 6:2", .3, "cola", 0),
        ("Doble golpe", "Dos de un lado, dos del otro", "123 123 456 456|135 135 246 246|16 16 34 34 25 25", .32, "golpe", 0),
        ("Remolino", "Tres brazos que giran", "14/25 25/36 36/14|135/246 246/135|1/3/5 2/4/6", .36, "cola", 0),
        ("Reggaetón", "Tum, pa-tum, pa: con el ritmo de siempre", "16:1.5 34 25:1.5|135:1.5 246 135:1.5|123:1.5 456 *:1.5", .34, "golpe", .06),
        ("Metralleta", "Saltos al azar que no avisan", "1 5 3 6 2 4|4 1 6 3 5 2|15 24 36 15 24 36", .3, "corte", 0),
        ("Cuenta regresiva", "Cada vez quedan menos, y revienta", "* 12456 1256 156 15 1 _ *:2|* 12356 2356 256 25 2 _ *:2", .4, "corte", 0),
        ("Serpiente", "Una cola de tres focos da la vuelta", "123 234 345 456 561 612|12/45 23/56 34/61|6 5 4 3 2 1", .32, "cola", 0),
        ("Uno contra cinco", "Uno solo de otro color contra todos", "1/23456 4/12356 2/13456 5/12346 3/12456 6/12345|15/2346 24/1356 36/1245", .42, "corte", 0),
        ("Ascensor", "Sube y baja por las filas", "16 25 34 25|16/34 25|16 1625 * 2534 34 _", .36, "cola", 0),
        ("Zigzag", "Cruza en diagonal de una punta a la otra", "1 5 3 4 2 6|6 2 4 3 5 1|15 26 35 24", .34, "cola", 0),
        ("Bombazo", "Parte del medio y explota hacia las puntas", "25 25 1346:2|25/1346 1346/25|25 * _ *", .4, "golpe", 0),
        ("Cambio de canción", "Cada parte es un efecto distinto", "135 246 135 246|123 456 123 456|16 25 34 25|14 36 14 36|1 2 3 4 5 6", .38, "corte", 0),
        ("Robot", "Movimientos secos con pausas", "12 _ 45 _ 36 _|1 3 _ 4 6 _|123/456 _ 456/123 _", .36, "corte", 0),
        ("Perseguidora doble", "Dos luces opuestas a toda velocidad", "1/4 2/5 3/6 4/1 5/2 6/3|12/45 23/56 34/61", .3, "cola", 0),
        ("Coro y solista", "Una canta, las otras responden", "1 23456 5 12346|3 12456 6 12345|135 2 246 5", .42, "golpe", 0),
        ("Semáforo loco", "Cada fila de un color, y van rotando", "16/25/34 34/16/25 25/34/16|1/2/3 6/5/4|* _", .45, "corte", 0),
        ("Salto mortal", "Da la vuelta, para y cae con todo", "1 2 3 _ 456:2|6 5 4 _ 123:2|14 25 36 _ *:2", .34, "golpe", 0),
        ("After", "Bajo y marcado, para cuando ya es tarde", "15:2 24:2|36 14 36 14|135:2 246:2", .42, "golpe", .1)], [
        ("Láser", (_V, _R, _AZ, _MG)), ("Tomorrowland", (_MG, _CE, _AM, _VI)), ("Perreo intenso", (_MG, _R, _VI, _N)), ("Ultra", (_AZ, _BL, _VI, _CE)),
        ("Candela", (_R, _AM, _N, _MG)), ("Matrix", (_V, _LI, _TQ, _BL)), ("Medellín", (_AM, _AZ, _R, _V)), ("Ácido", (_LI, _MG, _CE, _N)),
        ("Berlín", (_R, _BL, _AZ, _R)), ("Arcoíris bravo", (_R, _V, _VI, _AM))]),
    "Parpadeos bacanes": ("Destellos de un color sobre otro color", 90, [
        ("Chispazo cruzado", "Saltan diagonales sobre un fondo de color", "14 _ 36 _ 25 _|1 4 _ 3 6 _", .4, "golpe", .28),
        ("Doble parpadeo", "Pestañean dos veces y pasa al otro grupo", "135 _ 135 _:2 246 _ 246 _:2|15 _ 15 _:2 24 _ 24 _:2", .32, "corte", .22),
        ("Estrellas fugaces", "Cruza una y deja rastro", "1 5 4 _:3|6 2 3 _:3|1 2 3 _:2 6 5 4 _:2", .34, "cola", .2),
        ("Código morse", "Corto, corto, largo", "2 _ 2 _ 5:3 _|14 _ 14 _ 36:3 _|1 _ 6 _ 25:3 _", .32, "corte", .15),
        ("Paparazzi", "Flashes desde donde menos esperas", "3 _ 6 2 _:2 5 _ 1 4 _:2|16 _ 34 _ 25 _:2", .34, "golpe", .25),
        ("Luces del árbol", "Un foco sí y uno no, alternados", "135/246 246/135|1/4 2/5 3/6|135 _ 246 _", .6, "corte", .2),
        ("Corazonada", "Pum-pum, y silencio", "25 25 _:2 16 16 _:2|34 34 _:2 * * _:2", .32, "golpe", .12),
        ("Tormenta tropical", "Relámpagos que saltan 1, 4, 6, 3, 5", "1 4 _ 6 3 _ 5 _:3|14 _ 63 _:4", .33, "cola", .2),
        ("Burbujas", "Suben de a una por los dos lados", "1 5 3 6 2 4|1/6 2/5 3/4 _:2", .5, "golpe", .25),
        ("Interferencia", "Como tele vieja cambiando de canal", "123/456 _ 12/6 3/45 _|246/135 _ 1/5 2/4 _:2", .36, "corte", .18)], [
        ("Rosa sobre azul", (_RS, _BL, _MG, _AZ)), ("Oro sobre violeta", (_AM, _BL, _N, _VI)), ("Cian sobre rojo", (_CE, _BL, _TQ, _R)),
        ("Blanco sobre verde", (_BL, _LI, _AM, _V)), ("Fuego sobre morado", (_N, _AM, _R, _VI)), ("Verde sobre fucsia", (_LI, _TQ, _V, _MG)),
        ("Rojo sobre turquesa", (_R, _RS, _N, _TQ)), ("Violeta sobre naranjo", (_VI, _MG, _AZ, _N)), ("Hielo sobre azul", (_BL, _CE, _TQ, _AZ)),
        ("Lima sobre rojo", (_LI, _AM, _BL, _R))]),
    "Neón y ciudad": ("Tokio, Miami, autos y letreros", 95, [
        ("Cruce de Shibuya", "Pasan todos para todos lados", "16/34 25 14/36 25|1/4 3/6 2/5 _|123/456 456/123", .5, "cola", .08),
        ("Autopista", "Autos que van y autos que vienen", "1/4 2/5 3/6|1 2 3 _ 4 5 6 _|12/45 23/56 3/6 _", .36, "cola", .06),
        ("Letrero malo", "Un tubo que prende cuando quiere", "135 _ 135 13 135:3|246 24 _ 246:3 _|* _ *:3", .34, "corte", .06),
        ("Patrulla", "Rojo por un lado y azul por el otro", "123 _ 456 _|123 123 456 456|16/34 34/16", .38, "corte", 0),
        ("Skyline", "Edificios que se van iluminando", "1 14 145 1245 12456 *:2|* 2346 234 34 3 _", .45, "corte", .05),
        ("Metro", "Pasan los vagones por un lado y después el otro", "1 12 123 23 3 _|6 56 456 45 4 _|123/456:2 _", .36, "cola", 0),
        ("Holograma", "Las caras del cubo cambian de color", "1625/34 2534/16 1634/25|123/456 135/246 246/135", .65, "corte", 0),
        ("Nitro", "Acelera y sale disparado", "16:2 25:1.5 34 16:.7 25:.7 34:.7 *:2 _", .42, "cola", .06),
        ("Karaoke de Tokio", "Sube la letra y responde el público", "1 2 3 456 _|6 5 4 123 _|135 246 135 *", .44, "golpe", .08),
        ("Pac-Man", "Se va comiendo los focos del riel", "1/23456 2/3456 3/456 4/56 5/6 6 _|6/12345 5/1234 4/123 3/12 2/1 1 _", .42, "corte", 0)], [
        ("Cyberpunk", (_MG, _CE, _AM, _VI)), ("Tokio", (_RS, _AZ, _BL, _R)), ("Miami Vice", (_RS, _TQ, _MG, _CE)), ("Gotham", (_V, _VI, _AM, _R)),
        ("Dubái", (_AM, _CE, _BL, _N)), ("Tron", (_CE, _N, _BL, _AZ)), ("Seúl", (_VI, _LI, _RS, _CE)), ("Fórmula 1", (_R, _BL, _AM, _R)),
        ("Synthwave", (_N, _MG, _VI, _CE)), ("Blade Runner", (_N, _TQ, _R, _AZ))]),
    "Tranqui con onda": ("Lento, pero con figuras y colores que se notan", 70, [
        ("Triángulos", "2-4-6 y 1-3-5 se turnan con calma", "246:2 135:2|15:2 24:2 36:2|246/135:2 135/246:2", 1.1, "funde", .1),
        ("Diagonales", "Una X que se arma y se desarma", "14:2 36:2|14/36:2 25:2|36/14:2 25:2", 1.1, "funde", .12),
        ("Paseo", "Dos focos caminan por el riel", "12 23 34 45 56 61|1/4 2/5 3/6", 1.3, "funde", .15),
        ("Filas", "Un color cruza la pieza de fila en fila", "16/25 25/34 34/16|16 25 34 25", 1.4, "funde", .15),
        ("Lados", "La izquierda y la derecha conversan", "123/456:2 456/123:2|1/456 12/45 123/4", 1.3, "funde", .1),
        ("Tres colores", "Cada pareja con el suyo, y rotan", "14/25/36:2 36/14/25:2 25/36/14:2", 1.2, "funde", 0),
        ("Foco a foco", "Brilla uno y el resto lo mira", "1 5 3 6 2 4|4 2 6 3 5 1", 1.5, "funde", .22),
        ("Media luna", "Media pieza prendida que va girando", "123 234 345 456 561 612", 1.3, "funde", .12),
        ("Contraste", "Las puntas de un color y el centro de otro", "1346/25:2 25/1346:2|16/2345:2 34/1256:2", 1.2, "funde", 0),
        ("Uno y cinco lento", "1 con 5, 2 con 4, 3 con 6", "15/24:2 24/36:2 36/15:2|15 24 36", 1.2, "funde", .1)], [
        ("Aurora", (_TQ, _VI, _V, _CE)), ("Lava", (_R, _N, _MG, _AM)), ("Galaxia", (_VI, _AZ, _MG, _CE)), ("Bali", (_N, _TQ, _RS, _LI)),
        ("Medusa", (_CE, _MG, _AZ, _VI)), ("Desierto", (_N, _VI, _AM, _R)), ("Selva", (_V, _AM, _TQ, _AZ)), ("Seychelles", (_TQ, _RS, _CE, _AM)),
        ("Marte", (_R, _AZ, _N, _VI)), ("Sirena", (_TQ, _MG, _CE, _VI))]),
    "Fijos de colores": ("No se mueven, pero con colores que chocan", 85, [
        ("Triángulos", "1-3-5 de un color y 2-4-6 de otro", "010101", 0, "fijo", 0), ("Uno y cinco", "La 1 y la 5 de un color, el resto de otro", "011101", 0, "fijo", 0),
        ("Dos lados", "Izquierda de un color, derecha de otro", "000111", 0, "fijo", 0), ("Tres filas", "Cada fila cruza con su color", "012210", 0, "fijo", 0),
        ("Diagonales", "Cada foco igual al de la otra punta", "012012", 0, "fijo", 0), ("Centro vivo", "El medio de un color y las puntas de otro", "010010", 0, "fijo", 0),
        ("De a dos", "Parejas de vecinos", "001122", 0, "fijo", 0), ("La distinta", "Un solo foco de otro color", "001000", 0, "fijo", 0),
        ("Cuatro colores", "Todos los colores a la vez", "012321", 0, "fijo", 0), ("Degradé loco", "Va cambiando por el riel", "012330", 0, "fijo", 0)], [
        ("Miami", (_RS, _CE, _VI, _TQ)), ("Joker", (_VI, _V, _MG, _LI)), ("Llamas", (_R, _AM, _N, _MG)), ("Ártico", (_AZ, _TQ, _BL, _VI)),
        ("Tutti frutti", (_N, _MG, _LI, _CE)), ("Superhéroe", (_R, _AZ, _AM, _BL)), ("Hawái fijo", (_AM, _RS, _TQ, _N)), ("Alien", (_LI, _VI, _TQ, _MG)),
        ("Barbie", (_MG, _BL, _RS, _VI)), ("Galaxia fija", (_AZ, _MG, _CE, _VI))]),
}

_cor, COREO_DE = {}, {}
for _a, (_grupo, (_sub, _bri, _movs, _pals)) in enumerate(COREOS.items()):
    for _m, (_mov, _desc, _txt, _seg, _forma, _piso) in enumerate(_movs):
        for _j in range(5):
            _n = (_m * 3 + _j * 2 + (_m // 2 if len(_movs) > 10 else 0)) % 10
            _nom, _pal = _pals[_n]
            _clave = f"cor_{_a}_{_m}_{_n}"
            _fn = hacer_fijo(_txt, _pal) if _forma == "fijo" else hacer_coreo(_txt, _pal, _seg, _forma, _piso)
            _usa = sorted({int(c) for c in _txt}) if _forma == "fijo" else range(4)
            _cor[_clave] = (f"{_nom} · {_mov}", "", _grupo, _desc, [_pal[c] for c in _usa], _fn, 0.3 if _forma == "fijo" else 0.06, False)
            COREO_DE[_clave] = [_txt, _seg, _piso, [list(c) for c in _pal]]
            _r = random.Random(_clave)
            AJUSTE_REC[_clave] = (_r.choice((90, 95, 100, 105, 110, 115)), max(10, min(100, _bri + _r.choice((-5, 0, 5)))))
EFECTOS.update(_cor)
SUB_AMBIENTES = {g: v[0] for g, v in COREOS.items()}
FIJOS = {k for k in _cor if COREO_DE[k][1] == 0} | {k for k, v in EFECTOS.items() if v[2] == "Para grabar"}


# ======================================================================
#  LUCES FIJAS DEL DORMITORIO: no se mueven.  6 números = qué color lleva cada foco (1 a 6)
# ======================================================================
_MOMENTOS = [   # clave, nombre, descripción, intensidad, reparto, colores
    ("leer", "Leer en la cama", "Luz cálida cerca, suave al fondo", 70, "011110", [(255, 168, 88), (150, 72, 24)]),
    ("peli", "Ver una película", "Azul profundo al fondo, sin reflejo", 35, "011110", [(38, 10, 70), (16, 26, 150)]),
    ("dormir", "Antes de dormir", "Ámbar bajito, para bajar el ritmo", 22, "010010", [(255, 78, 8), (190, 34, 10)]),
    ("noche", "Levantarse de noche", "Un solo foco, apenas prendido", 10, "011111", [(255, 80, 10), (0, 0, 0)]),
    ("despertar", "Despertar", "Durazno claro, como sol de mañana", 65, "012210", [(255, 150, 70), (255, 178, 105), (255, 120, 80)]),
    ("estudiar", "Estudiar", "Blanco parejo, para concentrarse", 100, "000000", [(255, 226, 190)]),
    ("arreglarse", "Arreglarse", "Blanco cálido que muestra bien la cara", 100, "000000", [(255, 196, 140)]),
    ("ordenar", "Ordenar la pieza", "Blanco claro a toda luz", 100, "000000", [(255, 244, 228)]),
    ("musica", "Escuchar música", "Ciruela y ámbar, sin moverse", 55, "010101", [(140, 24, 130), (255, 92, 18)]),
    ("celu", "Estar en el celu", "Rosa tenue que no cansa la vista", 28, "001100", [(230, 70, 60), (180, 40, 90)]),
    ("conversar", "Conversar", "Cobre y rosa, como una mesa con velas", 55, "012210", [(255, 96, 20), (255, 120, 48), (230, 52, 58)]),
    ("alguien", "Con alguien", "Rojo profundo con un poco de rosa", 38, "010010", [(200, 6, 24), (235, 30, 90)]),
    ("siesta", "Siesta", "Lila y durazno muy bajitos", 18, "001100", [(255, 110, 60), (140, 80, 200)]),
    ("calma", "Respirar", "Petróleo e índigo", 35, "011110", [(0, 92, 110), (30, 30, 170)]),
    ("frio", "Noche fría", "Brasas: ámbar, cobre y rojo", 60, "012210", [(255, 66, 4), (255, 104, 16), (210, 18, 8)]),
    ("calor", "Noche de calor", "Agua y azul, para refrescar", 45, "010101", [(0, 190, 190), (0, 90, 220)]),
]
_HEX = lambda *x: [tuple(int(h[j:j + 2], 16) for j in (0, 2, 4)) for h in x]
_TONOS = [   # colores fuertes, quietos
    ("rojoazul", "Rojo y azul", "Mitad y mitad, sin medias tintas", 85, "000111", _HEX("ff0000", "0020ff")),
    ("miami", "Miami", "Rosado y celeste, uno y uno", 85, "010101", _HEX("ff0080", "00c8ff")),
    ("bandera", "Brasil", "Verde, amarillo y azul", 85, "012210", _HEX("00d020", "ffc800", "0030ff")),
    ("toro", "Toro", "Todo rojo y una sola luz blanca", 85, "000010", _HEX("ff0000", "fff0e0")),
    ("sandia", "Sandía", "Rojo al centro y verde en los bordes", 85, "011110", _HEX("00e030", "ff0030")),
    ("ultravioleta", "Ultravioleta", "Violeta puro con una punta verde neón", 85, "000001", _HEX("6000ff", "60ff00")),
    ("atardeceribiza", "Ibiza", "Amarillo, naranjo, rosado y morado en orden", 85, "012345", _HEX("ffc000", "ff7000", "ff2800", "ff0060", "d000b0", "7000ff")),
    ("arcoiris", "Arcoíris", "Seis focos, seis colores", 85, "012345", _HEX("ff0000", "ff8000", "ffe000", "00ff20", "0040ff", "b000ff")),
    ("tropico", "Papagayo", "Rojo, azul, amarillo y verde", 85, "012330", _HEX("ff0000", "0040ff", "ffc800", "00e040")),
    ("acido", "Ácido", "Lima y fucsia en triángulos", 85, "010101", _HEX("90ff00", "ff00a0")),
    ("marte", "Marte", "Rojo con el fondo naranjo quemado", 85, "001100", _HEX("e00000", "ff6000")),
    ("artico", "Hielo", "Celeste y blanco con azul al fondo", 85, "012210", _HEX("00d0ff", "e0f4ff", "0040ff")),
    ("villano", "Villano", "Verde y morado en diagonal", 85, "011001", _HEX("00ff30", "8000ff")),
    ("chicle", "Chicle", "Rosado por lado y lado, turquesa al medio", 85, "010010", _HEX("ff3090", "00ffc0")),
    ("casino", "Casino", "Rojo, verde y dorado", 85, "012012", _HEX("ff0010", "00b020", "ffa800")),
    ("calipso", "Calipso", "Turquesa y naranjo frente a frente", 85, "000111", _HEX("00ffd0", "ff5000")),
    ("realeza", "Realeza", "Azul eléctrico y dorado", 85, "010010", _HEX("0010ff", "ffb000")),
    ("dragon", "Dragón", "Rojo, naranjo y una lengua verde", 85, "012200", _HEX("ff0000", "ff6000", "30ff00")),
    ("galaxia", "Galaxia", "Morado, azul y fucsia", 85, "012210", _HEX("5000ff", "0030ff", "ff00b0")),
    ("limon", "Limonada", "Amarillo con verde lima", 85, "010101", _HEX("ffe000", "60ff00")),
    ("cereza2", "Cerezas", "Rojo y rosado con un tallo verde", 85, "010020", _HEX("ff0020", "ff2080", "00d040")),
    ("semaforo", "Semáforo", "Rojo, amarillo y verde por filas", 85, "012210", _HEX("ff0000", "ffb000", "00ff20")),
    ("tokio", "Tokio", "Fucsia, azul y una luz roja", 85, "001012", _HEX("ff00c0", "2000ff", "ff0000")),
    ("lagos", "Laguna", "Azul al fondo, verde agua cerca", 85, "012210", _HEX("00ffa0", "00a0ff", "0020e0")),
    ("halloween", "Halloween", "Naranjo y morado", 85, "010101", _HEX("ff5800", "7000ff")),
    ("navidad", "Navidad", "Rojo y verde con puntas doradas", 85, "012120", _HEX("ffb030", "ff0000", "00d020")),
    ("candela", "Candela", "Naranjo, rojo y fucsia bien prendidos", 85, "012210", _HEX("ff8000", "ff1000", "ff0080")),
    ("medusa", "Medusa", "Celeste y violeta con una punta rosada", 85, "001122", _HEX("00c0ff", "7000ff", "ff40b0")),
    ("helado", "Helado de frutas", "Frutilla, mango y menta", 85, "001122", _HEX("ff2060", "ffa000", "20ffa0")),
    ("apuesta", "Uno contra cinco", "Cinco azules y un naranjo", 85, "000100", _HEX("0020ff", "ff6000")),
]
SUB_FIJAS = {"Para cada momento": "Leer, dormir, ver una película", "Colores fuertes": "Se quedan puestos. Elige el que te tinque"}
_fijas = {}
for _grupo, _lista in (("Para cada momento", _MOMENTOS), ("Colores fuertes", _TONOS)):
    for _clave, _nom, _desc, _bri, _txt, _pal in _lista:
        _clave = "fj_" + _clave
        _fijas[_clave] = (_nom, "", _grupo, _desc, _pal, hacer_fijo(_txt, _pal), 0.3, False)
        COREO_DE[_clave] = [_txt, 0, 0, [list(c) for c in _pal]]
        AJUSTE_REC[_clave] = (100, _bri)
        FIJOS.add(_clave)
EFECTOS.update(_fijas)


# ======================================================================
#  DJ PARA LA PIEZA: dos capas.  Abajo, una base de colores fuertes que se queda puesta.
#  Arriba, golpes de otro color que saltan por el riel en cada beat y dejan estela.
#  Lleva su propio reloj de beats: si la música se oye bajito, sigue moviéndose igual.
# ======================================================================
_PALS_PZ = [(_VI, _N, _TQ, _RS), (_AZ, _RS, _AM, _CE), (_R, _VI, _N, _MG), (_TQ, _MG, _AZ, _N), (_MG, _AZ, _N, _CE), (_AZ, _N, _CE, _RS)]


class _Show:
    div, rapida = 2, 0.43      # tics por beat, y desde qué beat se considera "muy rápida"

    def __init__(self, rutina, pals=None, piso=0.34, cada=32):
        self.rutina, self.pals, self.piso, self.cada = rutina, pals, piso, cada
        self.t, self.reloj, self.oidos = None, 0.0, 0
        self._partir()

    def _partir(self):
        self.b, self.tic, self.P, self.vuelta = 0.0, -1, 0.72, 0
        self.cola = []                                 # cosas por pasar: (beat, función)
        self.base = [[self.c(k % 2), self.c(k % 2), -9.0, 1.0] for k in range(N)]   # parte prendido en dos colores
        self.golpes = [[NEGRO, -99.0, 0.0, 1.0] for _ in range(N)]
        self.energia, self.drop = 0.3, 0.0

    # --- lo que usan las rutinas ---
    def c(self, j):
        if self.pals is None:                          # colores de la canción: el suyo, el contrario y dos amigos
            h = VIBRA["tono"] + self.vuelta * 0.09
            return hsv(h + (0.0, 0.45, 0.14, 0.62)[j % 4])
        p = self.pals[self.vuelta % len(self.pals)]
        return p[j % len(p)]

    def pintar(self, focos, col, en=0.0, dura=0.3):    # cambia la base (focos "1".."6") y la deja así
        def f():
            for x in focos:
                k = int(x) - 1
                self.base[k] = [self._base(k), col, self.b, dura]
        self._luego(en, f)

    def golpe(self, focos, col, fuerza=1.0, cola=1.1, en=0.0):   # prende de una y se va yendo
        def f():
            for x in focos:
                self.golpes[int(x) - 1] = [col, self.b, fuerza, cola]
        self._luego(en, f)

    def _luego(self, en, f):
        if en <= 0:
            f()
        else:
            self.cola.append((self.b + en, f))

    # --- motor ---
    def _base(self, k):
        a, z, b0, dura = self.base[k]
        return entre(a, z, suave((self.b - b0) / dura))

    def _avanzar(self, t):
        ahora, o = time.time(), OIDO
        if self.t is None or t < self.t - 1:
            self._partir()
            self.t, self.reloj = t, ahora
        if ahora - self.reloj < 0.015:
            return
        real, dt = min(0.3, ahora - self.reloj), max(0.0, min(0.6, t - self.t))
        self.reloj, self.t = ahora, t
        _vibra_actualizar(o)
        n, dg, P = o.pulso()
        seguro = o.confianza > 0.35
        if dt <= 0:                                    # botón Quieto
            return
        vel = dt / max(real, 1e-3)
        if seguro:
            m = 2 if P < self.rapida else 1            # canciones muy rápidas: a la mitad, para que no maree
            if vel < 0.75:                             # la velocidad va en mitades y dobles, así nunca se sale del ritmo
                m *= 2
            elif vel > 1.4:
                m *= 0.5
            self.P = P * m
            self.b += real / self.P
            fase = ((n % m) * P + dg) / self.P % 1.0 if m >= 1 else dg / self.P % 1.0
            err = (fase - self.b + 0.5) % 1.0 - 0.5
            self.b = max(self.b - 0.01, self.b + err * min(0.35, real * 5))
        elif o.golpes and o.desde_golpe() < 2.5 and o.largo > 0.03:
            # todavía no pilla el ritmo: espera cada golpe de verdad, no se mueve por su cuenta
            if o.golpes != self.oidos:
                self.b = max(self.b, math.floor(self.b) + 1.0) if self.b % 1 > 0.3 else self.b
            else:
                self.b = min(self.b + dt / self.P, math.floor(self.b) + 0.97)
        else:
            self.b += dt / self.P
        self.oidos = o.golpes
        self.energia += ((o.vibra()[1] if o.largo > 0.05 else 0.25) - self.energia) * min(1.0, real * 0.7)
        if self.cola:
            listos = [f for f in self.cola if f[0] <= self.b]
            self.cola = [f for f in self.cola if f[0] > self.b]
            for _, f in sorted(listos, key=lambda x: x[0]):
                f()
        tic = int(self.b * self.div)
        while self.tic < tic:
            self.tic += 1
            if self.tic and self.tic % (self.cada * self.div) == 0:
                self.vuelta += 1
            if getattr(o, "t_drop", 0) > self.drop + 1 and ahora - o.t_drop < 1:   # la canción revienta: cruce de triángulos
                self.drop = o.t_drop
                for j in range(4):
                    self.golpe("135" if j % 2 else "246", self.c(j), 1.0, 0.8, en=j * 0.5)
            self.rutina(self, self.tic)
        self.extra(o)

    def extra(self, o):                                # para los que escuchan caja y platillos
        pass

    def __call__(self, i, t):
        self._avanzar(t)
        k = k_(i)
        col, b0, fuerza, cola = self.golpes[k]
        x = (self.b - b0) / cola
        v = fuerza * (1 - suave(x)) if 0 <= x < 1 else 0.0
        return entre(escala(self._base(k), self.piso + 0.1 * OIDO.lenta), col, v)


def _azul_hielo(c):
    return entre(c, BLANCO, 0.55)


# ---- rutinas: n son medios beats (n par = cae el golpe) ----
def rt_pintor(s, n):                       # cada golpe pinta un foco, y ese color se queda
    if n % 2 == 0:
        j = n // 2
        x = "146352"[j % 6]
        col = s.c(j // 6 + (2 if j % 2 else 0))
        s.pintar(x, col, dura=0.15)
        s.golpe(x, entre(col, BLANCO, 0.2), 1.0, 2.6)


_BARRIDOS = ["1 2 3 4 5 6", "16 25 34", "135 246", "6 5 4 3 2 1", "34 25 16", "14 25 36", "25 1346", "1 5 3 6 2 4"]


def rt_barridos(s, n):                     # un color nuevo barre la pieza, cada vez con otro dibujo
    if n % 8 == 0:
        j = n // 8
        pasos = _BARRIDOS[j % len(_BARRIDOS)].split()
        salto = 2.4 / len(pasos)
        for m, x in enumerate(pasos):
            col = s.c(j + (1 if len(pasos) < 4 and m % 2 else 0))
            s.pintar(x, col, en=m * salto, dura=0.15)
            s.golpe(x, entre(col, BLANCO, 0.15), 1.0, 2.8, en=m * salto)


def rt_triangulos(s, n):                   # 2-4-6 y 1-3-5, con una frase de a dos al final
    if n % 16 == 0:
        s.pintar("135", s.c(n // 16), dura=0.4)
        s.pintar("246", s.c(n // 16 + 1), dura=0.4)
    if n % 2 == 0:
        j = n // 2 % 8
        x = ("246", "135", "246", "135", "15", "24", "15", "36")[j]
        s.golpe(x, s.c(n // 16 + 2 + j % 2), 1.0, 1.3)


def rt_pelotas(s, n):                      # dos luces frente a frente dan vueltas; cambian de sentido
    if n % 32 == 0:
        s.pintar("123456", s.c(n // 32 + 3), dura=1.0)
    if n % 2 == 0:
        j = n // 2
        p = j % 16 if j // 16 % 2 == 0 else 15 - j % 16
        s.golpe(str(p % 6 + 1), s.c(0), 1.0, 2.3)
        s.golpe(str((p + 3) % 6 + 1), s.c(1), 1.0, 2.3)


def rt_pregunta(s, n):                     # la izquierda pregunta, la derecha contesta en otro color
    if n % 32 == 0:
        s.pintar("123", s.c(n // 32), dura=0.5)
        s.pintar("456", s.c(n // 32 + 1), dura=0.5)
    q = n % 16
    frase = ("1 2 3 _ _ _ _ _ 6 5 4 _ _ _ _ _", "13 _ 2 _ 13 _ _ _ 46 _ 5 _ 46 _ _ _", "3 _ 3 2 1 _ _ _ 4 _ 4 5 6 _ _ _",
             "2 _ 5 _ 1 _ 6 _ 3 _ 4 _ 123 _ 456 _")[n // 16 % 4].split()[q]
    if frase != "_":
        izq = frase[0] in "123"
        s.golpe(frase, s.c(2 if izq else 3), 1.0, 1.7)


def rt_relampago(s, n):                    # base profunda y un destello helado 1-4-6-3-5, como el que te gustó
    if n % 32 == 0:
        s.pintar("135", s.c(0), dura=1.0)
        s.pintar("246", s.c(1), dura=1.0)
    q = n % 16
    if q < 8 and q % 4 == 0:
        s.golpe("25" if q == 0 else "14" if n // 16 % 2 else "36", s.c(2), 0.9, 1.8)
    if q >= 9 and q <= 13:
        x = ("14635", "53641", "25163")[n // 16 % 3][q - 9]
        s.golpe(x, _azul_hielo(s.c(3)), 1.0, 1.6)


def rt_eco(s, n):                          # un golpe que rebota en los vecinos y vuelve del frente
    if n % 32 == 0:
        s.pintar("123456", s.c(n // 32), dura=0.8)
    if n % 4 == 0:
        k = (0, 3, 5, 2, 4, 1)[n // 4 % 6]
        col = s.c(n // 32 + 1 + n // 4 % 2)
        for d, fza, en in ((0, 1.0, 0), (1, 0.75, 0.5), (-1, 0.75, 0.5), (2, 0.5, 1.0), (-2, 0.5, 1.0), (3, 0.9, 1.5)):
            s.golpe(str((k + d) % 6 + 1), col if d != 3 else s.c(n // 32 + 3), fza, 1.2, en=en)


def rt_contrabajo(s, n):                   # pum al medio (2-5), y las puntas contestan a destiempo
    if n % 32 == 0:
        s.pintar("25", s.c(n // 32), dura=0.5)
        s.pintar("1346", s.c(n // 32 + 1), dura=0.5)
    q = n % 8
    if q in (0, 4):
        s.golpe("25", s.c(n // 32 + 2), 1.0, 1.5)
    elif q in (3, 6, 7):
        s.golpe({3: "16", 6: "34", 7: "14" if n // 8 % 2 else "36"}[q], s.c(n // 32 + 3), 0.85, 1.0)


def rt_equis(s, n):                        # las diagonales se cruzan y van quedando pintadas
    if n % 4 == 0:
        j = n // 4
        x = ("14", "36", "25", "36", "14", "25")[j % 6]
        s.pintar(x, s.c(j), dura=0.2)
        s.golpe(x, entre(s.c(j), BLANCO, 0.25), 1.0, 2.2)
    elif n % 4 == 2:
        s.golpe(("25", "14", "36")[n // 4 % 3], s.c(n // 4 + 2), 0.6, 1.0)


def rt_solista(s, n):                      # una canta largo y dos le hacen coro
    if n % 32 == 0:
        s.pintar("123456", s.c(n // 32 + 2), dura=1.0)
    if n % 8 == 0:
        s.golpe("153624"[n // 8 % 6], s.c(0), 1.0, 4.2)
    elif n % 8 in (3, 5):
        yo = "153624"[n // 8 % 6]
        coro = [x for x in ("246" if yo in "135" else "135")]
        s.golpe(coro[(n // 8) % 3] + coro[(n // 8 + 1) % 3], s.c(1), 0.8, 1.2)


def rt_filas(s, n):                        # una ola de color va y vuelve por las filas, y en cada vuelta pinta
    if n % 2 == 0:
        j = n // 2
        x = ("16", "25", "34", "25")[j % 4]
        s.golpe(x, s.c(j // 4 + 1), 1.0, 1.8)
        if j % 4 < 3 and j // 4 % 2 == 0:
            s.pintar(x, s.c(j // 8), en=0.5, dura=0.6)


_SUAVES, _MOVIDAS = (rt_pintor, rt_eco, rt_relampago, rt_solista, rt_barridos), (rt_triangulos, rt_contrabajo, rt_pelotas, rt_pregunta, rt_equis, rt_filas)


def rt_todo(s, n):                         # arma un show: elige la rutina según cómo va la canción
    if n % 32 == 0:
        lista = _MOVIDAS if s.energia > 0.42 else _SUAVES
        anterior = getattr(s, "toca", None)
        s.toca = random.choice([r for r in lista if r is not anterior])
        s.pintar("135", s.c(0), dura=0.5)
        s.pintar("246", s.c(1), dura=0.5)
    s.toca(s, n)


_PIEZA = [   # clave, nombre, descripción, rutina, paletas (None = las elige la canción), piso, intensidad, dibujo de la tarjeta
    ("pz_vibra", "DJ de pieza", "Mezcla todas las de abajo y elige según cómo va la canción", rt_todo, None, .34, 90, "246 135 246 135|1 4 6 3 5 2|16 25 34 25"),
    ("pz_pintor", "Pintor", "Cada golpe pinta un foco de otro color, y así se queda", rt_pintor, _PALS_PZ, .5, 90, "1 14 146 1346 13456 123456"),
    ("pz_barridos", "Barridos", "Un color nuevo cruza la pieza, cada vez con otro dibujo", rt_barridos, _PALS_PZ, .5, 90, "1 2 3 4 5 6 _ _|16 25 34 _|135 246 _"),
    ("pz_tri", "Dos, cuatro, seis", "2-4-6, después 1-3-5, y remata la 1 con la 5", rt_triangulos, _PALS_PZ, .3, 90, "246 135 246 135 15 24 15 36"),
    ("pz_pelotas", "Dos que se siguen", "Dos luces dan la vuelta al riel, siempre frente a frente", rt_pelotas, _PALS_PZ, .28, 90, "1/4 2/5 3/6 4/1 5/2 6/3"),
    ("pz_pregunta", "Pregunta y respuesta", "La izquierda toca una frase y la derecha le contesta", rt_pregunta, _PALS_PZ, .28, 90, "1 2 3 _ 6 5 4 _|13 2 13 _ 46 5 46 _"),
    ("pz_relampago", "Destello 1-4-6-3-5", "Base oscura y un destello helado que salta por la pieza", rt_relampago, [(_AZ, _VI, _MG, _CE), (_VI, _R, _N, _BL), (_AZ, _TQ, _RS, _CE)], .3, 85, "25:2 36:2 1 4 6 3 5 _"),
    ("pz_eco", "Eco", "Un golpe que rebota en los vecinos y vuelve del frente", rt_eco, _PALS_PZ, .28, 90, "1 26 35 4 4 35 26 1"),
    ("pz_bajo", "Contrabajo", "El bajo al medio y las puntas contestan a destiempo", rt_contrabajo, _PALS_PZ, .28, 90, "25 16 25 34 14 25 16 36"),
    ("pz_equis", "La equis", "Las diagonales se cruzan y van quedando pintadas", rt_equis, _PALS_PZ, .42, 90, "14 25 36 14 25 36"),
    ("pz_solista", "Solista y coro", "Un foco canta largo y otros dos le hacen coro", rt_solista, _PALS_PZ, .26, 85, "1:2 1/24 1:2 1/46|5:2 5/46 5:2 5/26"),
    ("pz_filas", "Va y vuelve", "Una ola de color cruza las filas y en cada pasada las pinta", rt_filas, _PALS_PZ, .4, 90, "16 25 34 25"),
]
for _clave, _nom, _desc, _rut, _ps, _piso, _bri, _dib in _PIEZA:
    _p4 = list((_ps or _PALS_PZ)[0])
    EFECTOS[_clave] = (_nom, "", "DJ para la pieza", _desc, _p4[:3], _Show(_rut, _ps, _piso), 0.06, True)
    COREO_DE[_clave] = [_dib, 0.6, 0.3, [list(c) for c in _p4]]
    AJUSTE_REC[_clave] = (100, _bri)


# ======================================================================
#  DJ EN VIVO: estilos de club, escritos como una batería (pasos por compás).
#  Cada paso: focos + color (a b c d = colores, w = casi blanco); "/" junta grupos y "." es silencio.
#  Todos hacen redoble cada 8 compases, crean tensión cuando la canción suelta el bajo y revientan cuando vuelve.
# ======================================================================
_PALS_CLUB = [(_MG, _CE, _VI, _N), (_R, _AZ, _MG, _AM), (_VI, _V, _MG, _CE), (_AZ, _N, _CE, _RS), (_R, _VI, _N, _CE), (_TQ, _MG, _AZ, _AM)]
_PALS_ARCO = [(_R, _AM, _V, _CE, _AZ, _MG), (_MG, _AZ, _CE, _V, _AM, _R)]


class _Club(_Show):
    div, rapida = 4, 0.34

    def __init__(self, compases, pals=_PALS_CLUB, piso=0.06, cola=1.0, brillos=False, caja=None):
        self.compases = [c.split() for c in compases]
        self.cola_pasos, self.brillos, self.con_caja, self.nombre = cola, brillos, caja, ""
        super().__init__(type(self).tocar, pals, piso, cada=32)

    def _partir(self):
        super()._partir()
        self.sin_bajo, self.oi = 0, {}

    def escena(self, n):                               # qué compases tocan ahora (el DJ en vivo lo cambia)
        return self

    def tono(self, letra):
        return entre(self.c(0), BLANCO, 0.75) if letra == "w" else self.c("abcdef".index(letra))

    def tocar(self, n):
        o, beat = OIDO, n // 4
        if n % 4 == 0:
            flojo = o.confianza > 0.35 and o.bajo_base > 0.06 and o.bajo_corto < 0.45 * o.bajo_base
            if flojo:
                self.sin_bajo += 1
            else:
                if self.sin_bajo >= 6:                 # volvió el bajo: revienta
                    self.vuelta += 1
                    self.golpe("123456", self.tono("w"), 1.0, 2.0)
                    self.pintar("135", self.c(0), dura=0.2)
                    self.pintar("246", self.c(1), dura=0.2)
                    self.sin_bajo = 0
                    return
                self.sin_bajo = 0
            if beat % 32 == 0:
                self.pintar("135", self.c(0), dura=0.3)
                self.pintar("246", self.c(1), dura=0.3)
        if self.sin_bajo >= 4:                         # sin bajo: una luz da vueltas cada vez más rápido
            paso = 4 if self.sin_bajo < 8 else 2 if self.sin_bajo < 16 else 1
            if n % paso == 0:
                k = n // paso
                self.golpe(str(k % 6 + 1), self.c(k // 6), 1.0, paso * 0.75)
            return
        if n % 128 >= 124:                             # redoble antes de cambiar de frase
            j = n % 128 - 124
            self.golpe(("16", "25", "34", "25")[j], self.tono("w"), 1.0, 0.5)
            return
        e = self.escena(n)
        comp = e.compases[n // 16 % len(e.compases)]
        salto = 16 // len(comp)
        if n % salto:
            return
        x = comp[n % 16 // salto]
        if x != ".":
            for g in x.split("/"):
                self.golpe(g[:-1], self.tono(g[-1]), 1.0, e.cola_pasos)

    def extra(self, o):
        e = self.escena(None)
        for que, si in (("plat", e.brillos), ("caja", e.con_caja)):
            v = o.cuenta[que]
            if v != self.oi.get(que, v) and si and o.largo > 0.04 and self.sin_bajo < 4:
                if que == "caja":
                    self.golpe(si[v % len(si)], self.c(3), 1.0, 0.9)
                else:                                  # platillos: chispa en un foco que esté apagado
                    libres = [k for k in range(N) if self.b - self.golpes[k][1] > 0.6 * self.golpes[k][3]]
                    if libres:
                        self.golpe(str(random.choice(libres) + 1), self.tono("w"), 0.75, 0.4)
            self.oi[que] = v


class _EnVivo(_Club):
    """Elige la escena según la fuerza de la canción y usa los colores de su vibra."""
    def escena(self, n):
        if n is not None and (n % 128 == 0 or self.toca is None):
            suaves, fuertes = ("dv_escenario", "dv_pingpong", "dv_palmas", "dv_perreo"), ("dv_carrera", "dv_laser", "dv_triangulos", "dv_contra", "dv_palmas", "dv_perreo", "dv_rayo")
            lista = [k for k in (fuertes if self.energia > 0.4 else suaves) if k in CLUB and CLUB[k] is not self.toca]
            self.toca = CLUB[random.choice(lista)]
        e = self.toca or self
        DJ["estilo"], DJ["sorpresa"] = ("Subida" if self.sin_bajo >= 4 else e.nombre), None
        return e

    def _partir(self):
        super()._partir()
        self.toca = None


class _Subida(_Club):
    """Cuatro compases que suman focos y velocidad, un silencio y la caída."""
    def tocar(self, n):
        q = n % 128
        if q == 0:
            self.vuelta += 1 if n else 0
            self.golpe("123456", self.tono("w"), 1.0, 2.2)
        if q < 64:                                     # la fiesta
            if q % 4 == 0 and q:
                self.golpe("246" if q % 8 else "135", self.c(q // 4 % 2), 1.0, 1.1)
            elif q % 4 == 2:
                self.golpe("14 25 36 25".split()[q // 4 % 4], self.c(2), 0.8, 0.6)
        elif q < 124:                                  # la subida
            r = q - 64
            paso = 4 if r < 16 else 2 if r < 40 else 1
            if r % paso == 0:
                j = r // paso
                cuantos = 1 + r // 24
                for m in range(cuantos):
                    self.golpe(str((j + m * 3) % 6 + 1), entre(self.c(m), BLANCO, r / 120), 1.0, paso * 0.45)
        # los últimos 4 pasos van a oscuras: el silencio antes de reventar


_CLUB_DEF = [   # clave, nombre, descripción, paletas, piso, estela, chispas con platillos, grupos que contestan la caja, compases
    ("dv_palmas", "Bombo y palmas", "El bombo al medio, las palmas en las puntas y chispas con los platillos", _PALS_CLUB, .05, .95, True, None,
     ["25a . 16b . 25a 25a 16b 34c", "25a . 34b . 25a 25a 34b 16c", "25a . 16b . 25a 25a 16b 34c", "25a 14c 36b . 25a 36c 14b 25b"]),
    ("dv_carrera", "Persecución", "Dos luces corren enfrentadas y se devuelven en cada frase", _PALS_CLUB, .05, .9, False, None,
     ["1a/4b 2a/5b 3a/6b 4a/1b 5a/2b 6a/3b 1a/4b 2a/5b", "3a/6b 4a/1b 5a/2b 6a/3b 1a/4b 2a/5b 3a/6b 4a/1b",
      "6a/3b 5a/2b 4a/1b 3a/6b 2a/5b 1a/4b 6a/3b 5a/2b", "4a/1b 3a/6b 2a/5b 1a/4b 6c/3d 5c/2d 4c/1d 3c/6d"]),
    ("dv_laser", "Láser", "Una luz rapidísima cose la pieza de lado a lado, en dos colores", _PALS_CLUB, .03, .42, False, None,
     ["1a 4b 2a 5b 3a 6b 1a . 3b 6a 2b 5a 1b 4a . .", "16a . 25b . 34a . 25b . 1a 2a 3a 4b 5b 6b . .",
      "1a 4b 2a 5b 3a 6b 1a . 3b 6a 2b 5a 1b 4a . .", "135c . 246d . 135c . 246d . 6a 5a 4a 3b 2b 1b . ."]),
    ("dv_triangulos", "Triángulos", "2-4-6 contra 1-3-5, y al final de la frase se apuran", _PALS_CLUB, .05, 1.1, False, None,
     ["246a . 135b . 246a . 135b .", "246a . 135b . 246a . 15c 24c", "246a . 135b . 246a . 135b .", "246a 135b 246a 135b 14c 25d 36c 15d"]),
    ("dv_perreo", "Perreo", "Marca el tumpa-tumpa: medio, puntas, frente", _PALS_CLUB, .06, .85, True, None,
     ["25a . . 16b . . 34b . 25a . . 16b . . 34b .", "25a . . 16b . . 34b . 25a . . 34c . . 16c .",
      "25a . . 16b . . 34b . 25a . . 16b . . 34b .", "14a . . 36b . . 14b . 25d . . 1c 2c 3c 4c 5c"]),
    ("dv_pingpong", "Ping-pong", "Un lado tira, el otro se la devuelve", _PALS_CLUB, .06, 1.0, False, None,
     ["123a . . 3a 456b . . 4b", "1a 3a 2a . 6b 4b 5b .", "123a . . 3a 456b . . 4b", "2c . 5d . 13a . 46b ."]),
    ("dv_rayo", "Relámpago 1-4-6-3-5", "El salto de la tormenta, justo antes de cada compás", _PALS_CLUB, .06, .7, False, None,
     ["25a . . . 14b . . . 25a . . 1w 4w 6w 3w 5w", "25a . . . 36b . . . 25a . . 5w 3w 6w 4w 1w"]),
    ("dv_contra", "Contragolpe", "Un color cae en el golpe y el otro, justo entremedio", _PALS_CLUB, .04, .6, False, None,
     ["14a 25b 36a 25b 14a 25b 36a 25b", "135a 2b 135a 4b 135a 6b 135a 4b", "14a 25b 36a 25b 14a 25b 36a 25b", "246b 1a 246b 3a 246b 5a 246b 3a"]),
    ("dv_escenario", "Escenario", "Fondo de color profundo y focos claros que van eligiendo su lugar", _PALS_CLUB, .34, 1.6, False, None,
     ["1w . 5w . 3w . 6w .", "2w . 4w . 1w . 5w .", "16c . 25c . 34c . 25c .", "3w . 6w . 2w . 14w ."]),
    ("dv_apagon", "Apagón", "Todo negro, y solo los golpes importantes prenden la pieza", _PALS_CLUB, 0, 1.5, False, None,
     ["123456a . . . 14b . . .", "36c . . . 25b . 25b .", "123456a . . . 14b . . .", "1c . 5c . 3c . 46b ."]),
    ("dv_arco", "Arcoíris de club", "Los seis colores corren por el riel y cambian de lugar", _PALS_ARCO, .12, 1.3, True, None,
     ["14a 25b 36c 14d 25e 36f 14a 25b", "1a 2b 3c 4d 5e 6f 135a 246d", "36c 14d 25e 36f 14a 25b 36c 14d", "6f 5e 4d 3c 2b 1a 246b 135e"]),
    ("dv_oido", "Batería", "Cada parte con sus focos: bombo al medio, caja en las puntas, platillos en los libres", _PALS_CLUB, .05, 1.0, True, ("16", "34", "14", "36"),
     ["25a . . . 25a . . .", "25a . . . 25a . 25b ."]),
]
CLUB = {}
for _clave, _nom, _desc, _ps, _piso, _cola, _bri, _caja, _comp in _CLUB_DEF:
    CLUB[_clave] = _Club(_comp, _ps, _piso, _cola, _bri, _caja)
    CLUB[_clave].nombre = _nom
CLUB["dv_subida"] = _Subida(["."], _PALS_CLUB, .05)
for _vieja in ("dj", "dj_tierno", "dj_onda", "dj_fiesta", "dj_experimental"):
    EFECTOS.pop(_vieja)
EFECTOS["dj"] = ("DJ en vivo", "", "DJ en vivo", "Saca los colores de la canción y va cambiando de estilo solo", [_MG, _VI, _CE], _EnVivo(["."], None, .06), 0.04, True)
for _clave, _nom, _desc, _ps, *_ in _CLUB_DEF[:7] + [("dv_subida", "Subida y caída", "Acelera, se queda un segundo a oscuras y revienta", _PALS_CLUB)] + _CLUB_DEF[7:]:
    EFECTOS[_clave] = (_nom, "", "DJ en vivo", _desc, list(_ps[0]), CLUB[_clave], 0.04, True)


# ======================================================================
#  EFECTOS VIVOS: cada uno es una pequeña simulación con su propia historia, no un mismo dibujo con otro color.
#  Reciben una paleta, así que también los usa "Inventa una".
#  El riel: 0..5 = focos 1..6.  Izquierda 0-1-2 (cerca -> fondo), derecha 3-4-5 (fondo -> cerca).
# ======================================================================
def _suma(a, b, f=1.0):
    return [min(255.0, a[j] + b[j] * f) for j in range(3)]


def _mez(a, b, f):
    f = 0.0 if f < 0 else 1.0 if f > 1 else f
    return [a[j] + (b[j] - a[j]) * f for j in range(3)]


def _aro(a, b):                        # distancia dando la vuelta al riel
    d = abs(a - b) % 6
    return min(d, 6 - d)


class _Vivo:
    DT = 1 / 50

    def __init__(self, pal):
        self.pal, self.t = [tuple(c) for c in pal], None

    def c(self, j):
        return self.pal[int(j) % len(self.pal)]

    def partir(self):
        pass

    def paso(self, dt):
        pass

    def decae(self, dt, cola):         # todo se va apagando (para los que pintan golpes)
        f = math.exp(-dt / cola)
        self.luz = [[v * f for v in x] for x in self.luz]

    def __call__(self, i, t):
        if self.t is None or t < self.t - 0.5 or t > self.t + 3:
            self.r, self.luz, self.s, self.t = random.Random(), [[0.0] * 3 for _ in range(N)], 0.0, t
            self.partir()
            for _ in range(5):
                self.paso(self.DT)
        while self.t + self.DT <= t:
            self.t += self.DT
            self.s += self.DT
            self.paso(self.DT)
        return tuple(int(max(0, min(255, v))) for v in self.luz[k_(i)])


# ---------------- tranquilos ----------------
class V_Lava(_Vivo):                   # tres gotas gordas que suben, se juntan y se separan
    def paso(self, dt):
        s = self.s
        gotas = [(2.5 + 2.6 * math.sin(s * .31) + .8 * math.sin(s * .77), 1), (2.5 + 2.7 * math.sin(s * .23 + 2), 2), (2.5 + 2.4 * math.cos(s * .41 + 1), 3)]
        for k in range(N):
            col = [v * .22 for v in self.c(0)]
            for x, j in gotas:
                col = _mez(col, self.c(j), 1.15 * math.exp(-((k - x) / .85) ** 2))
            self.luz[k] = col


class V_Agua(_Vivo):                   # reflejos del agua en el techo
    def paso(self, dt):
        s = self.s * 1.6
        for k in range(N):
            a = math.sin(s * 1.1 + k * 1.7) + math.sin(s * 1.63 - k * 2.3) + math.sin(s * .7 + k * .9)
            b = max(0.0, a / 3) ** 2.2
            self.luz[k] = _mez(_mez(self.c(0), self.c(1), .5 + .5 * math.sin(s * .35 + k)), _mez(self.c(2), BLANCO, .4), b * 1.5)
            self.luz[k] = [v * (.45 + .75 * b) for v in self.luz[k]]


class V_Pendulos(_Vivo):               # seis péndulos de distinto largo: se desordenan y cada tanto vuelven a juntarse
    def paso(self, dt):
        for k in range(N):
            x = math.cos(2 * math.pi * self.s * (14 + k) / 40)
            self.luz[k] = [v * (.25 + .75 * abs(x) ** .7) for v in (self.c(0) if x > 0 else self.c(1))]


class V_Planetas(_Vivo):               # tres luces en órbita; cuando se alcanzan, sus colores se suman
    def paso(self, dt):
        s = self.s
        for k in range(N):
            col = [4.0, 2.0, 10.0]
            for vel, j, ancho in ((.55, 0, .75), (-.34, 1, .95), (.19, 2, 1.2)):
                col = _suma(col, self.c(j), math.exp(-(_aro(k, s * vel % 6) / ancho) ** 2))
            self.luz[k] = col


class V_Luciernagas(_Vivo):            # se prenden una a una en la oscuridad, y a veces se contestan
    def partir(self):
        self.v, self.prox = [[-9.0, 0] for _ in range(N)], 0.3

    def paso(self, dt):
        if self.s > self.prox:
            k = self.r.choice([k for k in range(N) if self.s - self.v[k][0] > 2.2] or [0])
            self.v[k] = [self.s, self.r.randrange(1, 5)]
            if self.r.random() < .4:
                self.v[(k + 3) % 6] = [self.s + .45, self.v[k][1]]
            self.prox = self.s + self.r.uniform(.35, 1.3)
        for k in range(N):
            e = self.s - self.v[k][0]
            b = 0 if e < 0 else e / .35 if e < .35 else max(0.0, 1 - (e - .35) / 1.9) ** 1.6
            self.luz[k] = _mez([v * .07 for v in self.c(0)], self.c(self.v[k][1]), b)


class V_Fogata(_Vivo):                 # llamas con ráfagas de viento
    def partir(self):
        self.f, self.meta = [.5] * N, [.5] * N

    def paso(self, dt):
        viento = .5 + .5 * math.sin(self.s * .5) * math.sin(self.s * .17)
        for k in range(N):
            if self.r.random() < dt * (5 + 7 * viento):
                self.meta[k] = self.r.uniform(.12, 1)
            self.f[k] += (self.meta[k] - self.f[k]) * dt * 9
            x = self.f[k] * (len(self.pal) - 1)
            self.luz[k] = [v * (.25 + .8 * self.f[k]) for v in _mez(self.c(int(x)), self.c(min(len(self.pal) - 1, int(x) + 1)), x % 1)]


class V_Tormenta(_Vivo):               # nubes pesadas y, cada tanto, un rayo que salta 1-4-6-3-5
    def partir(self):
        self.rayo, self.n = 3.0, 0

    def paso(self, dt):
        for k in range(N):
            x = .5 + .5 * math.sin(self.s * .4 + k * 1.1) * math.sin(self.s * .23 - k * .6)
            self.luz[k] = [v * (.2 + .5 * x) for v in _mez(self.c(0), self.c(1), x)]
        e = self.s - self.rayo
        if e > 0:
            for m, k in enumerate((0, 3, 5, 2, 4)):
                q = e - m * .09
                if q > 0:
                    self.luz[k] = _mez(self.luz[k], _mez(self.c(2), BLANCO, .7), math.exp(-q / (.16 if m < 4 else .5)))
            if e > 2.5:
                self.rayo = self.s + self.r.uniform(2, 7)


class V_Tinta(_Vivo):                  # cae una gota de tinta en un foco y el color se corre a los vecinos
    def partir(self):
        self.luz, self.prox, self.n = [list(map(float, self.c(0))) for _ in range(N)], .2, 1

    def paso(self, dt):
        if self.s > self.prox:
            self.gota, self.col, self.n = self.r.randrange(N), self.c(self.n), self.n + 1
            self.prox = self.s + self.r.uniform(2.2, 3.8)
            self.fin = self.s + .9
        if self.s < getattr(self, "fin", 0):
            self.luz[self.gota] = _mez(self.luz[self.gota], self.col, dt * 12)
        v = [list(x) for x in self.luz]
        for k in range(N):
            for j in range(3):
                self.luz[k][j] += dt * .85 * (v[k - 1][j] + v[(k + 1) % 6][j] - 2 * v[k][j])


class V_Eclipse(_Vivo):                # una sombra da la vuelta, con un borde de luz que la sigue
    def paso(self, dt):
        x = self.s * .42 % 6
        for k in range(N):
            d = (k - x + 3) % 6 - 3
            base = _mez(self.c(0), self.c(1), .5 + .5 * math.sin(self.s * .2 + k * .5))
            borde = math.exp(-((d + 1.35) / .42) ** 2)
            sombra = math.exp(-(d / 1.0) ** 4)
            self.luz[k] = _mez([v * (1 - .97 * sombra) for v in base], _mez(self.c(2), BLANCO, .45), borde)


class V_Marea(_Vivo):                  # dos colores se disputan la orilla: uno entra, el otro se retira
    def paso(self, dt):
        borde = 2.5 + 2.6 * math.sin(self.s * .45) + .5 * math.sin(self.s * 1.3)
        for k in range(N):
            d = k - borde
            self.luz[k] = _mez(self.c(0), self.c(1), .5 + d * 1.2)
            self.luz[k] = _mez([v * .8 for v in self.luz[k]], _mez(self.c(2), BLANCO, .6), .85 * math.exp(-(d / .5) ** 2))


# ---------------- locos ----------------
class V_Pelota(_Vivo):                 # una pelota cae por el riel, rebota cada vez menos y la vuelven a lanzar
    def partir(self):
        self.y, self.v, self.n = 5.0, 0.0, 0

    def paso(self, dt):
        self.v -= 11 * dt
        self.y += self.v * dt
        self.decae(dt, .13)
        if self.y < 0:
            self.y, self.v, self.n = 0.0, -self.v * .8, self.n + 1
            self.golpe = self.s
            if self.v < 2.2:
                self.v = 10.4
        for k in range(N):
            f = math.exp(-((k - self.y) / .55) ** 2)
            if f > .05:
                self.luz[k] = [max(a, b * f) for a, b in zip(self.luz[k], self.c(self.n))]
        if self.s - getattr(self, "golpe", -9) < .05:
            self.luz[0] = [255.0, 255.0, 255.0]


class V_Billar(_Vivo):                 # tres bolas corren por el riel y se pegan entre ellas
    def partir(self):
        self.x, self.v, self.choque = [0.0, 2.0, 4.0], [3.2, -1.4, .6], [-9.0] * 3

    def paso(self, dt):
        for a in range(3):
            self.x[a] = (self.x[a] + self.v[a] * dt) % 6
            self.v[a] *= 1 - .05 * dt
        for a, b in ((0, 1), (1, 2), (0, 2)):
            d = (self.x[a] - self.x[b] + 3) % 6 - 3
            if abs(d) < .5 and (self.v[a] - self.v[b]) * d < 0:
                self.v[a], self.v[b] = self.v[b], self.v[a]
                self.choque[a] = self.choque[b] = self.s
        if sum(abs(v) for v in self.v) < 3.2:
            self.v = [self.r.choice((-1, 1)) * self.r.uniform(2, 5) for _ in range(3)]
        for k in range(N):
            col = [0.0, 0.0, 6.0]
            for a in range(3):
                col = _suma(col, _mez(self.c(a), BLANCO, .8 * math.exp(-(self.s - self.choque[a]) / .12)), math.exp(-(_aro(k, self.x[a]) / .5) ** 2))
            self.luz[k] = col


class V_Culebra(_Vivo):                # una culebra persigue comida, crece, y cuando llena el riel revienta
    def partir(self):
        self.x, self.largo, self.sig, self.fin, self.comida = 0, 1, 0.0, 0.0, 3

    def paso(self, dt):
        if self.fin:
            e = self.s - self.fin
            self.luz = [[v * math.exp(-e * 3) for v in (BLANCO if e < .1 else self.c(2))]] * N
            self.luz = [list(x) for x in self.luz]
            if e > 1.2:
                self.partir()
                self.sig = self.s
            return
        if self.s > self.sig:
            self.sig = self.s + max(.1, .3 - .035 * self.largo)
            self.x = (self.x + 1) % 6
            if self.x == self.comida:
                self.largo += 1
                libres = [k for k in range(N) if (self.x - k) % 6 >= self.largo]
                if not libres:
                    self.fin = self.s
                    return
                self.comida = self.r.choice(libres)
        for k in range(N):
            d = (self.x - k) % 6
            if d < self.largo:
                self.luz[k] = [v * (1 - .65 * d / max(1, self.largo)) for v in _mez(self.c(0), BLANCO, .35 if d == 0 else 0)]
            else:
                self.luz[k] = [v * (.5 + .5 * math.sin(self.s * 9)) for v in self.c(1)] if k == self.comida else [0.0, 0.0, 0.0]


class V_Ruleta(_Vivo):                 # gira rapidísimo, frena, y el foco ganador celebra
    def partir(self):
        self.x, self.v, self.n, self.gana = 0.0, self.r.uniform(17, 23), getattr(self, "n", -1) + 1, 0.0

    def paso(self, dt):
        self.decae(dt, .11)
        if self.gana:
            e, k = self.s - self.gana, round(self.x) % 6
            for j in range(N):
                self.luz[j] = [v * .12 for v in self.c(self.n + 1)]
            self.luz[k] = _mez(self.c(self.n), BLANCO, .5 + .5 * math.sin(e * 13))
            if e > 1.1:
                q = int((e - 1.1) / .13)
                for j in range(N):
                    if _aro(j, k) <= q:
                        self.luz[j] = list(self.c(self.n))
            if e > 2.8:
                self.partir()
            return
        self.v *= math.exp(-dt * .62)
        self.x = (self.x + self.v * dt) % 6
        if self.v < .75:
            self.gana = self.s
        self.luz[round(self.x) % 6] = list(map(float, _mez(self.c(self.n), BLANCO, .3)))


class V_Fuegos(_Vivo):                 # sube un cohete por un lado, revienta al fondo y caen las brasas
    def partir(self):
        self.t0, self.lado, self.n = self.s, self.r.random() < .5, getattr(self, "n", -1) + 1

    def paso(self, dt):
        e, orden = self.s - self.t0, (0, 1, 2, 3, 4, 5) if self.lado else (5, 4, 3, 2, 1, 0)
        self.decae(dt, .16 if e < .75 else .55)
        if e < .75:
            self.luz[orden[min(2, int(e / .25))]] = [255.0, 150.0, 60.0]
        elif e < .83:
            self.luz[orden[2]] = self.luz[orden[3]] = [255.0, 255.0, 255.0]
        elif e < 1.25:
            for j in range(N):
                if abs(j - 2.5) < (e - .8) * 8 and not getattr(self, "q%d" % j, 0) == self.n + 1:
                    setattr(self, "q%d" % j, self.n + 1)
                    self.luz[j] = list(map(float, self.c(self.n + (j % 2))))
        elif self.r.random() < dt * 9 * max(0, 2.6 - e):
            self.luz[self.r.randrange(N)] = [v * .8 for v in _mez(self.c(self.n), (255, 220, 150), .5)]
        if e > 2.9 + self.r.random():
            self.partir()


class V_Contagio(_Vivo):               # un color se contagia de foco en foco hasta tomarse el riel; después aparece otro
    def partir(self):
        self.de, self.n, self.prox, self.brote = [0] * N, 1, .5, [-9.0] * N
        self.foco = {self.r.randrange(N)}

    def paso(self, dt):
        if self.s > self.prox:
            if len(self.foco) == N:
                self.n, self.foco = self.n + 1, set()
            orilla = [k for k in range(N) if k not in self.foco and (not self.foco or (k + 1) % 6 in self.foco or (k - 1) % 6 in self.foco)]
            k = self.r.choice(orilla)
            self.foco.add(k)
            self.de[k], self.brote[k] = self.n, self.s
            self.prox = self.s + (1.1 if len(self.foco) == N else self.r.uniform(.1, .42))
        for k in range(N):
            e = self.s - self.brote[k]
            self.luz[k] = _mez([v * .8 for v in self.c(self.de[k])], BLANCO, .9 * math.exp(-e / .1))


class V_Domino(_Vivo):                 # caen las fichas una tras otra, cada vez más rápido, y se paran de a una
    def partir(self):
        self.n = getattr(self, "n", -1) + 1
        self.t0 = self.s

    def paso(self, dt):
        e, cae = self.s - self.t0, [.5, 1.0, 1.36, 1.62, 1.8, 1.93]
        for k in range(N):
            if e < cae[k]:
                self.luz[k] = list(map(float, self.c(self.n)))
            elif e < 2.5 + (5 - k) * .2:
                q = e - cae[k]
                self.luz[k] = _mez([v * .07 for v in self.c(self.n + 1)], BLANCO, math.exp(-q / .13))
            else:
                self.luz[k] = _mez(self.luz[k], self.c(self.n + 1), dt * 14)
        if e > 4.0:
            self.partir()


class V_Carrera(_Vivo):                # dos corredores dan vueltas; se pasan, y el que gana pinta la meta
    def partir(self):
        self.x, self.v = [0.0, 0.0], [5.0, 5.0]
        self.gana, self.meta = None, self.r.randrange(3, 6) * 6

    def paso(self, dt):
        self.decae(dt, .09)
        if self.gana is not None:
            e = self.s - self.tg
            for k in range(N):
                self.luz[k] = [v * (.55 + .45 * math.sin(e * 9 - k * 1.05)) for v in self.c(self.gana)]
            if e > 1.9:
                self.partir()
            return
        for a in (0, 1):
            self.v[a] += (self.r.uniform(3.5, 9.5) - self.v[a]) * dt * 2.2
            self.x[a] += self.v[a] * dt
            k = int(self.x[a]) % 6
            self.luz[k] = [max(p, q) for p, q in zip(self.luz[k], self.c(a))]
            if self.x[a] > self.meta:
                self.gana, self.tg = a, self.s


class V_Batalla(_Vivo):                # dos ejércitos se empujan; hay chispas donde chocan, y uno gana
    def partir(self):
        self.f, self.v, self.gana = 2.5, 0.0, None

    def paso(self, dt):
        if self.gana is not None:
            e = self.s - self.tg
            for k in range(N):
                self.luz[k] = _mez(self.c(self.gana), BLANCO, .55 * max(0, math.sin(e * 7 - k)))
            if e > 1.8:
                self.partir()
            return
        self.v += self.r.uniform(-1, 1) * dt * 26 - self.v * dt * 1.2
        self.f += self.v * dt
        if self.f < -.6 or self.f > 5.6:
            self.gana, self.tg = (1 if self.f < 0 else 0), self.s
        for k in range(N):
            d = k - self.f
            self.luz[k] = [v * .85 for v in self.c(0 if d < 0 else 1)]
            if abs(d) < .75 and self.r.random() < .35:
                self.luz[k] = [255.0, 255.0, 255.0] if self.r.random() < .5 else list(map(float, self.c(2)))


class V_Palomitas(_Vivo):              # salta una, después otra… hasta que saltan todas, y se calma
    def paso(self, dt):
        self.decae(dt, .2)
        fase = self.s % 11
        ritmo = .8 + 15 * max(0, math.sin(min(1, fase / 9) * math.pi)) ** 3
        if self.r.random() < dt * ritmo:
            self.luz[self.r.randrange(N)] = list(map(float, _mez(self.c(self.r.randrange(len(self.pal))), BLANCO, .2)))
        self.luz = [[max(v, b * .05) for v, b in zip(x, self.c(0))] for x in self.luz]


class V_Cortocircuito(_Vivo):          # un foco falla, saltan chispas, se corta todo y vuelve de a uno
    def partir(self):
        self.t0, self.malo, self.parp, self.n = self.s, self.r.randrange(N), 1.0, getattr(self, "n", -1) + 1

    def paso(self, dt):
        e = self.s - self.t0
        for k in range(N):
            self.luz[k] = _mez(self.luz[k], self.c(self.n + k % 2), dt * 10) if e < 4.2 else self.luz[k]
        if 1.2 < e < 3.4:
            if self.r.random() < dt * 14:
                self.parp = self.r.choice((0.05, .3, 1, 1.0))
            self.luz[self.malo] = [v * self.parp for v in self.c(self.n + self.malo % 2)]
        elif 3.4 <= e < 4.2:
            for m, k in enumerate((self.malo, (self.malo + 1) % 6, (self.malo - 1) % 6, (self.malo + 2) % 6, (self.malo - 2) % 6, (self.malo + 3) % 6)):
                q = e - 3.4 - m * .1
                if q > 0:
                    self.luz[k] = [v * math.exp(-q / .09) for v in (190, 220, 255)]
        elif e >= 4.2:
            for m, k in enumerate((1, 4, 0, 3, 5, 2)):
                q = e - 5.0 - m * .22
                self.luz[k] = [0.0] * 3 if q < 0 else _mez(BLANCO, self.c(self.n + 1 + k % 2), q / .25)
            if e > 6.8:
                self.partir()


class V_Pinball(_Vivo):                # la bola rebota como loca entre los focos y cada tanto hace premio
    def partir(self):
        self.k, self.sig, self.n, self.premio = 0, 0.0, 0, -9.0

    def paso(self, dt):
        self.decae(dt, .2)
        e = self.s - self.premio
        if 0 <= e < 1.5:
            k = int(e / .085)
            self.luz[k % 6] = list(map(float, self.c(k // 6)))
            self.luz[(k + 3) % 6] = [255.0, 255.0, 255.0]
            return
        if self.s > self.sig:
            self.n += 1
            self.k = self.r.choice([j for j in range(N) if j != self.k])
            self.luz[self.k] = list(map(float, self.c(self.n)))
            self.sig = self.s + self.r.choice((.1, .13, .17, .3, .42))
            if self.n % 22 == 0:
                self.premio = self.s + .25


class V_PingPong(_Vivo):               # peloteo entre la 1 y la 6, cada vez más rápido, hasta que uno la pierde
    def partir(self):
        self.x, self.d, self.v, self.punto, self.n = 0.0, 1, 5.0, None, 0

    def paso(self, dt):
        self.decae(dt, .1)
        if self.punto is not None:
            e, lado = self.s - self.tp, (3, 4, 5) if self.punto else (0, 1, 2)
            for k in lado:
                self.luz[k] = [v * (.5 + .5 * math.cos(e * 16)) for v in self.c(1 if self.punto else 0)]
            if e > 1.3:
                self.partir()
            return
        self.x += self.d * self.v * dt
        if not 0 <= self.x <= 5:
            self.n += 1
            if self.n > 6 and self.r.random() < .22:
                self.punto, self.tp = self.x < 0, self.s
                return
            self.x, self.d, self.v = max(0, min(5, self.x)), -self.d, min(15, self.v * 1.13)
        self.luz[0] = [max(a, b * .4) for a, b in zip(self.luz[0], self.c(0))]
        self.luz[5] = [max(a, b * .4) for a, b in zip(self.luz[5], self.c(1))]
        self.luz[round(self.x)] = [255.0, 255.0, 255.0]


class V_Caleidoscopio(_Vivo):          # dibujos con simetría que se van transformando
    def partir(self):
        self.a, self.sig, self.modo = [self.c(0)] * N, 0.0, 0

    def paso(self, dt):
        if self.s > self.sig:
            self.sig = self.s + .62
            self.modo = self.r.randrange(4)
            x = [self.c(self.r.randrange(len(self.pal))) if self.r.random() < .82 else NEGRO for _ in range(3)]
            self.a = {0: [x[0], x[1], x[2], x[2], x[1], x[0]], 1: x + x, 2: [x[0], x[1]] * 3, 3: [x[0], x[0], x[1], x[1], x[2], x[2]]}[self.modo]
        for k in range(N):
            self.luz[k] = _mez(self.luz[k], self.a[k], dt * 11)


class V_Carrusel(_Vivo):               # toda la paleta gira, acelera hasta marearse y se devuelve
    def partir(self):
        self.x = 0.0

    def paso(self, dt):
        self.x += 8.5 * math.sin(self.s * .48) ** 3 * dt + .4 * dt
        n = len(self.pal)
        for k in range(N):
            q = (k / 6 * n + self.x * n / 6) % n
            self.luz[k] = _mez(self.c(int(q)), self.c(int(q) + 1), (q % 1 - .6) / .4)


class V_Choque(_Vivo):                 # una ola sale de la 1 y otra de la 6; chocan al fondo y salpican
    def partir(self):
        self.t0, self.n = self.s, getattr(self, "n", -1) + 1

    def paso(self, dt):
        e = self.s - self.t0
        self.decae(dt, .24)
        if e < 1.0:
            x = (e / 1.0) ** 1.7 * 2.6
            for k in (0, 1, 2):
                f = math.exp(-((k - x) / .5) ** 2)
                for j, col in ((k, self.c(self.n)), (5 - k, self.c(self.n + 1))):
                    self.luz[j] = [max(a, b * f) for a, b in zip(self.luz[j], col)]
        elif e < 1.08:
            self.luz[2] = self.luz[3] = [255.0] * 3
        elif e < 1.7:
            x = 2 - (e - 1.08) / .62 * 2.6
            for k in (0, 1, 2):
                f = .9 * math.exp(-((k - x) / .5) ** 2)
                mix = self.c(self.n + 2)
                for j in (k, 5 - k):
                    self.luz[j] = [max(a, b * f) for a, b in zip(self.luz[j], mix)]
        if e > 2.2:
            self.partir()


_E = lambda *x: [tuple(int(h[j:j + 2], 16) for j in (0, 2, 4)) for h in x]
CUENTOS = [   # clave, nombre, descripción, tranquilo o loco, clase, paleta, intensidad
    ("lava", "Lámpara de lava", "Tres gotas que suben, se juntan y se separan", "Tranquilas", V_Lava, _E("5a00ff", "ff2a00", "ff0090", "ffa000"), 80),
    ("agua", "Piscina de noche", "Los reflejos del agua moviéndose en el techo", "Tranquilas", V_Agua, _E("0030ff", "00c8ff", "00ffc0"), 80),
    ("pendulos", "Seis péndulos", "Parten juntos, se desordenan y cada tanto vuelven a calzar", "Tranquilas", V_Pendulos, _E("ff0050", "00a0ff"), 80),
    ("planetas", "Planetas", "Tres luces en órbita que mezclan sus colores al cruzarse", "Tranquilas", V_Planetas, _E("ff2000", "0040ff", "00ff60"), 85),
    ("luciernagas", "Luciérnagas", "Se prenden de a una en lo oscuro y a veces se contestan", "Tranquilas", V_Luciernagas, _E("001a80", "c8ff00", "ffd000", "60ff40", "ffa000"), 85),
    ("fogata", "Fogata", "Llamas con ráfagas de viento", "Tranquilas", V_Fogata, _E("a00000", "ff2800", "ff7800", "ffc040"), 80),
    ("tormenta", "Tormenta lejana", "Nubes moradas y, de repente, un rayo", "Tranquilas", V_Tormenta, _E("1800a0", "7000d0", "a0d0ff"), 85),
    ("tinta", "Gota de tinta", "Cae un color en un foco y se va corriendo a los demás", "Tranquilas", V_Tinta, _E("0028ff", "ff0060", "ffb000", "00d8a0", "a000ff", "ff3c00"), 85),
    ("eclipse", "Eclipse", "Una sombra da la vuelta, con un borde de luz", "Tranquilas", V_Eclipse, _E("ff3000", "ff0080", "ffd080"), 80),
    ("orilla", "La orilla", "Un color entra, el otro se retira, y queda la espuma", "Tranquilas", V_Marea, _E("0070ff", "ff8000", "a0fff0"), 80),
    ("pelota", "Pelota que rebota", "Cae, rebota cada vez menos y la vuelven a lanzar", "Locas", V_Pelota, _E("ff0060", "00d0ff", "ffc000", "40ff00", "a000ff"), 100),
    ("billar", "Billar", "Tres bolas que chocan y se pegan entre ellas", "Locas", V_Billar, _E("ff1800", "0060ff", "ffc800"), 100),
    ("culebra", "La culebra", "Come, crece, y cuando ocupa todo el riel revienta", "Locas", V_Culebra, _E("20ff00", "ff0030", "ffe000"), 95),
    ("ruleta", "Ruleta", "Gira, frena, y el foco que gana celebra", "Locas", V_Ruleta, _E("ff0028", "ffc000", "00b0ff", "ff00c0", "30ff40"), 100),
    ("fuegos", "Fuegos artificiales", "Sube el cohete, revienta al fondo y caen las brasas", "Locas", V_Fuegos, _E("ff0050", "ffb000", "00c0ff", "b000ff", "30ff60"), 100),
    ("contagio", "Contagio", "Un color se pega de foco en foco hasta tomarse todo", "Locas", V_Contagio, _E("ff0000", "0050ff", "ff9000", "c000ff", "00ff70"), 90),
    ("domino", "Dominó", "Caen una tras otra, cada vez más rápido", "Locas", V_Domino, _E("ff4800", "3000ff", "ff0090", "00c8b0"), 95),
    ("carrera", "Carrera", "Rojo contra azul dando vueltas: nunca sabes quién gana", "Locas", V_Carrera, _E("ff0020", "0070ff"), 100),
    ("batalla", "Batalla", "Dos colores se empujan y saltan chispas donde chocan", "Locas", V_Batalla, _E("ff1000", "0040ff", "ffc000"), 95),
    ("palomitas", "Palomitas", "Salta una, después otra, hasta que saltan todas", "Locas", V_Palomitas, _E("ff9000", "ffe060", "ff3000", "ffffff"), 100),
    ("corto", "Cortocircuito", "Un foco falla, se corta todo y vuelve de a uno", "Locas", V_Cortocircuito, _E("ff5000", "ff0080", "00b0ff", "7000ff"), 90),
    ("pinball", "Pinball", "La bola rebota como loca y cada tanto saca premio", "Locas", V_Pinball, _E("ff00a0", "00e0ff", "ffe000", "ff4000"), 100),
    ("pingpong", "Peloteo", "La 1 contra la 6, más rápido cada vez, hasta que alguien pierde", "Locas", V_PingPong, _E("ff3000", "0090ff"), 100),
    ("caleido", "Caleidoscopio", "Dibujos con simetría que se van transformando", "Locas", V_Caleidoscopio, _E("ff0070", "ffa000", "00c8ff", "7000ff", "00ff80"), 95),
    ("carrusel", "Carrusel", "Los colores giran, se aceleran hasta marearse y se devuelven", "Locas", V_Carrusel, _E("ff0000", "ffb000", "00ff60", "0060ff", "d000ff"), 95),
    ("choque", "Olas que chocan", "Una sale de la 1, otra de la 6, y salpican al fondo", "Locas", V_Choque, _E("00a0ff", "ff0080", "ffc000", "8000ff"), 100),
]
SUB_VIVOS = {"Tranquilas": "Se mueven solas, sin apuro", "Locas": "Cada una cuenta algo distinto"}
CLASE_VIVA = {}
for _clave, _nom, _desc, _grupo, _cls, _pal, _bri in CUENTOS:
    EFECTOS["viv_" + _clave] = (_nom, "", _grupo, _desc, _pal, _cls(_pal), 0.06 if _grupo == "Tranquilas" else 0.04, False)
    AJUSTE_REC["viv_" + _clave] = (100, _bri)
    CLASE_VIVA[_nom] = _cls
# ======================================================================
#  ESCENAS: compuestas como las de un iluminador.  Un color manda, otro acompaña y uno chico da el acento;
#  no todos los focos van igual de fuertes.  Las mezclas se hacen en OKLab (como ve el ojo), así no pasan por gris.
#  Los colores se escriben como se ven en pantalla y se traducen a lo que necesita la ampolleta.
#  Cada movimiento es una función (c = colores, k = foco 0 a 5, s = segundos) -> color
# ======================================================================
def _lab(rgb):
    r, g, b = [max(0.0, v / 255) for v in rgb]
    l, m, s = [x ** (1 / 3) for x in (.4122214708 * r + .5363325363 * g + .0514459929 * b, .2119034982 * r + .6806995451 * g + .1073969566 * b,
                                      .0883024619 * r + .2817188376 * g + .6299787005 * b)]
    return (.2104542553 * l + .7936177850 * m - .0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + .4505937099 * s, .0259040371 * l + .7827717662 * m - .8086757660 * s)


def _de_lab(c):
    L, a, b = c
    l, m, s = [x * x * x for x in (L + .3963377774 * a + .2158037573 * b, L - .1055613458 * a - .0638541728 * b, L - .0894841775 * a - 1.2914855480 * b)]
    return tuple(int(max(0, min(255, round(255 * v)))) for v in (4.0767416621 * l - 3.3077115913 * m + .2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - .3413193965 * s,
                                                                -.0041960863 * l - .7034186147 * m + 1.7076147010 * s))


def _tono(txt):
    """"ffb48c" o "ffb48c*.5" (a media fuerza, según el ojo) -> color para la ampolleta"""
    h, _, f = txt.partition("*")
    v = [(int(h[j:j + 2], 16) / 255) ** 2.2 for j in (0, 2, 4)]
    return tuple(int(round(255 * x / max(v) * float(f or 1) ** 3)) for x in v)


_P = lambda txt: [_tono(x) for x in txt.split()]
_mx = lambda a, b, f: tuple(x + (y - x) * max(0.0, min(1.0, f)) for x, y in zip(a, b))
_lv = lambda c, f: tuple(x * max(0.0, f) for x in c)
_ga = lambda d, an: math.exp(-(d / an) ** 2)
_on = lambda s, per, f=0.0: .5 - .5 * math.cos(2 * math.pi * (s / per + f))       # va y viene entre 0 y 1
_FONDO = (0, 1, 2, 2, 1, 0)                                                        # qué tan al fondo de la pieza está cada foco


def _az(*x):
    v = 0.0
    for j, n in enumerate(x):
        v += n * (12.9898 + 65.233 * j)
    v = math.sin(v) * 43758.5453
    return v - math.floor(v)


def _ru(semilla, x):                   # azar suave, para que nada se repita igual
    i = math.floor(x)
    return _az(semilla, i) + (_az(semilla, i + 1) - _az(semilla, i)) * suave(x - i)


class _Escena:
    def __init__(self, mov, pal):
        self.mov, self.pal = mov, [_lab(c) for c in pal]

    def c(self, j):
        return self.pal[int(j) % len(self.pal)]

    def __call__(self, i, t):
        return _de_lab(self.mov(self.c, k_(i), max(0.0, t)))


# ---------------- de a dos: nada salta, todo se acerca y se aleja ----------------
def es_abrazo(c, k, s):
    m = suave(_on(s, 24) * 1.5 - .2)
    lado = 1 / (1 + math.exp(-(k - 2.5) * (3.2 - 2.5 * m)))
    col = _mx(c(0), c(1), lado)
    return _lv(_mx(col, c(2), m * _ga(k - 2.5, 2.4)), .72 + .28 * m * _ga(k - 2.5, 2) + .16 * (1 - m) * _ga(min(k, 5 - k), 1))


def es_respirar(c, k, s):
    fase = .42 * math.sin(2 * math.pi * s / 80)
    a = _on(s, 9, (fase if k > 2 else 0) - .05 * _FONDO[k])
    return _lv(_mx(c(1) if k > 2 else c(0), c(2), .55 * a), .58 + .42 * a)


def es_petalos(c, k, s):
    col = _lv(c(0), .62 + .1 * _ru(k, s / 7))
    for n in range(int(s // 2.6) - 3, int(s // 2.6) + 1):
        e = (s - n * 2.6) / 7.5
        if 0 < e < 1:
            x = 6 * _az(n, 3) + (1.7 if _az(n, 5) > .5 else -1.7) * e
            col = _mx(col, c(1 + n % 3), .95 * math.sin(math.pi * e) ** 1.4 * _ga(_aro(k, x), .85))
    return col


def es_cortina(c, k, s):
    x = 2.5 + 2.9 * math.sin(s * .19) + .5 * math.sin(s * .43)
    col = _lv(_mx(c(0), c(1), _ru(k + 9, s / 8)), .66)
    return _mx(col, c(2), _ga(k - x, 1.25) * (.85 + .15 * _ru(40, s * .8)))


def es_luna(c, k, s):
    borde = 1.3 * math.sin(s * .16) + .7 * math.sin(s * .37 + _FONDO[k])
    f = 1 / (1 + math.exp(-(k - 2.5 - borde) * 1.5))
    return _lv(_mx(_mx(c(0), c(1), f), c(2), .5 * (4 * f * (1 - f))), .7 + .3 * _ru(k + 3, s / 6))


def es_nube(c, k, s):
    a, b = suave(_ru(1, s / 9 + k * .55) * 1.6 - .3), suave(_ru(2, s / 12 - k * .6) * 1.6 - .3)
    return _lv(_mx(_mx(c(0), c(1), a), c(2), b), .74 + .26 * _ru(7, s / 7 + k * .8))


def es_vals(c, k, s):
    n = s / 1.5                                        # tres tiempos: se deslizan en uno y descansan en dos
    paso = 3 * math.floor(n / 3) / 3 + suave((n % 3) / 1.9)
    a, b = _ga(_aro(k, paso % 6), .95), _ga(_aro(k, (paso + 3) % 6), .95)
    return _mx(_mx(_lv(c(0), .6), c(1), a), c(2), b)


def es_velas(c, k, s):
    v = 1 if k > 2 else 0
    ll = .8 + .2 * _ru(v + 20, s * 1.6) - .22 * max(0, _ru(v + 30, s * .7) - .72) / .28 * _ru(v + 33, s * 2.6)
    cerca = (.62, 1, .5)[_FONDO[k]]
    return _lv(_mx(c(1), c(0), cerca * ll), ll * (.5 + .5 * cerca))


def es_susurro(c, k, s):
    x = 5 * _ru(11, s / 8)
    g = _ga(k - x, 1.0)
    return _mx(_lv(_mx(c(0), c(1), _ru(k, s / 10)), .55), c(2), g * (.75 + .25 * _on(s, 5)))


def es_latido(c, k, s):
    n, e = divmod(s - .16 * _FONDO[k], 4.6)
    g = _ga(e - .9, .48) + .65 * _ga(e - 1.95, .7)
    f = _FONDO[k] == int(n) % 3
    return _mx(_lv(c(0), .6), c(1) if f else c(2), g * (1 if f else .4))


def es_copa(c, k, s):
    a = s * .33 + .9 * math.sin(s * .13)
    v = .5 + .5 * math.cos(2 * math.pi * k / 6 - a)
    return _lv(_mx(_mx(c(0), c(1), v ** 1.5), c(2), .9 * max(0, v - .8) / .2 * _on(s, 13)), .55 + .45 * v)


def es_brasas(c, k, s):
    v = suave(_ru(k + 50, s / 3.6)) * .75 + .25 * _ru(k + 60, s * .9)
    return _lv(_mx(_mx(c(0), c(1), v * 1.5), c(2), max(0, v - .68) * 2.6), .42 + .58 * v)


def es_terciopelo(c, k, s):
    v = _on(s, 15, -(_FONDO[k] * .23 + (.11 if k > 2 else 0)))
    return _lv(_mx(_mx(c(0), c(1), suave(v)), c(2), 1.1 * max(0, 4 * v * (1 - v) - .55)), .5 + .5 * v)


def es_dormirse(c, k, s):
    e = min(1.0, s / 1200)
    col = _mx(c(0), c(1), e * 2) if e < .5 else _mx(c(1), c(2), e * 2 - 1)
    return _lv(col, (.95 - .68 * suave(e)) * (.86 + .14 * _on(s, 8 + 5 * e, k * .08)))


# ---------------- con amigos: se nota que pasa algo, pero se puede conversar ----------------
def es_guirnalda(c, k, s):
    col = _lv(c(0), .74 + .26 * _ru(k + 70, s * .9))
    n, e = divmod(s, 11)
    return _mx(col, c(1 + int(n) % 3), _ga(e - 2 - k * .75, 1.5))


def es_coctel(c, k, s):
    n, e = divmod(s, 15)
    n = int(n)
    nivel = 6.6 * suave(e / 4.5) if e < 11 else 6.6 * (1 - suave((e - 11) / 3.6))
    lleno = max(0.0, min(1.0, nivel - k + .25 * math.sin(s * 2.1 + k)))
    trago = _mx(c(n), c(n + 1), k / 5 + .12 * math.sin(s * .8 + k))
    return _mx(_lv(c(n), .25), trago, lleno)


def es_azotea(c, k, s):
    col = _lv(_mx(c(0), c(1), _FONDO[k] / 2 * (.7 + .3 * _on(s, 19))), .62)
    per = 5 + 2.4 * _az(k, 8)
    n, e = divmod(s + 9 * _az(k, 2), per)
    if _az(k, n, 4) > .42:
        col = _mx(col, c(2 + int(3 * _az(k, n, 6))), suave(e / .35) * (1 - suave((e - per + 1.6) / 1.5)))
    return col


def es_bola(c, k, s):
    col = _lv(_mx(c(0), c(1), suave(.5 + .75 * math.sin(2 * math.pi * k / 6 - s * .22))), .68)
    for v, f in ((.95, 0), (-.7, 2.3)):
        col = _mx(col, c(3), .85 * _ga(_aro(k, (s * v + f) % 6), .5))
    return col


def es_fogon(c, k, s):
    v = .5 * _ru(k + 80, s * 2.3) + .3 * _ru(k + 90, s * 4.6) + .25 * _ru(99, s * .5)
    col = _lv(_mx(c(0), c(1), v * 1.4), .5 + .5 * v)
    n, e = divmod(s, 2.3)
    lado, y = _az(n, 4) > .5, e / 1.1 * 3 - 1.3
    return _mx(col, c(2), _ga(_FONDO[k] - y, .55) * (1 if (k > 2) == lado else .12))


def es_brindis(c, k, s):
    n, e = divmod(s, 12)
    col = _lv(_mx(c(0), c(1), _ru(k, s / 4)), .58 + .42 * _ga(e - .9, .55) + .2 * suave(e / 1) * (1 - suave((e - 1) / 9)))
    q, f = divmod(s * 1.5 + k * .37, 1)
    if _az(k, q, 3) > .58:                             # burbujas
        col = _mx(col, c(2), .9 * math.exp(-f * 4) * suave(f / .12))
    return col


def es_piscina(c, k, s):
    v = (.5 + .5 * math.sin(s * .9 + k * 1.3 + 1.2 * math.sin(s * .37))) * (.5 + .5 * math.sin(s * .63 - k * 1.9))
    col = _lv(_mx(c(0), c(1), v * 1.6), .55 + .45 * min(1, v * 1.5))
    return _mx(col, c(2), _ga(_aro(k, (s * .21) % 6), .8))             # el flotador que da vueltas


def es_dembow(c, k, s):
    n, e = divmod(s, 60 / 94 / 2)
    n = int(n)
    col, g = _mx(_lv(c(n // 64), .5), _lv(c(n // 64 + 1), .5), _FONDO[k] / 2), 0
    for q in range(4):                                 # bombo en cada tiempo, caja en 3-3-2
        m = n - q
        d = e + q * 60 / 94 / 2
        if m >= 0 and m % 2 == 0 and _FONDO[k] == (m // 2) % 2 * 2:
            g = max(g, math.exp(-d * 2.6))
        if m >= 0 and m % 8 in (3, 6) and _FONDO[k] == 1:
            col = _mx(col, c(n // 64 + 2), math.exp(-d * 3.2))
    return _mx(col, c(n // 64 + 1 - _FONDO[k] // 2), g)


def es_ola(c, k, s):
    n, e = divmod(s, 3.4)
    n, x = int(n), e / 3.4 * 9.5 - 2
    pos = k if n % 2 == 0 else 5 - k
    col = _lv(_mx(c(n), c(n + 1), suave((x - pos) / 1.2 + .5)), .72)
    return _mx(col, c(n + 2), .95 * _ga(pos - x, .75))


def es_botella(c, k, s):
    n, e = divmod(s, 11)
    n = int(n)
    vueltas = 18 + math.floor(6 * _az(n, 7))
    giro = vueltas * (1 - (1 - min(1, e / 5.5)) ** 2.6)
    base = _lv(_mx(c(n), c(n + 1), suave((e - 10) / 1)), .48 + .1 * _on(s, 3))
    if e < 5.7:
        return _mx(base, c(n + 2), _ga(_aro(k, giro % 6), .62 + .3 * (1 - e / 5.7)) * suave(e / .4))
    return _mx(base, c(n + 2), (.8 + .2 * _on(e - 5.7, 1.4, .5)) * suave((11 - e) / .9)) if k == vueltas % 6 else _lv(base, 1 - .15 * suave((e - 5.7) / .5) * suave((11 - e) / .9))


def es_karaoke(c, k, s):
    n, e = divmod(s, 3.75)
    n, r = int(n), s % 22.5
    v = _on(s, 1.875, .5 * (k % 2))                    # el coro: cantan todos
    coro = _lv(_mx(c(1), c(2), suave(v)), .7 + .3 * v)
    x = _ru(5, n) * 5
    x += (_ru(5, n + 1) * 5 - x) * suave((e - 2.6) / 1.1)
    solo = _mx(_lv(_mx(c(0), c(1), k / 5), .6), c(3), _ga(k - x, .7))
    return _mx(solo, coro, suave((r - 14.6) / .4) * (1 - suave((r - 21.9) / .6)))


def es_neonbar(c, k, s):
    n, e = divmod(s + (0, .18, .4)[_FONDO[k]], 6)
    n = int(n)
    dibujo = ((0, 0, 0, 1, 1, 1), (0, 1, 2, 2, 1, 0), (0, 1, 0, 1, 0, 1), (2, 0, 1, 1, 0, 2))
    col = _mx(c(dibujo[(n - 1) % 4][k] + (n - 1) // 4), c(dibujo[n % 4][k] + n // 4), e / .12)
    prende = 1 if e > .9 or k != int(6 * _az(n, 1)) else .35 + .65 * (_az(n, int(e * 14)) > .45)   # un tubo titubea al prender
    return _lv(col, prende * (.94 + .06 * _ru(k, s * 3)))


def es_cambio(c, k, s):
    n, e = divmod(s, 2.8)
    n = int(n)
    dibujos = ((0, 0, 0, 1, 1, 1), (0, 1, 2, 2, 1, 0), (0, 1, 0, 2, 0, 1), (1, 1, 2, 0, 0, 2), (2, 0, 0, 1, 1, 2), (0, 2, 1, 0, 2, 1))
    f = suave((e - .13 * (_FONDO[k] if n % 2 else 2 - _FONDO[k])) / .45)
    col = _mx(c(dibujos[(n - 1) % 6][k]), c(dibujos[n % 6][k]), f)
    return _lv(col, .78 + .22 * _ga(f - .6, .5))


def es_feria(c, k, s):
    x, (n, e) = 4 * math.sin(s * .35) + s * .8, divmod(s, 9)
    v, f = suave(1.5 * math.sin(math.pi * (k - x) / 1.5) * .5 + .5), suave((e - 8) / 1)
    return _lv(_mx(_mx(c(n), c(n + 1), f), _mx(c(n + 1), c(n + 2), f), v), .6 + .4 * max(v, 1 - v))


# ---------------- para el día a día ----------------
def es_hora(c, k, s):                  # clarita de día, cálida en la tarde, brasa en la noche
    h = time.localtime(time.time())
    h = h.tm_hour + h.tm_min / 60
    puntos = [(0, 2, .5), (6, 2, .55), (7.5, 1, .85), (10, 0, 1), (16, 0, 1), (19, 1, .92), (21, 1, .78), (22.5, 2, .68), (24, 2, .5)]
    for (h0, a, p), (h1, b, q) in zip(puntos, puntos[1:]):
        if h0 <= h <= h1:
            f = (h - h0) / (h1 - h0)
            return _lv(_mx(c(a), c(b), f), p + (q - p) * f)
    return c(1)


def es_foco(c, k, s):                  # 25 minutos para concentrarse y 5 de descanso
    e = s % 1800
    descanso = suave((e - 1500) / 8) * (1 - suave((e - 1792) / 8)) if e > 1500 else 0
    return _mx(_lv(c(0), 1 if k < 4 else .9), _lv(_mx(c(1), c(2), _on(s, 9, k / 6)), .8), descanso)


def es_lluvia(c, k, s):
    col = _lv(_mx(c(0), c(1), _ru(k, s / 5)), .55)
    q, f = divmod(s * .8 + k * .61, 1)
    return _mx(col, c(2), .6 * math.exp(-f * 3) * suave(f / .15)) if _az(k, q, 9) > .6 else col


ESCENAS = [   # clave, nombre, descripción, ambiente, movimiento, colores (como se ven), intensidad
    ("abrazo", "Abrazo", "Durazno y lila se acercan hasta volverse un solo rosado", "Ternura", es_abrazo, "ffb38a c9a2ff ff9db4", 75),
    ("respirar", "Respirar juntos", "Cada lado respira a su ritmo, hasta que calzan", "Ternura", es_respirar, "ffa8a0 d8a8ff ffd2b0", 70),
    ("petalos", "Pétalos", "Caen despacito, uno por uno, sobre un rosa suave", "Ternura", es_petalos, "ff9aa8*.8 ffd0c0 f0a0e8 ffb07c", 75),
    ("cortina", "Domingo en la cama", "El sol entra por la cortina y se va moviendo", "Ternura", es_cortina, "ffa87c*.85 ff9c94*.8 ffe2bc", 85),
    ("luna", "Luna y piel", "Luz de luna por un lado, tibieza por el otro", "Ternura", es_luna, "ffa884 a4b4ff e0a4f0", 70),
    ("nube", "Algodón de azúcar", "Nubes rosadas, lilas y crema que se deshacen", "Ternura", es_nube, "ff9cc0 c4a8ff ffd8b4", 75),
    ("vals", "Vals", "Dos luces giran por la pieza sin soltarse", "Ternura", es_vals, "b890e8*.7 ffa890 ff94c0", 75),
    ("velas", "Dos velas", "Una a cada lado de la cama, y el resto en penumbra", "Noche de a dos", es_velas, "ffa04c d0485c*.6", 65),
    ("susurro", "Susurro", "Una luz tibia camina en voz baja", "Noche de a dos", es_susurro, "b04078*.75 80449c*.7 ffa07c", 65),
    ("latido", "Corazón tranquilo", "Pum-pum suave, que pasa de una fila a otra", "Noche de a dos", es_latido, "c03c58*.75 ff8488 e878a8", 65),
    ("copa", "Vino tinto", "El rojo da vueltas en la copa, con un reflejo dorado", "Noche de a dos", es_copa, "8c1840*.7 d83c50 ffb070", 65),
    ("brasas", "Después de la chimenea", "Las brasas se avivan y se apagan solas", "Noche de a dos", es_brasas, "b83030*.7 ff7040 ffb868", 65),
    ("terciopelo", "Terciopelo", "Un pliegue de seda recorre la pieza, del fondo hacia ti", "Noche de a dos", es_terciopelo, "6c2c90*.75 d85090 ff9c8c", 65),
    ("dormirse", "Quedarse dormidos", "Baja sola en 20 minutos, de durazno a brasa", "Noche de a dos", es_dormirse, "ffac78 f07868 b83c30", 60),

    ("guirnalda", "Terraza con guirnaldas", "Luces cálidas que titilan, y a ratos pasa un color", "Para juntarse", es_guirnalda, "ffc080 ff7098 60c8d8 ffa030", 95),
    ("coctel", "Barra de tragos", "Se sirve un trago, se toma y viene el siguiente", "Para juntarse", es_coctel, "ff5030 ffb040 f040a0 ff9860 40d0b0 c0e850", 95),
    ("azotea", "Azotea", "Cae la noche y se prenden ventanas por la ciudad", "Para juntarse", es_azotea, "e05890*.8 4030b0*.9 ffc070 40c8e0 ff6848", 95),
    ("bola", "Bola de espejos", "Reflejos que pasean lento sobre dos colores", "Para juntarse", es_bola, "e83090 4838d8 ff8040 ffe8d0", 95),
    ("fogon", "Fogón en la playa", "Llamas vivas y chispas que suben al fondo", "Para juntarse", es_fogon, "d83820*.85 ff8830 ffd890", 95),
    ("brindis", "Brindis", "Cada tanto, salud: sube el dorado y quedan burbujas", "Para juntarse", es_brindis, "e88838*.9 ffb058 fff0d0", 95),
    ("piscina", "Fiesta en la piscina", "Reflejos de agua y un flotador rosado dando vueltas", "Para juntarse", es_piscina, "1850d0*.85 30d8d8 ff6098", 95),
    ("dembow", "Perreo suave", "El ritmo del reggaetón sin flashes, con cola larga", "Para prenderse", es_dembow, "7030e0 f030a0 ffa040 2080f0", 95),
    ("ola", "La ola", "Cruza la pieza y deja todo de otro color", "Para prenderse", es_ola, "f04080 3060f0 ffb848 30c8b0 a048f0", 95),
    ("botella", "La botella", "Gira, frena y elige a alguien", "Para prenderse", es_botella, "4838c8 ff7050 ffe0b8 c03080 40d0d0 fff0d0", 95),
    ("karaoke", "Karaoke", "Un foco sigue al que canta y en el coro entran todos", "Para prenderse", es_karaoke, "6030c8 e03890 30a0e8 ffe4c4", 95),
    ("neonbar", "Bar de neón", "Los letreros cambian y un tubo siempre titubea", "Para prenderse", es_neonbar, "ff3060 30c0f0 ffa038 a040f0", 95),
    ("cambio", "Cambio de escena", "Los colores se reordenan en la pieza, como en un concierto", "Para prenderse", es_cambio, "ff5040 3850f0 ffb050", 95),
    ("feria", "Parque de diversiones", "Corren, se frenan y se devuelven", "Para prenderse", es_feria, "ff4050 ffc050 a040e8 30d0c0", 95),

    ("hora", "Según la hora", "Clara de día, cálida en la tarde y brasa en la noche", "Para el día a día", es_hora, "fff0e0 ffcc94 ff8a44", 100),
    ("foco", "Estudiar 25 y descansar 5", "Luz clara, y cuando se pone verde agua toca parar", "Para el día a día", es_foco, "fff0dc 50d0a0 60b0f0", 100),
    ("lluvia", "Lluvia en la ventana", "Gotas suaves para leer o no hacer nada", "Para el día a día", es_lluvia, "5078c8*.85 4c98b0*.85 d0e8ff", 75),
]
_QUIETAS = [   # clave, nombre, descripción, ambiente, los 6 focos (1 a 6; el 3 y el 4 están al fondo), intensidad
    ("dorada", "Hora dorada", "El último sol: dorado cerca, rosado al fondo", "Con estilo", "ffc070 ff9848 f0605c c84c88*.85 ff7c48 ffb864", 90),
    ("rojoazul", "Rojo y azul de cine", "Rojo profundo contra azul, con el fondo en sombra", "Con estilo", "ff2028 f01830 a81040*.65 2820b0*.7 1838f8 2c68ff", 90),
    ("replicante", "Ciudad del futuro", "Naranja con niebla y petróleo, como película de noche", "Con estilo", "ff8c30 ff6c20 e04818*.7 087888*.7 10a0b0 28c8d0", 90),
    ("tokio", "Tokio con lluvia", "Fucsia y celeste reflejados en la calle mojada", "Con estilo", "ff3c98 b830d0 5028c0*.75 5028c0*.75 2890f0 38d0f0", 90),
    ("amalfi", "Costa italiana", "Mar azul, limones y pared blanca", "Con estilo", "ffe8c8 2878e0 1448c0*.8 1448c0*.8 2898e0 ffd050", 90),
    ("bugambilia", "Buganvilia", "Fucsia sobre muro de barro, con una hoja verde", "Con estilo", "ff4890 f02c80 d04828*.8 e06830*.8 f02c80 58b860*.85", 90),
    ("paris", "París de noche", "Faroles dorados en una noche azul", "Con estilo", "ffb860 2838a0*.7 182c88*.65 182c88*.65 2838a0*.7 ffb860", 90),
    ("orquidea", "Orquídea", "Morado con el centro rosado y un toque crema", "Con estilo", "a050e8 c858d8 ff70b0 ff70b0*.85 8840e0 ffdcc0*.85", 90),
    ("mango", "Mango con chile", "Amarillo maduro, naranjo y un golpe de rojo", "Con estilo", "ffc038 ff9c28 f03828*.85 f03828 ff7c28 ffb030", 90),
    ("caribe", "Agua del Caribe", "Turquesa cerca, azul hondo y arena tibia", "Con estilo", "48e0d0 20b8d8 1468c8*.8 1468c8*.8 20a8d8 ffcc90*.9", 90),
    ("vinedo", "Viñedo", "Uva, vino y el sol entre las hojas", "Con estilo", "a03890 b02858 6c2080*.75 6c2080*.75 c83860 ffac58*.9", 90),
    ("jardin", "Jardín de noche", "Verde esmeralda con rosas asomadas", "Con estilo", "ff7c9c 18a878 08705c*.75 08705c*.75 20b070 ff7c9c*.85", 90),
    ("glaciar", "Glaciar", "Blanco hielo, celeste y un azul sin fondo", "Con estilo", "d8f0ff 78c8f8 2858d8*.8 1c38b0*.7 58b0f0 c0e8ff", 90),
    ("desierto", "Desierto", "Terracota, arena y el cielo que se pone lila", "Con estilo", "ffb478 e87444 a860b8*.85 8050b8*.75 e06848 ffa868", 90),
    ("estudio54", "Noche de los 70", "Dorado y magenta, puro glamour", "Con estilo", "ffbc50 e02c88 8c20a0*.8 8c20a0*.8 e02c88 ffbc50", 90),
    ("aurora", "Aurora boreal", "Verde, turquesa y violeta, de un lado al otro", "Con estilo", "48e080 28d0a0 18a0b8*.85 4060d8*.8 7850e0 b058d8", 90),
    ("galeria", "Galería de arte", "Una sola luz blanca en una pieza azul", "Con estilo", "2438c0*.8 2438c0*.75 1c2890*.65 1c2890*.65 2438c0*.75 fff0dc", 90),
    ("sandia", "Sandía helada", "Rojo rosado, con menta en los bordes", "Con estilo", "68e0a8 ff4860 ff3058 ff3058 ff4860 68e0a8", 90),
    ("volcan", "Volcán", "Lava al fondo y ceniza morada adelante", "Con estilo", "582070*.75 b02840*.85 ff4c18 ff8428 c82c38*.85 582070*.75", 90),
    ("lavanda", "Campo de lavanda", "Lilas con un sol bajito entremedio", "Con estilo", "b890ff 9870f0 7850d8*.85 ffb070 9870f0 c8a0ff", 90),
    ("acuario", "Acuario", "Azules hondos y un pez naranjo", "Con estilo", "1890d8 1058c8*.9 1838a8*.8 ff8038 1058c8*.9 18b0c8", 90),
    ("cerezos", "Cerezos", "Rosados claros con una rama verde tibia", "Con estilo", "ffb8c8 ff90b0 f070a0*.9 f070a0*.9 a8c870*.85 ffb8c8", 90),
    ("leer", "Leer en la cama", "Cálida y clara cerca tuyo, baja al fondo", "Para el día a día", "ffd8a8 ffc888*.85 ffac68*.6 ffac68*.6 ffc888*.85 ffd8a8", 90),
    ("estudiar", "Trabajar o estudiar", "Blanca y pareja, sin sombras", "Para el día a día", "fff0e0 fff0e0 fff0e0 fff0e0 fff0e0 fff0e0", 100),
    ("espejo", "Arreglarse", "La luz que mejor muestra la cara", "Para el día a día", "ffe4c8 ffe4c8 ffdcbc ffdcbc ffe4c8 ffe4c8", 100),
    ("peli", "Ver una peli", "Azul muy bajo al fondo y un poco de ámbar atrás", "Para el día a día", "ff9850*.62 5040a0*.6 2c3ca8*.7 2c3ca8*.7 5040a0*.6 ff9850*.62", 80),
    ("jugar", "Jugar en la tele", "Morado y cian con fuerza, sin encandilar", "Para el día a día", "8840f0*.8 6038f0*.8 20a0f0*.85 20a0f0*.85 c038d0*.8 e038a0*.8", 85),
    ("video", "Videollamada", "Ilumina parejo de frente, con fondo de color", "Para el día a día", "ffe8d0 ffe8d0 8070e8*.7 8070e8*.7 ffe8d0 ffe8d0", 95),
    ("celu", "Antes de dormir", "Ámbar bajito, sin nada de azul", "Para el día a día", "ff9448*.7 ff8038*.6 e86430*.5 e86430*.5 ff8038*.6 ff9448*.7", 70),
    ("bano", "Levantarse de noche", "Un solo foco apenas prendido", "Para el día a día", "ff8438*.52 000001*0 000001*0 000001*0 000001*0 000001*0", 60),
]
# ======================================================================
#  PIEZA GAMER, PLAYA, LLUVIA, UNA SOLA LUZ, ATARDECER Y NOCHE   (s = segundos, k = foco; 2 y 3 son los del fondo)
# ======================================================================
_NADA = (0.0, 0.0, 0.0)
_ent = lambda x, a, b, r=.25: suave((x - a) / r) * (1 - suave((x - b + r) / r))         # prendido entre a y b, con bordes suaves


def _fila(c, x):                       # recorre los colores de la lista sin saltos
    n = math.floor(x)
    return _mx(c(n), c(n + 1), suave(x - n))


# ---------------- pieza gamer ----------------
def es_teclado(c, k, s):               # la ola de colores de un teclado, con teclas que se iluminan
    col = _lv(_fila(c, k * .8 - s * .55), .86)
    q, f = divmod(s * 1.4 + _az(k, 2) * 3, 1)
    return _mx(col, c(1 + k), .9 * math.exp(-f * 4)) if _az(k, q, 4) > .78 else col


def es_arcade(c, k, s):                # el comecocos arranca de los fantasmas, come la pastilla y los persigue
    n, e = divmod(s, 13)
    huye = e < 6.5
    x = e * 1.5 if huye else 9.75 - (e - 6.5) * 2.1
    col = _lv(c(4), .42 + .05 * _ru(k, s))
    for j in range(3):
        d = x - (1.5 + j * .95) if huye else x - (1.2 + j * .9) + (e - 6.5) * .25
        azul = c(4) if int(e * 4) % 2 else c(5)
        col = _mx(col, c(1 + j) if huye else azul, _ga(_aro(k, d % 6), .5))
    boca = .72 + .28 * math.cos(2 * math.pi * s * 2.2)
    return _mx(col, _lv(c(0), boca), _ga(_aro(k, x % 6), .58))


def es_cargando(c, k, s):              # la barra se llena foco a foco, celebra y sube de nivel
    n, e = divmod(s, 12)
    lleno = 6.4 * suave(min(1, e / 8.2)) ** .85 + .12 * math.sin(s * 5)
    f = max(0.0, min(1.0, lleno - k))
    col = _mx(_lv(c(n), .4), c(n), f)
    col = _mx(col, c(4), .75 * _ga(lleno - k - .4, .45) * (1 if e < 8 else 0))          # la punta de la barra
    if e > 8.6:
        q = e - 8.6
        col = _mx(col, _mx(c(4), c(n + 1), suave(q / 1.6)), suave(q / .18) * (.75 + .25 * math.cos(q * 8) * math.exp(-q)))
        col = _mx(col, _lv(c(n + 1), .4), suave((q - 2.2) / 1.2))
    return col


def es_portal(c, k, s):                # portal azul a un lado, naranjo al otro: algo entra por uno y sale por el otro
    a, b = _ga(k - .5, 1.0 + .25 * _on(s, 2.6)), _ga(k - 4.5, 1.0 + .25 * _on(s, 2.6, .5))
    col = _mx(_mx(_lv(c(2), .5), c(0), a), c(1), b)
    n, e = divmod(s, 7)
    x = 3.2 - 3.4 * suave(e / 1.5) if e < 1.5 else 5.2 - 3.4 * suave((e - 1.6) / 2)
    return _mx(col, c(3), .9 * _ga(k - x, .5) * (1 - suave((e - 2.8) / .9)) * suave(e / .3))


def es_codigo(c, k, s):                # líneas de código que caen del fondo hacia ti
    col, f = _lv(c(1), .36 + .1 * _ru(k, s * .8)), _FONDO[k]
    lado = 1 if k > 2 else 0
    for j in range(2):
        q, e = divmod(s * (.42 + .13 * j) + lado * .47 + j * .31, 1)
        x = 3.4 - e * 5.6 + _az(q, lado, j) * .6                                        # del fondo (2) a la entrada (0)
        col = _mx(col, c(0), .9 * max(0, 1 - max(0, f - x) / 2.2) * suave((f - x + .5) / .5))
        col = _mx(col, c(2), .85 * _ga(f - x, .38))
    return col


def es_jefe(c, k, s):                  # la pelea final: late cada vez más rápido, golpe, y victoria dorada
    e = s % 48
    if e < 36:
        r = .7 * e + .012 * e * e                                                       # los latidos se aceleran
        l, f = math.exp(-(r % 1) * 4.2), e / 36
        base = _mx(_lv(c(0), .5), _lv(c(1), .75), .5 + .5 * math.sin(k * 1.05 - s * .6))
        return _mx(base, c(2), l * (.4 + .6 * f) * (1 if (k + int(r)) % 2 or f > .7 else .35))
    q = e - 36
    if q < 1.2:
        return _lv(c(0), .62 * (1 - suave(q / .5)) + .02)                               # silencio
    q -= 1.2
    col = _mx(c(3), c(4), .5 + .5 * math.sin(q * 2 - _FONDO[k] * 1.2))
    return _lv(_mx(col, _lv(c(0), .5), suave((q - 8) / 2.8)), suave((q - (2 - _FONDO[k]) * .12) / .2))


def es_hiper(c, k, s):                 # las estrellas empiezan a correr, salto de luz, y se llega a otro planeta
    n, e = divmod(s, 22)
    f, lado = _FONDO[k], 1 if k > 2 else 0
    if e < 12:
        v = .25 * e + .11 * e * e
        col = _mx(_lv(c(0), .48), _lv(c(1), .75), suave((e - 6) / 6))
        x = (2 - f) * .33 - v * .5 + .5 * lado * (1 - e / 12)                           # al final los dos lados van juntos
        return _mx(col, c(2), (.35 + .65 * e / 12) * (.5 + .5 * math.cos(2 * math.pi * x)) ** 5)
    q = e - 12 - (2 - f) * .07
    destino = _fila(lambda j: c(3 + (int(n) * 2 + int(j)) % 4), k * .4 + e * .12)
    col = _mx(c(2), _lv(destino, .85), suave((q - .25) / 2))
    return _mx(col, _lv(c(0), .48), suave((e - 20) / 2))


def es_vidas(c, k, s):                 # a la izquierda la vida, a la derecha el maná; bajan, y una poción los llena
    e, f = s % 16, _FONDO[k]
    if k < 3:
        niv = 3.1 - .95 * (suave((e - 2.5) / .25) + suave((e - 5.2) / .25) + .75 * suave((e - 8) / .25)) + 2.6 * suave((e - 12) / 1.6)
        golpe = sum(math.exp(-(e - h) * 5) for h in (2.5, 5.2, 8) if e > h)
        col, peligro = c(0), (.6 + .4 * math.cos(e * 8)) if 8.3 < e < 12 else 1
    else:
        niv = 3.1 - .28 * min(e, 10) + .12 * math.sin(e * 3) + 2.8 * suave((e - 12.6) / 1.6)
        golpe, col, peligro = 0, c(1), 1
    lleno = max(0.0, min(1.0, niv - f))
    sal = _mx(_lv(c(2), .45), _lv(col, peligro), lleno)
    sal = _mx(sal, c(3), min(1, golpe) * .75)
    return _mx(sal, c(4), .8 * _ga(e - 12.6 - f * .45, .4))


def es_cyber(c, k, s):                 # calle de noche: carteles de neón, uno con falla, y pasa un auto volador
    cartel = _fila(lambda j: c((0, 1, 2, 3, 2, 1)[int(j) % 6]), k * .9 + .25 * math.sin(s * .2) + s * .05)
    col = _lv(cartel, .78 + .22 * _ru(k + 5, s * .7))
    if k == int(s / 17) * 5 % 6 and _ru(77, s * 9) > .62 and s % 17 < 5:
        col = _lv(col, .35)
    e = s % 9
    return _mx(col, c(4), .85 * _ga(k + 1 - e * 2.6, .7))


def es_vapor(c, k, s):                 # dos colores que giran al revés uno del otro; donde se topan, nace otro
    a = .5 + .5 * math.cos(2 * math.pi * k / 6 - s * .42)
    b = .5 + .5 * math.cos(2 * math.pi * k / 6 + s * .31 + 1)
    return _lv(_mx(_mx(c(2), c(0), a * a), c(1), b * b * (1 - .45 * a)), .72 + .28 * max(a, b))


def es_nave(c, k, s):                  # puente de mando: paneles que parpadean y un radar que da la vuelta
    q = math.floor(s * .7 + _az(k) * 4)
    col = _lv(_mx(c(0), c(1), .85 * (_az(k, q) > .55)), .58 + .16 * _ru(k, s * 2))
    d = (s * 1.1 - k) % 6
    col = _mx(col, c(2), math.exp(-d * 1.15) * suave(d / .2))
    return _mx(col, c(3), .9 * _on(s, 1.3) * _ent(s % 34, 26, 33, .8) * (1 if k in (0, 2, 4) else .45))


# ---------------- playa con estilo ----------------
def es_plancton(c, k, s):              # mar negro azulado; la ola que entra enciende el agua
    f, lado = _FONDO[k], 1 if k > 2 else 0
    e = (s + .9 * lado) % 7.5
    x = 2.6 - e * 1.15
    ola = max(0, 1 - max(0, f - x) / 1.9) * suave((f - x + .7) / .7) * (1 - suave((e - 4.2) / 2.8))
    col = _mx(_lv(_mx(c(0), c(1), _ru(k, s / 5)), .5), c(2), ola)
    q, g = divmod(s * 1.6 + _az(k) * 5, 1)
    return _mx(col, c(3), .9 * math.exp(-g * 3.5) * (_az(k, q, 8) > .72) * (.3 + .7 * ola))


def es_palmeras(c, k, s):              # el sol entra entre las hojas, que se mecen con el viento
    viento = math.sin(s * .55) + .45 * math.sin(s * 1.27 + 1) + .8 * _ru(3, s / 4)
    hoja = .5 + .5 * math.sin(k * 1.9 + viento * 1.15)
    return _mx(_lv(_mx(c(0), c(1), _ru(k + 4, s / 6)), .7), _mx(c(2), c(3), _ru(9, s / 8)), suave(hoja * 1.5 - .3))


def es_faro(c, k, s):                  # el haz da la vuelta completa sobre el mar de noche
    d = _aro(k, (s * .75) % 6)
    col = _lv(_mx(c(0), c(1), _on(s, 8, k * .17)), .56 + .1 * _ru(k, s / 2))
    return _mx(col, c(2), _ga(d, .8) + .22 * _ga(d, 1.7))


def es_hamaca(c, k, s):                # un vaivén lento de un lado al otro, que frena en las puntas
    x = 2.5 + 2.7 * math.sin(s * 2 * math.pi / 7)
    col = _mx(c(0), c(1), suave((k - x) / 4 + .5))
    return _lv(_mx(col, c(2), .9 * _ga(k - x, 1.0)), .84 + .16 * _ru(k, s / 4))


def es_medusas(c, k, s):               # dos medusas que se abren y se cierran mientras cruzan
    col = _lv(_mx(c(0), c(1), _ru(k + 2, s / 7)), .6)
    for j in range(2):
        p = s / 3.4 + .4 * j
        x = (p + .12 * math.sin(2 * math.pi * p)) * (.7 if j else -.55) + 3 * j
        g = (.5 + .5 * math.sin(2 * math.pi * p)) ** 2
        col = _mx(col, c(2 + j), (.5 + .5 * g) * _ga(_aro(k, x % 6), .6 + .7 * g))
    return col


def es_tiki(c, k, s):                  # antorchas en las puntas, la barra turquesa al medio y un trago que pasa
    if k in (0, 5):
        v = .74 + .26 * _ru(k + 80, s * 3.2)
        return _lv(_mx(c(0), c(1), suave(_ru(k + 81, s * 1.7))), v)
    col = _lv(_mx(c(2), c(3), _on(s, 10, k * .2)), .78 + .1 * _ru(k, s))
    e = s % 8
    return _mx(col, c(4), .9 * _ga(k + .5 - e * 1.1, .55))


def es_espuma(c, k, s):                # turquesa que entra con espuma blanca, y al irse deja la arena mojada
    f, lado = _FONDO[k], 1 if k > 2 else 0
    e = ((s + .7 * lado) % 9) / 9
    av = suave(e / .4) if e < .4 else 1 - suave((e - .48) / .52)
    x = 2.7 - 3.2 * av
    agua = suave((f - x) / .9 + .5)
    arena = _mx(c(2), c(3), suave((e - .45) / .2) * (1 - suave((e - .85) / .15)))
    col = _mx(_lv(arena, .85), _mx(c(0), c(1), f / 2 + .3 * _ru(k, s)), agua)
    return _mx(col, c(4), .85 * _ga(f - x, .45) * av)


# ---------------- lluvia y truenos ----------------
def _gotas(col, agua, k, s, cada, fuerza=.7):
    q, f = divmod(s * cada + _az(k, 6) * 7, 1)
    return _mx(col, agua, fuerza * (.5 + .5 * _az(k, q, 7)) * math.exp(-f * 3.4) * suave(f / .1)) if _az(k, q, 9) > .45 else col


def _trueno(s, cada, sem):             # (fuerza del destello, resplandor que queda, foco donde cae)
    n = math.floor(s / cada)
    e = s - n * cada - (.15 + .5 * _az(n, sem)) * cada
    if e < 0:
        return 0, 0, 0
    dest = (1 if e < .1 else math.exp(-(e - .1) / .12)) + (math.exp(-(e - .42) / .28) if e > .42 else 0)     # dos golpes de luz, como los de verdad
    return min(1, dest), math.exp(-e / 1.5) * suave(e / .3), int(_az(n, sem + 1) * 6)


def es_truenos(c, k, s):
    nube = _ru(k * .7 + 1, s / 4)
    col = _gotas(_lv(_mx(c(0), c(1), nube), .5 + .12 * nube), c(2), k, s, 1.7, .45)
    d, r, x = _trueno(s, 9.5, 21)
    cerca = .45 + .55 * _ga(_aro(k, x), 1.6)
    return _mx(_mx(col, c(4), .75 * r * cerca), c(3), d * cerca)


def es_lampara_tormenta(c, k, s):      # tú con tu lámpara prendida; la tormenta queda afuera, al fondo
    if k in (0, 5):
        return _lv(c(0) if k == 0 else _lv(c(1), .7), .95 + .05 * _ru(k, s * .6))
    col = _gotas(_lv(_mx(c(2), c(3), _ru(k, s / 5)), .55), c(4), k, s, 1.1, .5)
    d, r, x = _trueno(s, 14, 33)
    return _mx(col, c(4), (d + .4 * r) * (.9 if k in (2, 3) else .35))


def es_aguacero(c, k, s):              # cortinas de agua que pasan del fondo hacia ti
    f, lado = _FONDO[k], 1 if k > 2 else 0
    v = (.5 + .5 * math.sin(2 * math.pi * (s * .3 + f * .28) + lado * .9)) ** 2 * (.6 + .4 * _ru(5, s / 3))
    col = _lv(_mx(c(0), c(1), v), .56 + .3 * v)
    return _gotas(_gotas(col, c(2), k, s, 2.6, .6), c(3), k + 11, s, 1.9, .5)


def es_charcos(c, k, s):               # los letreros de la calle temblando en los charcos
    q, f = divmod(s * .55 + _az(k, 1) * 4, 1)
    tiem = .35 * math.exp(-f * 2.2) * math.sin(f * 26) if _az(k, q) > .4 else 0
    col = _fila(c, k * .75 + s * .07 + tiem)
    return _lv(col, .7 + .2 * _ru(k, s * .8) + tiem * .5)


def es_auto_lluvia(c, k, s):           # desde la ventana: pasan autos, primero las luces blancas y después las rojas
    col = _gotas(_lv(_mx(c(0), c(1), _ru(k, s / 6)), .54), c(2), k, s, 1.2, .45)
    n, e = divmod(s, 8.5)
    x = k if _az(n, 4) > .5 else 5 - k
    p = e * 2.1 - 1.2
    return _mx(_mx(col, c(3), .95 * _ga(x - p, .75)), c(4), .9 * _ga(x - p + 2.4, .75))


def es_escampa(c, k, s):               # llueve, escampa, sale el sol por el fondo y vuelve a nublarse
    e = s % 70
    sol = suave((e - 22) / 16) * (1 - suave((e - 56) / 13))
    gris = _gotas(_lv(_mx(c(0), c(1), _ru(k, s / 5)), .58), c(2), k, s, 1.5 , .6 * (1 - sol))
    claro = _mx(c(3), c(4), suave(.5 + .5 * math.sin(s * .3 + k * .9)))
    return _mx(gris, _lv(claro, .9), max(0.0, min(1.0, sol * 1.9 - (2 - _FONDO[k]) * .42)))


# ---------------- una sola luz ----------------
def _sola(foco, mov=lambda s: 1.0, halo=0.0):
    return lambda c, k, s: _lv(c(0), mov(s)) if k == foco else _lv(c(1), halo) if halo and abs(k - foco) == 1 else _NADA


es_vela_sola = _sola(5, lambda s: .86 + .14 * _ru(90, s * 2.2) - .3 * max(0, _ru(91, s * .6) - .75) / .25 * _ru(92, s * 5))


def es_farol(c, k, s):                 # un farol viejo al fondo, que de repente falla
    if k != 2:
        return _lv(c(1), .34) if k == 3 else _NADA
    e = s % 13
    falla = 9.2 < e < 11.4
    return _lv(c(0), (.45 if _az(math.floor(s * 9), 3) > .5 else .95) if falla else .95 + .05 * _ru(1, s * 4))


def es_camina(c, k, s):                # una luz sola que se pasea: se queda un rato y sigue
    n, e = divmod(s, 9)
    x = n + suave((e - 5) / 4)
    col = _fila(c, s / 27)
    return _lv(col, (1 - min(1, _aro(k, x % 6))) ** .7) if _aro(k, x % 6) < 1 else _NADA


def es_respuesta(c, k, s):             # una luz prendida cerca, y a lo lejos otra que a veces le contesta
    if k == 0:
        return _lv(c(0), .84 + .16 * _on(s, 8))
    n, e = divmod(s, 15)
    return _lv(c(1 + int(n) % 2), .85 * _ent(e, 5, 12.5, 2.6)) if k == 3 + int(_az(n, 2) * 1.99) else _NADA


def es_ventana(c, k, s):               # ventanas del edificio del frente: siempre hay una sola despierta
    n, e = divmod(s, 12)
    este, otro = int(_az(n, 12) * 6), int(_az(n - 1, 12) * 6)
    otro = otro if otro != este else (este + 2) % 6
    sal = _lv(_fila(c, n), suave((e - .8) / .5)) if k == este else _NADA
    return _mx(_fila(c, n - 1), _NADA, suave(e / .9)) if k == otro and e < 1 else sal


# ---------------- al atardecer ----------------
def es_tarde_entera(c, k, s):          # 30 minutos de verdad: de la tarde dorada a la noche azul; el fondo va adelantado
    x = min(5.0, max(0.0, min(1.0, s / 1800) * 4.6 + _FONDO[k] * .2))
    return _lv(_fila(c, x), (.97 + .03 * _on(s, 11, k / 6)) * (1 - .22 * suave(s / 1800)))


def es_cielo_fuego(c, k, s):           # nubes que arden por debajo y se van poniendo moradas
    n1, n2 = _ru(1, s / 6 + k * .62), _ru(2, s / 9 - k * .5)
    col = _mx(_mx(c(0), c(1), suave(n1 * 1.5 - .25)), c(2), suave(n2 * 1.9 - .65))
    return _lv(_mx(col, c(3), .9 * max(0, n1 - .7) / .3), .76 + .24 * n1)


def es_ultimo_rayo(c, k, s):           # una franja dorada cruza la pared, se pone rosada y se apaga en el fondo
    e, f = (s % 45) / 45, _FONDO[k]
    x = -0.6 + 3.2 * e
    rayo = _mx(c(0), c(1), suave(e * 1.4 - .2))
    col = _lv(_mx(c(2), c(3), suave(.5 + .35 * math.sin(s * .2 + k) + .25 * math.sin(math.pi * e))), .66)
    return _mx(col, rayo, _ga(f - x, .75) * suave(e / .08) * (1 - suave((e - .86) / .14)))


def es_ciudad_prende(c, k, s):         # hora azul: las luces de la ciudad se van prendiendo de a una
    e = s % 48
    col = _lv(_mx(c(0), c(1), .5 + .5 * math.sin(s * .17 + k * .8)), .74)
    cuando = 3 + ((k * 5 + int(s / 48) * 2) % 6) * 4.2
    return _mx(col, c(2 + k % 2), _ent(e, cuando, 40 + k * .9, .5) * (.9 + .1 * _ru(k, s * 2)))


def es_carretera(c, k, s):             # en auto hacia la playa: el sol pasa entre los árboles
    v = (.5 + .5 * math.sin(2 * math.pi * (s * .42 + (2 - _FONDO[k]) * .26))) * .65 + .35 * _ru(6, s * 1.1 + (2 - _FONDO[k]) * .6)
    lado = 1 if k < 3 else .45                                                          # el sol viene de un solo lado
    return _mx(_lv(_mx(c(2), c(3), _ru(k, s / 6)), .74), _mx(c(1), c(0), v), suave(v * 1.7 - .35) * lado)


def es_sol_mar(c, k, s):               # el sol baja por el fondo y su reflejo tiembla en el agua
    e, f = (s % 60) / 60, _FONDO[k]
    sol = 1 - suave((e - .55) / .3) + suave((e - .92) / .08)
    e = e if e < .88 else .88 * (1 - suave((e - .88) / .06))       # vuelve al dorado mientras está escondido
    if f == 2:
        return _mx(_lv(c(3), .8), _mx(c(0), c(1), suave(e * 1.6)), sol)
    brillo = max(0, math.sin(s * 1.5 + k * 1.9) * math.sin(s * .83 + k)) * (1 if f else .65)
    return _mx(_lv(_mx(c(2), c(3), suave(e * 1.2 - .1)), .75), c(1), brillo * sol)


# ---------------- para la noche ----------------
def es_estrellas(c, k, s):             # cielo azul hondo, estrellas que titilan y un satélite que cruza
    col = _lv(_mx(c(0), c(1), _ru(k * .6, s / 12)), .6)
    q, f = divmod(s * .33 + _az(k, 4) * 5, 1)
    if _az(k, q, 2) > .5:
        col = _mx(col, c(2), .8 * math.sin(math.pi * f) ** 3 * (.75 + .25 * math.sin(s * 11)))
    return _mx(col, c(3), .75 * _ga(k + 1 - (s % 26) * .75, .5))


def es_lofi_noche(c, k, s):            # lámpara ámbar a un lado, violeta al otro, y un compás lento de vinilo
    f = k / 5
    p = math.exp(-(s * .64 % 1) * 2.6) if int(s * .64) % 4 in (1, 3) else .55 * math.exp(-(s * .64 % 1) * 2)
    col = _mx(_mx(c(0), c(1), suave(f * 1.5 - .1)), c(2), suave(f * 2.2 - 1.2 + .3 * math.sin(s * .3)))
    return _lv(_mx(col, c(0), .16 * p * (1 - f)), .74 + .2 * p * (1 if _FONDO[k] == 2 else .55) + .05 * _ru(k, s * 5))


def es_478(c, k, s):                   # 4 segundos entra el aire, 7 se queda, 8 sale: se llena del fondo a ti y se vacía
    e, f = s % 19, _FONDO[k]
    if e < 4:
        v = suave(e / 4 * 1.7 - (2 - f) * .35)
    elif e < 11:
        v = 1
    else:
        v = 1 - suave((e - 11) / 8 * 1.6 - f * .3)
    col = _mx(_mx(c(0), c(1), v), c(2), _ent(e, 4, 11.5, 1.2) * .8)
    return _lv(col, .5 + .5 * v)


def es_tren(c, k, s):                  # en un tren de noche: pasan las luces de las estaciones por la ventana
    n, e = divmod(s, 24)
    lado = 1 if k > 2 else 0
    col = _lv(_mx(c(0), c(1), _ru(k, s / 5)), .58)
    p = (s * .5 + (_FONDO[k] if lado else -_FONDO[k] - .4) * .3) % 1
    col = _mx(col, c(2), .85 * _ga(p - .5, .11) * (1 - _ent(e, 14, 20, 1)) * (_az(math.floor(s * .5), 3) > .25))
    return _mx(col, c(3), .85 * _ent(e, 14.5 + k * .12, 19.5 + k * .12, .6))             # una estación


def es_neon_noche(c, k, s):            # tubos de neón bajo la cama: se corren lentísimo y uno respira
    x = s * .09
    a = _fila(c, x + (0, .35, .7, 1.4, 1.75, 2.1)[k])
    return _lv(a, .72 + .28 * _on(s, 7, _FONDO[k] * .22))


# ---------------- día a día ----------------
def es_entrenar(c, k, s):              # 40 segundos de ejercicio y 20 de descanso; avisa los últimos 3
    e = s % 60
    if e < 40:
        col = _lv(_mx(c(0), c(1), suave(.5 + .5 * math.sin(s * 3.2 - _FONDO[k] * 1.1))), 1)
        return _mx(col, c(3), .85 * math.exp(-((e % 1) * 4))) if e >= 37 else col
    q = e - 40
    col = _lv(c(2), 1 if k < 6 * (1 - q / 20) else .45)                                 # el descanso se va gastando foco a foco
    return _mx(col, c(3), .85 * math.exp(-((e % 1) * 4))) if q >= 17 else col


def es_reloj30(c, k, s):               # cada foco son 5 minutos: se van apagando; al final avisa
    if s >= 1800:
        return _mx(_lv(c(2), .55), c(1), _on(s, 2.4, _FONDO[k] * .15)) if s < 1860 else _lv(c(2), .7)
    queda = (1800 - s) / 300 - (5 - k)
    viva = max(0.0, min(1.0, queda))
    late = .86 + .14 * _on(s, 4) if 0 < queda < 1 else 1
    return _mx(_lv(c(3), .42), _lv(_mx(c(1), c(0), viva), late), 1 if viva > 0 else 0)


def es_leer_lluvia(c, k, s):           # blanco tibio para leer cerca tuyo; al fondo, lluvia
    if _FONDO[k] == 0:
        return c(0)
    if _FONDO[k] == 1:
        return _lv(c(1), .84)
    return _gotas(_lv(_mx(c(2), c(3), _ru(k, s / 5)), .62), c(4), k, s, .9, .55)


def es_manana(c, k, s):                # sol de la mañana: claro cerca, cielo al fondo, y la luz que se mueve apenas
    if _FONDO[k] == 2:
        return _lv(_mx(c(1), c(2), _on(s, 18, k * .3)), .92)
    return _mx(c(0), c(3), .75 * suave(_ru(k, s / 9) * 1.5 - .3))


_G, _PL, _LL, _U, _AT, _NO, _DD = "Pieza gamer", "Playa con estilo", "Lluvia y truenos", "Una sola luz", "Al atardecer", "Para la noche", "Para el día a día"
ESCENAS += [
    ("teclado", "Teclado RGB", "La ola de colores de un teclado, con teclas que se marcan solas", _G, es_teclado, "ff2060 ff8020 30e070 20c0ff 6040ff d030f0", 100),
    ("cyber", "Calle cyberpunk", "Carteles de neón, uno con falla, y pasa un auto volador", _G, es_cyber, "ffd020 ff2880 7030ff 20d8f0 e8f4ff", 100),
    ("arcade", "Arcade", "El comecocos arranca de los fantasmas y después los persigue", _G, es_arcade, "ffe020 ff3030 ff80c0 20e0f0 2030ff c0c8ff", 100),
    ("cargando", "Subir de nivel", "La barra se llena foco a foco, celebra y cambia de color", _G, es_cargando, "20c8ff 40e080 b040ff ff5060 fff0d0", 100),
    ("portal", "Portales", "Algo entra por el portal azul y sale por el naranjo", _G, es_portal, "2080ff ff7818 5030a0 e8f0ff", 100),
    ("codigo", "Código verde", "Líneas que caen del fondo hacia ti, con la punta brillante", _G, es_codigo, "20f060 087858 d8ffc0", 100),
    ("jefe", "Jefe final", "Late cada vez más rápido, silencio, y victoria dorada", _G, es_jefe, "a01040 6020c0 ff3028 ffc040 ff8030", 100),
    ("hiper", "Salto al hiperespacio", "Las estrellas aceleran y llegas a otro planeta", _G, es_hiper, "2028a0 4050f0 d8ecff ff5090 9040f0 20d0b0 ffb050", 100),
    ("vidas", "Vida y maná", "Rojo a un lado, azul al otro: bajan, y una poción los llena", _G, es_vidas, "ff2838 2070ff 502878 ffd8b0 60f0a0", 100),
    ("vapor", "Vaporwave", "Rosado y celeste que giran al revés uno del otro", _G, es_vapor, "ff60b0 40d0f0 8040e8", 100),
    ("nave", "Puente de mando", "Paneles, un radar que da la vuelta y a veces una alerta", _G, es_nave, "1060d0 20c8c0 d0f8ff ff3830", 100),

    ("palmeras", "Sol entre las palmeras", "La luz entra por las hojas, que se mecen con el viento", _PL, es_palmeras, "109880 30b870 ffb850 ff8850", 100),
    ("espuma", "Espuma en la arena", "La ola entra turquesa, deja espuma y se devuelve", _PL, es_espuma, "20d0c8 1078d8 ffc078 f09060 f0fcff", 100),
    ("hamaca", "Hamaca", "Un vaivén lento entre el mar y el atardecer", _PL, es_hamaca, "18b8c8 ff7868 ffd898", 100),
    ("tiki", "Bar en la playa", "Antorchas en las puntas, barra turquesa y un trago que pasa", _PL, es_tiki, "ff6820 ffa840 18c0b0 2080d0 ff4890", 100),
    ("plancton", "Mar que brilla", "De noche, la ola enciende el agua en celeste", _PL, es_plancton, "1030a0 204898 20c8f0 c0fff0", 100),
    ("medusas", "Medusas", "Dos medusas se abren y se cierran mientras cruzan", _PL, es_medusas, "1838b0 3050c8 ff70c0 a070ff", 100),
    ("faro", "Faro", "La luz del faro da la vuelta sobre el mar de noche", _PL, es_faro, "142c98 186088 ffe0a8", 100),

    ("truenos", "Tormenta con truenos", "Nubes moradas, lluvia y rayos que caen donde quieren", _LL, es_truenos, "202c90 482890 5890d8 e4ecff 8868f0", 100),
    ("lampara_tormenta", "Tormenta desde la cama", "Tu lámpara prendida, y los rayos lejos, al fondo", _LL, es_lampara_tormenta, "ffb868 e88850 283498 502c98 c8d8ff", 100),
    ("aguacero", "Aguacero", "Cortinas de agua que pasan del fondo hacia ti", _LL, es_aguacero, "1c3ca0 2088b0 80d0f0 a8a0ff", 100),
    ("charcos", "Neón en los charcos", "Letreros de colores que tiemblan con cada gota", _LL, es_charcos, "ff3078 8030e0 20a0f0 6040f0 f040a0 ff8038", 100),
    ("auto_lluvia", "Autos bajo la lluvia", "Pasan por la ventana: luces blancas, y después las rojas", _LL, es_auto_lluvia, "203090 305898 78a8e0 fff0d0 ff2420", 100),
    ("escampa", "Escampó", "Llueve, sale el sol por el fondo y vuelve a nublarse", _LL, es_escampa, "3858a8 407c98 a0c8f0 ffb050 ff8878", 100),

    ("vela_sola", "Una vela", "Una sola llama, cerca, en la oscuridad", _U, es_vela_sola, "ffa048", 100),
    ("farol", "Farol de la esquina", "Solo, al fondo, y de repente falla", _U, es_farol, "ffa040 482890", 100),
    ("camina", "Luz que pasea", "Una sola luz se queda un rato en cada foco y sigue", _U, es_camina, "ffb070 ff6888 8060f0 40a8e0", 100),
    ("respuesta", "Alguien contesta", "Tu luz prendida, y a lo lejos otra que a veces responde", _U, es_respuesta, "ffb468 5878ff e060b0", 100),
    ("ventana", "Ventana del frente", "Siempre hay una sola ventana despierta", _U, es_ventana, "ffc078 70a8ff ff9050 c080f0", 100),

    ("tarde_entera", "Atardecer de 30 minutos", "Parte dorado y termina en noche azul, sin que te des cuenta", _AT, es_tarde_entera, "ffc878 ff9848 f8605c c84890 6840b8 2840a0", 100),
    ("cielo_fuego", "Cielo en llamas", "Nubes rojas y naranjas que se van poniendo moradas", _AT, es_cielo_fuego, "e83c38 ff7c30 7c38b0 ffc860", 100),
    ("ultimo_rayo", "Último rayo", "Una franja de sol cruza la pared y se apaga al fondo", _AT, es_ultimo_rayo, "ffc058 ff6868 8848a8 4848b0", 100),
    ("sol_mar", "El sol se mete al mar", "Baja por el fondo y su reflejo tiembla en el agua", _AT, es_sol_mar, "ffb040 ff5c40 4868c8 6838a0", 100),
    ("carretera", "En auto a la playa", "El sol pasa entre los árboles, de un solo lado", _AT, es_carretera, "ffc868 ff8838 a04880 486098", 100),
    ("ciudad_prende", "La ciudad se prende", "Hora azul, y las luces aparecen de a una", _AT, es_ciudad_prende, "2c50d0 7048c8 ffb858 ff8848", 100),

    ("estrellas", "Cielo estrellado", "Azul hondo, estrellas que titilan y un satélite que cruza", _NO, es_estrellas, "182c98 40289c e8ecff ffd8a0", 100),
    ("lofi_noche", "Lofi de madrugada", "Ámbar a un lado, violeta al otro, al ritmo de un vinilo", _NO, es_lofi_noche, "ffa050 d04890 6038d0", 100),
    ("478", "Respirar para dormir", "Inhala 4, sostén 7, bota 8: sigue la luz", _NO, es_478, "3838a0 9068d0 ffa888", 100),
    ("tren", "Tren de noche", "Pasan los faroles por la ventana, y a veces una estación", _NO, es_tren, "1c3490 382c88 ff9838 ffe0b8", 100),
    ("neon_noche", "Neón lento", "Colores de neón que se corren muy despacio", _NO, es_neon_noche, "e03098 7030e8 2068f0 18b8c0", 100),

    ("manana", "Mañana con sol", "Blanco claro cerca y cielo celeste al fondo", _DD, es_manana, "fff0dc 60b8ff 88d0f0 ffd090", 100),
    ("leer_lluvia", "Leer con lluvia", "Blanco tibio donde estás tú, lluvia al fondo", _DD, es_leer_lluvia, "ffdcb0 ffb878 2c50b0 3c7ca0 a8d0ff", 100),
    ("entrenar", "Entrenar 40 y descansar 20", "Rojo dale, turquesa descansa; avisa los últimos 3 segundos", _DD, es_entrenar, "ff3020 ff8020 20d0b0 fff0d8", 100),
    ("reloj30", "Cuenta de 30 minutos", "Se apaga un foco cada 5 minutos; al final avisa en rosado", _DD, es_reloj30, "30c8b0 ff9040 f04898 3030a0", 100),
]
_N0 = "000001*0"
_QUIETAS += [
    ("setup", "Setup morado y cian", "Cian cerca, fucsia al fondo y morado entremedio", _G, "20d0f0 6040ff f030b0 f030b0*.9 6040ff 20d0f0", 100),
    ("streamer", "En vivo por cámara", "Blanca para la cara y neón para el fondo", _G, "ffe4cc ffe4cc*.85 8030ff 20b0ff e030a0*.9 ffe4cc", 100),
    ("dragon", "Guarida del dragón", "Rojo y brasa, con una luz verde al fondo", _G, "ff3018 c81828*.85 20d078 601878*.75 d82828*.85 ff7820", 100),
    ("toxico", "Verde tóxico", "Verde ácido contra morado", _G, "80f020 30c850*.85 6020c0*.85 8030e8*.85 5028b0*.8 a8f030", 100),
    ("consola", "Consola retro", "Cada foco, un botón del control", _G, "ff3840 ffc828 30c868 3870f8 a048e8 ff8028", 100),

    ("malibu", "Tarde en Malibú", "Durazno, rosado y celeste de piscina", _PL, "ffb080 ff7890 58b8f0 38c8e0 ff88a8 ffc890", 100),
    ("bali", "Villa en Bali", "Verde selva, madera tibia y flor coral", _PL, "ffb868 28a870 108c78*.85 ff6858 28a870 ffb868", 100),
    ("surf", "Tabla de surf", "Amarillo, coral y turquesa, como de los 70", _PL, "ffc838 ff7040 f04868*.9 2080c0*.9 20c0b8 ffe0a0", 100),

    ("una_cerca", "Solo la de cerca", "Un foco cálido, los otros cinco apagados", _U, f"ffb870 {_N0} {_N0} {_N0} {_N0} {_N0}", 100),
    ("una_fondo", "Solo la del fondo", "Un foco cálido allá al fondo, y nada más", _U, f"{_N0} {_N0} ffa858 {_N0} {_N0} {_N0}", 100),
    ("una_azul", "Soledad", "Una luz azul al fondo, en la oscuridad", _U, f"{_N0} {_N0} {_N0} 3058ff {_N0} {_N0}", 100),
    ("una_roja", "Cuarto rojo", "Un foco rojo, y el resto en negro", _U, f"{_N0} ff2020 {_N0} {_N0} {_N0} {_N0}", 100),
    ("una_neon", "Letrero prendido", "Un rosado fuerte y apenas un morado al lado", _U, f"{_N0} {_N0} ff3098 5028c0*.5 {_N0} {_N0}", 100),
    ("una_luna", "Luna por la ventana", "Luz fría de un solo lado", _U, f"{_N0} {_N0} {_N0} 5070d0*.55 b8d0ff {_N0}", 100),

    ("durazno_lila", "Durazno y lila", "El cielo justo después del sol", _AT, "ffb078 ff8878 c070c8 9068d0 f07890 ffc088", 100),
    ("sol_rojo", "Sol rojo", "Una bola roja al fondo, con el cielo morado", _AT, "ffa050 c04890*.85 ff3820 ff3820 8840a8*.85 ff9048", 100),
    ("terraza", "Once en la terraza", "Dorado para conversar, con un rosado de fondo", _AT, "ffc880 ffb060 f07068 e06088*.9 ffb060 ffc880", 100),

    ("lampara_azul", "Lámpara y noche", "Una luz cálida cerca y noche azul al fondo", _NO, "ffb468 6848b8*.65 2038a0*.75 2038a0*.75 3848b8*.7 e08850*.75", 100),
    ("estudio_noche", "Estudiar de noche", "Blanca donde trabajas, índigo alrededor", _NO, "ffecd4 ffdcb0*.85 4038c0*.8 4038c0*.8 5848d0*.8 ffecd4", 100),
    ("madrugada", "Tres de la mañana", "Índigo, violeta y un poco de rosado", _NO, "a050c8*.8 5838c0*.8 2438a8*.8 2438a8*.8 5838c0*.8 e86098*.85", 100),

    ("ordenar", "Ordenar la pieza", "Blanca fuerte, con un celeste que despierta", _DD, "fff4e8 fff4e8 80d0f8 80d0f8 fff4e8 fff4e8", 100),
    ("comer", "Comer en la pieza", "Dorada y clara, que todo se vea rico", _DD, "ffd8a0 ffd8a0 ffa860*.85 ffa860*.85 ffd8a0 ffd8a0", 100),
]
SUB_ESCENAS_NUEVAS = {_G: "Con todo el setup prendido", _PL: "Mar, sol y palmeras, cada una con su movimiento", _LL: "Con la pieza oscura y la ventana mojada",
                      _U: "Un foco prendido y el resto apagado", _AT: "El sol bajando, de muchas formas", _NO: "Oscuras pero con color, para estar despierto tranquilo"}
# En estas la oscuridad es parte del dibujo: lo que va bajito se queda bajito (ver a_la_pieza)
CON_SOMBRA = {"es_" + x[0] for x in ESCENAS if x[3] in (_LL, _U, _NO)} | {"es_" + x[0] + "_f" for x in _QUIETAS if x[3] in (_U, _NO)} | {
    "es_" + x for x in "arcade codigo jefe hiper vidas cargando plancton faro ciudad_prende ultimo_rayo reloj30 leer_lluvia lampara_tormenta".split()}


SUB_ESCENAS = {"Ternura": "Colores tiernos y todo muy lento", "Noche de a dos": "Bajita y cálida, para quedarse ahí", "Para juntarse": "Con onda, pero se puede conversar",
               "Para prenderse": "Cuando ya están todos de pie", "Con estilo": "Quietas. Cada foco tiene su color y su fuerza", "Para el día a día": "Las que sirven todos los días", **SUB_ESCENAS_NUEVAS}
for _clave, _nom, _desc, _grupo, _cols, _bri in _QUIETAS:
    _k6, _clave = _P(_cols), "es_" + _clave + "_f"
    EFECTOS[_clave] = (_nom, "", _grupo, _desc, _k6, hacer_fijo("012345", _k6), 0.3, False)
    COREO_DE[_clave] = ["012345", 0, 0, [list(c) for c in _k6]]
    AJUSTE_REC[_clave] = (100, _bri)
    FIJOS.add(_clave)
for _clave, _nom, _desc, _grupo, _fn, _cols, _bri in ESCENAS:
    EFECTOS["es_" + _clave] = (_nom, "", _grupo, _desc, _P(_cols), _Escena(_fn, _P(_cols)), 0.05 if _grupo == "Para prenderse" else 0.08, False)
    AJUSTE_REC["es_" + _clave] = (100, _bri)
    CLASE_VIVA[_nom] = (lambda f: lambda pal: _Escena(f, pal))(_fn)
ANIMOS = {"Romántica": ["Abrazo", "Respirar juntos", "Pétalos", "Luna y piel", "Algodón de azúcar", "Vals", "Dos velas", "Susurro", "Corazón tranquilo", "Vino tinto", "Terciopelo"],
          "Relajo": ["Domingo en la cama", "Algodón de azúcar", "Después de la chimenea", "Lluvia en la ventana", "Fiesta en la piscina", "Lámpara de lava", "Planetas", "Gota de tinta", "Vals", "Abrazo"],
          "Amigos": [x[1] for x in ESCENAS if x[3] in ("Para juntarse", "Para prenderse")],
          "Gamer": [x[1] for x in ESCENAS if x[3] == _G],
          "Noche": [x[1] for x in ESCENAS if x[3] in (_NO, _LL)] + ["Mar que brilla", "Faro", "Medusas", "Luz que pasea"],
          "Loca": ["Cambio de escena", "Parque de diversiones", "La ola", "Perreo suave", "Bar de neón", "Caleidoscopio", "Carrusel", "Olas que chocan", "Pinball", "Contagio", "Dominó", "Batalla"]}
for _clave, _v in [(x, v) for x, v in EFECTOS.items() if x in FIJOS and v[2] in (_G, _PL, _AT, _NO)]:
    EFECTOS[_clave] = EFECTOS.pop(_clave)              # primero las que se mueven, después las quietas
assert all(x in CLASE_VIVA for a in ANIMOS.values() for x in a)
for _clave in ("p_despertar", "p_buenas_noches"):      # estos dos ya servían para todos los días
    EFECTOS[_clave] = (*EFECTOS[_clave][:2], "Para el día a día", *EFECTOS[_clave][3:])


# ======================================================================
#  LOS 500: DÍA A DÍA, PAREJA Y NOCHE
#  Cada renglón es  nombre | movimiento | colores.  Un mismo movimiento se usa pocas veces, y cada vez cambia de sentido,
#  de velocidad y de colores.  Con "=" el efecto es quieto: 3 colores (cerca, medio, fondo) o 6 (uno por foco).
# ======================================================================
TINTES = dict(x.split(":") for x in """blanco:fff0e0 marfil:fff6ea crema:ffe4c4 hueso:ffdcb0 vainilla:ffd8a0 miel:ffb850 ámbar:ffa040 dorado:ffc058 naranjo:ff8028
mandarina:ff6820 durazno:ffac80 salmón:ff8c78 coral:ff6858 ladrillo:d84c30 terracota:e87444 canela:d07838 caramelo:f09848 rojo:ff2028 cereza:e02048 rubí:d01840 vino:981c44
frambuesa:f03070 fucsia:ff2890 rosa:ff80a8 rosado:ff9cc0 palo-rosa:f0a0a8 chicle:ff60b8 magenta:e030c0 orquídea:c858d8 lila:c4a0ff lavanda:a888ff violeta:8040f0 morado:6c30d8
uva:5c20a8 berenjena:481880 índigo:3c30c8 azul:2050f0 marino:1c34a8 medianoche:182890 cobalto:1c50e0 celeste:58b8f8 cielo:88d0ff hielo:d0ecff acero:5078c8 petróleo:107890
turquesa:20d0c8 calipso:20b8d8 agua:70e0e0 menta:70e8b8 verde:30c868 esmeralda:18a878 musgo:589840 oliva:98a030 lima:a8e838 limón:ffe040 amarillo:ffd028 pera:d0e060 jade:28c098
luna:b8d0ff brasa:c83820 arena:ffcc90 cobre:e0702c sangre:b01020 eléctrico:2878ff ácido:b8ff20 ultra:5030ff tabaco:b86830 bosque:18803c whisky:f08828 nada:000001""".split())


TINTES_VIVOS = {"petróleo": "00c8b0", "acero": "5068ff", "tabaco": "ff6a10", "cobre": "ff3c18", "whisky": "ffa010", "ámbar": "ffb800", "bosque": "00d040", "marino": "1828ff",
                "cobalto": "0060ff", "oliva": "a0e000", "musgo": "50e000", "brasa": "ff1c10", "sangre": "ff0028", "vino": "e00070", "uva": "7000ff", "arena": "ffc060", "ladrillo": "ff3820",
                "esmeralda": "00ff90", "turquesa": "00ffe0", "jade": "00ffa0"}


def _avivar(c):                        # le quita el blanco a los colores deslavados; los blancos de verdad se quedan
    m, n = max(c), min(c)
    if m <= 1 or n / m > .5:
        return c
    return tuple(round((v - .8 * n) * m / (m - .8 * n)) for v in c)


def _tinte(t, vivo=False):
    n, _, f = t.partition("*")
    if vivo and n in TINTES_VIVOS:
        return TINTES_VIVOS[n] + ("*" + f if f else "")
    return TINTES[n] + ("*0" if n == "nada" else "*" + f if f else "")


_lado = lambda k: 1 if k > 2 else 0
_ds = lambda s, per: divmod(s, per)


# ---- suaves, para cualquier momento ----
def nv_marea(c, k, s):
    v = .5 + .5 * math.sin(s * .5 + _FONDO[k] * 1.15 + _lado(k) * .5)
    return _lv(_mx(_mx(c(0), c(1), suave(v)), c(2), max(0, v - .78) / .22 * .8), .74 + .26 * v)


def nv_diagonal(c, k, s):
    x = (_lado(k) * 1.5 + _FONDO[k] * .9 - s * .28) % 3
    return _mx(_mx(c(0), c(1), suave(x)), c(2), suave(x - 1) * (1 - suave(x - 2))) if x < 2 else _mx(c(2), c(0), suave(x - 2))


def nv_cruce(c, k, s):
    e = suave(_on(s, 16))
    a, b = _ga(k - 5 * e, 1.15), _ga(k - 5 + 5 * e, 1.15)
    return _mx(_mx(_lv(c(2), .78), c(0), a), c(1), b / (a + b + .3) if a > .1 else b)


def nv_relevo(c, k, s):
    n, e = _ds(s, 3.2)
    veces = lambda q: math.floor((q + 6 - (0, 3, 1, 4, 2, 5)[k]) / 6)
    return _mx(c(veces(n - 1) + k), c(veces(n) + k), suave(e / 2.4))


def nv_opuestas(c, k, s):
    n, e = _ds(s, 6)
    v = _ent(e, .2, 5.9, 1.9) if _FONDO[k] == int(n * 2) % 3 else 0
    return _mx(_lv(_mx(c(0), c(1), _FONDO[k] / 2), .72), c(2), v)


def nv_remolino(c, k, s):
    return _lv(_fila(lambda j: c(int(j) % 3), k / 2 + s * .16 + .25 * math.sin(s * .3)), .86 + .14 * _on(s, 10))


def nv_gota(c, k, s):
    col = _lv(_mx(c(0), c(1), _ru(k + 3, s / 9)), .72)
    for j in range(2):
        n = math.floor(s / 5.5) - j
        d = _aro(k, int(_az(n, 8) * 6)) - (s - n * 5.5) * .85
        col = _mx(col, c(2), .95 * _ga(d, .7) * max(0, 1 - (s - n * 5.5) / 6.5))
    return col


def nv_niebla(c, k, s):
    a, b = _ru(5, s / 10 + k * .45), _ru(6, s / 13 + _FONDO[k] * .7 + _lado(k) * .4)
    return _lv(_mx(_mx(c(0), c(1), suave(a * 1.8 - .4)), c(2), suave(b * 2 - .8)), .78 + .22 * a)


def nv_ascenso(c, k, s):
    n, e = _ds(s, 12)
    v = suave(e / 5 * 1.8 - _FONDO[k] * .4)
    return _mx(c(n), c(n + 1), v) if e < 9 else c(n + 1)


def nv_espejo(c, k, s):
    lado = _mx(c(0), c(1), _on(s, 11, _FONDO[k] * .12))
    return _lv(lado, .85) if _FONDO[k] < 2 else _mx(lado, c(2), .5 + .5 * _on(s, 7))


def nv_dos_ritmos(c, k, s):
    v = _on(s, 13 if _lado(k) else 8, _FONDO[k] * .1)
    return _lv(_mx(c(1) if _lado(k) else c(0), c(2), suave(v) * .85), .74 + .26 * v)


def nv_destellos(c, k, s):
    q, f = divmod(s / 4.5 + _az(k, 3) * 3, 1)
    return _mx(_lv(_mx(c(0), c(1), _FONDO[k] / 2), .8), c(2), math.sin(math.pi * f) ** 4 * (_az(k, q, 5) > .45))


def nv_fondo_respira(c, k, s):
    return _lv(_mx(c(1), c(2), _on(s, 12, .08 * _lado(k))), .7 + .3 * _on(s, 12, .08 * _lado(k))) if _FONDO[k] == 2 else _lv(c(0), (.95, .84)[_FONDO[k]])


def nv_cerca_respira(c, k, s):
    return _lv(_mx(c(0), c(1), _on(s, 10, .1 * _lado(k))), (.72 + .28 * _on(s, 10, .1 * _lado(k))) * (1, .92)[_FONDO[k]]) if _FONDO[k] < 2 else _lv(c(2), .9)


def nv_cinta(c, k, s):
    n, e = _ds(s, 10)
    x = -1 + 7 * suave(e / 8) if n % 2 < 1 else 6 - 7 * suave(e / 8)
    ya = suave((x - k if n % 2 < 1 else k - x) + .5)
    return _mx(_lv(_mx(c(n), c(n + 1), ya), .84), c(n + 2), .85 * _ga(k - x, .7))


def nv_solape(c, k, s):
    p = [_ga(_aro(k, (s * v + o) % 6), 1.35) for v, o in ((.31, 0), (-.23, 2), (.17, 4))]
    z = sum(p) + .02
    return _lv(tuple(sum(p[j] * c(j)[m] for j in range(3)) / z for m in range(3)), .8 + .2 * min(1, z))


def nv_persiana(c, k, s):
    v = suave(1.35 * _on(s, 9) - .17)
    v = v if k % 2 else 1 - v
    return _lv(_mx(_mx(c(0), c(1), v), c(2), .7 * 4 * v * (1 - v)), .8 + .2 * abs(2 * v - 1))


def nv_abanico(c, k, s):
    v = suave(_on(s, 12) * 2.3 - (2 - _FONDO[k]) * .6)
    return _mx(_lv(c(0), .76), _mx(c(2), c(1), (2 - _FONDO[k]) / 2), v)


def nv_hilo(c, k, s):
    x = s * .55
    d = _aro(k, x % 6)
    return _mx(_lv(_mx(c(0), c(1), _on(s, 20, k / 6)), .7), c(2), _ga(d, .75))


def nv_sol_bruma(c, k, s):
    d = abs(k - .9 - 1.1 * math.sin(s * .28)) / 5
    return _lv(_mx(_mx(c(0), c(1), suave(d * 1.7)), c(2), suave(d * 2 - .9 + .3 * _ru(4, s / 5))), 1 - .22 * d - .1 * _ru(k, s / 4))


def nv_candil(c, k, s):
    v = .78 + .22 * _ru(k + 100, s * 1.9) - .16 * max(0, _ru(k + 110, s * .8) - .6) * _ru(k, s * 4)
    return _lv(_mx(c(k % 3), c(0), .45 * _ru(k + 120, s * .7)), v)


def nv_chimenea(c, k, s):
    if _FONDO[k] == 2:
        return _lv(_mx(c(0), c(1), suave(_ru(k + 7, s * 1.6))), .8 + .2 * _ru(k, s * 2.7))
    v = _ru(9, s * 1.3)
    return _lv(_mx(c(2), c(0), .35 * v), .68 + (.14 + .1 * _FONDO[k]) * v)


def nv_burbujas(c, k, s):
    col = _lv(_mx(c(0), c(1), _FONDO[k] / 2 * .7 + .3 * _ru(k, s / 6)), .78)
    for lado in (0, 1):
        n, e = _ds(s + lado * 1.9, 3.8)
        if lado == _lado(k) and _az(n, lado, 4) > .3:
            col = _mx(col, c(2), .9 * _ga(_FONDO[k] - e * .95 + .4, .5))
    return col


def nv_nieve(c, k, s):
    q, f = divmod(s / 3.6 + _az(k, 2) * 4, 1)
    return _mx(_lv(_mx(c(0), c(1), _ru(k + 8, s / 8)), .72), c(2), .8 * (1 - f) ** 1.6 * suave(f / .22) * (_az(k, q, 1) > .35))


def nv_hojas(c, k, s):
    n, e = _ds(s, 4.4)
    lado = int(n) % 2
    x = 2.5 - e * .8
    y = _ga(_FONDO[k] - x, .62) * (1 if _lado(k) == (lado if e < 2.2 else 1 - lado) else .25)
    return _mx(_lv(_mx(c(0), c(1), _on(s, 14, k / 6)), .78), c(2 + int(n) % 2), .95 * y)


def nv_cometa(c, k, s):
    d = (s * .8 - k) % 6
    return _mx(_lv(c(0), .66), _mx(c(2), c(1), suave(d / 1.6)), math.exp(-d * .7) * suave((6 - d) / 1.3))


def nv_balanza(c, k, s):
    v = suave(_on(s, 14)) if _lado(k) else 1 - suave(_on(s, 14))
    return _lv(_mx(c(_lado(k)), c(2), .45 * (1 - v) * (_FONDO[k] / 2)), .58 + .42 * v)


def nv_orbita(c, k, s):
    x = s * .42 + .6 * math.sin(s * .21)
    return _mx(_mx(_lv(c(2), .66), c(0), _ga(_aro(k, x % 6), .95)), c(1), _ga(_aro(k, (x + 3) % 6), .95))


def nv_aurora(c, k, s):
    x = k * .55 + .8 * math.sin(s * .23) + .5 * math.sin(s * .41 + k * .5)
    return _lv(_fila(lambda j: c(int(j) % 3), x + s * .06), .66 + .34 * (.5 + .5 * math.sin(k * 1.3 - s * .6)) ** 1.3)


def nv_dialogo(c, k, s):                # dos golpecitos a un lado, y del otro lado contestan
    e = (s - (3.5 if _lado(k) else 0)) % 7
    g = _ga(e - .8 - _FONDO[k] * .14, .42) + .8 * _ga(e - 1.9 - _FONDO[k] * .14, .6)
    return _mx(_lv(c(2), .74), c(1) if _lado(k) else c(0), g)


def nv_encuentro(c, k, s):              # parten lejos, se acercan, se quedan juntas un rato y vuelven a empezar
    e = s % 22
    j = suave(e / 9) * (1 - suave((e - 18) / 4))
    a, b = _ga(k - 2.3 * j, .95 + .5 * j), _ga(k - 5 + 2.3 * j, .95 + .5 * j)
    col = _mx(_mx(_lv(c(2), .62), c(0), a), c(1), b)
    return _mx(col, _mx(c(0), c(1), .5), min(a, b) * 1.3 + .55 * _ent(e, 8, 18.5, 2) * _ga(k - 2.5, 1.7))


def nv_luna_pasa(c, k, s):
    x = (s / 8) % 8 - 1
    return _mx(_lv(_mx(c(0), c(1), _on(s, 24, k * .13)), .62), c(2), _ga(k - x, .85) + .18 * _ga(k - x, 2))


def nv_bote(c, k, s):                   # un farol que se mece en el agua
    x = 1.1 + 1.0 * math.sin(s * .9) + .35 * math.sin(s * .57)
    agua = _lv(_mx(c(0), c(1), .5 + .5 * math.sin(s * .7 + k * 1.4)), .68)
    return _mx(agua, c(2), _ga(k - x, .95) + .3 * _ga(k - 5 + x * .7, .6) * _on(s, 3))


def nv_semillas(c, k, s):               # se prenden de a una hasta llenar la pieza, y se van juntas
    n, e = _ds(s, 17)
    v = _ent(e, .6 + ((k * 5 + int(n)) % 6) * 1.7, 16.6, 2)
    return _mx(_lv(c(0), .62), _mx(c(1), c(2), (k * 2 + int(n)) % 5 / 4), v)


def nv_cuerda(c, k, s):                 # como una cuerda de guitarra: los nudos quietos, las guatas se mueven
    v = math.sin(math.pi * (k + .5) / 3) * math.sin(s * .85)
    return _lv(_mx(_mx(c(2), c(0), suave(v * 1.2)), c(1), suave(-v * 1.2)), .78 + .22 * abs(v))


def nv_telon(c, k, s):                  # se abre del medio a las puntas y deja ver otro color
    n, e = _ds(s, 14)
    ab = suave((e - 2) / 4) * 3.4
    d = abs(k - 2.5)
    return _mx(_lv(_mx(c(n), c(n + 1), suave((ab - d) * 1.3)), .88), c(n + 2), .6 * _ga(ab - d, .5) * (1 if 2 < e < 7 else 0))


def nv_tornasol(c, k, s):
    v = .5 + .25 * math.sin(s * .45 + k * 2.1) + .25 * math.sin(s * .31 - k * 1.3)
    return _lv(_mx(c(0), c(1), v * 2) if v < .5 else _mx(c(1), c(2), v * 2 - 1), .84 + .16 * _ru(k, s / 3))


def nv_pestanas(c, k, s):               # parpadeo lento, como quedarse dormido
    v = 1 - .75 * _ga((s % 8) - 4 - _FONDO[k] * .2, .8) - .4 * _ga((s % 8) - 6.2, .6)
    return _lv(_mx(c(1), c(0), v), .55 + .45 * v) if _FONDO[k] < 2 else _lv(c(2), .6 + .3 * v)


def nv_ronda(c, k, s):                  # un paso y descanso: cada foco le pasa su color al de al lado
    n, e = _ds(s, 4)
    p = [c(0), c(1), c(2), c(0), c(2), c(1)]
    return _mx(p[int(k - n) % 6], p[int(k - n - 1) % 6], suave((e - 1.6) / 2.2))


# ---- de noche ----
def nv_lluvia(c, k, s):
    return _gotas(_lv(_mx(c(0), c(1), _ru(k, s / 6)), .74), c(2), k, s, 1.1, .75)


def nv_llovizna(c, k, s):
    return _gotas(_lv(_mx(c(0), c(1), suave(.5 + .5 * math.sin(s * .2 + k))), .66), c(2), k + 20, s, .55, .5)


def nv_rayos(c, k, s):
    col = _gotas(_lv(_mx(c(0), c(1), _ru(k * .7, s / 5)), .74), c(2), k, s, 1.3, .4)
    d, r, x = _trueno(s, 13, 51)
    cerca = .3 + .7 * _ga(_aro(k, x), 1.4)
    return _mx(_mx(col, c(1), .6 * r * cerca), c(2), .95 * d * cerca)


def nv_neon_falla(c, k, s):
    e, cual = s % 15, int(s / 15) * 5 % 6
    col = _lv((c(0), c(1), c(2), c(0), c(1), c(2))[k], .82 + .05 * _ru(k, s * 6))
    return _lv(col, .5) if k == cual and 8 < e < 10.5 and _az(math.floor(s * 8), 6) > .5 else col


def nv_autos(c, k, s):
    n, e = _ds(s, 10)
    x = (k if _az(n, 7) > .5 else 5 - k) - e * 1.7 + 1.3
    return _mx(_mx(_lv(_mx(c(0), c(1), _on(s, 18, k / 6)), .66), c(2), .85 * _ga(x, .9)), c(1), .7 * _ga(x + 2.2, .9))


def nv_estrellas(c, k, s):
    q, f = divmod(s * .28 + _az(k, 14) * 5, 1)
    return _mx(_lv(_mx(c(0), c(1), _ru(k * .5 + 9, s / 11)), .64), c(2), .85 * math.sin(math.pi * f) ** 3 * (_az(k, q, 12) > .5))


def nv_fugaz(c, k, s):
    n, e = _ds(s, 9)
    d = (e - 2) * 7 - (k if _az(n, 5) > .5 else 5 - k)
    col = _lv(_mx(c(0), c(1), suave(.5 + .5 * math.sin(s * .16 + k * .8))), .66)
    return _mx(col, c(2), math.exp(-d * .55) * suave((d + .6) / .6)) if d > -.6 else col


def nv_ventanas(c, k, s):
    q, f = divmod(s / 11 + _az(k, 31), 1)
    v = suave(f / .06) * (1 - suave((f - .9) / .08)) if _az(k, q, 33) > .45 else 0
    return _mx(_lv(_mx(c(0), c(1), _FONDO[k] / 2), .62), c(2), v)


def nv_bichitos(c, k, s):
    q, f = divmod(s / 3.1 + _az(k, 41) * 3, 1)
    return _mx(_lv(_mx(c(0), c(1), _ru(k, s / 7)), .62), c(2), (_ga(f - .3, .1) + .7 * _ga(f - .55, .12)) * (_az(k, q, 43) > .5))


def nv_una_respira(c, k, s):
    return _lv(_mx(c(1), c(0), _on(s, 9)), .7 + .3 * _on(s, 9)) if k == 0 else _lv(c(2), .5 * _on(s, 9, .5)) if k == 1 else _NADA


def nv_dos_lamparas(c, k, s):
    return _lv(c(0), .86 + .14 * _ru(1, s / 3)) if k == 0 else _lv(c(1), .86 + .14 * _ru(2, s / 3)) if k == 5 else _lv(c(2), .48) if _FONDO[k] == 2 else _NADA


def nv_pasillo(c, k, s):                # de a un lado se prende y se apaga, como sensores en un pasillo
    n, e = _ds(s, 12)
    f = _FONDO[k] if n % 2 < 1 else 2 - _FONDO[k]
    return _mx(_lv(c(2), .42), _mx(c(0), c(1), f / 2), _ent(e, f * 2.6, 5.6 + f * 2.6, 1))


def nv_una_cambia(c, k, s):
    return _fila(c, s / 12) if k == 2 else _lv(_fila(c, s / 12 + 1), .42) if k == 3 else _NADA


# ---- que sirven para algo ----
def _bloques(trabajo, pausa):           # minutos de concentración y minutos de descanso
    def mov(c, k, s):
        e = s % ((trabajo + pausa) * 60)
        d = suave((e - trabajo * 60) / 8) * (1 - suave((e - (trabajo + pausa) * 60 + 8) / 8)) if e > trabajo * 60 else 0
        return _mx(_lv(c(0), (1, .95, .88)[_FONDO[k]]), _lv(_mx(c(1), c(2), _on(s, 9, k / 6)), .88), d)
    return mov


def _cuenta(minutos):                   # se apaga un foco cada sexto del tiempo; al final avisa
    def mov(c, k, s):
        t = minutos * 60
        if s >= t:
            return _mx(_lv(c(2), .5), c(1), _on(s, 2.4, _FONDO[k] * .15)) if s < t + 60 else _lv(c(2), .7)
        q = (t - s) / (t / 6) - (5 - k)
        return _lv(_mx(c(1), c(0), q), .88 + .12 * _on(s, 4) if q < 1 else 1) if q > 0 else _lv(c(2), .45)
    return mov


def _pasos(segundos):                   # cada foco es un turno; el que toca, late
    def mov(c, k, s):
        n, e = _ds(s, segundos)
        n = int(n) % 6
        return _lv(_mx(c(1), c(0), .6 + .4 * _on(s, 1.2)), 1) if k == n else _lv(c(2), .85) if k < n else _lv(c(0), .5)
    return mov


def _series(dale, para):                # segundos de ejercicio y de descanso, con aviso al final de cada uno
    def mov(c, k, s):
        e = s % (dale + para)
        hecho, dura = (e, dale) if e < dale else (e - dale, para)
        col = _mx(c(0), c(1), .5 + .5 * math.sin(s * 2.6 - _FONDO[k] * 1.1)) if e < dale else _lv(c(2), 1 if k < 6 * (1 - hecho / para) else .5)
        return _mx(col, c(3) if e < dale else c(0), .8 * math.exp(-(e % 1) * 4)) if hecho > dura - 3 else col
    return mov


def _aire(entra, queda, sale, espera=0):
    def mov(c, k, s):
        e, f = s % (entra + queda + sale + espera), _FONDO[k]
        v = suave(e / entra * 1.6 - (2 - f) * .3) if e < entra else 1 if e < entra + queda else 1 - suave((e - entra - queda) / sale * 1.5 - f * .25)
        return _lv(_mx(_mx(c(0), c(1), v), c(2), v * v * .6), .6 + .4 * v)
    return mov


def _despierta(minutos):                # de brasa a día, de a poco
    def mov(c, k, s):
        e = min(1.0, s / (minutos * 60))
        v = max(0.0, min(1.0, e * 1.3 - (2 - _FONDO[k]) * .12))
        return _lv(_mx(c(0), c(1), v * 2) if v < .5 else _mx(c(1), c(2), v * 2 - 1), .42 + .58 * suave(v))
    return mov


def _duerme(minutos, queda=0.0):        # baja sola y termina apagada, o con un solo foco apenas prendido
    def mov(c, k, s):
        e = min(1.0, s / (minutos * 60))
        f = (1 - e) ** .55 * .95 * (.9 + .1 * _on(s, 9, k * .1))
        f = max(f * (1 - suave((e - .9) / .1)), queda if k == 0 else 0)
        return _lv(_mx(c(0), c(1), e * 2) if e < .5 else _mx(c(1), c(2), e * 2 - 1), f)
    return mov


def nv_trabajo(c, k, s):                # blanca firme donde trabajas; solo el fondo se mueve
    return _lv(c(0), (1, .94)[_FONDO[k]]) if _FONDO[k] < 2 else _mx(c(1), c(2), suave(_on(s, 26, .25 * _lado(k))))


def nv_lectura(c, k, s):                # una esquina clara para leer, el resto a media luz y moviéndose apenas
    return c(0) if k < 2 else _lv(_mx(c(1), c(2), _on(s, 17, k * .16)), .66 + .28 * _on(s, 13, k * .2))


def nv_sol_ventana(c, k, s):            # claridad que entra por un lado y va cambiando, como nubes que pasan
    nube = suave(_ru(2, s / 12) * 1.7 - .35)
    return _lv(_mx(_mx(c(0), c(1), k / 5), c(2), .55 * nube * (.4 + .6 * k / 5)), 1 - .18 * nube)


def nv_animo(c, k, s):                  # una ola corta que sube del fondo, descansa y vuelve: empuja sin marear
    n, e = _ds(s, 4.5)
    return _mx(_lv(_mx(c(0), c(1), _FONDO[k] / 2), .8), c(2), _ga(e - .6 - (2 - _FONDO[k]) * .45, .42))


# ---- para la pieza ----
def nv_eco(c, k, s):                    # un golpe de luz en la entrada que rebota hacia el fondo, cada vez más suave
    e = s % 6.5
    v = sum(f * _ga(e - .5 - j * 1.35 - _FONDO[k] * .38, .34) for j, f in enumerate((1, .68, .42, .22)))
    return _mx(_lv(_mx(c(1), c(2), .5 + .5 * math.sin(s * .3 + k)), .74), c(0), min(1, v))


def nv_acordeon(c, k, s):               # los colores se aprietan al medio y se estiran hacia las puntas
    d = abs(k - 2.5) / 2.5
    x = d * (1.15 + .85 * math.sin(s * .62)) + .25 * math.sin(s * .27)
    return _lv(_fila(lambda j: c((0, 1, 2, 1)[int(j) % 4]), x * 1.25), .84 + .16 * math.cos(x * 3))


def nv_metronomo(c, k, s):              # tic a un lado, tac al otro
    n, e = divmod(s / 1.9, 1)
    v = math.exp(-e * 2.4) * suave(e / .12)
    return _mx(_lv(c(2), .78), c(_lado(k)), v if _lado(k) == int(n) % 2 else .22 * v)


def nv_pingpong(c, k, s):               # una luz va y viene; cada vez que rebota cambia de color
    n, e = divmod(s / 3.1, 1)
    x = 5 * e if int(n) % 2 == 0 else 5 - 5 * e
    return _mx(_lv(c(2), .74), c(int(n) % 2), _ga(k - x, .72) + .3 * _ga(k - x, 1.5))


def nv_zigzag(c, k, s):                 # salta de un lado al otro mientras avanza hacia el fondo
    orden = (0, 5, 1, 4, 2, 3)
    d = (s * 1.15 - orden.index(k)) % 6
    return _mx(_lv(_mx(c(1), c(2), orden.index(k) / 5), .8), c(0), math.exp(-d * .8) * suave((6 - d) / 1.1))


def nv_temblor(c, k, s):                # vibra finito, como electricidad contenida
    v = _ru(k * 3 + 1, s * 2.4) * .6 + _ru(k * 3 + 2, s * 1.1) * .4
    return _lv(_mx(_mx(c(0), c(1), suave(v * 1.7 - .35)), c(2), suave(_ru(k + 70, s / 3) * 2 - 1)), .76 + .24 * v)


def nv_puntitos(c, k, s):               # puntos de dos colores que brotan en cualquier foco
    col = _lv(c(2), .72)
    for j in range(2):
        q, f = divmod(s / (2.6 + j * .9) + _az(k, j, 61) * 3, 1)
        col = _mx(col, c(j), math.sin(math.pi * min(1, f * 1.3)) ** 2 * (_az(k, q, j) > .52) if f < .77 else 0)
    return col


def nv_domino(c, k, s):                 # caen de a uno, se quedan, y se paran en orden contrario con otro color
    n, e = divmod(s, 11)
    n = int(n)
    v = suave((e - .5 - k * .62) / .8)
    w = suave((e - 5.8 - (5 - k) * .62) / .8)
    return _mx(c(n), c(n + 1), v) if w <= 0 else _lv(c(n + 1), 1 - .4 * math.sin(math.pi * min(1, w)))


def nv_espiral(c, k, s):                # una tira de colores que corre por toda la pieza
    return _fila(lambda j: c(int(j) % 3), k * .5 - s * .38)


def nv_lupa(c, k, s):                   # una zona grande y clara que crece y se achica mientras se pasea
    x, an = 2.5 + 2.4 * math.sin(s * .33), 1.15 + .75 * math.sin(s * .8)
    g = _ga(k - x, an)
    return _mx(_lv(c(0), .78), _mx(c(1), c(2), g), suave(g * 1.4))


def nv_tejido(c, k, s):                 # dos hebras que se cruzan por arriba y por abajo
    a, b = .5 + .5 * math.sin(s * .7 + k * 1.2), .5 + .5 * math.sin(s * .7 - k * 1.2 + 1.5)
    return _lv(_mx(_mx(c(2), c(0), a ** 1.5), c(1), b ** 1.5 * (1 if int(k + s * .22) % 2 else .5)), .8 + .2 * max(a, b))


def nv_deriva(c, k, s):                 # todo flota: cada foco cambia tan lento que no se nota cuándo
    x = 1.5 + 1.3 * math.sin(s * .13 + k * .42) + .7 * math.sin(s * .21 - _FONDO[k] * .8) + .4 * _ru(k + 5, s / 6)
    return _lv(_fila(lambda j: c(int(j) % 3), x), .82 + .18 * _ru(k + 15, s / 4))


LISTA_500 = """
# Mañanas | Para partir el día con luz y sin apuro
Café recién hecho|=|crema caramelo terracota*.85
Pan tostado|cerca|crema hueso durazno
Jugo de naranja|=|blanco mandarina*.95 naranjo
Primera luz|desp10|cobalto rosa blanco
Despertar en 5 minutos|desp5|brasa miel marfil
Despertar en 20 minutos|desp20|vino durazno blanco
Despertar celeste|desp15|uva lila hielo
Despertar rosado|desp12|berenjena rosa crema
Sol por un costado|ventana_sol|blanco vainilla celeste
Cielo despejado|ventana_sol|marfil cielo celeste
Mañana nublada|niebla|crema hielo lavanda
Ventana abierta|marea|blanco cielo menta
Ducha tibia|cinta|agua crema durazno
Elegir la ropa|=|marfil blanco crema
Lunes con ganas|animo|crema vainilla coral
Lunes despacito|ascenso|durazno vainilla cielo
Mañana de feriado|cortina|rosado*.9 durazno crema
Flores en la mesa|=|crema rosa verde crema rosa amarillo
Yogur con frutos rojos|opuestas|crema rosado frambuesa
Té con limón|=|hueso limón*.95 miel
Mermelada de frutilla|nube|crema rosa cereza*.9
Mañana en el campo|palmeras|lima*.9 verde hueso amarillo
Escarcha|destellos|hielo cielo marfil
Antes de salir|=|blanco cielo durazno

# Estudiar y trabajar | Blanca donde escribes y color para no aburrirse
Escritorio claro|trabajo|marfil celeste lavanda
Escritorio y bosque|trabajo|blanco verde turquesa
Escritorio y atardecer|trabajo|crema coral orquídea
Escritorio y mar|trabajo|marfil turquesa azul
Biblioteca|=|hueso caramelo esmeralda*.85
Biblioteca moderna|=|blanco acero*.9 petróleo*.9
Concentración fría|=|marfil hielo celeste
Concentración tibia|=|crema vainilla durazno
Prueba mañana|=|marfil marfil amarillo
Leer en el sillón|lectura|hueso terracota*.9 vino
Leer con verde|lectura|crema esmeralda petróleo
Leer en la noche|lectura|vainilla violeta índigo
Leer un misterio|lectura|hueso cereza*.8 berenjena
Estudiar 50 y descansar 10|foco50|blanco turquesa celeste
Estudiar 45 y descansar 15|foco45|crema lila rosa
Estudiar 30 y descansar 5|foco30|marfil verde lima
Estudiar 15 y descansar 3|foco15|blanco coral durazno
Hora y media de corrido|foco90|crema menta cielo
Ideas nuevas|relevo|crema amarillo celeste
Pizarra|=|blanco verde*.8 esmeralda*.75
Reunión importante|=|crema crema índigo*.85
Clase por cámara|=|blanco crema lila*.9
Dibujar|=|marfil marfil marfil cielo vainilla marfil
Escribir a mano|sol_bruma|hueso durazno palo-rosa
Programar|=|hielo azul*.85 violeta*.85
Último esfuerzo|animo|blanco celeste turquesa
Tarea terminada|telon|lima turquesa amarillo
Café y computador|=|vainilla canela*.85 petróleo*.85

# Relojes y rutinas | La luz te cuenta el tiempo, sin mirar el teléfono
Cuenta de 6 minutos|cuenta6|turquesa naranjo violeta*.8
Cuenta de 10 minutos|cuenta10|celeste coral uva
Cuenta de 12 minutos|cuenta12|limón fucsia índigo
Cuenta de 15 minutos|cuenta15|verde amarillo petróleo
Cuenta de 20 minutos|cuenta20|lila rosa marino
Cuenta de 45 minutos|cuenta45|crema mandarina cobalto*.8
Cuenta de 1 hora|cuenta60|agua durazno uva
Pasta al dente, 9 minutos|cuenta9|hueso rojo ladrillo*.8
Té listo en 4 minutos|cuenta4|menta miel musgo*.8
Huevo duro, 11 minutos|cuenta11|cielo amarillo acero*.8
Mascarilla de 15|cuenta15|rosado menta orquídea*.8
Lavarse los dientes|pasos20|cielo turquesa marfil
Pasos de 10 segundos|pasos10|amarillo naranjo verde
Pasos de 30 segundos|pasos30|rosa violeta menta
Pasos de 1 minuto|pasos60|celeste azul crema
Pasos de 5 minutos|pasos300|lila violeta durazno
Turnos para jugar|pasos45|fucsia naranjo calipso
Respirar parejo|aire4040|azul turquesa hielo
Respirar en caja|aire4444|violeta lila crema
Respirar 5 y 5|aire5050|petróleo menta vainilla
Respirar profundo|aire4260|uva rosa durazno
Bajar los nervios|aire4180|marino lavanda rosado
Pausa para la vista|=|menta*.85 verde*.8 esmeralda*.8
Siesta de 20 minutos|cuenta20|durazno*.7 crema*.8 vino*.7

# Moverse | Para entrenar, bailar u ordenar con energía
Ejercicio 30 y 10|series30-10|rojo naranjo turquesa blanco
Ejercicio 20 y 10|series20-10|fucsia violeta lima blanco
Ejercicio 45 y 15|series45-15|mandarina amarillo azul blanco
Ejercicio 50 y 10|series50-10|coral magenta menta blanco
Ejercicio 60 y 30|series60-30|azul calipso naranjo crema
Estirarse|abanico|celeste lila crema
Yoga de la mañana|solape|vainilla rosado cielo
Yoga de la tarde|marea|terracota lila durazno
Abdominales|animo|rojo mandarina amarillo
Bicicleta|orbita|lima calipso azul
Trotar sin salir|cinta|turquesa naranjo amarillo
Doblar ropa bailando|remolino|rosa amarillo turquesa
Barrer con ganas|cometa|celeste lima amarillo
Cambio de sábanas|telon|crema cielo rosado
Pesas|=|rojo ladrillo naranjo
Calentar los músculos|ascenso|ladrillo naranjo amarillo
Vuelta a la calma|solape|celeste menta lavanda
Vaso de agua|burbujas|celeste azul hielo

# Casa y cocina | Comer, recibir y estar
Cocinar rico|=|blanco vainilla mandarina*.9
Sopa en invierno|candil|caramelo miel terracota
Desayuno en la cama|=|crema durazno rosado
Almuerzo de domingo|=|hueso amarillo verde*.9
Once con palta|=|crema lima*.9 caramelo
Torta recién salida|opuestas|vainilla caramelo chicle
Ensalada fresca|persiana|lima verde crema
Pizza en la pieza|=|rojo amarillo verde rojo amarillo naranjo
Sushi en casa|=|crema coral índigo*.85
Helado de tres sabores|relevo|rosado crema menta
Chocolate caliente|chimenea|caramelo miel terracota
Vela con olor a vainilla|sol_bruma|vainilla caramelo rosa
Plantas contentas|=|lima verde crema crema esmeralda lima
Cuadros en la pared|=|marfil coral marfil marfil celeste marfil
Visitas en la casa|=|hueso durazno orquídea*.9
Desempacar|dos_ritmos|crema cielo blanco
Regar las plantas|burbujas|esmeralda verde agua
Olor a lluvia y tierra|hojas|terracota musgo lima agua
Fruta en la feria|relevo|naranjo lima cereza amarillo
Limonada con menta|tornasol|limón lima marfil

# Pausas | Cinco minutos para no hacer nada
Mirar el techo|nube|cielo lila hielo
Nubes que pasan|niebla|celeste hielo rosado
Respirar hondo|fondo_respira|hueso turquesa menta
Pausa verde|marea|verde menta vainilla
Pausa azul|cerca_respira|celeste azul turquesa
Pausa rosada|fondo_respira|crema rosa lila
Gotas en una taza|gota|canela miel crema
Piedra en el lago|gota|petróleo turquesa hielo
Cuerda de guitarra|cuerda|miel coral ladrillo
Móvil de cuna|ronda|rosado cielo vainilla
Dientes de león|nieve|musgo verde marfil
Pompas de jabón|burbujas|lila celeste rosado
Plumas|nieve|lavanda rosado marfil
Gato al sol|sol_bruma|amarillo naranjo terracota
Papel de seda|tornasol|lila durazno agua
Caramelos|persiana|chicle turquesa limón
Columpio|hamaca|lila limón crema
Barrilete|hilo|celeste cielo rojo
Pecera|medusas|petróleo calipso naranjo amarillo
Arcoíris lavado|remolino|rosa limón cielo
Música suave|cuerda|lila cielo rosa
Trébol|opuestas|esmeralda verde limón
Mar a lo lejos|diagonal|celeste turquesa arena
Sin teléfono|semillas|palo-rosa durazno lila
Nada que hacer|dos_ritmos|durazno lavanda menta
Vacaciones por cinco minutos|palmeras|turquesa verde limón naranjo

# Tardes en la pieza | Cuando ya pasó lo importante del día
Tarde de series|=|durazno violeta*.85 azul*.85
Tarde de juegos de mesa|=|amarillo rojo*.9 azul*.9
Tarde de manualidades|=|marfil rosa turquesa
Tarde de cumbia|animo|naranjo fucsia limón
Tarde de vinilos|cuerda|terracota vino miel
Tarde de otoño|hojas|ladrillo caramelo miel rojo
Tarde de primavera|hojas|verde menta rosado limón
Tarde de invierno|nieve|acero lavanda crema
Tarde de verano|diagonal|mandarina calipso limón
Tarde en patines|cinta|chicle celeste limón
Tarde lila|solape|lila rosa celeste
Tarde dorada|niebla|miel durazno rosa
Cinco de la tarde|=|vainilla miel coral
Seis de la tarde|=|miel salmón orquídea*.9
Siete de la tarde|=|salmón orquídea*.9 índigo*.85
Ocho de la tarde|=|lila*.9 violeta*.85 marino*.85
Conversar largo|candil|durazno coral miel
Amigos de visita|opuestas|rosa durazno amarillo
Peinarse y maquillarse|=|crema marfil rosado
Probarse ropa|=|blanco blanco blanco lila*.9 blanco blanco
Uñas recién pintadas|tornasol|fucsia coral rosado
Mascarilla y descanso|abanico|menta agua rosado
Escuchar un podcast|dos_ritmos|caramelo petróleo crema
Ordenar fotos|telon|durazno lavanda vainilla
Fuerte de frazadas|guirnalda|miel rosa lila durazno
Lluvia con sol|lluvia|celeste amarillo marfil
Globos|burbujas|coral limón turquesa
Fin de semana|remolino|naranjo fucsia celeste

# Primera cita | Nervios ricos y colores que se acercan
Primera cita|encuentro|rosa durazno uva
Mariposas en la guata|bichitos|orquídea rosa vainilla
Te vi llegar|ascenso|uva frambuesa durazno
Mirarse de lejos|dialogo|celeste rosa índigo
Primer beso|encuentro|coral lila vino
Tomarse la mano|abrazo|durazno*.9 celeste palo-rosa
Mensaje a las doce|dialogo|lila fucsia marino
Doble tic azul|dialogo|celeste azul uva
Risa nerviosa|destellos|rosa salmón limón
Helado para dos|opuestas|menta rosado crema
Caminar a tu lado|orbita|naranjo lila petróleo
Cine y cabritas|=|miel*.9 rojo*.85 azul*.8
Algodón en la feria|nube|chicle celeste*.9 crema
Rueda de la fortuna|ronda|magenta azul miel
Sonrojarse|fondo_respira|durazno salmón frambuesa
Tu perfume|niebla|lila orquídea vainilla
Vestido rojo|copa|vino rojo rosa
Camisa celeste|luna|durazno celeste crema
La segunda cita|vals|índigo*.85 coral miel
Quédate un rato|cerca_respira|miel salmón vino

# Abrazados | Muy lento, para quedarse quietos
Cucharita|abrazo|miel rosa coral
Bajo la misma frazada|solape|terracota rosa lila
Tu hombro|terciopelo|canela*.85 durazno crema
Respirar en tu cuello|respirar|coral lavanda crema
Corazones al mismo ritmo|latido|uva*.85 rosa durazno
Cosquillas|destellos|durazno rosado marfil
Abrazo después de un mal día|abrazo|azul*.85 ámbar rosa
Abrazo largo|fondo_respira|rosa*.9 vino coral
Dormir de la mano|pestanas|rosa violeta uva
Mejilla con mejilla|espejo|rosado durazno coral
Calorcito|chimenea|coral miel rosa
Pies helados|luna|celeste miel rosado
Nido|solape|caramelo crema palo-rosa
Piel de durazno|=|durazno salmón palo-rosa
Siesta de a dos|cortina|lila*.85 rosado*.85 miel
Susurrar tu nombre|susurro|vino*.8 orquídea*.75 durazno
Almohada compartida|dos_ritmos|lila rosa crema
Ojos cerrados|pestanas|durazno frambuesa vino
Ovillo|remolino|palo-rosa lila durazno
Sin soltarse|vals|petróleo*.8 rosa crema

# Cena para dos | Mesa puesta, pieza bajita
Mesa junto a la ventana|velas|miel frambuesa*.6
Velas largas|velas|vainilla vino*.65
Cena italiana|=|miel rojo*.85 verde*.8
Cena japonesa|=|crema rojo*.85 berenjena*.8
Cena en la terraza|guirnalda|ámbar celeste rosa lila
Cena sorpresa|semillas|vino ámbar rosa
Copa de rosé|copa|frambuesa*.8 rosado crema
Pisco sour|=|limón*.85 crema*.9 esmeralda*.8
Postre para compartir|opuestas|canela rosado crema
Fondue|chimenea|amarillo ámbar rosa
Chocolate y frutillas|latido|ladrillo*.7 cereza crema
Brindis chiquitito|burbujas|fucsia miel marfil
Luz de restorán|=|ámbar*.85 ladrillo*.8 vino*.75
Rincón reservado|=|miel nada vino*.7 vino*.7 nada miel
Mantel blanco|=|crema crema*.85 durazno*.8 durazno*.8 rosa*.85 crema
Receta de los dos|relevo|miel coral rosa
Segunda botella|copa|uva*.8 magenta durazno
Sobremesa|candil|ámbar durazno frambuesa
Música de fondo y tú|cuerda|cereza*.9 miel uva
Café después de cenar|brasas|terracota*.8 caramelo crema

# Viajes de a dos | Lugares para ir sin salir de la cama
Venecia de noche|bote|esmeralda azul miel
Noche en Roma|=|miel terracota oliva*.8
Lisboa al atardecer|cielo_fuego|salmón miel celeste crema
Cartagena|=|amarillo coral azul
Valparaíso|=|amarillo celeste rojo verde fucsia naranjo
San Pedro de noche|estrellas|ladrillo uva marfil
Carretera Austral|aurora|esmeralda celeste petróleo
Isla para dos|marea|turquesa azul arena
Cabaña en el sur|chimenea|rojo ámbar esmeralda
Termas con nieve|nieve|petróleo turquesa marfil
Globo en Capadocia|ascenso|lila durazno naranjo
Góndola|balanza|calipso violeta miel
París con lluvia|llovizna|marino violeta miel
Nueva York juntos|azotea|fucsia*.8 marino*.9 miel celeste rojo
Templo de Kioto|=|rojo naranjo rosado
Santorini|=|marfil celeste azul
Marrakech|=|naranjo fucsia turquesa*.9
Río de noche|diagonal|verde azul limón
Tren a ninguna parte|tren|uva vino miel rosa
Motel en la carretera|neon_falla|fucsia turquesa naranjo
Luna de miel|luna_pasa|azul violeta miel

# Aniversario | Para los días que se celebran
Aniversario|semillas|frambuesa miel rosado
Un año juntos|relevo|rosa dorado lila
Cinco años juntos|telon|coral lila miel
Nuestra canción|cuerda|violeta rosa durazno
Carta de amor|cinta|crema rosa coral
Ramo de rosas|=|rosa rojo verde*.75 vino*.85 frambuesa rosado
Ramo de girasoles|=|amarillo miel verde*.8 verde*.8 naranjo amarillo
Ramo de peonías|=|rosado chicle esmeralda*.75 rosa crema palo-rosa
Caja de bombones|persiana|ladrillo rosa miel
Anillo|hilo|violeta rosa marfil
Sorpresa en la puerta|abanico|violeta rosa dorado
Velas de cumpleaños|bichitos|rosa violeta miel
San Valentín|latido|magenta*.8 rojo rosado
Pétalos en la cama|petalos|frambuesa*.8 rosado rojo durazno
Fuegos en tus ojos|fugaz|vino violeta dorado
Champaña|burbujas|miel vainilla marfil
Dorado y vino|=|dorado vino*.85 rubí*.85
Fotos viejas|sol_bruma|caramelo palo-rosa vino
Volver a conquistarte|encuentro|fucsia miel marino
Te elijo de nuevo|orbita|rosa dorado vino

# Domingo juntos | Sin planes y sin alarma
Domingo lento|marea|durazno rosado crema
Domingo con lluvia|llovizna|lavanda acero rosado
Domingo de películas|=|lila*.85 índigo*.85 vino*.85
Domingo de panqueques|=|crema miel frambuesa*.9
Domingo de sol|cortina|limón*.85 durazno*.85 marfil
Domingo en pijama|nube|menta lila durazno
Diario y café|=|crema canela*.85 hueso*.9
Cama deshecha|terciopelo|lila*.8 rosado marfil
Rayo en tu pelo|sol_bruma|miel rosa violeta
Regalonear|abrazo|lila menta rosado
Jugar cartas en la cama|opuestas|verde crema rojo
Plan de no salir|dos_ritmos|coral lila vainilla
Maratón de series|=|uva*.9 azul*.85 calipso*.85
Cocinar juntos|balanza|miel lima coral
Bailar en calcetines|hamaca|violeta miel rosa
Perro a los pies|chimenea|miel crema verde
Guitarra en la cama|dialogo|miel menta terracota
Planear un viaje|diagonal|celeste durazno lima
Tarde entera contigo|tornasol|rosa miel lavanda
Que no llegue el lunes|pestanas|miel lila violeta

# Bailar lento | Un ritmo suave, para bailar pegados
Baile lento|vals|vino*.85 rosa miel
Bolero|copa|ladrillo*.8 ámbar rosa
Bachata suave|balanza|fucsia naranjo violeta
Jazz a media luz|lofi|miel vino petróleo
Bossa nova|hamaca|verde durazno limón
Tango|persiana|rojo berenjena naranjo
Balada de los ochenta|remolino|violeta rosa celeste
Salón vacío|orbita|crema dorado uva
Vuelta y abrazo|ronda|rosa crema violeta
Pies descalzos|marea|caramelo rosa lila
Disco chiquitita|destellos|violeta fucsia marfil
Última canción|semillas|uva rosa celeste
Frente con frente|encuentro|celeste rosado violeta
Vestido que gira|cometa|uva rosa crema
Saxofón|hilo|vino azul ámbar
Piano a oscuras|gota|uva azul crema
Nuestro compás|latido|azul*.75 celeste rosa
Uno, dos, tres|ronda|durazno violeta miel
Girar hasta marearse|aurora|rosa violeta durazno
Última vuelta|telon|violeta miel rosa

# Pasión | Rojos, vinos y poca luz
Rojo profundo|brasas|vino*.8 rojo coral
Seda roja|terciopelo|vino*.85 rojo rosa
Labial|=|rojo frambuesa*.9 vino*.8
Encaje negro|=|violeta*.7 berenjena*.7 frambuesa
Terciopelo azul|terciopelo|marino*.85 azul orquídea
Fuego lento|chimenea|rojo naranjo vino
Espejo en el techo|espejo|frambuesa violeta durazno
Rojo y violeta|balanza|rojo violeta rosa
Ámbar y sombra|=|ámbar ladrillo*.65 berenjena*.6
Cereza negra|copa|berenjena*.85 cereza rosa
Pulso bajito|latido|vino*.75 rojo coral
Solo los dos|dos_lamparas|coral frambuesa uva
Una lámpara roja|una_respira|rojo vino ladrillo
Cortina roja|abanico|vino rojo salmón
Habitación 212|neon_falla|rojo frambuesa violeta
Espalda|susurro|ladrillo*.75 uva*.7 salmón
Canela y piel|=|canela*.9 salmón*.9 vino*.8
Calor de verano|solape|rojo naranjo fucsia
Media luz|=|durazno*.75 frambuesa*.7 uva*.7
Después de medianoche|diagonal|vino violeta rosa
Humo y miel|niebla|uva cereza miel
Secreto|fondo_respira|vino*.8 uva frambuesa
Corazón acelerado|animo|vino frambuesa coral
Magnetismo|cruce|rojo azul uva
Polos opuestos|cruce|naranjo celeste violeta

# Cielo de noche | Estrellas, lunas y planetas
Luna llena|luna_pasa|marino índigo marfil
Luna rosada|luna_pasa|uva violeta rosado
Luna roja|luna_pasa|berenjena vino mandarina
Luna creciente|=|luna índigo*.7 marino*.7
Vía láctea|estrellas|violeta azul marfil
Estrellas del norte|estrellas|petróleo marino cielo
Estrellas del desierto|estrellas|marino vino vainilla
Estrella fugaz|fugaz|marino violeta marfil
Pide un deseo|fugaz|petróleo azul dorado
Cometa azul|cometa|marino celeste hielo
Saturno|orbita|miel durazno uva
Neptuno|marea|azul calipso violeta
Nebulosa|niebla|violeta magenta azul
Aurora verde|aurora|verde turquesa violeta
Aurora rosada|aurora|rosa violeta azul
Eclipse de luna|telon|medianoche rojo lila
Constelación|semillas|marino celeste marfil
Planetario|relevo|índigo magenta calipso
Gravedad cero|solape|azul magenta turquesa
Satélite|hilo|marino uva menta
Cielo de campo|=|azul*.85 violeta*.85 orquídea*.8
Noche sin luna|=|marino*.75 medianoche*.75 uva*.75
Polvo de estrellas|destellos|índigo violeta rosado

# Ciudad de noche | Ventanas, autos y letreros
Edificio del frente|ventanas|marino uva miel
Ventanas celestes|ventanas|uva vino cielo
Oficinas vacías|ventanas|petróleo marino marfil
Avenida|autos|marino rojo crema
Autopista|autos|uva naranjo hielo
Taxi amarillo|autos|violeta amarillo miel
Azotea con música|azotea|violeta*.8 azul*.9 naranjo menta chicle
Metro de noche|tren|petróleo marino hielo amarillo
Último bus|tren|uva azul verde crema
Kiosco abierto|=|verde marino*.7 uva*.7 uva*.7 marino*.7 amarillo
Farmacia de turno|=|verde verde*.75 marino*.75 marino*.75 celeste*.75 hielo
Barrio chino|=|rojo amarillo verde*.85
Semáforo a las tres|relevo|rojo ámbar verde
Reflejo en la vitrina|tornasol|azul magenta miel
Puente iluminado|cinta|marino azul dorado
Puerto de noche|bote|marino petróleo rojo
Ascensor de vidrio|ascenso|marino violeta celeste
Plaza con faroles|=|miel verde*.7 petróleo*.7
Estación vacía|pasillo|hielo celeste marino
Patio de luces|guirnalda|violeta*.8 turquesa miel rosa
Skyline|=|celeste*.85 violeta*.85 naranjo*.9

# Mar y bosque de noche | Naturaleza a oscuras, con vida
Luciérnagas en el sur|bichitos|esmeralda petróleo limón
Luciérnagas violetas|bichitos|uva marino rosado
Luciérnagas de verano|bichitos|musgo petróleo miel
Bote con farol|bote|azul petróleo ámbar
Pesca nocturna|bote|uva marino menta
Faro lejano|faro|violeta marino crema
Faro verde|faro|petróleo marino menta
Mar negro|marea|medianoche petróleo celeste
Marea con luna|diagonal|marino calipso luna
Medusa azul|medusas|marino violeta calipso celeste
Arrecife dormido|medusas|petróleo azul coral lima
Bosque de pinos|=|esmeralda*.85 petróleo*.8 marino*.8
Bosque encantado|niebla|esmeralda violeta menta
Cueva de hielo|destellos|azul petróleo hielo
Cascada de noche|burbujas|petróleo azul hielo
Nieve a medianoche|nieve|marino índigo hielo
Nieve en el farol|nieve|violeta marino vainilla
Fogata apagándose|brasas|ladrillo*.75 naranjo miel
Carpa en la montaña|=|naranjo esmeralda*.7 marino*.75
Grillos|opuestas|musgo petróleo limón
Viento en los árboles|palmeras|petróleo*.9 esmeralda luna celeste
Laguna escondida|gota|marino esmeralda agua

# Lluvia de noche | La ventana mojada y tú adentro
Lluvia azul|lluvia|calipso marino hielo
Lluvia violeta|lluvia|uva índigo rosado
Lluvia en la selva|lluvia|esmeralda petróleo lima
Lluvia sobre el zinc|lluvia|acero marino marfil
Llovizna|llovizna|índigo petróleo agua
Garúa en el puerto|llovizna|petróleo acero miel
Llovizna lila|llovizna|violeta azul lila
Tormenta morada|rayos|magenta morado marfil
Tormenta en el mar|rayos|petróleo marino hielo
Tormenta de verano|rayos|vino violeta vainilla
Tormenta verde|rayos|musgo esmeralda limón
Truenos lejanos|rayos|medianoche índigo lila
Calle mojada|charcos|rojo azul violeta turquesa
Paraguas rojo|=|rojo acero*.75 marino*.75 marino*.75 acero*.75 índigo*.8
Taxi con lluvia|autos|acero rojo miel
Té mientras llueve|lectura|miel acero petróleo
Última gota|gota|índigo uva luna
Truenos y frazada|chimenea|azul celeste ámbar
Vidrio empañado|niebla|acero violeta hielo
Goteras|destellos|petróleo marino agua

# Lámparas | Una o dos luces, y el resto a oscuras
Lámpara de velador|=|miel nada nada nada nada nada
Los dos veladores|=|ámbar nada nada nada nada ámbar
Velador y luna|=|miel nada nada luna*.8 nada nada
Velador rosado|=|rosa nada nada nada nada nada
Velador verde|=|nada nada nada nada nada esmeralda
Rincón violeta|=|nada nada violeta nada nada nada
Rincón turquesa|=|nada nada nada turquesa nada nada
Rincón naranjo|=|nada nada nada nada naranjo nada
Dos esquinas|=|naranjo nada nada azul nada nada
Azul y rojo, nada más|=|nada azul nada nada rojo nada
Fondo encendido|=|nada nada coral coral nada nada
Fondo azul|=|nada nada azul azul nada nada
Solo un costado|=|miel durazno coral nada nada nada
El otro costado|=|nada nada nada índigo azul celeste
Tres brasas|=|brasa nada ladrillo nada ámbar nada
Luz que respira|una_respira|miel rosa uva
Azul que respira|una_respira|celeste azul violeta
Lámparas que conversan|dos_lamparas|miel lila azul
Verde y miel|dos_lamparas|esmeralda miel petróleo
Una luz que cambia|una_cambia|coral violeta turquesa
Fría y tibia|una_cambia|miel celeste lila
Pasillo de hotel|pasillo|miel durazno vino
Luz de refrigerador|=|nada nada hielo cielo*.5 nada nada

# Desvelo | Para cuando no llega el sueño
Dos de la mañana|=|índigo*.85 violeta*.8 uva*.8
Cuatro de la mañana|=|uva*.8 marino*.8 petróleo*.8
Cinco de la mañana|=|marino*.8 lila*.8 durazno*.8
Vueltas en la cama|ronda|índigo petróleo rosa
Pensar de más|tornasol|índigo petróleo orquídea
Escribirlo todo|=|hueso nada índigo*.7 índigo*.7 nada violeta*.7
Scroll infinito|diagonal|azul fucsia celeste
Serie de madrugada|=|azul*.8 calipso*.8 uva*.8
Insomnio azul|cerca_respira|azul violeta marino
Insomnio verde|fondo_respira|petróleo esmeralda jade
Contar ovejas|cinta|índigo violeta crema
Vaso de agua a oscuras|=|agua petróleo*.65 marino*.65
Antojo de medianoche|=|miel*.85 magenta*.8 índigo*.8
Conversación de madrugada|dialogo|violeta calipso índigo
Audífonos puestos|cuerda|calipso violeta marino
Lofi azul|lofi|celeste azul violeta
Lofi verde|lofi|lima esmeralda índigo
Lofi rosado|lofi|rosa violeta azul
Playlist triste|llovizna|acero violeta celeste
Extrañar|encuentro|azul violeta marino
Mañana será otro día|ascenso|marino violeta salmón

# Para quedarse dormido | Van bajando solas, sin que tengas que apagar
Dormir en 10 minutos|duerme10|vainilla coral uva
Dormir en 15 minutos|duerme15|rosa vino uva
Dormir en 25 minutos|duerme25|naranjo rosa violeta
Dormir en 30 minutos|duerme30|durazno lila índigo
Dormir en 45 minutos|duerme45|miel salmón vino
Dormir en 1 hora|duerme60|hueso caramelo brasa
Dormir en violeta|duerme20|lila violeta uva
Dormir en verde|duerme20|menta esmeralda petróleo
Dormir junto al fuego|duerme35|ámbar rojo brasa
Dormir con luz chica|duermeluz20|crema palo-rosa brasa
Dormir con luz rosada|duermeluz30|rosado rosa vino
Respirar y dormir|aire4070|brasa coral durazno
Suspiro|aire3060|uva violeta rosa
Barco que se aleja|aire5070|petróleo azul lavanda
Ronroneo|pestanas|caramelo ladrillo brasa

# Neón de noche | Oscuras, pero con mucho color
Neón rosado y azul|remolino|fucsia azul violeta
Neón y verde agua|persiana|magenta turquesa violeta
Letrero de motel|neon_falla|magenta celeste rojo
Letrero de ramen|neon_falla|rojo amarillo turquesa
Letrero de billar|neon_falla|verde magenta azul
Casete|vapor|naranjo turquesa violeta
Sintetizador|vapor|magenta azul índigo
Ochentera|vapor|rosa violeta azul
Autocine|=|rojo*.85 uva*.8 celeste
Lava de neón|solape|fucsia naranjo violeta
Medusa de neón|aurora|magenta calipso azul
Línea láser|hilo|violeta azul fucsia
Cian y rojo|cruce|calipso rojo índigo
Uva eléctrica|cometa|índigo magenta celeste
Galáctica|tornasol|violeta azul magenta
Túnel|abanico|índigo magenta calipso
Esquina de neón|=|fucsia violeta*.7 azul*.8 azul*.8 violeta*.7 calipso
Verde radiactivo|=|lima verde*.8 uva*.85
Karaoke a las cuatro|opuestas|índigo violeta chicle
Pista vacía|cometa|violeta verde calipso
Ácido suave|neon_noche|lima turquesa violeta fucsia
"""
LISTA_PIEZA = """
# Fijas para dos | Quietas, para pololear sin distraerse
Tú y yo|=|rosa rosa*.9 lila lila*.8 celeste*.9 celeste
Contigo|=|coral rosa*.9 orquídea*.85
Te quiero|=|rosa rosado coral coral rosado rosa
Te amo|=|rojo*.95 rosa durazno
Pololos|=|chicle lila celeste*.9
Dos años contigo|=|miel miel*.9 rosa rosa*.9 violeta*.9 violeta*.85
Mi persona|=|durazno lavanda rosado
Nosotros|=|miel coral frambuesa violeta*.9 azul*.9 celeste
Cada uno su lado|=|azul*.9 violeta*.85 rosa rosa violeta*.85 azul*.9
Tu lado, mi lado|=|turquesa turquesa*.85 celeste*.8 rosa*.8 coral*.85 coral
Media naranja|=|naranjo naranjo*.9 naranjo*.9 turquesa*.85 naranjo*.9 naranjo
Dulce|=|chicle rosado crema
Coqueta|=|fucsia*.95 rosado lila*.9
Para besarse|=|frambuesa rosa*.9 vino*.8
Para mirarse|=|durazno durazno*.9 rosado rosado durazno*.9 crema
Para conversar hasta tarde|=|miel durazno violeta*.8 índigo*.8 durazno miel
Para regalonear|=|salmón rosado lavanda*.9
Para pedir perdón|=|celeste*.9 celeste*.85 rosado rosa lila*.9 lila
Para una sorpresa|=|dorado rosa dorado dorado rosa dorado
Para quedarse|=|ámbar ámbar*.85 rosa*.85 uva*.8 uva*.8 rosa*.85
Noviembre contigo|=|lila menta rosado
Agosto contigo|=|celeste azul*.9 miel
Febrero contigo|=|coral miel turquesa*.9
Chaqueta prestada|=|acero*.9 índigo*.8 durazno
Polerón tuyo|=|violeta*.85 lavanda crema*.9
Foto en el espejo|=|rosado fucsia*.85 celeste
Selfie de los dos|=|crema rosado*.95 violeta*.85
Mesa del fondo|=|nada vino*.8 ámbar ámbar*.85 rubí*.8 vino*.8
Cartas guardadas|=|palo-rosa crema*.9 terracota*.85
Pulsera igual|=|turquesa lila turquesa rosa turquesa lila
Anillo de plata|=|luna lavanda rosa*.85
Beso en la frente|=|hueso rosado durazno*.9
Beso de buenas noches|=|lila*.85 rosa*.8 índigo*.8
Beso con chicle|=|chicle menta chicle chicle menta chicle
Pelea de cosquillas|=|limón rosa celeste limón rosa celeste
Amor de verano|=|turquesa coral miel
Amor de invierno|=|celeste luna rosa
Amor eterno|=|rubí*.95 dorado rosa
Pacto de meñique|=|lila rosa lila lila coral lila
Corazón violeta|=|violeta orquídea rosa rosa orquídea violeta
Corazón azul|=|azul celeste lila lila celeste azul
Corazón verde|=|esmeralda menta rosado rosado menta esmeralda

# Rojos y rosados | Del rosa más suave al vino más hondo
Rosa antigua|=|palo-rosa rosa vino*.8
Rosa neón|=|fucsia chicle violeta*.85
Rosa eléctrica|=|fucsia fucsia*.9 azul*.85
Rosa y oro|=|rosa dorado rosado
Rosa y menta|=|rosa menta*.9 rosado
Rosa y cielo|=|rosado cielo lila
Rosa y noche|=|rosa uva*.8 marino*.8
Rosa con rojo|=|chicle rojo rosa
Rojo y oro|=|rojo dorado rojo rojo dorado rojo
Rojo y lila|=|rojo lila lila*.9 rojo*.9 lila rojo
Rojo y turquesa|=|rojo turquesa*.85 rojo*.85 turquesa*.85 rojo turquesa
Rojo y rosado|=|rojo rosado rojo*.9 rosado rojo rosado
Rojo en el fondo|=|rosado rosa*.85 rojo
Vino y durazno|=|vino durazno vino*.85
Vino y lila|=|vino*.9 lila uva*.85
Frambuesas|=|frambuesa cereza*.9 rosa
Granada|=|rubí frambuesa*.9 naranjo*.9
Coral y vino|=|coral vino*.85 coral*.9 vino*.85 coral vino*.85
Coral y azul|=|coral lila*.9 azul*.9
Flamencos|=|chicle coral turquesa*.85
Labios rojos|=|crema rojo rosado
Chocolate y rosa|=|canela rosa ladrillo*.8
Chicle y uva|=|chicle uva*.85 chicle*.9 uva*.85 chicle uva*.85
Magenta puro|=|magenta magenta*.9 violeta

# Flores para ti | Un ramo distinto cada día
Tulipanes|=|rojo amarillo rosa esmeralda*.8 naranjo rosado
Orquídea blanca|=|marfil rosado*.9 orquídea
Lirios|=|crema lila esmeralda*.8
Violetas|=|violeta lavanda verde*.75
Margaritas|=|marfil amarillo marfil marfil verde*.8 marfil
Hortensias|=|celeste lavanda rosado
Girasol y cielo|=|amarillo naranjo*.9 celeste*.9
Amapolas|=|rojo rojo*.9 musgo*.85
Jazmín de noche|=|marfil menta*.85 índigo*.8
Magnolia|=|rosado crema orquídea*.9
Copihue|=|frambuesa rojo esmeralda*.8
Camelias|=|rosa crema esmeralda*.8 rosa crema rosa
Glicinas|=|lavanda violeta*.9 menta*.85
Clavel|=|coral rosado verde*.8
Loto|=|turquesa*.9 rosa crema
Nomeolvides|=|celeste cielo miel
Ramo del supermercado|=|naranjo rosa lila verde*.8 amarillo chicle
Flor de cerezo|=|rosado rosado*.85 marfil rosa canela*.8 rosado
Cactus con flor|=|esmeralda esmeralda*.85 fucsia
Suculentas|=|jade palo-rosa menta

# Coqueteo | Con movimiento y harta chispa
Me estás mirando|dialogo|rosa celeste violeta
Guiño|bichitos|fucsia violeta crema
Te pillé|eco|coral lila uva
Sube y baja|acordeon|rosa violeta miel
Acércate|encuentro|violeta turquesa rosa
Más cerca|acordeon|coral frambuesa miel
Juego de miradas|metronomo|fucsia turquesa índigo
Chiste interno|pingpong|limón rosa violeta
Baile en la cama|zigzag|rosa turquesa lila
Cosas que no te digo|susurro|índigo violeta rosa
Nervios|temblor|rosa coral violeta
Casi casi|encuentro|miel rosa esmeralda
Primer mensaje del día|eco|miel rosado celeste
Visto|dos_ritmos|turquesa violeta rosado
Escribiendo|puntitos|celeste lila índigo
Risa contagiosa|domino|rosa limón violeta
Se te nota|abanico|rosa coral miel
Dime que sí|latido|violeta*.8 fucsia miel
Vuelta de carnero|espiral|chicle miel turquesa
Media luna y tú|lupa|índigo lila rosa

# Regalonear | Para estar tirados en la cama
Bajo el plumón|solape|rosa violeta durazno
Un capítulo más|dos_ritmos|violeta coral azul
Piernas enredadas|tejido|rosa miel violeta
Cinco minutos más|pestanas|celeste lila rosa
Cabeza en tu pecho|acordeon|durazno*.9 rosa lila
Dedos en el pelo|zigzag|miel durazno rosa
Cama tibia|lupa|canela rosa crema
Todo el día acostados|deriva|rosado celeste miel
Nube para dos|nube|rosa cielo lila
Masaje|diagonal|violeta rosa crema
Respira conmigo|aire5060|frambuesa coral crema
Olor a ti|deriva|violeta miel rosa
Manta roja|tejido|rojo coral miel
Manta azul|tejido|azul celeste lila
Almohadas en el suelo|relevo|lila coral menta
Siesta abrazados|fondo_respira|lila*.9 rosa miel
Te tapo|abanico|índigo lila crema
Sueño compartido|deriva|índigo rosa turquesa
Mimos|gota|rosa lila crema
Oso de peluche|candil|caramelo rosa crema
Silencio rico|marea|lavanda rosado menta
Aquí me quedo|semillas|violeta rosa miel

# A distancia | Cuando cada uno está en su pieza
Te echo de menos|respuesta|miel azul rosa
Videollamada larga|=|crema crema*.9 violeta*.85 rosa*.85 crema*.9 crema
Dos ciudades|metronomo|miel celeste índigo
Misma luna|luna_pasa|violeta azul crema
Te mando un abrazo|cinta|azul rosa miel
Cuenta los días|semillas|marino fucsia miel
Aeropuerto|autos|índigo coral hielo
Bus de vuelta|tren|violeta índigo rosa miel
Llegaste|ascenso|azul rosa dorado
Audio de tres minutos|cuerda|rosa turquesa violeta
Buenos días a lo lejos|respuesta|crema coral celeste
Buenas noches a lo lejos|respuesta|violeta miel celeste
Mapa|puntitos|rosa turquesa marino
Juntos en diez días|domino|violeta rosa celeste
Carta en el velador|=|nada nada nada nada crema rosa*.75
Tu foto al lado|=|nada rosado nada nada celeste*.8 nada

# En penumbra | Oscuritas, con un color que manda
Secretos|=|violeta*.8 vino*.75 rosa*.9
Cortina cerrada|=|rubí*.85 berenjena*.75 rubí*.8
Humo rosado|deriva|uva rosa violeta
Solo una vela roja|=|nada nada nada rojo nada nada
Rojo a tu lado|=|rojo nada nada nada nada rosa*.8
Violeta a tu lado|=|violeta violeta*.7 nada nada nada magenta
Azul y rosa en penumbra|=|azul*.85 nada rosa nada azul*.85 rosa
Dos brasas|=|nada brasa nada nada coral nada
Fondo rojo|=|nada vino*.7 rojo rojo vino*.7 nada
Fondo violeta|=|nada uva*.7 violeta violeta uva*.7 nada
Fondo rosa|=|nada nada fucsia fucsia nada nada
Debajo de la cama|=|azul*.7 fucsia azul*.7 azul*.7 fucsia azul*.7
Motel de película|=|fucsia rojo*.85 turquesa*.85
Suite|=|ámbar*.9 vino*.8 violeta*.85
Hotel en la playa|=|turquesa*.85 índigo*.8 miel*.9
Champaña a oscuras|puntitos|miel rosa vino
Piel y sombra|lupa|vino coral miel
Terciopelo verde|terciopelo|petróleo*.8 esmeralda miel
Luna en la espalda|luna_pasa|vino uva luna
Reloj a las tres|ronda|violeta vino azul
Lento|deriva|vino naranjo violeta
Muy lento|marea|uva frambuesa miel
Susurros violetas|susurro|uva*.8 índigo*.8 chicle
Tu silueta|abanico|berenjena frambuesa naranjo
Nadie más|una_respira|fucsia violeta índigo
Último beso|encuentro|rojo violeta marino

# Dos colores | Quietas, un contraste que se nota al tiro
Azul y naranjo|=|azul naranjo azul azul naranjo azul
Violeta y miel|=|violeta violeta*.9 miel
Turquesa y coral|=|turquesa turquesa*.9 coral
Verde y fucsia|=|verde fucsia verde*.85 verde*.85 fucsia verde
Lila y limón|=|lila limón*.9 lila
Celeste y rojo|=|celeste celeste*.9 rojo
Menta y violeta|=|menta menta*.9 violeta
Durazno y azul|=|durazno durazno*.9 azul
Rosa y petróleo|=|rosa petróleo*.9 rosa rosa petróleo*.9 rosa
Amarillo y uva|=|amarillo amarillo*.9 uva*.9
Hielo y fuego|=|hielo hielo*.9 celeste*.9 rojo naranjo*.9 naranjo
Mitad lila, mitad menta|=|lila lila lila menta menta menta
Mitad roja, mitad azul|=|rojo rojo rojo azul azul azul
Mitad rosa, mitad turquesa|=|rosa rosa rosa turquesa turquesa turquesa
Mitad miel, mitad índigo|=|miel miel miel índigo índigo índigo
Mitad verde, mitad violeta|=|verde verde verde violeta violeta violeta
Mitad coral, mitad celeste|=|coral coral coral celeste celeste celeste
Ajedrez rosa|=|rosa índigo*.8 rosa índigo*.8 rosa índigo*.8
Ajedrez verde|=|lima petróleo*.8 lima petróleo*.8 lima petróleo*.8
Ajedrez naranjo|=|naranjo violeta*.8 naranjo violeta*.8 naranjo violeta*.8
Ajedrez celeste|=|celeste magenta*.85 celeste magenta*.85 celeste magenta*.85
Fondo amarillo|=|violeta*.9 magenta*.9 amarillo
Fondo turquesa|=|coral naranjo*.9 turquesa
Fondo lima|=|azul*.9 petróleo*.9 lima
Fondo coral|=|celeste*.9 azul*.85 coral
Un solo acento rojo|=|celeste celeste rojo celeste celeste celeste
Un solo acento rosa|=|esmeralda esmeralda esmeralda rosa esmeralda esmeralda
Un solo acento limón|=|violeta limón violeta violeta violeta violeta

# Pastel | Suavecitas, sin ser fomes
Macarrones|=|rosado menta lavanda
Helado de frutilla|=|rosado crema rosado rosado marfil rosa
Algodón de dulce|=|cielo rosado cielo rosado cielo rosado
Unicornio|=|rosado lavanda cielo menta crema chicle
Pastel de limón|=|limón*.95 marfil limón*.9 marfil menta menta
Pastel y noche|=|rosado lavanda*.9 índigo*.85
Malvavisco|=|rosado marfil rosado*.9 cielo marfil cielo*.9
Sorbete|=|salmón salmón limón*.9 limón*.9 menta menta
Conejito|=|marfil rosado lila*.9
Pañuelo de seda|=|agua lila durazno
Brisa|=|agua hueso cielo
Sueño de algodón|=|lavanda crema rosado rosado cielo lavanda
Perlas|=|marfil luna rosado
Manzanilla|=|marfil limón*.9 menta*.9
Cielo de porcelana|=|cielo marfil lavanda
Lavanda y crema|=|lavanda crema lavanda*.9 lavanda*.9 crema lavanda
Menta y crema|=|menta crema agua
Durazno y cielo|=|durazno cielo durazno*.9
Pastel tropical|=|salmón agua limón*.9
Galleta de vainilla|=|vainilla hueso palo-rosa
Nube con sol|=|cielo crema miel
Papel de carta|=|crema palo-rosa luna
Pijama rayado|=|cielo marfil cielo marfil cielo marfil
Cuento antes de dormir|=|lavanda*.9 miel*.9 celeste*.85

# Oscuras y elegantes | Profundas, con la luz justa
Noche de ópera|=|rubí*.9 dorado*.85 berenjena*.8
Tinta|=|azul*.85 celeste*.85 nada azul*.85 violeta*.8 nada
Ónix y oro|=|miel nada medianoche*.8 medianoche*.8 nada miel
Esmeralda profunda|=|esmeralda*.9 petróleo*.8 miel*.8
Zafiro|=|cobalto*.95 marino*.8 celeste*.85
Amatista|=|violeta*.9 uva*.8 orquídea*.9
Rubí en la sombra|=|rubí*.95 vino*.75 uva*.75
Biblioteca secreta|=|caramelo*.9 ladrillo*.75 esmeralda*.75
Whisky|=|ámbar*.95 canela*.85 vino*.75
Cuero|=|terracota*.85 canela*.8 ámbar*.85
Habano|=|canela*.9 oliva*.75 ámbar*.85
Bosque negro|=|musgo*.9 petróleo*.75 cereza*.85
Medianoche en Viena|=|índigo*.85 dorado*.85 azul*.8
Teatro vacío|=|nada rubí*.85 crema rubí*.85 nada nada
Sombra y celeste|=|nada celeste*.85 nada nada nada hielo
Sombra y magenta|=|magenta nada nada violeta*.75 nada magenta*.85
Sombra y verde|=|nada nada esmeralda nada jade*.8 nada
Sombra y ámbar|=|nada ámbar nada nada ámbar nada
Museo de noche|=|crema nada índigo*.8 crema nada índigo*.8
Pantera|=|violeta*.8 nada esmeralda*.85 esmeralda*.85 nada violeta*.8
Murciélago|=|naranjo*.9 uva*.75 nada nada uva*.75 violeta*.85
Gótica|=|rubí*.9 nada violeta*.8 violeta*.8 nada rubí*.9
Luna y terciopelo|=|luna*.9 vino*.75 violeta*.8
Azul casi negro|=|azul*.8 nada azul*.75 marino*.75 nada celeste*.8

# Dulces y frutas | Colores que dan hambre
Frutillas con crema|=|rojo crema rosa
Maracuyá|=|amarillo violeta*.85 amarillo naranjo violeta*.85 naranjo
Arándanos|=|índigo*.9 violeta lavanda
Kiwi|=|lima crema verde*.9 lima canela*.85 verde*.9
Piña colada|=|limón limón*.9 marfil turquesa*.9 marfil limón
Papaya|=|naranjo coral lima*.9
Uvas verdes|=|pera lima*.9 uva*.85
Higos|=|uva*.9 palo-rosa musgo*.85
Pomelo|=|salmón coral limón
Ciruela|=|violeta*.9 vino*.9 miel
Manzana confitada|=|rojo*.95 caramelo verde*.85
Gomitas|=|rojo limón verde naranjo chicle celeste
Algodón y frutilla|=|cielo rosa rojo
Donas|=|chicle canela celeste
Chupete de mora|=|azul magenta violeta
Paleta de tres sabores|=|rojo rojo crema crema azul azul
Brownie con helado|=|ladrillo*.85 ladrillo*.85 marfil marfil rosa ladrillo*.85
Torta de terciopelo|=|rubí crema rubí rubí crema rubí
Cereal de colores|=|amarillo celeste rosa verde naranjo violeta
Limón y arándano|=|limón violeta azul*.9
Durazno en almíbar|=|durazno miel naranjo
Coco y lima|=|marfil lima menta
Chirimoya|=|marfil verde*.85 limón*.9
Mora y menta|=|uva*.9 menta magenta*.9

# Piedras y joyas | Cada una con su brillo
Ópalo|=|agua rosado lima*.9 lavanda cielo durazno
Cuarzo rosa|=|rosado palo-rosa marfil
Aguamarina|=|agua celeste marfil
Lapislázuli|=|cobalto azul*.9 dorado
Turmalina|=|rosa rosa*.9 verde
Jade y oro|=|jade esmeralda*.85 dorado
Ámbar antiguo|=|ámbar miel ladrillo*.85
Topacio|=|miel celeste*.9 azul*.9
Piedra de luna|=|luna lavanda*.9 celeste*.85
Granate|=|rubí*.95 violeta*.8 rubí*.9 ámbar*.85 violeta*.8 rubí*.95
Citrino|=|limón miel*.95 terracota*.85
Malaquita|=|esmeralda menta petróleo*.85
Perla negra|=|acero*.9 violeta*.8 agua*.85
Obsidiana arcoíris|=|violeta*.85 nada turquesa*.85 fucsia*.85 nada miel*.85
Coral rojo|=|rojo coral turquesa*.85
Diamante azul|=|hielo azul hielo hielo azul hielo
Oro rosa|=|palo-rosa palo-rosa miel rosado miel coral
Plata|=|luna hielo acero*.85

# Ciudades quietas | Un lugar en seis focos
Tokio de noche|=|fucsia turquesa violeta*.85 azul*.85 rojo celeste
Miami de noche|=|chicle turquesa naranjo turquesa*.9 chicle violeta
La Habana|=|turquesa amarillo coral rosa verde*.9 naranjo
Las Vegas|=|rojo dorado fucsia violeta dorado azul
Berlín|=|verde nada magenta nada azul nada
Estocolmo|=|celeste amarillo celeste*.9 celeste*.9 amarillo celeste
Río de Janeiro|=|verde amarillo azul
Buenos Aires|=|celeste marfil celeste celeste marfil dorado
Ciudad de México|=|fucsia naranjo verde violeta amarillo rojo
Estambul|=|petróleo*.9 dorado rubí*.85
Seúl|=|lavanda chicle azul
Bombay|=|dorado fucsia verde*.9 violeta naranjo magenta
El Cairo|=|arena miel índigo*.85
Islandia|=|menta petróleo*.9 violeta*.85
Hawái quieto|=|coral lima turquesa
Atacama|=|terracota durazno lila*.9 violeta*.85 azul*.85 terracota
Chiloé|=|rojo*.9 acero musgo*.9 amarillo*.9 celeste*.9 naranjo*.9
Patagonia|=|cielo esmeralda*.85 marfil
Pucón|=|azul*.9 esmeralda*.9 naranjo
Viña en verano|=|celeste arena coral
Torres del Paine|=|luna rosado petróleo*.85
Nueva Orleans|=|violeta dorado verde violeta dorado verde
Bangkok|=|dorado magenta turquesa
Ámsterdam|=|naranjo azul*.85 rojo

# Neón quieto | Fuertes, sin que se mueva nada
Neón arcade|=|fucsia amarillo turquesa
Neón tropical|=|lima fucsia naranjo
Neón océano|=|turquesa azul magenta
Neón ácido|=|limón verde magenta
Neón dulce|=|chicle celeste limón*.9
Neón rojo y cian|=|rojo calipso rojo calipso rojo calipso
Neón ultravioleta|=|violeta magenta azul
Neón eléctrico|=|azul turquesa limón
Neón sunset|=|naranjo fucsia violeta*.95
Neón pantano|=|verde lima violeta
Neón sirena|=|turquesa violeta rosa
Neón de noche larga|=|azul fucsia azul azul fucsia azul
Neón y blanco|=|marfil fucsia turquesa
Neón cereza|=|rojo magenta rosa
Neón planeta|=|naranjo turquesa uva*.9
Neón láser|=|verde azul verde verde rojo verde
Neón cómic|=|amarillo azul rojo azul amarillo rojo
Neón hielo|=|hielo turquesa violeta
Neón fogata|=|rojo naranjo amarillo
Neón invertido|=|violeta*.9 verde naranjo

# Pieza aesthetic | Para que la pieza se vea como de foto
Pieza de pinterest|=|crema rosado*.9 miel
Pieza de tumblr|=|violeta azul*.9 rosa
Pieza soft|=|rosado crema lavanda crema rosado crema
Pieza indie|=|naranjo verde*.9 violeta*.9
Pieza grunge|=|oliva vino*.85 violeta*.8
Pieza dark academia|=|caramelo esmeralda*.8 vino*.8
Pieza light academia|=|hueso marfil menta*.85 caramelo*.9 hueso marfil
Pieza coquette|=|rosado marfil rosa rosado marfil palo-rosa
Pieza cottage|=|verde*.9 vainilla rosado
Pieza y2k|=|chicle luna calipso
Pieza vintage|=|caramelo petróleo*.85 ladrillo*.9
Pieza boho|=|terracota miel esmeralda*.85
Pieza minimalista|=|marfil marfil*.85 durazno*.8
Pieza japonesa|=|crema musgo*.85 rojo*.8
Pieza coreana|=|crema durazno*.9 lavanda
Pieza galáctica|=|violeta magenta azul turquesa magenta*.9 violeta
Pieza de sirena|=|agua lavanda turquesa
Pieza de bruja|=|verde*.85 violeta*.85 naranjo
Pieza de hada|bichitos|esmeralda lavanda rosado
Pieza de artista|relevo|amarillo rosa azul turquesa
Luces de hadas|guirnalda|miel menta rosa lila
Tira led lenta|espiral|fucsia azul turquesa
Tira led pastel|espiral|rosado cielo lavanda
Tira led atardecer|espiral|naranjo rosa violeta
Lámpara de sol|lupa|rosa naranjo miel
Lámpara de burbujas|burbujas|fucsia naranjo amarillo
Lámpara de medusas|medusas|violeta turquesa rosa crema
Lámpara de galaxia|deriva|violeta azul rosa
Proyector de estrellas|puntitos|violeta turquesa marino
Proyector de olas|acordeon|azul turquesa menta
Letrero con tu nombre|=|nada violeta*.7 chicle turquesa violeta*.7 nada
Espejo con ampolletas|=|crema crema marfil marfil crema crema
Pared de discos|temblor|naranjo turquesa rojo

# En tu pieza | Un modo para cada cosa que haces ahí
Maquillarse de noche|=|marfil marfil rosa*.85 rosa*.85 marfil marfil
Skincare|=|marfil menta*.9 cielo
Hacer tiktoks|=|marfil fucsia*.9 azul*.9
Cantar frente al espejo|metronomo|rosa violeta miel
Bailar sin que te vean|zigzag|fucsia azul limón
Escuchar un disco entero|deriva|naranjo violeta turquesa
Llorar un rato|llovizna|azul lila celeste
Escribir en el diario|=|miel lila*.8 índigo*.8
Leer bajo la frazada|lectura|hueso rosa violeta
Leer fantasía|lectura|crema violeta turquesa
Pintarse las uñas|=|marfil rosa marfil marfil coral marfil
Probar peinados|=|marfil marfil*.9 celeste*.85 rosa*.85 marfil*.9 marfil
Jugar en el celular|=|azul*.9 violeta*.9 verde*.9
Jugar toda la noche|tejido|azul violeta fucsia
Armar un puzzle|=|marfil marfil celeste*.9
Dibujar de noche|=|marfil naranjo*.85 índigo*.8
Meditar|aire6060|índigo turquesa crema
Calmar la ansiedad|aire4060|celeste menta rosado
No pensar en nada|deriva|azul menta lavanda
Amigos en la pieza|domino|chicle limón celeste
Pijamada|puntitos|rosa celeste violeta
Contar historias de miedo|temblor|rojo uva verde
Ver anime|=|chicle azul*.9 naranjo*.9
Ver una de terror|=|rojo*.8 nada verde*.75 verde*.75 nada rojo*.8
Ver una romántica|=|rosa*.8 vino*.7 celeste*.8 celeste*.8 vino*.7 rosa*.8
Estudiar sin sueño|trabajo|hielo azul turquesa
Estudiar con música|trabajo|crema violeta fucsia
Estudiar con calma|trabajo|crema menta celeste
Mala noche|=|azul*.85 acero*.8 violeta*.8
Noche de gala para ti|semillas|uva fucsia dorado

# Hipnóticas | Para quedarse mirando el techo
Espiral violeta|espiral|violeta turquesa magenta
Espiral de fuego|espiral|rojo miel fucsia
Espiral verde|espiral|esmeralda limón violeta
Metrónomo rojo|metronomo|rojo azul uva
Metrónomo menta|metronomo|menta coral petróleo
Acordeón azul|acordeon|azul calipso lila
Acordeón de oro|acordeon|ladrillo dorado rosa
Eco turquesa|eco|turquesa azul índigo
Eco rosado|eco|chicle naranjo violeta
Eco en la montaña|eco|menta lavanda petróleo
Zigzag|zigzag|amarillo fucsia azul
Zigzag de hielo|zigzag|celeste hielo violeta
Tejido de colores|tejido|rojo turquesa amarillo
Tejido de noche|tejido|índigo magenta calipso
Dominó lento|domino|naranjo azul rosa
Dominó verde|domino|esmeralda limón turquesa
Lupa|lupa|azul turquesa limón
Lupa roja|lupa|violeta rojo miel
A la deriva|deriva|turquesa violeta miel
Flotar en el espacio|deriva|azul magenta índigo
Puntitos de luz|puntitos|turquesa fucsia índigo
Ping pong en cámara lenta|pingpong|turquesa naranjo violeta
Ping pong de noche|pingpong|rosa celeste marino
Electricidad|temblor|calipso violeta azul
Cuerda de violín|cuerda|violeta turquesa naranjo
Láser cruzado|cruce|turquesa fucsia violeta
Cien espejos|espejo|turquesa rosa limón
Olas de pintura|cinta|fucsia turquesa amarillo
Molino|remolino|rojo azul limón
Tornasol azul|tornasol|turquesa violeta rosa
Marea roja|marea|rojo violeta naranjo
Péndulo|balanza|turquesa rosa violeta
Sombra que pasa|telon|turquesa violeta naranjo
Cometa verde|cometa|violeta limón verde

# Cielos quietos | Un pedazo de cielo en tu techo
Amanecer en la cordillera|=|durazno rosado celeste*.9
Cielo de tormenta|=|acero violeta*.8 limón*.8
Cielo de verano a las nueve|=|coral naranjo*.9 rosa lila*.9 celeste*.9 azul*.85
Cielo rosado de invierno|=|rosa lavanda celeste
Cielo verde|=|menta verde violeta*.9
Cielo rojo|=|rojo*.95 naranjo magenta*.85
Cielo de Marte|=|terracota durazno celeste*.85
Cielo de Júpiter|=|caramelo crema ladrillo terracota crema caramelo
Arcoíris quieto|=|rojo naranjo amarillo verde azul violeta
Arcoíris al revés|=|violeta azul turquesa limón naranjo fucsia
Media noche con luna|=|índigo*.85 índigo*.8 luna marino*.8 índigo*.8 índigo*.85
Sol de medianoche|=|azul*.9 azul*.9 miel naranjo azul*.9 celeste*.85
Eclipse total|=|nada miel naranjo naranjo miel nada
Vía láctea quieta|=|índigo*.85 violeta*.85 orquídea luna*.9 violeta*.85 índigo*.85
Aurora quieta|=|menta esmeralda*.9 turquesa violeta*.9 magenta*.85 verde
Horizonte|=|azul*.9 celeste naranjo
Atardecer en lila|=|lila rosa naranjo
Atardecer en verde|=|limón coral jade*.9
Neblina de la mañana|=|luna menta*.85 crema
Luna de sangre|=|vino*.85 rojo naranjo*.9 rojo vino*.85 vino*.8

# Promesas | Quietas, cada una con algo que decir
Siempre|=|rosa dorado violeta*.85
Nunca te vayas|=|azul*.85 violeta coral
Solo tú|=|nada nada rosa nada nada rosado*.8
Para toda la vida|=|rubí dorado marfil rubí dorado marfil
Nuestro secreto|=|nada violeta nada chicle nada violeta
Lo nuestro|=|turquesa miel rosa rosa miel turquesa
Juntos es mejor|=|lima turquesa*.9 rosa
Mi lugar favorito|=|menta menta rosa rosa vainilla vainilla
Eres mi casa|=|miel terracota rosa*.9
Te espero|=|índigo*.85 índigo*.8 celeste celeste*.9 durazno durazno*.9
Volví|=|dorado dorado*.9 coral turquesa*.9 celeste*.9 dorado
Me haces bien|=|menta amarillo*.9 rosado
Me vuelves loca, me vuelves loco|=|rojo turquesa fucsia azul naranjo magenta
Sin miedo|=|violeta coral dorado
Con todo|=|rojo fucsia miel
De a poquito|=|rosado*.85 rosado rosa rosa rosado rosado*.85
Hasta la luna|=|índigo*.85 lavanda luna
Y de vuelta|=|luna lavanda*.9 índigo*.85
Prometido|=|verde*.9 dorado rosa
Tu color favorito y el mío|=|azul azul fucsia fucsia verde verde
Mi calma|=|agua agua*.9 lavanda*.9 lavanda*.9 durazno*.9 durazno
Mi desorden|=|naranjo lila lima rosa celeste rojo
Mi domingo|=|amarillo*.95 durazno lila
Mi viernes|=|violeta fucsia turquesa
Mi cable a tierra|=|musgo terracota miel

# Tres colores | Quietas, cada foco con su lugar
Bandera inventada|=|turquesa marfil fucsia
Verano inglés|=|limón celeste verde
Loro|=|verde rojo amarillo
Pavo real|=|turquesa azul verde violeta*.9 turquesa azul
Mariposa monarca|=|naranjo nada miel naranjo nada amarillo
Colibrí|=|verde magenta turquesa
Pez payaso|=|naranjo marfil azul
Camaleón|=|lima turquesa violeta
Zorro|=|naranjo crema ladrillo*.85
Delfín|=|acero celeste hielo
Pulpo|=|violeta coral turquesa*.9
Cometa de papel|=|rojo celeste amarillo
Circo|=|rojo marfil dorado
Trompo|=|azul rojo amarillo verde naranjo violeta
Caja de lápices|=|rojo naranjo limón menta celeste lila
Retro setenta|=|naranjo oliva*.9 terracota amarillo*.9 oliva*.9 ladrillo*.9
Retro ochenta|=|magenta turquesa limón*.9
Retro noventa|=|violeta turquesa*.9 amarillo
Dos mil|=|rosado calipso lima
Futuro|=|hielo violeta verde
Otoño en tu pieza|=|miel ladrillo musgo
Invierno en tu pieza|=|hielo acero violeta*.85
Primavera en tu pieza|=|rosado verde amarillo
Verano en tu pieza|=|turquesa amarillo coral
Mi cumpleaños|=|chicle dorado turquesa violeta dorado chicle
Fiesta en la cama|=|fucsia lima azul
"""


_DICE = {   # movimiento: (función, qué se ve)
    "cerca": (nv_fondo_respira, "Claro cerca tuyo; el fondo va de {b} a {c}"), "cerca_respira": (nv_cerca_respira, "Cerca va de {a} a {b}; al fondo, {c} quieto"),
    "fondo_respira": (nv_fondo_respira, "{A} cerca, y el fondo respira entre {b} y {c}"), "marea": (nv_marea, "Olas de {a} y {b}, con {c} en la cresta"),
    "diagonal": (nv_diagonal, "Franjas de {a}, {b} y {c} cruzan la pieza en diagonal"), "cruce": (nv_cruce, "{A} y {b} se cruzan de lado a lado sobre {c}"),
    "relevo": (nv_relevo, "De a un foco, cambia de {a} a {b} y a {c}"), "opuestas": (nv_opuestas, "{C} se prende de a pares sobre {a} y {b}"),
    "remolino": (nv_remolino, "{A}, {b} y {c} dan vueltas por la pieza"), "gota": (nv_gota, "Cae una gota {c} y la onda llega a los vecinos"),
    "niebla": (nv_niebla, "{A}, {b} y {c} se mezclan como niebla"), "ascenso": (nv_ascenso, "Un color empuja al otro: {a}, {b} y {c}"),
    "espejo": (nv_espejo, "Los dos lados iguales en {a} y {b}; {c} al fondo"), "dos_ritmos": (nv_dos_ritmos, "{A} a un lado, {b} al otro, cada uno a su ritmo"),
    "destellos": (nv_destellos, "{A} y {b}, con destellos {c} muy suaves"), "cinta": (nv_cinta, "Una cinta pasa y deja todo {b}; a la vuelta, {c}"),
    "solape": (nv_solape, "Manchas de {a}, {b} y {c} que se juntan y se separan"), "persiana": (nv_persiana, "Un foco {a} y otro {b}, que se van turnando"),
    "abanico": (nv_abanico, "{B} y {c} se abren como abanico sobre {a}"), "hilo": (nv_hilo, "Un hilo {c} da la vuelta sobre {a} y {b}"),
    "sol_bruma": (nv_sol_bruma, "{A} en una esquina, que se deshace en {b} y {c}"), "candil": (nv_candil, "Llamitas de {a}, {b} y {c}, cada una a su aire"),
    "chimenea": (nv_chimenea, "Fuego {a} y {b}; alrededor, {c}"), "burbujas": (nv_burbujas, "Burbujas {c} que suben entre {a} y {b}"),
    "nieve": (nv_nieve, "Copos {c} que caen sobre {a} y {b}"), "hojas": (nv_hojas, "Caen de lado a lado sobre {a} y {b}"),
    "cometa": (nv_cometa, "Una luz {b} con cola {c} da vueltas sobre {a}"), "balanza": (nv_balanza, "{A} sube cuando {b} baja, como una balanza"),
    "orbita": (nv_orbita, "{A} y {b} giran frente a frente sobre {c}"), "aurora": (nv_aurora, "Cortinas de {a}, {b} y {c} que ondulan"),
    "dialogo": (nv_dialogo, "Un lado habla en {a} y el otro contesta en {b}"), "encuentro": (nv_encuentro, "{A} y {b} parten lejos y terminan juntos"),
    "luna_pasa": (nv_luna_pasa, "Una luna {c} cruza despacio sobre {a} y {b}"), "bote": (nv_bote, "Un farol {c} se mece sobre agua {a} y {b}"),
    "semillas": (nv_semillas, "Se prenden de a uno en {b} y {c} hasta llenar la pieza"), "cuerda": (nv_cuerda, "{A} y {b} vibran sobre {c}, como una cuerda"),
    "telon": (nv_telon, "Se abre del medio a las puntas: {a}, {b} y {c}"), "tornasol": (nv_tornasol, "Cada foco cambia entre {a}, {b} y {c}"),
    "pestanas": (nv_pestanas, "Parpadea lento entre {a} y {b}, con {c} al fondo"), "ronda": (nv_ronda, "Cada foco le pasa su color al de al lado: {a}, {b} y {c}"),
    "lluvia": (nv_lluvia, "Gotas {c} sobre {a} y {b}"), "llovizna": (nv_llovizna, "Pocas gotas {c}, lentas, sobre {a} y {b}"),
    "rayos": (nv_rayos, "Nubes {a} y {b}, y cada tanto un rayo {c}"), "neon_falla": (nv_neon_falla, "Letreros {a}, {b} y {c}; a veces uno falla"),
    "autos": (nv_autos, "Pasa un auto: luz {c} adelante y {b} atrás"), "estrellas": (nv_estrellas, "Estrellas {c} que titilan sobre {a} y {b}"),
    "fugaz": (nv_fugaz, "Cada tanto, una estrella {c} cruza el cielo {a}"), "ventanas": (nv_ventanas, "Ventanas {c} que se prenden y se apagan en la noche"),
    "bichitos": (nv_bichitos, "Puntitos {c} que aparecen entre {a} y {b}"), "una_respira": (nv_una_respira, "Un solo foco va de {a} a {b}; el resto, apagado"),
    "dos_lamparas": (nv_dos_lamparas, "{A} a un lado, {b} al otro y apenas {c} al fondo"), "pasillo": (nv_pasillo, "Se prende por tramos, como si alguien caminara"),
    "una_cambia": (nv_una_cambia, "Una luz al fondo que pasa por {a}, {b} y {c}"),
    "trabajo": (nv_trabajo, "{A} firme donde trabajas; el fondo va de {b} a {c}"), "lectura": (nv_lectura, "{A} de un lado para leer; el resto, {b} y {c}"),
    "ventana_sol": (nv_sol_ventana, "Claridad de un lado, y nubes que pasan en {c}"), "animo": (nv_animo, "Una ola corta {c} empuja sobre {a} y {b}"),
    "abrazo": (es_abrazo, "{A} y {b} se acercan hasta volverse {c}"), "respirar": (es_respirar, "{A} y {b} respiran hasta calzar en {c}"),
    "petalos": (es_petalos, "Pétalos {b} y {c} que caen sobre {a}"), "cortina": (es_cortina, "El sol {c} se mueve sobre {a} y {b}"),
    "luna": (es_luna, "{A} de un lado y {b} del otro, con el borde que se mueve"), "nube": (es_nube, "Nubes {a}, {b} y {c} que se deshacen"),
    "vals": (es_vals, "{B} y {c} giran por la pieza sin soltarse"), "velas": (es_velas, "Una vela a cada lado, y el resto {b} en penumbra"),
    "susurro": (es_susurro, "Una luz {c} camina bajito entre {a} y {b}"), "latido": (es_latido, "Pum-pum en {b} y {c}, muy suave"),
    "copa": (es_copa, "{A} y {b} dan vueltas en la copa, con reflejo {c}"), "brasas": (es_brasas, "Brasas en {a} que se avivan en {b} y {c}"),
    "terciopelo": (es_terciopelo, "Un pliegue {b} recorre la pieza, con borde {c}"), "guirnalda": (es_guirnalda, "Luces {a} que titilan, y a ratos pasa otro color"),
    "azotea": (es_azotea, "Cielo {a} y {b}, con ventanas que se prenden"), "hamaca": (es_hamaca, "Vaivén lento entre {a} y {b}"),
    "medusas": (es_medusas, "Dos medusas, {c} y {d}, se abren y se cierran"), "palmeras": (es_palmeras, "Luz {c} y {d} entre hojas que se mecen"),
    "cielo_fuego": (es_cielo_fuego, "Nubes {a} y {b} que se van poniendo {c}"), "lofi": (es_lofi_noche, "{A} a un lado, {c} al otro, con un compás lento"),
    "tren": (es_tren, "Pasan luces {c} por la ventana, y a veces una estación"), "faro": (es_faro, "Un haz {c} da la vuelta sobre {a} y {b}"),
    "charcos": (es_charcos, "Letreros de colores que tiemblan con cada gota"), "neon_noche": (es_neon_noche, "{A}, {b} y {c} se corren muy despacio"),
    "respuesta": (es_respuesta, "Una luz {a} cerca, y a lo lejos otra que a veces responde"),
    "eco": (nv_eco, "Un golpe {a} que rebota hacia el fondo sobre {b} y {c}"), "acordeon": (nv_acordeon, "{A}, {b} y {c} se aprietan al medio y se estiran"),
    "metronomo": (nv_metronomo, "Tic {a} a un lado, tac {b} al otro"), "pingpong": (nv_pingpong, "Una luz va y viene; con cada rebote cambia entre {a} y {b}"),
    "zigzag": (nv_zigzag, "Un {a} salta de lado a lado sobre {b} y {c}"), "temblor": (nv_temblor, "{A}, {b} y {c} vibran finito"),
    "puntitos": (nv_puntitos, "Brotan puntos {a} y {b} sobre {c}"), "domino": (nv_domino, "Caen de a uno y cambian: {a}, {b} y {c}"),
    "espiral": (nv_espiral, "Una tira de {a}, {b} y {c} corre por toda la pieza"), "lupa": (nv_lupa, "Una zona {c} crece y se achica sobre {a}"),
    "tejido": (nv_tejido, "Hebras {a} y {b} que se cruzan sobre {c}"), "deriva": (nv_deriva, "{A}, {b} y {c} flotan sin que notes cuándo cambian"),
    "vapor": (es_vapor, "{A} y {b} giran al revés uno del otro"),
}
_AL_REVES = {"marea", "opuestas", "ascenso", "burbujas", "abanico", "diagonal", "terciopelo", "latido", "telon"}      # pueden ir del fondo a la puerta o al revés
_FIJO_LUGAR = {"trabajo", "lectura", "una_respira", "una_cambia", "dos_lamparas", "respuesta"}


class _Variante(_Escena):              # el mismo movimiento, en otro sentido y a otra velocidad
    def __init__(self, mov, pal, n=0, revez=False):
        super().__init__(mov, pal)
        self.vel, self.des = (1, .82, 1.2, .68, 1.34, .9, 1.1, .75, 1.27)[n % 9], n * 37.3
        self.viva = .85 * min([math.hypot(a, b) / L for L, a, b in self.pal if L > .02] or [0])
        self.iris = 0.0
        self.orden = [5, 4, 3, 2, 1, 0] if n % 2 else [0, 1, 2, 3, 4, 5]
        if revez and n % 4 > 1:
            self.orden = [(2, 1, 0, 5, 4, 3)[k] for k in self.orden]

    def __call__(self, i, t):
        L, a, b = self.mov(self.c, self.orden[k_(i)], max(0.0, t) * self.vel + self.des)
        if self.iris:                                                  # el tono viaja un poco por la pieza: nunca se ve plano
            g = self.iris * (math.sin(t / 5.3 + k_(i) * 1.15 + self.des) + .5 * math.sin(t / 2.9 - k_(i) * .7))
            a, b = a * math.cos(g) - b * math.sin(g), a * math.sin(g) + b * math.cos(g)
        viveza = math.hypot(a, b) / L if L > .02 else 1                # dos colores opuestos se mezclan en gris: se le devuelve el color
        f = min(2.6, self.viva / max(viveza, .001)) if viveza < self.viva else 1
        return _de_lab((L, a * f, b * f))


def _funcional(mov):
    """Los que llevan un número en el nombre -> (función, descripción, segundos que dura)"""
    m = re.match(r"(desp|foco|cuenta|pasos|series|aire|duermeluz|duerme)([\d-]+)$", mov)
    if not m:
        return None
    q, n = m.groups()
    if q == "desp":
        return _despierta(int(n)), f"Sube sola en {n} minutos, de {{a}} a {{c}}", int(n) * 60
    if q == "foco":
        d = {"50": 10, "45": 15, "30": 5, "15": 3, "90": 15}[n]
        return _bloques(int(n), d), f"{n} minutos en {{a}}; cuando cambia a {{b}}, {d} de descanso", (int(n) + d) * 60
    if q == "cuenta":
        paso = int(n) * 10
        m_, s_ = divmod(paso, 60)
        cada = "minuto" if paso == 60 else " y ".join(([f"{m_} minuto{'s' * (m_ > 1)}"] if m_ else []) + ([f"{s_} segundos"] if s_ else []))
        return _cuenta(int(n)), f"Se apaga un foco cada {cada}; al final avisa en {{b}}", int(n) * 60 + 20
    if q == "pasos":
        x = int(n)
        return _pasos(x), f"Cada foco es un turno de {f'{x} segundos' if x < 60 else '1 minuto' if x == 60 else f'{x // 60} minutos'}", x * 6
    if q == "series":
        a, b = map(int, n.split("-"))
        return _series(a, b), f"{a} segundos dale, {b} en {{c}} para descansar", a + b
    if q == "aire":
        a, b, c_, d = map(int, n)
        return _aire(a, b, c_, d), f"Inhala {a}, " + (f"sostén {b}, " if b else "") + f"bota {c_}" + (f", espera {d}" if d else "") + ": sigue la luz", a + b + c_ + d
    return _duerme(int(n), .42 if q == "duermeluz" else 0.0), f"Baja sola en {n} minutos" + (" y deja un foco apenas prendido" if q == "duermeluz" else " hasta apagarse"), int(n) * 60


_LUGAR = ("cerca, a la izquierda", "a la izquierda", "al fondo, a la izquierda", "al fondo, a la derecha", "a la derecha", "cerca, a la derecha")


_DICHO = {"brasa": "rojo brasa", "palo-rosa": "palo rosa", "eléctrico": "azul eléctrico", "ácido": "verde ácido", "ultra": "ultravioleta", "bosque": "verde bosque", "sangre": "rojo sangre"}


def _cuenta_fijo(ts):
    n = [_DICHO.get(t.split("*")[0], t.split("*")[0]) for t in ts]
    if len(ts) == 3:
        return f"{n[0]} cerca, {n[1]} al medio y {n[2]} al fondo" if len(set(n)) == 3 else f"{n[0]} en casi todo, con {n[2]} al fondo" if n[0] == n[1] else f"{n[0]}, con {n[1]} al medio"
    hay = [(x, _LUGAR[k]) for k, x in enumerate(n) if x != "nada"]
    if len(hay) == 1:
        return f"un solo foco {hay[0][0]}, {hay[0][1]}"
    if len(hay) == 2:
        return "dos focos: " + " y ".join(x for x, _ in hay) + ", el resto apagado" if hay[0][0] != hay[1][0] else f"dos focos {hay[0][0]}, el resto apagado"
    x = list(dict.fromkeys(a for a, _ in hay))
    return (", ".join(x[:-1]) + " y " + x[-1] if len(x) > 1 else x[0]) + (", el resto apagado" if len(hay) < 6 else ", cada foco con lo suyo")


# 1000 para los dos: azules, verdes, cobres y rojos con fuerza, nada de pastel
LISTA_DOS = """
# Los dos | Ustedes, en colores con fuerza
Tú a la izquierda, yo a la derecha|=|eléctrico eléctrico*.85 ultra*.8 brasa*.8 naranjo*.9 naranjo
Azul tú, rojo yo|opuestas|eléctrico rojo violeta
Compañeros|=|cobre petróleo eléctrico*.9
Mi compañero de todo|abrazo|esmeralda cobre miel
Los dos contra el mundo|=|rojo rojo*.8 nada nada eléctrico*.8 eléctrico
Tal para cual|espejo|turquesa ultra cobre
Espalda con espalda|dos_ritmos|cobalto brasa violeta
Hombro con hombro|=|ámbar cobalto ámbar cobalto ámbar cobalto
Mi lugar es contigo|fondo_respira|ámbar esmeralda petróleo
Dos fuegos|brasas|brasa naranjo eléctrico
Puño con puño|encuentro|rojo eléctrico blanco
Socios en todo|=|esmeralda dorado cobalto
El mismo equipo|=|eléctrico marfil rojo rojo marfil eléctrico
Cómplices|susurro|ultra petróleo cobre
Imparables|animo|rojo naranjo eléctrico
Mi mejor amigo y mi pololo|=|turquesa turquesa*.85 cobalto cobalto*.85 cobre cobre*.9
Nos entendemos sin hablar|dialogo|petróleo cobre miel
Dos cabros enamorados|latido|marino eléctrico rojo
Así, tal como somos|deriva|cobre esmeralda ultra
Mano en la nuca|cerca_respira|cobre brasa marino
Abrazo fuerte|abrazo|cobalto rojo violeta
Abrazo por la espalda|=|brasa brasa*.85 cobre cobre*.85 petróleo petróleo*.85
Tu polerón puesto|=|cobalto*.9 acero cobre
Tu risa de fondo|puntitos|dorado turquesa marino
Contigo hasta el final|ascenso|brasa ámbar cobalto
Doble o nada|=|rojo nada rojo eléctrico nada eléctrico
Los dos solos|=|nada cobre cobre nada nada nada
La pieza es nuestra|diagonal|ultra turquesa naranjo
Reyes de la pieza|=|dorado uva dorado*.9 uva dorado uva
Dos leones|orbita|ámbar brasa bosque
Dos lobos|luna|acero petróleo hielo
Fuerza y calma|balanza|brasa petróleo miel
Agua y fuego|dos_ritmos|eléctrico naranjo rojo
Tierra y cielo|=|tabaco tabaco*.9 cobre*.9 celeste*.9 cobalto cobalto*.9
Norte y sur|=|naranjo ámbar*.9 tabaco petróleo cobalto*.9 hielo*.9
Día tuyo, noche mía|=|limón*.95 naranjo*.9 cobre*.9 ultra*.9 índigo marino
Doce meses contigo|ronda|eléctrico turquesa cobre
Otro año más juntos|semillas|marino cobre dorado
Lo nuestro es en serio|=|cobalto esmeralda dorado ultra esmeralda dorado*.9
Los mismos de siempre|tornasol|petróleo cobalto ámbar
Te cubro la espalda|=|eléctrico nada cobre nada eléctrico*.8 cobre*.8
Me ganaste al tiro|gota|marino ultra naranjo
Primera vez que te vi|cometa|marino turquesa dorado
Mensaje a las tres de la mañana|una_respira|eléctrico ultra nada
Llave de la casa|=|dorado cobalto esmeralda
Mochila para dos|=|oliva naranjo cobalto naranjo oliva cobalto
Dos tazas, un velador|=|nada cobre turquesa*.8 nada nada miel*.8
Planes para el próximo año|aurora|turquesa cobalto naranjo
Siempre de tu lado|dialogo|eléctrico cobre blanco
# Juegos y duelos | Para jugar los dos, uno a cada lado
Jugador uno, jugador dos|=|eléctrico eléctrico*.9 eléctrico*.75 rojo*.75 rojo*.9 rojo
Duelo final|opuestas|rojo eléctrico blanco
Revancha|pingpong|eléctrico naranjo marino
Pantalla dividida|=|verde verde*.85 verde*.7 ultra*.8 ultra*.9 ultra
Modo cooperativo|encuentro|turquesa naranjo limón
Partida rápida|domino|ácido eléctrico ultra
Último round|balanza|rojo uva amarillo
Segunda fase del jefe|terciopelo|ultra rojo ácido
Barra de vida|ascenso|ácido limón rojo
Zona segura|=|ácido*.9 bosque turquesa
Entra la zona|cruce|ultra eléctrico magenta
Botín legendario|destellos|ámbar naranjo dorado
Botín épico|destellos|morado violeta orquídea
Botín raro|destellos|marino eléctrico celeste
Subiste de rango|abanico|ultra turquesa dorado
Rango diamante|=|celeste hielo eléctrico
Rango oro|=|dorado ámbar miel*.9
Rango platino|=|turquesa agua hielo*.9
Rango maestro|=|violeta rojo*.9 violeta violeta rojo*.9 violeta
Sala arcade|neon_noche|fucsia turquesa limón
Fichas infinitas|puntitos|amarillo rojo eléctrico
Máquina de peleas|opuestas|naranjo eléctrico amarillo
Hockey de mesa|pingpong|celeste rojo hielo
Carrera de karts|cometa|verde rojo amarillo
Nitro|cometa|marino eléctrico turquesa
Derrape|cinta|naranjo rojo ultra
Cancha de noche|=|blanco verde verde verde verde blanco
Gol en el último minuto|abanico|bosque ácido blanco
Penales|metronomo|eléctrico rojo blanco
Modo sigilo|susurro|bosque petróleo ácido
Visión nocturna|=|ácido*.8 bosque ácido*.7 bosque ácido*.8 bosque
Cargar la espada|ascenso|marino turquesa ácido
Poción de vida|burbujas|sangre rojo salmón
Poción de maná|burbujas|ultra cobalto turquesa
Portal azul, portal naranjo|=|eléctrico celeste*.9 eléctrico*.8 naranjo*.8 ámbar*.9 naranjo
Calabozo|=|petróleo naranjo*.9 nada sangre petróleo*.8 nada
Dragón dormido|brasas|sangre naranjo bosque
Castillo en ruinas|niebla|petróleo musgo cobre
Mapa sin explorar|deriva|bosque tabaco cobalto
Fogata del campamento base|chimenea|naranjo rojo petróleo
Trasnoche de consola|=|ultra turquesa*.8 ultra*.9 eléctrico*.9 turquesa*.8 ultra
El que pierde cocina|balanza|ácido rojo amarillo
Mejor de tres|relevo|rojo eléctrico ácido
Dados sobre la mesa|=|rojo nada blanco rojo nada blanco
Póker de dos|=|bosque bosque*.9 rojo rojo*.9 bosque bosque*.9
Ajedrez de noche|persiana|marfil petróleo cobre
Victoria para los dos|aurora|dorado ácido eléctrico
# Carretera | Autos, motos y viajes de a dos
Ruta 5 de noche|autos|bosque rojo ámbar
Copiloto|=|naranjo*.9 naranjo*.7 nada cobalto*.7 cobalto*.9 eléctrico
Tablero del auto|=|eléctrico petróleo rojo*.9
Luces largas|faro|petróleo marino blanco
Focos traseros|=|rojo sangre nada nada sangre rojo
Túnel Lo Prado|pasillo|ámbar naranjo petróleo
Túnel de neón|pasillo|eléctrico ultra turquesa
Peaje de madrugada|=|blanco ácido*.8 naranjo*.8 marino marino ácido*.8
Bencinera vacía|=|hielo rojo hielo*.8 marino cobalto rojo*.8
Moto nueva|=|naranjo petróleo blanco*.8 naranjo*.9 petróleo blanco*.7
Motor en marcha|temblor|rojo naranjo acero
Escape al rojo|brasas|rojo naranjo cobalto
Asfalto caliente|deriva|cobre brasa ultra
Asfalto mojado|charcos|rojo eléctrico ámbar
Semáforo en rojo|=|rojo rojo*.8 nada nada nada amarillo*.7
Los tres del semáforo|una_cambia|rojo amarillo verde
Taller mecánico|=|blanco naranjo petróleo blanco*.9 rojo*.9 petróleo
Pintura metálica|tornasol|acero cobalto turquesa
Rojo italiano|=|rojo rojo*.9 sangre rojo*.85 rojo rojo*.95
Azul de rally|=|eléctrico amarillo eléctrico eléctrico amarillo eléctrico
Verde de carrera|=|bosque bosque*.9 dorado dorado*.9 bosque bosque*.9
Amarillo taxi|=|amarillo petróleo amarillo amarillo petróleo amarillo
Muscle car|diagonal|rojo sangre blanco
Convertible al atardecer|cortina|naranjo ultra ámbar
Ventana abajo|hamaca|naranjo amarillo celeste
Playlist para manejar|cinta|ultra fucsia turquesa
Carretera del desierto|=|naranjo cobre tabaco tabaco cobalto ultra*.9
Curva peligrosa|zigzag|naranjo rojo marino
Cuesta abajo|domino|cobalto turquesa ámbar
Mirador con el auto apagado|azotea|marino ultra ámbar
Estacionados mirando el mar|marea|cobalto petróleo ámbar
Sopaipillas en la ruta|=|naranjo ámbar cobre*.85 nada cobalto*.8 cobalto*.9
Camión que pasa|autos|petróleo naranjo ámbar
Parada en la nada|estrellas|marino ultra ámbar
Dormir en el auto|=|nada nada petróleo cobalto*.8 nada cobre*.8
Van camper|=|cobre ámbar esmeralda*.8 petróleo cobalto*.8 ámbar*.9
Perdidos, pero juntos|niebla|cobalto esmeralda naranjo
GPS en la noche|una_cambia|eléctrico ácido naranjo
Vuelo nocturno|fugaz|marino ultra blanco
Pista de aterrizaje|pasillo|eléctrico cobalto blanco
Ala sobre las nubes|nube|celeste ultra durazno
Aeropuerto a las cinco|=|hielo acero eléctrico*.9 naranjo*.8 acero hielo
Tren bala|tren|marino eléctrico blanco
Metro vacío|tren|petróleo rojo hielo
Ferry de noche|bote|marino petróleo naranjo
Bicis por la Alameda|relevo|turquesa naranjo ultra
Patineta bajo el puente|cinta|petróleo naranjo ácido
Kilómetro mil|=|naranjo cobalto*.9 ámbar ultra*.9 cobre petróleo
Volver a la casa|=|marino cobalto*.8 tabaco cobre ámbar ámbar
# Neón nuestro | Letreros, subterráneos y ciudad del futuro
Cyber dos mil setenta y siete|neon_noche|amarillo turquesa fucsia
Barrio bajo el neón|=|fucsia turquesa ultra ácido*.9 eléctrico rojo
Club sin letrero|=|ultra nada rojo rojo nada ultra
Neón de tatuador|neon_falla|rojo turquesa ámbar
Neón de barbería|espiral|rojo blanco eléctrico
Neón de taller|=|naranjo ácido naranjo*.9 eléctrico naranjo ácido*.9
Androide|=|eléctrico hielo eléctrico*.8 ultra hielo*.8 ultra
Replicante|rayos|naranjo petróleo blanco
Lluvia sobre el cromo|charcos|turquesa fucsia naranjo
Terminal encendida|puntitos|ácido verde petróleo
Holograma|temblor|celeste turquesa lila
Implante|=|rojo acero turquesa turquesa acero rojo
Piso cuarenta y nueve|ventanas|ultra marino turquesa
Estacionamiento subterráneo|=|ácido*.8 nada ácido*.8 nada naranjo*.8 nada
Fuente de poder|latido|petróleo turquesa ácido
Cable pelado|rayos|marino ultra ácido
Láser verde|cruce|ácido esmeralda ultra
Láser rojo|cruce|rojo sangre eléctrico
Sensor de movimiento|faro|sangre petróleo rojo
Callejón con vapor|niebla|turquesa rojo petróleo
Mercado nocturno|guirnalda|naranjo turquesa rojo
Tienda de vinilos|=|rojo ámbar turquesa turquesa*.8 ámbar rojo
Letrero de hotel|neon_falla|rojo rojo eléctrico
Humo y violeta|nube|violeta ultra rojo
Pasarela elevada|cometa|ultra eléctrico ácido
Mono carril|tren|ultra turquesa naranjo
Dron vigilante|luna_pasa|marino petróleo rojo
Ciudad flotante|aurora|ultra turquesa naranjo
Servidores|destellos|marino eléctrico ácido
Nave abandonada|neon_falla|petróleo sangre ácido
Motor de plasma|remolino|ultra fucsia turquesa
Reactor|fondo_respira|turquesa eléctrico hielo
Alarma silenciosa|fondo_respira|eléctrico rojo sangre
Modo hacker|=|ácido verde*.9 nada nada verde*.9 ácido
Doble pantalla|=|eléctrico ultra nada nada fucsia*.9 naranjo
Grafiti fresco|tornasol|fucsia ácido eléctrico
Muro de parlantes|eco|ultra rojo turquesa
Subsuelo|deriva|ultra sangre petróleo
Turquesa contra rojo|opuestas|turquesa rojo ultra
Ultravioleta puro|=|ultra ultra*.9 violeta violeta*.9 ultra*.9 ultra
Azul eléctrico|=|eléctrico eléctrico*.9 cobalto cobalto*.9 eléctrico*.9 eléctrico
Naranjo industrial|=|naranjo mandarina*.9 cobre cobre*.9 mandarina*.9 naranjo
Rojo de alarma|=|rojo hielo*.8 rojo*.9 rojo*.9 hielo*.8 rojo
Noche de Tokio los dos|=|rojo fucsia*.9 ultra turquesa*.9 eléctrico blanco*.8
Amanece en la megaciudad|cielo_fuego|ultra turquesa naranjo
# Entrenar juntos | Gimnasio, deporte y energía
Día de pecho|=|rojo hielo*.8 naranjo rojo*.9 hielo*.7 naranjo*.9
Día de piernas|=|eléctrico naranjo*.9 eléctrico*.9 naranjo eléctrico naranjo*.9
Última repetición|animo|naranjo rojo amarillo
Una más, dale|metronomo|amarillo rojo ultra
Ayúdame con la barra|balanza|eléctrico rojo blanco
Calentamiento|ascenso|cobalto naranjo rojo
Récord personal|abanico|rojo dorado blanco
Round de boxeo|opuestas|rojo eléctrico ámbar
Guantes rojos|=|rojo nada sangre sangre nada rojo
Esquina azul|=|eléctrico eléctrico*.8 nada nada blanco*.8 eléctrico
Saco de boxeo|eco|rojo petróleo naranjo
Campanazo|gota|sangre rojo amarillo
Corazón a ciento sesenta|temblor|rojo fucsia naranjo
Trote al amanecer|ascenso|ultra naranjo limón
Trote bajo la lluvia|lluvia|petróleo eléctrico ácido
Sprint|domino|ácido turquesa eléctrico
Maratón|espiral|eléctrico ácido naranjo
Últimos cien metros|cometa|rojo naranjo blanco
Escalada|ascenso|tabaco naranjo turquesa
Natación nocturna|marea|eléctrico cobalto turquesa
Piscina olímpica|=|turquesa celeste eléctrico eléctrico celeste turquesa
Waterpolo|pingpong|turquesa amarillo cobalto
Partido de los domingos|=|verde blanco*.9 bosque bosque blanco*.9 verde
Estadio lleno|marea|rojo blanco eléctrico
Camarín|persiana|hielo cobalto ámbar
Ducha fría|llovizna|eléctrico celeste hielo
Sauna|vapor|naranjo tabaco brasa
Elongar de a dos|hamaca|turquesa cobalto hielo
Proteína y siesta|=|tabaco cobre*.9 crema*.8 cobre*.9 tabaco nada
Basket en la cancha|pingpong|naranjo blanco ultra
Tres segundos en el reloj|relevo|rojo naranjo blanco
Volley de playa|pingpong|amarillo celeste naranjo
Tenis nocturno|pingpong|ácido eléctrico bosque
Skate park|zigzag|naranjo ultra turquesa
Surf temprano|marea|turquesa cobalto naranjo
Snowboard|cinta|hielo eléctrico naranjo
Muay thai|opuestas|rojo dorado eléctrico
Lucha de cosquillas, round dos|puntitos|naranjo eléctrico ácido
Camiseta transpirada|deriva|cobalto rojo acero
Pre entreno|temblor|ácido naranjo fucsia
Modo bestia|brasas|rojo ácido ultra
Enfriamiento|deriva|eléctrico turquesa ultra
Sangre, sudor y risas|tornasol|rojo eléctrico limón
Campeones|=|dorado rojo dorado dorado eléctrico dorado
Podio|=|acero dorado cobre cobre dorado acero
Medalla de oro|=|dorado rojo*.9 dorado eléctrico*.9 dorado rojo*.8
La previa del partido|cruce|rojo eléctrico amarillo
Entretiempo|=|verde nada naranjo*.9 naranjo*.9 nada verde
Equipo rojo|=|rojo blanco*.9 rojo*.9 rojo*.9 nada rojo
Equipo azul|=|eléctrico blanco*.9 cobalto cobalto blanco*.9 eléctrico
# El bar de los dos | Tragos, barra y conversación
Whisky con un hielo|=|whisky whisky*.85 cobre hielo*.7 cobre*.85 whisky
Negroni|copa|rojo naranjo ámbar
Old fashioned|copa|whisky sangre naranjo
Piscola bien helada|burbujas|petróleo turquesa limón
Terremoto|temblor|limón rosa rojo
Michelada|=|ámbar rojo*.9 limón*.9 limón*.9 rojo*.9 ámbar
Cerveza negra|=|tabaco sangre*.9 crema*.8 crema*.8 sangre*.9 tabaco
Schop de a litro|=|crema dorado ámbar*.9 ámbar*.9 dorado crema
Gin con pepino|burbujas|bosque turquesa hielo
Ron y tabaco|deriva|tabaco whisky sangre
Mezcal ahumado|niebla|cobre musgo naranjo
Tequila, limón y sal|=|ácido limón blanco blanco limón ácido
Margarita azul|=|eléctrico turquesa ácido*.9 ácido*.9 turquesa eléctrico
Vodka con luz negra|=|ultra hielo*.8 violeta violeta hielo*.8 ultra
Fernet a las dos|=|tabaco sangre ultra*.8 ultra*.8 sangre tabaco
Jote frío|=|vino sangre uva uva*.9 sangre*.9 vino*.9
Vino en vaso|dos_ritmos|vino cobre petróleo
Carménère|=|vino uva*.9 bosque*.8 bosque*.8 uva*.9 vino
Barra de mármol|=|hielo cobre hielo*.8 cobre*.8 hielo cobre
Barra de bronce|=|cobre ámbar*.9 petróleo petróleo ámbar*.9 cobre
Estante de botellas|destellos|cobre tabaco esmeralda
Bar escondido|=|nada whisky nada sangre whisky*.8 nada
Puerta trasera|=|nada ácido*.8 nada nada nada sangre
Jazz en el subterráneo|deriva|cobalto whisky violeta
Blues y whisky|dialogo|cobalto whisky sangre
Pool de noche|=|bosque verde bosque ámbar*.8 verde bosque
Bola ocho|pingpong|ámbar bosque ultra
Dardos|gota|bosque rojo amarillo
Karaoke para dos|neon_noche|ultra fucsia turquesa
Rocola|tornasol|rojo ámbar turquesa
Última ronda|relevo|whisky cobre cobalto
La cuenta, por favor|=|nada ámbar ámbar*.8 nada nada cobre*.7
Parrilla encendida|brasas|rojo naranjo ámbar
Humo de parrilla|niebla|cobre acero naranjo
Hamburguesa a medianoche|=|tabaco amarillo rojo bosque*.9 amarillo*.9 tabaco
Pizza y cerveza|=|rojo ámbar naranjo ámbar rojo dorado
Sushi en la cama|=|salmón esmeralda blanco blanco*.8 esmeralda salmón
Ají extra|temblor|rojo naranjo ácido
Barra de sushi|=|rojo hielo turquesa*.8 turquesa*.8 hielo rojo
Café cargado|=|tabaco cobre tabaco*.8 crema*.8 cobre tabaco
Mesa del rincón para dos|=|whisky cobre*.9 nada nada uva*.8 nada
Conversación larga|fondo_respira|whisky esmeralda cobalto
Risa con trago en la boca|puntitos|naranjo ámbar turquesa
Salud por nosotros|abanico|cobre dorado esmeralda
Vela en una botella|=|nada whisky nada bosque*.8 nada nada
Terraza con estufa|=|naranjo rojo*.85 marino marino cobalto*.8 naranjo*.8
After office|=|cobalto cobalto*.85 naranjo naranjo*.9 acero*.9 whisky
Cócteles de autor|relevo|esmeralda naranjo ultra
Nos corrieron del bar|neon_falla|rojo whisky ultra
# Fuego y metal | Cobre, acero, brasas y forja
Forja|brasas|rojo ámbar acero
Yunque|eco|naranjo acero brasa
Acero al rojo|ascenso|acero rojo naranjo
Hierro y cobre|=|acero cobre acero*.85 cobre*.85 acero cobre
Cobre chileno|=|cobre cobre*.9 turquesa*.9 turquesa*.8 cobre*.9 cobre
Cobre oxidado|deriva|turquesa esmeralda cobre
Bronce viejo|=|oliva cobre petróleo*.9 petróleo*.9 cobre oliva
Oro líquido|tornasol|dorado naranjo miel
Titanio quemado|=|eléctrico violeta cobre cobre*.9 violeta*.9 eléctrico*.9
Titanio|=|acero hielo*.8 cobalto*.8 cobalto*.8 hielo*.8 acero
Mercurio|deriva|acero hielo eléctrico
Cromo|espiral|acero blanco cobalto
Magma|brasas|rojo naranjo sangre
Lava y océano|marea|rojo cobalto naranjo
Volcán Villarrica|=|acero rojo naranjo naranjo rojo acero
Volcán de noche|brasas|sangre naranjo marino
Ceniza y brasa|=|acero*.7 brasa acero*.7 brasa acero*.7 brasa
Carbón encendido|=|nada rojo nada rojo*.8 nada rojo*.9
Soldadora|rayos|petróleo cobalto hielo
Pólvora|puntitos|amarillo naranjo sangre
Dinamita|relevo|rojo naranjo blanco
Mecha corta|fugaz|uva sangre amarillo
Fósforo|una_cambia|naranjo amarillo sangre
Encendedor en la oscuridad|=|nada nada naranjo eléctrico*.8 nada nada
Llama azul|chimenea|eléctrico celeste ultra
Llama verde|chimenea|verde ácido petróleo
Llama violeta|chimenea|violeta fucsia marino
Fuego frío|candil|eléctrico turquesa hielo
Antorchas|velas|naranjo sangre tabaco
Templo en llamas|cielo_fuego|sangre rojo ámbar
Fénix|aurora|rojo naranjo dorado
Sol de cobre|=|cobre naranjo amarillo*.9 amarillo*.9 naranjo cobre
Sol negro|=|amarillo naranjo*.9 nada nada nada ultra
Armadura|=|acero dorado sangre sangre dorado acero
Espada y escudo|opuestas|acero dorado rojo
Gladiador|=|brasa dorado tabaco tabaco*.9 dorado*.9 brasa*.9
Espartanos|terciopelo|sangre rojo dorado
Vikingos|chimenea|naranjo brasa acero
Samurái|=|rojo nada hielo hielo nada rojo
Cuero y cobre|=|tabaco tabaco*.9 cobre ultra*.8 cobre*.9 tabaco
Cuero negro|terciopelo|sangre tabaco acero
Cadena de plata|hilo|marino cobalto hielo
Anillo de acero|hilo|petróleo acero dorado
Imán|encuentro|rojo acero eléctrico
Polos de un imán|=|rojo rojo*.8 acero*.8 acero*.8 eléctrico*.8 eléctrico
Turbina|remolino|acero naranjo cobalto
Motor a vapor|vapor|cobre acero brasa
Fundición|marea|naranjo rojo amarillo
Metal fundido en la noche|cinta|marino naranjo dorado
# Concierto | Rock, electrónica y after
Primera fila|cruce|rojo ultra blanco
Se apagan las luces del estadio|telon|eléctrico ultra blanco
Encore|abanico|ultra rojo dorado
Solo de guitarra|cuerda|rojo naranjo ultra
Solo de batería|eco|eléctrico rojo blanco
Bajo que retumba|eco|violeta bosque turquesa
Amplificador a todo|temblor|rojo naranjo ultra
Rock pesado|opuestas|rojo blanco sangre
Punk|zigzag|ácido fucsia petróleo
Grunge|niebla|oliva tabaco cobalto
Metal|rayos|sangre ultra hielo
Indie los dos|deriva|turquesa naranjo violeta
Synthwave|neon_noche|fucsia ultra naranjo
Techno de madrugada|metronomo|eléctrico ultra blanco
Techno rojo|eco|sangre rojo blanco
House en la terraza|animo|turquesa ultra naranjo
Drum and bass|domino|ácido ultra turquesa
Trance|aurora|eléctrico ultra turquesa
Dubstep|temblor|ultra violeta turquesa
Reggaetón viejo|animo|violeta rojo ámbar
Trap|deriva|ultra sangre turquesa
Rap de los noventa|=|dorado sangre dorado*.9 sangre*.9 dorado sangre
Cumbia rebajada|hamaca|verde amarillo ultra
Vinilo girando|hilo|tabaco uva ácido
Cabina del DJ|=|turquesa ultra eléctrico eléctrico ultra turquesa
After sin hora|deriva|ultra violeta rojo
After en la casa|=|violeta rojo*.8 nada nada eléctrico*.8 violeta
Luz estrobo lenta|persiana|blanco ultra eléctrico
Humo en el escenario|nube|ultra rojo turquesa
Cañón de luz|faro|ultra marino blanco
Cabezas móviles|abanico|marino turquesa fucsia
Pantalla led gigante|ronda|eléctrico fucsia ácido
Camerino|=|ámbar rojo*.8 ámbar*.9 ámbar*.9 rojo*.8 ámbar
Prueba de sonido|relevo|turquesa naranjo ultra
Mosh|puntitos|rojo amarillo ultra
Te subo a los hombros|ascenso|cobalto turquesa amarillo
Nuestra canción en vivo|ronda|cobalto violeta naranjo
Festival al atardecer|cielo_fuego|ultra violeta naranjo
Festival de noche|guirnalda|naranjo turquesa ultra
Carpa electrónica|cruce|turquesa ácido ultra
Sala chica, banda buena|=|rojo rojo*.8 cobalto cobalto*.8 ámbar ámbar*.8
Micrófono abierto|=|nada nada blanco blanco*.8 nada nada
Audífonos compartidos|dialogo|turquesa ultra ámbar
Bar de rock|=|rojo petróleo rojo*.8 ámbar petróleo rojo
Rave industrial|rayos|ultra sangre ácido
Bola de espejos oscura|puntitos|hielo ultra eléctrico
Micro de vuelta|autos|marino rojo ámbar
Se acaba la música|telon|ultra sangre petróleo
# Espacio para dos | Planetas, naves y galaxias
Dos astronautas|dos_lamparas|naranjo turquesa uva
Estación espacial|=|hielo acero cobalto cobalto naranjo*.8 hielo
Despegue en tres, dos, uno|ascenso|marino naranjo blanco
Motores encendidos|brasas|eléctrico turquesa naranjo
Caminata espacial|luna_pasa|marino ultra naranjo
Atardecer en Marte|cortina|brasa cobre celeste
Júpiter|marea|cobre crema brasa
Urano|=|turquesa agua celeste*.9 celeste*.9 agua turquesa
Venus ácido|nube|ácido amarillo naranjo
Mercurio de día|=|naranjo acero blanco*.9 blanco*.9 acero naranjo
Plutón con frío|=|hielo*.8 tabaco cobalto cobalto tabaco hielo*.8
Io, la luna de los volcanes|brasas|amarillo rojo ácido
Europa bajo el hielo|marea|hielo eléctrico turquesa
Lluvia de meteoritos|nieve|marino ultra naranjo
Cinturón de asteroides|puntitos|tabaco acero marino
Agujero negro|remolino|naranjo sangre ultra
Horizonte de sucesos|=|naranjo ámbar*.9 nada nada eléctrico*.9 cobalto
Agujero de gusano|espiral|ultra turquesa fucsia
Supernova|abanico|rojo turquesa blanco
Enana roja|=|rojo uva rojo*.8 uva*.9 rojo uva*.8
Gigante azul|lupa|eléctrico cobalto hielo
Estrella de neutrones|faro|ultra marino hielo
Púlsar|latido|ultra eléctrico hielo
Sistema binario|orbita|naranjo eléctrico ultra
Dos soles|=|naranjo amarillo rojo*.8 rojo*.8 amarillo naranjo
Planeta esmeralda|nube|esmeralda ácido petróleo
Planeta de cobre|nube|cobre turquesa sangre
Andrómeda|solape|ultra fucsia cobalto
Vía Láctea en Atacama|estrellas|ultra marino crema
Nebulosa del Cangrejo|solape|rojo turquesa ámbar
Nebulosa verde|solape|esmeralda eléctrico ácido
Pilares de la creación|=|tabaco cobre esmeralda turquesa cobre*.9 tabaco
Polvo cósmico|niebla|violeta cobre turquesa
Eclipse contigo|=|ultra naranjo ultra*.8 nada amarillo nada
Satélite perdido|luna_pasa|marino cobalto rojo
Señal desconocida|respuesta|ácido marino petróleo
Primer contacto|respuesta|turquesa ultra marino
Nave nodriza|cerca_respira|turquesa ácido ultra
Abducción|=|nada nada ácido ácido nada nada
Colonia en la Luna|ventanas|acero marino turquesa
Cabina de mando|=|eléctrico ácido*.8 rojo*.8 rojo*.8 ácido*.8 eléctrico
Órbita compartida|orbita|turquesa cobre marino
Volver a la Tierra|=|celeste verde*.9 cobalto cobalto verde*.9 celeste
# Sur y montaña | Camping, bosque y frío rico
Carpa para dos|=|naranjo naranjo*.8 bosque petróleo bosque cobre*.8
Fogata y guitarra|chimenea|naranjo rojo bosque
Bosque de noche con linterna|faro|bosque petróleo ámbar
Torres al amanecer|=|naranjo rojo*.9 cobre cobalto*.9 petróleo acero
Refugio de montaña|=|ámbar cobre hielo*.8 acero cobalto*.8 tabaco
Cumbre los dos|ascenso|bosque acero hielo
Saco doble|=|cobre brasa*.8 petróleo petróleo brasa*.8 cobre
Termas bajo la nieve|nieve|turquesa cobalto hielo
Termas de noche|vapor|turquesa petróleo ámbar
Lago Todos los Santos|=|esmeralda turquesa bosque bosque turquesa esmeralda
Río Baker|marea|turquesa eléctrico esmeralda
Araucarias|=|bosque musgo cobre*.8 cobre*.8 musgo bosque
Lenga en otoño|hojas|rojo naranjo tabaco
Alerce milenario|=|brasa tabaco bosque bosque tabaco brasa
Niebla en Chiloé|niebla|petróleo musgo acero
Palafitos|=|rojo amarillo*.9 turquesa cobalto naranjo esmeralda
Curanto|brasas|naranjo musgo brasa
Lluvia en el techo de lata|lluvia|petróleo cobre acero
Estufa a leña|=|naranjo rojo*.9 tabaco nada nada tabaco*.8
Tormenta en la cordillera|rayos|bosque acero blanco
Cóndor|luna_pasa|celeste cobalto tabaco
Puma|susurro|tabaco petróleo ámbar
Zorro culpeo|=|cobre naranjo tabaco tabaco*.8 oliva oliva*.8
Huemul|=|tabaco musgo hielo*.8 hielo*.8 musgo tabaco
Cielo del Elqui|estrellas|uva cobalto ámbar
Salar al atardecer|cortina|cobre ultra hielo
Géiser del Tatio|vapor|hielo naranjo cobalto
Valle de la Luna|=|cobre brasa tabaco ultra*.8 ultra*.9 cobalto
Desierto estrellado|fugaz|ultra cobre hielo
Hacha y leña|=|rojo tabaco cobre cobre tabaco rojo
Camisa de leñador|persiana|rojo petróleo tabaco
Mate compartido|=|musgo oliva ámbar*.9 ámbar*.9 oliva musgo
Cascada escondida|ascenso|petróleo esmeralda hielo
Musgo y piedra|=|musgo acero*.8 ámbar*.8 musgo*.9 bosque acero
Puente colgante|hamaca|bosque turquesa tabaco
Trekking con barro|deriva|tabaco oliva naranjo
Huellas en la nieve|semillas|hielo cobalto turquesa
Luciérnagas en el bosque|bichitos|bosque petróleo ácido
Aurora austral|aurora|ácido turquesa violeta
Noche polar|=|cobalto turquesa*.9 ultra ultra turquesa*.9 cobalto
Iglú|=|hielo celeste ámbar*.8 ámbar*.8 celeste hielo
Trineo|cinta|hielo cobalto rojo
Último rayo en la cumbre|cortina|cobalto acero naranjo
Chocolate en el refugio|=|tabaco crema*.8 brasa brasa crema*.8 tabaco
Kayak al amanecer|bote|petróleo turquesa naranjo
Pesca de madrugada|bote|marino bosque ámbar
Valdivia con lluvia|llovizna|bosque acero turquesa
Quedarse una noche más|=|ámbar naranjo*.8 bosque esmeralda*.8 cobalto*.9 marino
# Mar adentro | Agua, surf y noches en la costa
Buceo nocturno|medusas|petróleo marino turquesa eléctrico
Tiburones|susurro|cobalto petróleo hielo
Manta raya|luna_pasa|cobalto turquesa hielo
Submarino|=|ácido*.8 petróleo cobalto cobalto petróleo rojo*.8
Barco hundido|deriva|petróleo tabaco turquesa
Tesoro en el fondo|destellos|petróleo cobalto dorado
Ancla|=|cobalto acero rojo*.8 rojo*.8 acero cobalto
Marineros|=|cobalto blanco cobalto*.9 cobalto*.9 blanco cobalto
Puerto de Valparaíso|azotea|cobalto ultra naranjo
Grúas del puerto|=|naranjo nada amarillo rojo*.9 nada cobalto
Faro en la tormenta|faro|petróleo cobalto ámbar
Ola de tres metros|marea|turquesa cobalto blanco
Ola Punta de Lobos|marea|esmeralda petróleo hielo
Tabla encerada|cinta|turquesa naranjo amarillo
Traje de neopreno|=|petróleo turquesa petróleo naranjo*.8 petróleo turquesa
Fogata en la arena|chimenea|naranjo ámbar cobalto
Noche en Pichilemu|=|naranjo cobre*.9 cobalto petróleo cobalto*.8 turquesa*.8
Mar de noche contigo|hamaca|cobalto petróleo hielo
Bañarse a medianoche|gota|marino cobalto turquesa
Plancton que brilla|semillas|marino turquesa eléctrico
Corriente de Humboldt|deriva|petróleo eléctrico esmeralda
Isla de Pascua|=|brasa tabaco cobalto turquesa*.9 tabaco brasa
Moáis al atardecer|cortina|naranjo tabaco ultra
Caleta|=|turquesa rojo amarillo amarillo cobalto turquesa
Roca y espuma|eco|hielo petróleo acero
Velero negro|bote|marino ultra hielo
Pirata|=|rojo nada hielo*.9 nada dorado nada
Kraken|medusas|petróleo ultra ácido rojo
Abismo|una_respira|eléctrico turquesa nada
Presión bajo el agua|cerca_respira|eléctrico cobalto petróleo
Arrecife de noche|tornasol|fucsia turquesa naranjo
Coral de fuego|deriva|rojo turquesa amarillo
Orca|persiana|hielo petróleo cobalto
Ballena azul|latido|cobalto petróleo celeste
Delfines|relevo|turquesa celeste cobalto
Moto de agua|cometa|turquesa amarillo hielo
Yate para dos|bote|turquesa cobalto blanco
Bronceados|deriva|cobre amarillo turquesa
Lentes de sol|cortina|turquesa ultra naranjo
Toalla compartida|=|turquesa naranjo turquesa*.9 naranjo*.9 turquesa naranjo
Viento sur|hojas|cobalto turquesa arena
Dunas de Concón|=|arena cobre cobalto*.9 celeste*.9 cobre arena
Marejada|temblor|petróleo cobalto hielo
Muelle de noche|azotea|petróleo cobalto ámbar
Red de pesca|tejido|petróleo cobalto naranjo
Caldillo y vino blanco|=|naranjo limón*.9 turquesa*.8 turquesa*.8 limón*.9 naranjo
Sal en la piel|deriva|celeste cobre hielo
Última zambullida|gota|cobalto eléctrico naranjo
La costa desde el auto|ventana_sol|celeste turquesa naranjo
# Pantalla grande | Géneros de película para ver de a dos
Película de acción|opuestas|naranjo petróleo blanco
Persecución en auto|autos|petróleo rojo blanco
Explosión en cámara lenta|abanico|rojo naranjo amarillo
Ciencia ficción ochentera|=|naranjo ámbar*.9 eléctrico eléctrico*.9 fucsia ultra
Terror y frazada|=|sangre nada nada petróleo*.8 nada cobre*.8
No abras esa puerta|respuesta|sangre petróleo ácido
Vampiros|terciopelo|sangre vino ultra
Hombre lobo|luna|hielo petróleo ámbar
Zombis|=|ácido*.8 musgo sangre sangre musgo ácido*.8
Casa embrujada|neon_falla|petróleo ácido violeta
Asesino suelto|respuesta|rojo marino petróleo
Detective|persiana|ámbar petróleo tabaco
Cine negro|=|hielo nada acero nada acero*.8 nada
Mafia italiana|=|whisky sangre bosque bosque sangre whisky
Western|=|naranjo tabaco brasa brasa tabaco cobalto*.8
Duelo al mediodía|opuestas|amarillo cobre rojo
Superhéroes|=|rojo eléctrico amarillo amarillo eléctrico rojo
Superhéroe de noche|=|amarillo nada acero acero nada cobalto
Héroe de rojo y azul|diagonal|rojo eléctrico rojo
Martillo y trueno|rayos|acero cobalto blanco
Escudo con estrella|=|rojo blanco eléctrico eléctrico blanco rojo
Guerra de las galaxias lejanas|opuestas|eléctrico rojo verde
Sable verde|hilo|petróleo bosque ácido
Sable violeta|hilo|marino ultra violeta
Rebelión|abanico|cobalto naranjo blanco
Distopía|=|naranjo mandarina*.9 tabaco tabaco mandarina*.9 turquesa*.8
Desierto y especias|cielo_fuego|tabaco cobre naranjo
Mundo azul|bichitos|cobalto ultra turquesa
Dinosaurios|lluvia|bosque petróleo amarillo
Aventura en la selva|palmeras|bosque esmeralda ámbar turquesa
Templo perdido|velas|ámbar dorado bosque
Robo al banco|faro|marino petróleo rojo
Agente secreto|=|dorado nada rojo*.8 nada hielo*.8 nada
Artes marciales|cruce|rojo dorado petróleo
Kung fu bajo la lluvia|lluvia|petróleo rojo hielo
Mecha japonés|=|eléctrico amarillo blanco rojo amarillo eléctrico*.9
Romance entre hombres|encuentro|cobalto cobre turquesa
Nuestra película|aurora|cobre cobalto turquesa
Créditos finales|ascenso|marino acero blanco
Escena después de los créditos|gota|marino petróleo rojo
Comedia tonta|puntitos|amarillo turquesa naranjo
Documental de animales|deriva|oliva tabaco celeste
Serie policial|opuestas|rojo eléctrico marino
Maratón de sagas|ronda|cobalto rojo dorado
Cabritas en la cama|=|dorado rojo*.9 crema*.9 rojo*.9 dorado crema*.9
Final abierto|deriva|cobalto naranjo petróleo
Se durmió en la mitad|=|nada nada cobalto*.9 petróleo nada nada
# En la cama | Cerca, bajo y sin apuro
Piel con piel|solape|cobre brasa vino
Verde profundo|=|bosque petróleo esmeralda*.8 esmeralda*.8 petróleo bosque
Violeta profundo|=|morado petróleo*.9 uva uva petróleo*.9 morado
Ámbar profundo|=|cobre tabaco whisky whisky tabaco cobre
Sábanas negras|=|uva*.7 sangre nada nada uva*.8 cobre*.8
Sábanas revueltas|terciopelo|cobalto ultra cobre
Respirar al mismo ritmo|respirar|petróleo cobre ámbar
Tu cuello|cerca_respira|rojo cobre ultra
Tu espalda|luna|cobre marino ámbar
Barba de tres días|deriva|tabaco cobre brasa
Beso con ganas|encuentro|rojo brasa naranjo
Beso contra la pared|respirar|rojo ultra fucsia
Luz que entra por la persiana|persiana|naranjo petróleo cobre
Calor de enero|deriva|rojo naranjo ultra
Frío afuera, calor adentro|=|rojo cobre rojo*.8 cobalto cobalto*.8 acero
Sin polera|fondo_respira|cobre rojo cobalto
La puerta cerrada|=|rojo*.8 nada ultra*.8 ultra*.8 nada rojo*.8
No prendas la luz|=|nada nada nada bosque*.8 cobre*.8 nada
Susurro en la oreja|susurro|sangre uva cobre
Masaje en los hombros|hamaca|cobre brasa uva
Aceite tibio|copa|ámbar cobre dorado
Vela de cuero|velas|cobre tabaco sangre
Vela azul|=|nada eléctrico nada ultra*.6 nada nada
Dos velas rojas|velas|rojo sangre bosque
Tentación|terciopelo|sangre rojo ultra
Peligro rico|latido|sangre rojo naranjo
Despacito|hamaca|rojo violeta cobre
A media luz|=|cobre*.9 cobre*.7 nada nada ultra*.7 ultra*.8
Lo que pasa en la pieza|deriva|sangre ultra cobre
Otra vez|ronda|rojo ultra naranjo
Sin mirar la hora|deriva|petróleo ultra cobre
Después|=|cobre cobre*.8 petróleo petróleo*.8 cobalto cobalto*.8
Agua fría a las tres|=|nada nada turquesa*.9 turquesa*.8 nada nada
Duerme en mi pecho|latido|uva petróleo cobre
Piernas encima|=|cobalto*.9 cobalto*.8 cobre*.9 cobre*.8 cobalto*.9 cobalto*.8
Ronquidos tiernos|hamaca|marino petróleo acero
Cinco minutos más contigo|cortina|cobalto cobre ámbar
Despertar a su lado|ventana_sol|ámbar cobre celeste
Domingo sin ropa de salir|ventana_sol|miel naranjo turquesa
Pelo revuelto|ventana_sol|crema cobre verde
Luz roja al fondo|=|cobalto*.7 nada rojo rojo*.9 nada cobalto*.7
Luz azul al fondo|=|naranjo*.7 nada eléctrico eléctrico*.9 nada naranjo*.7
Luz violeta al fondo|=|uva*.6 nada violeta ultra nada fucsia*.6
Luz verde al fondo|=|uva*.7 nada esmeralda esmeralda*.9 nada uva*.7
Luz de cobre al fondo|=|turquesa*.6 nada cobre cobre*.9 nada turquesa*.6
Nada más que tú|una_cambia|rojo ultra cobre
Guerra de almohadas|pingpong|eléctrico naranjo rojo
Quédate|cerca_respira|ámbar cobre cobalto
# Orgullo | Banderas y colores para mostrar
Bandera de los hombres|=|esmeralda turquesa menta hielo celeste*.9 ultra
Verde a violeta|=|bosque jade agua celeste cobalto morado
Orgullo en movimiento|ascenso|esmeralda hielo ultra
Orgullo completo|tornasol|rojo amarillo violeta
Orgullo que camina|domino|rojo amarillo eléctrico
Orgullo que respira|deriva|rojo verde violeta
Orgullo en espejo|espejo|rojo eléctrico amarillo
Orgullo de noche|=|sangre cobre bosque petróleo cobalto uva
Bandera en la ventana|hojas|esmeralda turquesa ultra
Dos hombres, una bandera|=|esmeralda jade hielo hielo cobalto ultra
La marcha|espiral|rojo amarillo violeta
Alameda de colores|ronda|naranjo verde violeta
Carro alegórico|diagonal|fucsia amarillo turquesa
Confeti de junio|puntitos|fucsia amarillo turquesa
Besarte en la calle|abrazo|esmeralda ultra hielo
De la mano en público|encuentro|turquesa ultra hielo
Sin escondernos|abanico|marino turquesa amarillo
Primera marcha juntos|ascenso|rojo verde ultra
Orgullosos|animo|esmeralda turquesa ultra
Familia elegida|tornasol|naranjo turquesa violeta
Acuerdo firmado|=|dorado esmeralda hielo hielo ultra dorado
Dos novios|=|dorado cobalto hielo hielo cobalto dorado
Los novios se besan|encuentro|cobalto dorado hielo
Dos anillos iguales|hilo|cobalto esmeralda dorado
Primer baile de casados|orbita|cobalto dorado hielo
Somos así|opuestas|turquesa violeta amarillo
Libres|aurora|rojo amarillo eléctrico
Amor sin explicación|solape|turquesa ultra verde
Drag en el escenario|neon_noche|fucsia dorado ultra
Lentejuelas|destellos|ultra fucsia dorado
Pista de la disco|puntitos|fucsia eléctrico limón
Bar de ambiente|=|fucsia ultra turquesa turquesa ultra fucsia
Pop a todo volumen|animo|fucsia turquesa amarillo
Himno de la noche|cruce|fucsia dorado eléctrico
Osos|=|tabaco cobre amarillo crema*.8 acero tabaco*.8
Verano de 1969|hamaca|naranjo fucsia amarillo
Triángulo|=|fucsia*.9 uva*.8 fucsia uva fucsia*.9 uva*.8
Clavel verde|=|verde esmeralda nada nada jade verde*.9
Violetas en la solapa|=|violeta nada bosque bosque nada violeta
Arcoíris de neón|neon_noche|rojo ácido ultra
Arcoíris después de la pelea|cortina|petróleo violeta amarillo
Arcoíris en la pared|cortina|violeta turquesa rojo
Arcoíris eléctrico|espiral|fucsia ácido eléctrico
Arcoíris oscuro|marea|sangre bosque ultra
Trío de azules|=|celeste eléctrico ultra celeste eléctrico ultra
Trío de verdes|=|ácido esmeralda bosque ácido esmeralda bosque
Salir juntos del clóset|telon|turquesa violeta amarillo
Todos los colores, los dos|tornasol|rojo verde ultra
Verde, blanco y azul|marea|esmeralda cobalto hielo
Nuestra bandera|=|cobalto turquesa cobre cobre turquesa cobalto
# Poderes | Anime, magia y criaturas
Despertó su poder|ascenso|cobalto amarillo blanco
Aura dorada|fondo_respira|dorado naranjo amarillo
Aura azul|fondo_respira|hielo eléctrico cobalto
Aura roja|fondo_respira|naranjo rojo sangre
Aura negra|terciopelo|uva ultra sangre
Bola de energía|lupa|cobalto eléctrico turquesa
Rayo en la mano|rayos|cobalto eléctrico hielo
Técnica prohibida|remolino|sangre ultra rojo
Ojo rojo|=|ultra rojo ultra*.8 ultra*.8 rojo ultra
Sello maldito|cerca_respira|violeta sangre ultra
Dominio expandido|lupa|ultra rojo eléctrico
Fusión|abrazo|naranjo eléctrico blanco
Entrenamiento en la montaña|deriva|bosque naranjo celeste
Torneo|opuestas|naranjo bosque amarillo
Ninja de la hoja|hojas|bosque naranjo ácido
Ninja de la niebla|niebla|petróleo acero cobalto
Cazador de demonios|marea|turquesa cobalto rojo
Respiración del agua|marea|eléctrico celeste hielo
Respiración del fuego|aurora|rojo naranjo amarillo
Respiración del trueno|rayos|ámbar petróleo amarillo
Respiración del viento|hojas|esmeralda menta hielo
Espada negra|hilo|marino sangre rojo
Katana al sol|cinta|acero naranjo hielo
Demonio de la luna|luna|ultra sangre hielo
Nueve colas|medusas|brasa tabaco naranjo rojo
Dragón azul|espiral|cobalto turquesa hielo
Dragón rojo|espiral|sangre naranjo rojo
Dragón de jade|espiral|bosque jade dorado
Dos dragones|orbita|rojo esmeralda petróleo
Tigre blanco|persiana|hielo uva ámbar
Cuervo|susurro|ultra marino rojo
Alquimia|tornasol|dorado esmeralda sangre
Magia de hielo|nieve|eléctrico cobalto hielo
Magia de sangre|medusas|uva sangre rojo fucsia
Magia verde|burbujas|bosque esmeralda ácido
Círculo mágico|hilo|ultra violeta turquesa
Grimorio|destellos|uva tabaco ácido
Runa encendida|eco|eléctrico petróleo turquesa
Titán|latido|bosque brasa amarillo
Piloto de robot|=|violeta ácido violeta*.9 ácido*.9 violeta naranjo
Chico mágico|estrellas|eléctrico ultra amarillo
Amigos hasta la muerte|encuentro|naranjo cobalto amarillo
Rivales que se gustan|opuestas|naranjo ultra fucsia
Opening a todo volumen|diagonal|rojo amarillo eléctrico
Ending triste|cortina|violeta cobalto naranjo
Capítulo de playa|marea|turquesa celeste amarillo
Azotea del colegio|cielo_fuego|celeste ultra naranjo
Fuegos del festival|puntitos|rojo turquesa dorado
Espíritus del bosque|bichitos|petróleo bosque hielo
Tren sobre el agua|tren|turquesa ultra ámbar
# Motor y noche | Estilo oscuro, cuero y velocidad
Chaqueta de cuero|=|tabaco nada cobre nada tabaco sangre*.9
Bar de motoqueros|=|rojo naranjo nada nada ámbar*.9 rojo
Moto bajo la lluvia|lluvia|marino petróleo rojo
Casco negro|=|eléctrico nada nada nada nada rojo
Medianoche en el garage|=|naranjo nada hielo*.8 hielo*.8 nada eléctrico
Carrera clandestina|autos|ultra fucsia turquesa
Bandera a cuadros|persiana|blanco petróleo rojo
Luz bajo el auto|=|ultra turquesa ultra*.8 turquesa*.8 ultra turquesa
Luz bajo el auto, roja|=|rojo ultra*.9 rojo*.8 ultra*.8 rojo ultra*.9
Turbo|cometa|petróleo naranjo hielo
Óxido nitroso|domino|cobalto turquesa hielo
Velocímetro|ascenso|ácido naranjo rojo
Línea roja|abanico|blanco naranjo rojo
Frenos calientes|=|rojo naranjo petróleo*.8 petróleo*.8 amarillo*.9 rojo
Doble tracción|dos_ritmos|naranjo oliva tabaco
Jeep con barro|=|oliva tabaco naranjo naranjo tabaco oliva
Negro y dorado|=|dorado nada dorado*.8 nada dorado nada
Negro y verde|=|ácido nada esmeralda nada ácido nada
Negro y turquesa|=|turquesa nada turquesa*.8 nada turquesa nada
Negro y violeta|=|violeta nada ultra nada violeta nada
Negro y cobre|=|nada cobre cobre*.9 nada petróleo*.8 nada
Negro y azul|=|eléctrico nada cobalto nada eléctrico nada
Humo rojo|nube|rojo sangre petróleo
Humo azul|nube|eléctrico cobalto ultra
Humo verde|nube|esmeralda bosque turquesa
Tinta de tatuaje|deriva|marino petróleo sangre
Aguja y tinta|temblor|cobalto rojo petróleo
Tatuaje a juego|espejo|rojo bosque eléctrico
Perfume de madera|deriva|tabaco bosque whisky
Perfume caro|copa|uva whisky acero
Camisa negra abierta|=|whisky nada sangre*.9 sangre*.9 nada whisky
Traje azul noche|=|marino hielo*.7 cobalto cobalto hielo*.7 marino
Reloj de acero|metronomo|acero cobalto hielo
Corbata suelta|cinta|marino vino cobre
Zapatillas nuevas|=|blanco ácido naranjo naranjo ácido blanco
Barbería|=|rojo blanco eléctrico rojo blanco eléctrico
Corte recién hecho|=|hielo eléctrico hielo*.8 ámbar hielo eléctrico
Loft de ladrillo|=|brasa ámbar tabaco acero tabaco ámbar
Ventanal con lluvia|llovizna|cobalto tabaco naranjo
Billar en penumbra|=|nada bosque ámbar*.9 nada bosque*.9 nada
Caja fuerte|=|acero nada dorado dorado nada acero
Serpiente|espiral|bosque ácido tabaco
Escorpión|=|sangre nada ámbar ámbar nada sangre
Halcón nocturno|luna_pasa|marino tabaco ámbar
Elegancia oscura|terciopelo|petróleo marino cobre
Hotel de diseño|=|cobre petróleo cobre*.8 petróleo*.9 violeta*.8 petróleo
Piscina del hotel|vapor|turquesa ultra cobre
Noche sin testigos|=|nada uva nada sangre nada petróleo
# Fijas con carácter | Quietas y con colores marcados
Cobre y petróleo|=|petróleo cobre petróleo*.9 cobre*.9 petróleo cobre
Cobre y ultravioleta|=|cobre ultra ultra*.9
Esmeralda y cobre|=|esmeralda esmeralda*.9 cobre
Esmeralda y ámbar|=|ámbar esmeralda bosque
Azul eléctrico y naranjo|=|eléctrico eléctrico*.9 naranjo
Azul eléctrico y ácido|=|eléctrico ácido eléctrico*.8
Rojo y petróleo|=|petróleo petróleo*.9 rojo
Rojo y verde bosque|=|bosque rojo bosque*.8
Rojo, azul y nada|=|rojo eléctrico nada
Violeta y ámbar|=|ámbar violeta ultra
Violeta y verde ácido|=|violeta ácido violeta*.8
Violeta y turquesa|=|turquesa violeta violeta*.9
Ultravioleta y rojo|=|rojo ultra*.9 ultra
Ultravioleta y hielo|=|hielo ultra ultra*.8
Turquesa y cobre|=|cobre cobre*.8 turquesa turquesa*.9 cobre*.8 cobre
Turquesa y sangre|=|sangre sangre*.9 turquesa
Whisky y bosque|=|whisky bosque whisky*.8
Whisky y marino|=|whisky whisky*.8 marino
Whisky y esmeralda|=|esmeralda whisky whisky*.9
Ladrillo y cobalto|=|ladrillo cobalto ladrillo*.9
Mostaza y petróleo|=|amarillo*.8 petróleo amarillo*.7
Mostaza y vino|=|amarillo*.8 vino vino*.9
Oliva y naranjo|=|oliva oliva*.9 naranjo
Oliva y violeta|=|oliva violeta oliva*.8
Arena y cobalto|=|arena cobalto cobalto*.9
Acero y rojo|=|acero acero*.9 rojo
Acero y naranjo|=|naranjo acero acero*.9
Hielo y sangre|=|hielo sangre sangre*.9
Hielo y bosque|=|hielo bosque bosque*.9
Tres metales|=|dorado acero cobre
Tres bosques|=|ácido*.9 bosque petróleo
Tres fuegos|=|amarillo naranjo rojo
Tres océanos|=|turquesa eléctrico marino
Tres noches|=|cobalto ultra uva
Cuatro elementos|=|naranjo turquesa hielo*.9 bosque rojo eléctrico
Fuego cruzado|=|rojo eléctrico naranjo rojo*.9 cobalto naranjo
Franjas de equipo|=|rojo eléctrico rojo eléctrico rojo eléctrico
Franjas de abeja|=|amarillo nada amarillo nada amarillo nada
Franjas ácidas|=|ácido turquesa ácido turquesa ácido turquesa
Degradé de fuego|=|amarillo ámbar naranjo mandarina rojo sangre
Degradé de mar|=|hielo turquesa calipso eléctrico cobalto marino
Degradé de selva|=|ácido verde esmeralda bosque petróleo cobalto
Degradé eléctrico|=|turquesa celeste eléctrico ultra violeta fucsia
Degradé de óxido|=|turquesa esmeralda oliva tabaco cobre brasa
Degradé de madrugada|=|marino cobalto ultra violeta brasa naranjo
Esquinas rojas|=|rojo petróleo*.8 rojo rojo petróleo*.8 rojo
Esquinas de cobre|=|cobre marino cobre cobre marino cobre
Centro de fuego|=|petróleo naranjo petróleo petróleo naranjo petróleo
Centro de hielo|=|ultra hielo ultra ultra hielo ultra
# Domingo de los dos | Para estar en la pieza sin hacer nada
Desayuno de campeones|=|amarillo turquesa naranjo turquesa*.9 amarillo naranjo*.9
Huevos revueltos en la cama|=|amarillo crema*.9 verde*.8 verde*.8 crema*.9 amarillo
Resaca compartida|=|petróleo petróleo*.8 cobre*.8 cobre*.8 petróleo*.8 petróleo
Cortinas a medio abrir|cortina|celeste petróleo ámbar
Partido en la tele|=|verde ámbar*.9 eléctrico*.8 eléctrico*.8 ámbar*.9 verde
Siesta de dos horas|hamaca|petróleo musgo cobre
Siesta con ventilador|remolino|turquesa celeste petróleo
Cocinar sin polera|=|naranjo verde*.9 ámbar ámbar rojo*.8 naranjo
Música mientras ordenas|relevo|turquesa naranjo cobalto
Ropa de los dos revuelta|solape|cobalto brasa oliva
Planta que sobrevivió|=|verde bosque ámbar ámbar bosque ácido*.8
El gato nos mira|=|ácido*.9 nada ácido*.8 nada cobre cobre*.8
Lego en el suelo|=|rojo amarillo eléctrico verde naranjo eléctrico*.8
Armar un mueble|=|crema naranjo acero acero naranjo crema
Afeitarse juntos|=|hielo turquesa hielo*.9 hielo*.9 turquesa hielo
Podcast y mate|deriva|musgo ámbar petróleo
Tele en silencio|ventanas|cobalto uva celeste
Discusión boba|metronomo|naranjo turquesa rojo
Ya, perdón|encuentro|petróleo cobre miel
Pedir delivery|autos|marino naranjo rojo
Ramen los dos|copa|naranjo crema rojo
Anticuchos en el balcón|brasas|naranjo rojo bosque
Atardecer desde la cama|cortina|naranjo cobre violeta
Se largó a llover|lluvia|petróleo ámbar celeste
Frazada en el sillón|=|tabaco oliva cobre cobre oliva tabaco
Cada uno en su teléfono|dialogo|eléctrico turquesa cobre
Muéstrame ese video|puntitos|eléctrico naranjo ácido
Plan cancelado, qué rico|=|cobre turquesa*.8 cobre*.8 turquesa*.7 cobre turquesa*.8
Ducha juntos|llovizna|turquesa cobre hielo
Toalla en la cintura|vapor|celeste cobre turquesa
Pijama de calzoncillo|=|cobalto rojo*.8 cobalto*.9 ámbar cobalto ámbar*.8
Cucharita al revés|=|cobre*.9 bosque*.9 cobalto*.8 cobre*.8 bosque*.8 cobalto*.9
Quién apaga la luz|balanza|cobre cobalto ámbar
Última serie del domingo|=|ultra cobre*.8 eléctrico*.8 eléctrico*.8 cobre*.8 ultra
Mañana hay que trabajar|=|acero naranjo*.8 marino marino naranjo*.8 acero
Alarma a las siete|ascenso|cobalto naranjo amarillo
Te espero con comida|=|ámbar naranjo esmeralda*.8 esmeralda*.8 naranjo ámbar
Mudarnos juntos|semillas|petróleo ámbar cobalto
Nuestra primera pieza|=|ámbar esmeralda cobalto cobalto*.9 esmeralda*.9 ámbar
Cuadro chueco|=|naranjo cobalto*.9 cobalto*.8 amarillo cobalto cobalto*.8
Luz que elegimos juntos|fondo_respira|cobre turquesa ultra
Calor de hogar, de los dos|=|cobre ámbar brasa brasa*.9 ámbar*.9 cobre*.9
Leer espalda con espalda|=|crema petróleo crema*.9 ámbar cobalto*.9 ámbar*.9
Crucigrama difícil|persiana|ámbar cobalto verde
Reírse de la nada|animo|amarillo turquesa naranjo
Lunes los dos|=|eléctrico hielo*.9 naranjo naranjo hielo*.9 eléctrico
# Selva y bestias | Animales, plantas y noches salvajes
Selva de noche|palmeras|petróleo bosque ácido turquesa
Jaguar|deriva|ámbar bosque tabaco
Tigre|persiana|naranjo uva amarillo
León|=|ámbar cobre brasa brasa cobre ámbar
Gorila de montaña|=|bosque acero musgo musgo acero bosque
Cocodrilo|susurro|musgo petróleo amarillo
Rana venenosa|=|eléctrico nada naranjo naranjo nada eléctrico
Camaleón completo|tornasol|ácido naranjo violeta
Escarabajo metálico|tornasol|esmeralda cobalto cobre
Tucán|=|naranjo amarillo petróleo petróleo rojo*.9 naranjo
Guacamayo|=|rojo amarillo eléctrico eléctrico*.9 verde rojo
Pavo real macho|abanico|cobalto turquesa esmeralda
Orquídea salvaje|tornasol|violeta esmeralda fucsia
Planta carnívora|cerca_respira|ácido rojo bosque
Río Amazonas|marea|bosque tabaco turquesa
Tormenta tropical|rayos|petróleo esmeralda ácido
Monzón|lluvia|esmeralda petróleo hielo
Liana|hamaca|bosque ácido tabaco
Hongos que brillan|bichitos|uva petróleo turquesa
Manglar|bote|petróleo bosque ámbar
Volcán en la jungla|brasas|bosque rojo naranjo
Templo con musgo|=|musgo ámbar bosque bosque ámbar musgo
Sabana al atardecer|cielo_fuego|oliva ámbar rojo
Sabana de noche|azotea|marino tabaco ámbar
Cobra|espiral|tabaco dorado bosque
Oso pardo|=|tabaco tabaco*.9 brasa*.8 brasa*.8 bosque bosque*.9
Oso polar|=|hielo celeste*.9 cobalto cobalto celeste*.9 hielo
Lobo ártico|luna|hielo cobalto turquesa
Águila|luna_pasa|cobalto celeste dorado
Manada|ronda|tabaco acero petróleo
Rugido|eco|ámbar bosque rojo
Ojos en la oscuridad|=|nada ácido nada nada ácido*.9 nada
Huella fresca|semillas|bosque musgo naranjo
Cactus|=|verde bosque fucsia*.9 fucsia*.9 bosque verde
Cactus en flor|gota|bosque verde fucsia
Bambú|=|ácido*.9 verde bosque bosque verde ácido*.9
Bambú con viento|hojas|bosque ácido limón
Té verde helado|=|lima verde*.9 turquesa*.8 turquesa*.8 verde*.9 lima
Mango verde|=|lima amarillo naranjo naranjo amarillo lima
Cacao amargo|=|tabaco sangre cobre cobre*.8 sangre*.9 tabaco*.9
Pimienta roja|puntitos|rojo naranjo tabaco
Canopia|solape|verde bosque amarillo
Insecto de luz|cometa|petróleo ácido amarillo
Sapo de neón|=|ácido fucsia*.9 turquesa turquesa fucsia*.9 ácido
Pantano|niebla|musgo petróleo ácido
Safari nocturno|faro|oliva tabaco ámbar
Dormir en la copa de un árbol|estrellas|bosque petróleo ámbar
# Viajes pendientes | Lugares para conocer de a dos
Berlín bajo cero|=|rojo nada ácido*.8 acero nada rojo*.8
Berlín, cuatro de la mañana|metronomo|ultra rojo hielo
Madrid en verano|=|rojo amarillo*.9 naranjo naranjo amarillo*.9 fucsia*.9
Chueca de noche|neon_noche|fucsia naranjo turquesa
Barcelona desde el búnker|azotea|cobalto violeta naranjo
Lisboa con eléctrico amarillo|tren|cobalto naranjo amarillo
Roma de noche|=|ámbar cobre bosque bosque*.9 cobre ámbar
Nápoles|=|rojo celeste*.9 amarillo verde*.9 coral cobalto
París sin cliché|=|cobalto ámbar acero acero ámbar cobalto
Londres con niebla|niebla|acero ámbar rojo
Ámsterdam en bici|=|rojo naranjo*.9 bosque cobalto naranjo*.9 rojo
Canales de noche|bote|uva petróleo rojo
Copenhague|=|rojo amarillo cobalto turquesa naranjo*.9 celeste
Reikiavik|aurora|ácido turquesa cobalto
Noruega en cabaña|=|rojo ámbar cobalto cobalto*.9 turquesa*.8 ámbar*.9
Atenas al sol|cortina|eléctrico celeste amarillo
Mikonos los dos|=|blanco eléctrico turquesa turquesa eléctrico blanco
Sahara|cielo_fuego|cobre naranjo violeta
Egipto|diagonal|dorado cobalto turquesa
Dubái|ventanas|cobalto turquesa dorado
Bombay de fiesta|diagonal|naranjo fucsia verde
Vietnam en moto|autos|bosque rojo amarillo
Bali al amanecer|cortina|bosque turquesa naranjo
Shibuya|autos|ultra rojo turquesa
Kioto de noche|=|rojo brasa ámbar*.9 bosque brasa rojo
Osaka|=|amarillo rojo turquesa turquesa rojo amarillo
Hong Kong|=|rojo ácido turquesa fucsia*.9 ámbar eléctrico
Singapur|aurora|esmeralda ultra fucsia
Sídney|abanico|cobalto turquesa blanco
Nueva Zelanda|=|esmeralda ácido*.8 turquesa turquesa celeste*.9 bosque
Nueva York desde arriba|ventanas|marino ultra ámbar
Brooklyn|=|ladrillo ámbar cobalto cobalto acero ladrillo*.9
San Francisco|niebla|rojo acero naranjo
Castro Street|=|rojo amarillo verde eléctrico violeta fucsia
Los Ángeles de noche|=|naranjo fucsia ultra ultra cobalto naranjo
La Habana en un auto viejo|autos|turquesa coral amarillo
Carnaval en Río|diagonal|verde amarillo fucsia
Buenos Aires, dos de la mañana|=|celeste nada ámbar ámbar nada celeste*.9
Cartagena con calor|deriva|amarillo fucsia celeste
Machu Picchu|nube|bosque turquesa dorado
Uyuni|espejo|celeste hielo naranjo
Pasajes comprados|fugaz|eléctrico cobalto amarillo
# Ustedes dos en calma | Movimientos lentos con colores profundos
Todo lento|deriva|cobalto esmeralda uva
Marea baja|marea|petróleo bosque cobre
Humo de incienso|nube|uva petróleo cobre
Aceite y agua|solape|petróleo whisky turquesa
Tinta en el agua|nube|cobalto marino violeta
Acuario oscuro|medusas|marino petróleo esmeralda violeta
Lámpara de lava azul|burbujas|cobalto ultra turquesa
Lámpara de lava verde|burbujas|bosque petróleo ácido
Lámpara de lava roja|burbujas|uva sangre naranjo
Reloj de arena|ascenso|tabaco ámbar petróleo
Piedras calientes|brasas|tabaco brasa whisky
Jardín zen|gota|musgo arena petróleo
Campana tibetana|eco|dorado uva cobre
Templo en silencio|velas|jade petróleo ámbar
Respirar hondo, los dos|respirar|petróleo esmeralda turquesa
Pulso tranquilo|latido|petróleo cobalto turquesa
Viento entre cortinas|cinta|petróleo celeste cobre
Sombra y cobre|luna|cobre petróleo whisky
Sombra y jade|luna|jade uva turquesa
Media luna azul|luna|eléctrico marino celeste
Lluvia lejana|llovizna|marino bosque celeste
Niebla violeta|niebla|violeta cobalto vino
Niebla verde|niebla|esmeralda petróleo oliva
Niebla de cobre|niebla|cobre brasa uva
Río negro|marea|marino uva turquesa
Río de cobre|marea|cobre tabaco dorado
Terciopelo cobre|terciopelo|tabaco cobre ámbar
Terciopelo ultravioleta|terciopelo|ultra sangre violeta
Trenza de luz|tejido|cobalto cobre petróleo
Trenza de jade|tejido|jade dorado bosque
Hebra roja|hilo|marino petróleo rojo
Hebra de oro|hilo|bosque petróleo dorado
Hebra turquesa|tejido|uva sangre turquesa
Vals de acero|vals|acero turquesa cobalto
Vals de medianoche, los dos|vals|marino cobre ultra
Vaivén de cobre|hamaca|cobre amarillo bosque
Vaivén de jade|hamaca|jade cobalto petróleo
Aurora tranquila|aurora|jade cobalto uva
Aurora de cobre|aurora|cobre vino dorado
Aurora de hielo|aurora|hielo cobalto turquesa
Ronda de azules|ronda|turquesa cobalto ultra
Ronda de tierra|ronda|tabaco oliva brasa
Brisa de noche|hojas|marino petróleo cobre
Ola de jade|marea|jade petróleo ácido
Planeta que gira despacio|vapor|cobalto esmeralda cobre
Sol que se apaga|=|amarillo naranjo brasa sangre uva marino
Hasta mañana, compañero|hamaca|marino cobre uva
"""

BAJOS_500, GRUPOS_500, SUB_500, CON_BLANCO, DURACION = set(), [], {}, set(), {}
_usos = {}
_OSCUROS = {"Cielo de noche", "Ciudad de noche", "Mar y bosque de noche", "Lluvia de noche", "Lámparas", "Desvelo", "Para quedarse dormido", "Neón de noche",
            "En penumbra", "Oscuras y elegantes", "En la cama", "Motor y noche"}
_DE_CASA = {"Pasta al dente, 9 minutos", "Huevo duro, 11 minutos", "Barrer con ganas", "Doblar ropa bailando"}      # no son de pieza: solo salen al buscar
for _l in (LISTA_500 + LISTA_PIEZA + LISTA_DOS).strip().splitlines():
    if _l.startswith("#"):
        _grupo, _sub = _l[2:].split(" | ")
        GRUPOS_500.append(_grupo)
        SUB_500[_grupo] = _sub
        continue
    if not _l.strip():
        continue
    _nom, _mov, _ts = _l.split("|")
    _ts = _ts.split()
    _de_dos = len(GRUPOS_500) > 43                                      # los grupos de LISTA_DOS
    _clave = "n_" + re.sub(r"[^a-z0-9]+", "_", _nom.lower().translate(str.maketrans("áéíóúüñ", "aeiouun")))
    assert _clave not in EFECTOS, _clave
    _cols = _P(" ".join(_tinte(x, _de_dos) for x in _ts))
    if len(GRUPOS_500) > 7:                                            # menos los del día a día, que usan luz de verdad
        _cols = [_avivar(x) for x in _cols]
    _nombres = [_DICHO.get(x.split("*")[0], x.split("*")[0]) for x in _ts]
    AJUSTE_REC[_clave] = (100, 100)
    if _mov == "=":
        _k6 = _cols if len(_cols) == 6 else _cols + _cols[::-1]
        _desc = _cuenta_fijo(_ts).replace("palo-rosa", "palo rosa").replace(" y índigo", " e índigo")
        EFECTOS[_clave] = (_nom, "", _grupo, _desc[0].upper() + _desc[1:], [x for x in _k6 if max(x) > 0] or _k6, hacer_fijo("012345", _k6), 0.3, False)
        COREO_DE[_clave] = ["012345", 0, 0, [list(c) for c in _k6]]
        FIJOS.add(_clave)
    else:
        _fn = _funcional(_mov)
        if _fn:
            _esc, _desc, DURACION[_clave] = _Escena(_fn[0], _cols), _fn[1], _fn[2]
        else:
            _n = 0 if _mov in _FIJO_LUGAR else _usos.get(_mov, 0)
            _usos[_mov] = _usos.get(_mov, 0) + 1
            _esc, _desc = _Variante(_DICE[_mov][0], _cols, _n, _mov in _AL_REVES), _DICE[_mov][1]
            _esc.iris = .3 if _de_dos else .2 if len(GRUPOS_500) > 7 and _mov not in _FIJO_LUGAR else 0.0
        _d = {x: _nombres[j % len(_nombres)] for j, x in enumerate("abcd")}
        _d.update({x.upper(): v.capitalize() for x, v in list(_d.items())})
        EFECTOS[_clave] = (_nom, "", _grupo, _desc.format(**_d).replace(" y índigo", " e índigo"), _cols, _esc, 0.08, False)
        if _mov in ("trabajo", "lectura") or _mov.startswith("foco"):
            CON_BLANCO.add(_clave)
        if re.match("desp|duerme", _mov):
            BAJOS_500.add(_clave)
        elif re.match("cuenta|pasos|series|aire", _mov):
            CON_SOMBRA.add(_clave)
    if _nom in _DE_CASA:
        EFECTOS[_clave] = (*EFECTOS[_clave][:2], "Casa y cocina", *EFECTOS[_clave][3:])
    if _grupo in _OSCUROS and _clave not in BAJOS_500:
        CON_SOMBRA.add(_clave)
GRUPOS_DIA, GRUPOS_PAREJA, GRUPOS_NOCHE = GRUPOS_500[:7], GRUPOS_500[7:15], GRUPOS_500[15:23]
GRUPOS_POLOLEO = ["Fijas para dos", "Promesas", "Regalonear", "Coqueteo", "En penumbra", "Rojos y rosados", "Flores para ti", "A distancia"]
GRUPOS_FIJAS = ["Dos colores", "Tres colores", "Pastel", "Oscuras y elegantes", "Neón quieto", "Cielos quietos", "Ciudades quietas", "Piedras y joyas", "Dulces y frutas"]
GRUPOS_DOS = ['Los dos', 'Fijas con carácter', 'En la cama', 'Domingo de los dos', 'El bar de los dos', 'Orgullo', 'Ustedes dos en calma', 'Pantalla grande', 'Juegos y duelos', 'Entrenar juntos']
GRUPOS_BACAN = ['Carretera', 'Neón nuestro', 'Fuego y metal', 'Concierto', 'Espacio para dos', 'Sur y montaña', 'Mar adentro', 'Poderes', 'Motor y noche', 'Selva y bestias', 'Viajes pendientes']
GRUPOS_PIEZA = ["Pieza aesthetic", "En tu pieza", "Hipnóticas"]


# NOVA-INI
LISTA_NOVA = """
# Los dos | Para quedar con la boca abierta | Colores que no paran, para mirar los dos
Química pura R m3
Big bang de a dos R h2
Colisión de mundos C m4
Tú fuego, yo rayo M d4
Dos cometas y un testigo D c4
El universo en la pieza P g1
Corazones en estéreo E f2
Adrenalina de a dos I d3
Choque de planetas C b4
Sincronizados F c2
Nuestro propio show J l3
Cielo partido en dos M a5
Fuegos para ustedes G h2
Explota el amor R f1
Como en las películas J a4
Pulso doble E m3
Abrazo de galaxias B g4
Doble hélice H c1
Piel eléctrica H f4
Noche en el multiverso J c3
Los dos en órbita D g2
Hipnotizados A a2
Latidos de neón E c2
Súper dúo M l2
Infinito de a dos A b4
Gravedad al revés I b1
Cuando te miro P f2
Fiebre de a dos K d1
Marea de colores B b5
Planeta para dos N b3
Tormenta de besos L f4
Todo o nada C d2
El gran final G a1
Imanes M g4
Energía compartida F m4
Vértigo rico I a2
Fuera de este mundo P c5
Dos héroes O l2
Choque de miradas C f4
Hasta las estrellas D j2
# Bacán | Brutales | Las más potentes, hechas para presumir
Hiperespacio I j2
Supernova total R a3
Volcán de neón G d1
Reactor en crisis R c3
Tormenta solar K d3
Ciberataque O m1
Motor cuántico I c1
Ola de choque C b2
Meteoros gigantes D d4
Dragón de plasma K a2
Furia verde M c5
Láser en cadena O c4
Agujero blanco N j2
Trueno de colores R l2
Colisionador C l1
Máquina del tiempo J m2
Nave en llamas D a1
Planeta radioactivo B c5
Tornado de neón I c2
Ciudad invadida M m1
Escudo de energía F b2
Portal interdimensional I l3
Bestia despierta E d1
Espada de plasma H c4
Invasión alienígena G c3
Fusión nuclear R i3
Alas de fuego F d2
Ráfaga O d3
Centro de la galaxia A g1
Guerra de titanes M d2
Choque térmico C d4
Serpiente de luz D e4
Cristal líquido B j3
Combustión K d4
Modo dios J i2
Campo de fuerza H b1
Cohete a Marte G d4
Ruido eléctrico O g4
Metal líquido B j1
Última bala R m4
# Fijas | Quietas, pero brutales | No se mueven y aun así se roban la pieza
Arcoíris perfecto 012345 h1
Miami fija 021430 a2
Laguna de otro mundo 013104 b1
Cartel de neón 041230 c1
Atardecer con todo 210034 a1
Tropical sin moverse 340214 b3
Súper contraste 030303 d2
Algodón y cielo 400014 f1
Galaxia quieta 120342 g1
Fuego y rayo 014410 d4
Selva brillante 024130 e4
Helados del mundo 012340 k2
Gominolas 340120 h2
Tres pares de neón 001122 c2
Puertas del cielo 420024 j3
Vitral 014231 h3
Ácido y morado 010010 c5
Cubo de colores 031420 m1
Fogata cósmica 012012 d3
Mar y mango 110033 b4
Fucsia con lima 030030 m2
Dos mitades de neón 000111 c2
Corona de oro 041140 i1
Reino azul 213312 j3
Punch de frutas 102301 a3
Pista recién prendida 203302 l3
Espejo de rubí 041140 f4
Carnaval congelado 420134 l1
Espectro frío 012321 b2
Espectro caliente 210123 d1
Golosina ácida 203120 c5
Fantasía 410230 e2
Cometa de seda 340043 k3
Retro de verdad 102201 k1
Neón en los bordes 100001 m3
Corazón de neón 201102 m3
Semana en colores 135024 h1
Oro y cobalto 010010 i2
Rayo rosado 033330 j3
Cielo de fiesta 314213 h3
# Pololeo | Enamorados a todo color | Románticas, pero con vida
Primer beso en cámara lenta B f1
Corazón desbocado E f4
Guata llena de mariposas L f3
Declaración en el techo G f2
Bailando pegados K f2
Besos de colores L h2
Luna de miel en Saturno P i3
Amor eléctrico H f1
Me vuelves loco I f4
Cita en las nubes B k2
Cada beso, un color E h2
Nos encontramos C f1
Nuestra aurora P e2
Cosquillas de luz D k3
Te veo y brillo R f3
Serenata de neón A c1
Promesa bajo fuegos G a4
El cielo en tu cuarto P g2
Enamorarse de nuevo Q f2
Perdidos en tus ojos N b1
Latido compartido E a4
Amor de otro planeta J f1
Chispas entre los dos G f4
Vals de galaxias F g2
Ríos de miel B i1
Miradas que chocan M f1
Aniversario de colores J h2
Pasión líquida B f4
Caricia de arcoíris A k2
Aquí y ahora Q a5
Rosas de neón K f1
Suspiro largo Q k3
Secretos de colores L g4
Tu nombre en luces O f1
Encuentro en la pista C a2
Dulce vértigo I f1
Noche de los dos N f4
Ternura eléctrica H k3
Dos almas, mil colores F h3
Para siempre jamás A f1
# Pieza | Pieza del futuro | Tu pieza como nunca la viste
Techo de galaxias P c2
Pieza líquida B c1
Habitación holograma H c2
Cápsula espacial D b2
Paredes de aurora P e3
Techo vivo K h3
Cuarto de espejos F c1
Pieza bajo el mar B b1
Cama en órbita D j3
Cuarto dimensional J c2
Pieza de cristal A j1
Nube privada K k1
Pecera gigante L b5
Lámpara imposible N c1
Dormitorio en Neptuno P b2
Rincón de neón H m3
Cuarto de los deseos L k2
Pieza que respira Q b4
Museo de luz Q c4
Techo de arcoíris A h3
Cuarto secreto N g4
Pieza de videoclip O a2
Techo de fuego K d2
Cuarto de algodón B k1
Pieza que piensa J b4
Salón de los espejos F i3
Laboratorio H e1
Invernadero lunar P e1
Pieza retrofuturista A k1
Sueño en colores Q h3
Terrario L e4
Cuarto zen del futuro Q e3
Techo con vida propia J h3
Túnel de luz I b2
Cubo de luz O b4
Pieza en Tokio H c3
Pieza en Ibiza K b4
Pieza en Saturno N i2
Bosque de cristal L e3
Velador cósmico D k1
# Gamer | Partida legendaria | Para jugar con toda la pieza encendida
Subiste de nivel R l1
Combo infinito O c1
Invocación I c5
Rayo final C c4
Ultimate lista R c2
Zona de guerra M d1
Cofre abierto G i1
Speedrun O l3
Jefe de tres cabezas J d3
Modo hardcore E d2
Pixel fiesta O l1
Nave contra nave M c4
Sobrecarga de maná R b1
Teclado infinito A c2
Mundo abierto B e4
Victoria magistral G i2
Escape del laberinto N c3
Duelo de magos C c5
Mundo de lava K a1
Mundo de hielo P j3
Nivel secreto F m1
Velocidad máxima D m1
Última vida E m4
Nivel submarino L b2
Cazarrecompensas M i3
Evento mundial J h1
Tira RGB infinita A l1
Racha de diez O d4
Hechizo legendario I i3
Setup de campeonato H m1
Batalla real M l3
Arma cargada R m1
Respawn N m1
Mapa de neón K c3
Final boss rush J m3
Doble salto C l3
Escuadrón D l2
Código trampa H l1
Dimensión pixel F l1
Cuenta regresiva gamer O m4
# Noche | Noche eléctrica | De noche, con colores profundos
Medianoche líquida B g1
Luna de neón N g1
Cielo que respira Q g2
Meteoros de medianoche D g1
Ciudad soñada K g4
Aurora de medianoche P e4
Lluvia de estrellas fugaces L g2
Noche ultravioleta H g1
Insomnio hermoso A g4
Ovni sobre la casa N c2
Tormenta ultravioleta R g1
Noche en la Antártica P j1
Sueño profundo, colores vivos Q g3
Relámpago violeta C g1
Luciérnagas de neón L c5
Eclipse de medianoche N d1
Ballena entre estrellas B g2
Rascacielos dormidos O g1
Búho de cristal F g3
Planeta nocturno P g3
Callejón de neón H c5
Noche de planetas D g3
Cielo del desierto K g3
Nocturno en azul y fuego M g3
Madrugada cósmica J g1
Constelaciones que giran F g1
Pulso de la ciudad E g4
Fuegos a medianoche G g4
Agujero de luz I g1
Mar de medianoche B g3
Sombras de colores N b4
Vigilia K g1
Sonámbulo Q g4
Espejismo nocturno A g3
Lluvia ultravioleta L g1
Tren nocturno a la luna D g4
Corazón nocturno E g1
Última estrella Q j3
Luces del norte P b1
Noche sin fondo N g2
# Atardecer | Cielos imposibles | Atardeceres que no existen en la Tierra
Atardecer en otro planeta P a1
Sol derretido B a1
Dos soles que caen C i1
Cielo incendiado K a3
Atardecer de neón A a1
Último sol de verano N a3
Horizonte morado Q a4
Nubes de fuego P d3
Sol de mandarina K i1
Cielo de sandía B a4
Crepúsculo eléctrico H a2
Sol contra luna M a1
Atardecer en Malibú Q a1
Hora mágica A i1
Cielo de acuarela B k3
Rayos entre nubes L a3
Sol rojo, mar azul M d3
Atardecer salvaje J a1
Hora dorada líquida B i3
Crepúsculo en Venus P i1
Mil atardeceres J a3
Cielo de papaya Q a2
Horizonte en llamas C a1
El sol se esconde N i1
Atardecer sobre Tokio K k2
Ocaso de rubí Q f4
Cielo partido M a2
Tarde de fuego F a3
Nubes rosadas y lila P k3
Sol que late E i1
Verano infinito A a3
Arrebol K a4
Arrebol sobre el mar M b4
Último rayo verde N e4
Cielo bicolor M k1
Atardecer en espejo F a1
Horizonte vivo L a1
Ocaso en la azotea D a4
Polvo de sol L i1
Brasas en el cielo K i3
# Tranquilas | Hipnosis suave | Lentas, pero imposibles de dejar de mirar
Río de colores B b2
Medusa gigante Q b1
Nubes de algodón B f2
Aurora en calma P b3
Respiración del océano Q b2
Aceite en el agua K b1
Jardín flotante L e1
Pétalos de luz L k3
Marea de jade B e3
Espuma de estrellas K j1
Seda de colores A k3
Corriente cálida B a5
Lago espejo F j3
Globo aerostático Q a3
Bosque hechizado P b4
Burbujas lentas L k1
Sol en cámara lenta N a5
Flotar K b2
Nieve de colores L j3
Humo de arcoíris B h3
Piscina al atardecer P b5
Planeador D k2
Cristal de agua A b2
Musgo mágico K e1
Brisa de neón P c1
Abanico de seda F k1
Meditación cósmica Q g1
Paz en Saturno N k1
Arena que brilla L i2
Agua de vidrio H j1
Tarde flotante Q k2
Campos de lavanda P k1
Corales dormidos B b3
Giro lento A e2
Luz de miel Q i1
Cometa dormilón D j1
Laguna rosada K f3
Viento de colores A h1
Ondas de paz F b1
Sueño tibio P k2
# Locas | Sin frenos | Las más rápidas y exageradas
Locura absoluta J l1
Electroshock O j2
Licuadora I l1
Explosión de dulces G h3
Carnaval espacial J m1
Trampolín C l2
Fuegos sin parar G l1
Montaña rusa I m2
Circo en llamas M l1
Batalla de confeti L l1
Robot descompuesto O m2
Tormenta de neón R c1
Ping pong cósmico C c1
Corazón a dos mil E l2
Torbellino I h3
Caos hermoso K l1
Delirio F l3
Fiesta en Júpiter J a2
Remolino ácido I c3
Cortocircuito total O c3
Lluvia de caramelos L h1
Centrífuga I l2
Guerra de globos M h3
Súper rebote C m2
Zoológico de neón O h2
Cometas locos D l1
Sacudón R l3
Arcoíris en esteroides A l2
Terremoto de colores R h3
Espejos locos F l2
Delirio tropical K m2
Choques sin parar C m3
Ametralladora de colores O m3
Patines de fuego D d3
Volantín cortado L m2
Turbulencia K m1
Rompecabezas F m2
Máquina de chicles G m2
Salto mortal I m3
Todo a la vez J m4
# Música | Pegadas al ritmo | Se mueven con cada golpe de la canción
Bombo de neón E c1
Ola de bajo B c2
Golpe y explosión C m1
Ecualizador vivo O h1
Coro en colores A h2
Beat de fuego K a5
Vórtice de la pista I c4
Guerra de DJs M c1
Cometas al ritmo D h2
Espejo del beat F c3
Aurora con bajo P j2
Rebote de colores L h3
Drop gigante R a2
Pista holograma H m2
Canción en cuatro actos J l2
Reggaetón de neón O f2
Rock en llamas M a3
Techno azul H g2
Pop de colores A f2
Cumbia galáctica D e1
Salsa de fuego K i2
Trap violeta N g3
House tropical P a2
Synth infinito A f3
Corazón bombo E f1
Fuegos con la música G h1
Batucada O e4
Balada de aurora Q f1
Drum de neón C c2
Ópera cósmica P g4
Karaoke brutal J a5
Guitarra eléctrica D d1
Saltos en la pista C h1
Latido del DJ E m1
Rave bajo el agua L b1
Escenario en llamas K b3
Espejo disco F h1
Bajo profundo N m3
Remix I m1
La última canción Q i2
# Playa | Playa de otro planeta | Mar, sol y noches de otro mundo
Ola de neón B b4
Arrecife eléctrico K b5
Surf en Saturno D b3
Caribe líquido B e1
Playa con tres lunas N b5
Mar que late E b4
Medusas de neón L b3
Tormenta tropical viva R b4
Atardecer caribeño K c1
Fuegos en la playa G b3
Delfines de luz D b5
Choque de olas C b1
Laguna turquesa Q b3
Fiesta en la arena J b1
Sirenas H b2
Isla de fuego M b3
Peces de colores L b4
Coral infinito A b1
Corriente del Golfo P a3
Volcán y mar M a4
Coctel tropical B m2
Bahía que brilla L e2
Sol de Copacabana K e4
Palmeras de neón F e4
Playa de noche viva P a4
Zambullida C b3
Espuma de colores A b3
Ibiza a las seis Q b5
Acuario sin fondo B e2
Surfista de plata D b1
Mar de lava M i1
Remolino marino I b5
Pulpo arcoíris F b4
Ola gigante C b5
Catamarán Q e1
Verano en loop J b3
Tiki de neón O b3
Espejismo en el mar A b5
Islas flotantes P a5
Marea bioluminiscente L j1
# Amigos | La previa | Para que lleguen y digan guau
Llegó la gente J b2
Ronda de shots O a3
Brindis gigante G i3
Pista en el living K c2
Todos a bailar C a3
Selfie grupal H h2
Cumpleaños épico G l2
Piñata R h1
Karaoke de colores A c4
Juego de la botella I a3
Barra libre B a3
Verdad o reto N c4
La foto del recuerdo F a5
Se armó R a5
Chelas y neón H b4
Los de siempre Q h2
Fiesta en la terraza P i2
Amanecida J i1
Batalla de baile M c2
Choque de vasos C i3
Conga D h3
Tragos de colores L a2
Once con onda K k3
Noche de cartas O i3
Carrete cósmico J c1
Hielo y luces H j2
Historia para contar Q c2
Risas sin control L c2
DJ invitado O c2
Asado eléctrico K c4
Fondas P l2
Dieciocho G l3
Año nuevo en la pieza G j2
Halloween de a varios N e2
Mundial con amigos M e4
Pool party B j2
Fiesta de espuma L j2
After en colores A g2
Último en irse Q i3
Despedida con todo R c4
"""
# ======================================================================
#  NOVA: 5 colores vivos por luz y movimientos grandes, en todas las pestañas
# ======================================================================
_nl = lambda c, f: _lv(c, .5 + .5 * max(0.0, f))          # nunca se va a negro: la pieza sigue llena de color


def nx_prisma(c, k, s):
    return _nl(_fila(c, k * .62 + s * .42 + .9 * math.sin(s * .21)), .5 + .5 * _on(s, 3.4, k * .21) ** 1.4)


def nx_liquido(c, k, s):
    v = 2.6 * _ru(3, k * .42 + s * .23) + 2.6 * _ru(8, k * .6 - s * .31) + s * .12
    return _nl(_fila(c, v), .38 + .62 * _ru(5, k * .8 + s * .55) ** 1.1)


def nx_choque(c, k, s):
    n, f = divmod(s, 4.2)
    n, a, b, z = int(n), c(int(n)), c(int(n) + 1), c(int(n) + 2)
    x = 2.9 * min(1, f / 1.5) ** 1.6
    d = min(k, 5 - k)
    if f < 1.5:
        return _nl(a if k < 3 else b, .12 + .88 * _ga(d - x, .75))
    g = f - 1.5
    golpe = _ga(abs(k - 2.5) - g * 4.2, .9) * math.exp(-g * .55)
    return _nl(_mx(z, a if k < 3 else b, suave(g / 2.4)), .16 + .84 * max(golpe, math.exp(-g * 1.5)))


def nx_cometas(c, k, s):
    col = _nl(c(3), .22)
    for j, (v, des) in enumerate(((1.25, 0), (-.95, 2.3), (.7, 4.1))):
        x = (s * v + des) % 6
        d = (x - k) % 6 if v > 0 else (k - x) % 6
        f = math.exp(-d * .95) if d < 5.4 else suave(1 - (6 - d) / .6)
        col = _mx(col, _fila(c, j + s / 13), f)
    return col


def nx_corazon(c, k, s):
    n, f = divmod(s, 1.7)
    p = math.exp(-((f - .18) / .1) ** 2) + .75 * math.exp(-((f - .5) / .14) ** 2)
    d = _FONDO[k] * .05
    p = max(p, math.exp(-max(0, f - .5 - d) * 2.1) * (f > .5) * .8)
    return _nl(_mx(c(int(n) + k // 2), c(int(n) + 1), suave((f - .9) / .8)), .2 + .8 * min(1, p))


def nx_caleido(c, k, s):
    m, giro = min(k, 5 - k), s * .5
    v = 1.5 * math.sin(giro + m * 1.3) + 1.2 * math.sin(giro * .63 - m * 2.1) + s * .28
    return _nl(_fila(c, v + (m % 2) * 1.5), .45 + .55 * _on(s, 2.6, m * .33))


def nx_fuegos(c, k, s):
    n, f = divmod(s, 3.6)
    n = int(n)
    cae, col = 6 * _az(n, 2) - .5, c(n)
    if f < .9:
        return _nl(_mx(c(n + 3), (1, 0, 0), .5 * f), .12 + .75 * _ga(_aro(k, cae - 3 + 3 * f / .9), .55) * f)
    g = f - .9
    onda = min(1, math.exp(-max(0, g - _aro(k, cae) * .13) * 1.25)) * (g > _aro(k, cae) * .13)
    chispa = .55 * (_az(k, int(s * 7), n) > .7) * math.exp(-g * .9)
    return _nl(_mx(col, c(n + 1 + k % 3), suave(g / 1.3)), .1 + .9 * max(onda, chispa))


def nx_holo(c, k, s):
    par = k % 2
    x = s * .5 + par * 2.5 + .35 * math.sin(s * 1.7 + k)
    return _nl(_fila(c, x), .4 + .6 * (.5 + .5 * math.sin(s * 2.1 + par * math.pi + k * .3)) ** .8)


def nx_vortice(c, k, s):
    n, f = divmod(s, 9)
    giro = 14 * suave(f / 9) ** 1.4 + n * 14
    d = (k - giro) % 6
    col = _fila(c, d * .83 + s / 9)
    return _nl(col, .15 + .85 * max(math.exp(-d * .5), _ga(f - 8.5, .55)))


def nx_viaje(c, k, s):
    n, f = divmod(s, 7)
    e, n = int(n) % 4, int(n)
    if e == 0:
        col, l = _fila(c, k * .5 + s * .5), .4 + .6 * _ga(_aro(k, s * 1.6), 1.1)
    elif e == 1:
        col, l = c(n + (k > 2) * 2), .35 + .65 * (_on(s, 1.75) if k > 2 else 1 - _on(s, 1.75))
    elif e == 2:
        col, l = c(n + min(k, 5 - k)), .3 + .7 * _ga(abs(k - 2.5) - 3 * (f * .6 % 1), .8)
    else:
        col, l = _fila(c, s * .9), .55 + .45 * _on(s, 2.3)
    borde = min(1, f / .7, (7 - f) / .5)
    return _nl(col, l * (.35 + .65 * suave(borde)))


def nx_plasma(c, k, s):
    v = math.sin(k * 1.1 + s * .8) + math.sin(k * .7 - s * .53) + math.sin(s * .37 + math.sin(k + s * .2) * 1.6)
    return _nl(_fila(c, 2.5 + v * 1.15 + s * .1), .5 + .5 * _on(v, 2.2))


def nx_gotas(c, k, s):
    col, luz = c(4), .16
    for n in range(int(s / .95) - 4, int(s / .95) + 1):
        e = s - n * .95
        x, r = 6 * _az(n, 11), e * 2.1
        f = _ga(_aro(k, x) - r * .6, .65) * math.exp(-e * .75) * suave(e / .12) if e >= 0 else 0
        col, luz = _mx(col, c(n % 4), min(1, f * 1.6)), max(luz, f)
    return _nl(col, .16 + .84 * min(1, luz * 1.15))


def nx_batalla(c, k, s):
    f = 2.5 + 2.1 * math.sin(s * .55) + 1.1 * math.sin(s * 1.37 + 1)
    lado = 1 / (1 + math.exp(-(k - f) * 3.2))
    col = _mx(_fila(c, s / 11), _fila(c, s / 11 + 2), lado)
    return _nl(_mx(col, _fila(c, s / 11 + 4), _ga(k - f, .5)), .5 + .5 * max(_ga(k - f, .8), _on(s, 1.3 if k < f else 1.7, k * .3)))


def nx_eclipse(c, k, s):
    n, f = divmod(s, 11)
    x = -2.2 + 10 * f / 11
    d = k - x
    base = _fila(c, k * .35 + s * .2)
    return _nl(_mx(base, _fila(c, 3 + s / 11), max(_ga(d - 1.25, .55), _ga(d + 1.25, .55))), .07 + .93 * min(1, (abs(d) / 1.25) ** 3))


def nx_escalera(c, k, s):
    n, f = divmod(s, .62)
    n = int(n)
    v, p = divmod(n, 8)
    orden = ((0, 1, 2, 3, 4, 5), (2, 1, 0, 0, 1, 2), (0, 3, 1, 4, 2, 5), (0, 1, 0, 1, 0, 1))[v % 4][k]
    on = (p % 6 >= orden) if v % 4 == 0 else (p % 3 == orden) if v % 4 == 1 else (p % 6 == orden or (p + 3) % 6 == orden) if v % 4 == 2 else (p % 2 == orden)
    return _nl(c(v + (p if v % 2 else orden)), (.3 + .7 * math.exp(-f * 1.1) if on else .1))


def nx_aurora(c, k, s):
    a, b = _ru(1, k * .5 + s * .34), _ru(7, k * .85 - s * .46)
    return _nl(_mx(_fila(c, a * 3 + s * .09), c(3 + int(s / 17)), suave(b * 1.8 - .6)), .3 + .7 * suave(.25 + .9 * max(a, b) * (.7 + .3 * math.sin(s * 1.1 + k))))


def nx_relevo(c, k, s):
    n, f = divmod(s / 5 + (5 - _FONDO[k] * 1.5 - k * .3) * .06, 1)
    return _nl(_mx(c(int(n)), c(int(n) + 1), suave((f - .45) / .4)), .62 + .38 * _on(s, 5, k * .12))


def nx_estallido(c, k, s):
    n, f = divmod(s, 5.4)
    n = int(n)
    if f < 3:
        p = f / 3
        return _nl(_fila(c, n + k * .55 + p * 1.2), .12 + .62 * p * (.55 + .45 * math.sin(f * (3 + 3 * p) + k * 2.1)))
    g = f - 3
    return _nl(_fila(c, n + 2 + k * .7 + g * .9), .14 + .86 * math.exp(-g * .85))


NOVAS = {   # letra -> (nombre del movimiento, función, cómo se cuenta, ánimos en que sirve al inventar)
    "A": ("Prisma", nx_prisma, "El arcoíris propio de esta luz corre por el techo", "Relajo Noche Amigos"),
    "B": ("Líquido", nx_liquido, "Colores líquidos que se mezclan y nunca se repiten", "Relajo Noche Romántica"),
    "C": ("Choque", nx_choque, "Dos luces corren desde las puntas, chocan y explotan al medio", "Loca Gamer"),
    "D": ("Tres cometas", nx_cometas, "Tres cometas se persiguen en sentidos distintos", "Amigos Gamer Noche"),
    "E": ("Latido de colores", nx_corazon, "Late como corazón y cambia de color en cada latido", "Romántica Amigos"),
    "F": ("Espejo mágico", nx_caleido, "Un caleidoscopio: los dos lados se doblan como espejo", "Amigos Noche Loca"),
    "G": ("Fuegos artificiales", nx_fuegos, "Sube un cohete y revienta en chispas, cada vez en otra parte", "Loca Amigos"),
    "H": ("Holograma", nx_holo, "Focos intercalados que brillan como un holograma", "Gamer Noche"),
    "I": ("Vórtice", nx_vortice, "Gira cada vez más rápido hasta encender toda la pieza", "Loca Gamer"),
    "J": ("Viaje", nx_viaje, "Cuatro movimientos distintos, uno detrás de otro", "Amigos Loca Gamer"),
    "K": ("Plasma", nx_plasma, "Plasma que ondula con todos los colores a la vez", "Relajo Amigos Noche"),
    "L": ("Gotas de color", nx_gotas, "Cada gota cae con otro color y abre una onda", "Relajo Romántica Noche"),
    "M": ("Guerra de colores", nx_batalla, "Dos colores pelean por el techo y la frontera se enciende", "Loca Gamer Amigos"),
    "N": ("Eclipse total", nx_eclipse, "Una sombra cruza el techo con el borde encendido", "Noche Relajo"),
    "O": ("Escalera", nx_escalera, "Figuras de focos que cambian de dibujo a cada rato", "Loca Gamer"),
    "P": ("Aurora viva", nx_aurora, "Cortinas de aurora que ondulan y cambian de color", "Relajo Romántica Noche"),
    "Q": ("Relevo lento", nx_relevo, "Cada color llega desde el fondo y tapa al anterior", "Romántica Relajo"),
    "R": ("Estallido", nx_estallido, "Se carga, tiembla y revienta en todos los colores", "Loca Amigos Gamer"),
}
PAL_NOVA = dict(x.split(" ", 1) for x in """a1 ff0040 ff7a00 ffe000 ff00a0 7a00ff
a2 ff3d00 ff0080 8000ff 2a00ff ffb000
a3 ffcc00 ff5a00 ff0055 a000ff 00c8ff
a4 ff8a00 ff2060 c000ff 3050ff ffd24a
a5 ff5030 ffb000 ff2aa0 5020ff 20d0ff
b1 00ffd0 0080ff 3000ff a000ff 00ff80
b2 00e0ff 0040ff 00ffa0 8000ff ffffff
b3 00ffa0 00b0ff 0030ff ffe060 ff6040
b4 20ffe0 00a0ff ff4080 ffb020 4020ff
b5 0060ff 00ffe0 fff04a ff5a5a 7030ff
c1 ff00c8 00e5ff 7a00ff fff200 00ff85
c2 ff0066 00ffcc 2200ff ffaa00 cc00ff
c3 39ff14 ff00ff 00ffff ff3c00 3a00ff
c4 ff1e00 00c2ff ffffff 7a00ff ffd000
c5 b4ff00 8a00ff 00ffd5 ff0090 1030ff
d1 ff0000 ff5a00 ffb400 ff0050 6a00ff
d2 ff2400 ffd000 ff7a00 e0002a 0040ff
d3 ff0030 ff9000 2000ff ff00b0 ffe600
d4 ff4a00 00b4ff ff0048 ffc400 2a10ff
e1 00ff6a 00c8a0 b4ff00 0080ff ffd400
e2 00ff90 8a00ff 00c0ff d0ff30 ff40a0
e3 30ff60 00ffd8 0060ff c040ff ffffff
e4 7aff00 00d050 ffc800 00d0ff ff5000
f1 ff2070 ff7ab0 ffb070 a040ff 3060ff
f2 ff0038 ff4a8a 8a30ff ff9a50 ff00a8
f3 ff5a7a ffc070 c060ff 50a0ff ff2a50
f4 f00040 ff3a20 ff8a30 9a10f0 2a40ff
g1 2000ff 6a00ff c800ff ff0090 00a0ff
g2 0a20ff 00a0ff 7a30ff ff5ac0 ffffff
g3 1800f0 4a00ff 00e0c0 ff9a30 b000ff
g4 3a00ff ff0060 0090ff ffb050 8a00ff
h1 ff0000 ff8000 ffee00 00d030 0050ff 9000ff
h2 ff0080 ffb000 40ff60 00c0ff 9030ff
h3 ff3b3b ffd93b 3bff8f 3bb8ff b03bff
i1 ffb000 ff6a00 ffe27a ff3020 a03cff
i2 ffd040 1030ff ff8a10 00c0ff ffffff
i3 ffc000 8a00ff ff3a00 ffe890 ff0070
j1 ffffff a0e0ff 3080ff 00ffe0 8a60ff
j2 ffffff ff0050 3000ff 00e0ff ffcc00
j3 c8f0ff 0070ff 5000ff ff70d0 00ffc0
k1 ff6ad5 c774e8 ad8cff 8795e8 94d0ff
k2 ff9ac8 ffd08a a0ffc8 8ac8ff d0a0ff
k3 ffa07a ff70a0 a080ff 60c0ff ffe0a0
l1 ff4000 ffe000 00ff40 00ffff ff00ff
l2 ff0000 ffffff 0050ff ffe000 ff00aa
l3 ff8000 00ff88 4000ff ff0080 00d0ff
m1 00ff40 101cff ff0040 ffe000 00ffff
m2 ff5500 5500ff 00ffbb ff0099 ffee00
m3 ff0000 1000ff ff00d0 00ffff ff7000
m4 00c8ff ff6a00 0030ff ffd000 ff0060""".splitlines())


class _NovaRitmo(_Variante):           # el mismo movimiento, pero cada paso cae con la música
    def __call__(self, i, t):
        n, dt, p = OIDO.pulso()
        if dt > 4 or p <= 0:                                             # sin música: sigue solo, más tranquilo
            return super().__call__(i, t * .7)
        f = min(1.0, dt / p)
        c = super().__call__(i, (n + 1 - (1 - f) ** 2.2) * .78)
        g = .42 + .58 * math.exp(-dt * 3.2) * (.55 + .45 * min(1.0, OIDO.energia * 1.4)) + .25 * OIDO.energia
        return tuple(int(min(255, v * min(1.15, g))) for v in c)


GRUPO_NOVA, SUB_NOVA = {}, {}
for _l in LISTA_NOVA.strip().splitlines():
    if _l.startswith("#"):
        _pest, _grupo, _sub = _l[2:].split(" | ")
        GRUPO_NOVA[_pest] = _grupo
        SUB_NOVA[_grupo] = _sub
        continue
    _nom, _m, _p = _l.rsplit(" ", 2)
    _clave = "x_" + re.sub(r"[^a-z0-9]+", "_", _nom.lower().translate(str.maketrans("áéíóúüñ", "aeiouun")))
    assert _clave not in EFECTOS, _clave
    _cols = _P(" ".join(PAL_NOVA[_p].split()))
    AJUSTE_REC[_clave] = (100, 100)
    if _m.isdigit():
        _k6 = [_cols[int(x)] for x in _m]
        EFECTOS[_clave] = (_nom, "", _grupo, f"Quieta, con {len(set(_m))} colores a la vez", _k6, hacer_fijo("012345", _k6), 0.3, False)
        COREO_DE[_clave] = ["012345", 0, 0, [list(c) for c in _k6]]
        FIJOS.add(_clave)
        continue
    _n = len(EFECTOS)
    _cl = _NovaRitmo if _pest == "Música" else _Variante
    _e = _cl(NOVAS[_m][1], _cols, _n)
    _e.vel, _e.iris = (1, .86, 1.14, .94)[_n % 4] * (.55 if _pest == "Tranquilas" else 1.25 if _pest == "Locas" else 1), .16
    EFECTOS[_clave] = (_nom, "", _grupo, NOVAS[_m][2] + (", al ritmo de la música" if _pest == "Música" else ""), _cols, _e, 0.06, _pest == "Música")
    CON_SOMBRA.add(_clave)

for _l, (_nom, _fn, _d, _an) in NOVAS.items():          # y sirven para inventar
    CLASE_VIVA[_nom] = (lambda f: lambda pal: _Variante(f, pal))(_fn)
    for _a in _an.split():
        ANIMOS[_a].append(_nom)
# NOVA-FIN
# ======================================================================
#  CÓMODAS: para estar en la pieza.  Pocos colores, puros, muy lentas, y con luz blanca de verdad donde hace falta ver.
#  El nombre dice lo que se ve: qué color, dónde está y qué hace.
# ======================================================================
CALMA = {}                                # clave -> cuánto más lento va
_CQ = {n: _tono(h) for n, h in (x.split(":") for x in """dorado:ffae00 ámbar:ff8a00 naranjo:ff6400 coral:ff4030 rojo:ff0c0c durazno:ff8a48 frambuesa:ff0058 fucsia:ff0098
rosado:ff3c90 magenta:e400ff morado:9400ff violeta:5c1cff azul:0030ff cobalto:0068ff celeste:20a8ff agua:00e0ff turquesa:00ffc8 menta:38ff9c verde:00ff48 lima:a4ff00""".split())}
_CQ.update({"luz de velador": (255, 147, 44), "luz cálida": (255, 169, 87), "luz clara": (255, 209, 163), "luz de día": (255, 236, 224)})
_ES_LUZ = ("luz de velador", "luz cálida", "luz clara", "luz de día")
_CER = (1.0, .5, 0.0, 0.0, .5, 1.0)      # qué tan cerca de la puerta está cada foco


def cq_cerca(c, k, s):                   # cerca un color firme; el fondo respira otro
    return _lv(_mx(c(1), c(0), suave(_CER[k] * 1.6)), 1 - (.09 * _on(s, 26) if _CER[k] < 1 else 0))


def cq_util(c, k, s):                    # cuatro focos de luz firme y el fondo de color, que cambia apenas
    return c(0) if _CER[k] > 0 else _mx(c(1), c(2), suave(_on(s, 64, .12 * _lado(k))))


def cq_pantalla(c, k, s):                # fondo fuerte detrás de la pantalla, los lados más bajos
    return _lv(_mx(c(0), c(1), suave(_on(s, 70, .2 * _lado(k)))), (.93, .8, .7)[int(2 - _FONDO[k])] if k < 6 else 1)


def cq_lados(c, k, s):                   # un color a cada lado; la línea del medio se corre de a poco
    x = 2.5 + 1.6 * math.sin(s * 2 * math.pi / 75)
    return _mx(c(0), c(1), suave((k - x) / 2.2 + .5))


def cq_marea(c, k, s):                   # un color avanza desde el fondo y se devuelve
    return _mx(c(0), c(1), suave(_FONDO[k] / 2 * 1.05 + .85 * _on(s + 12, 80) - .25))


def cq_vuelta(c, k, s):                  # los colores dan la vuelta a la pieza
    return _fila(c, k * len(_CV3) / 6 + s / 24)


def cq_deriva(c, k, s):                  # cada foco flota entre los tres, a su ritmo
    return _fila(c, 3 * _ru(k, s / 34) + s / 70)


def cq_cambia(c, k, s):                  # toda la pieza pasa de un color al siguiente; el fondo llega primero
    return _fila(c, s / 32 + _FONDO[k] * .16)


def cq_tonos(c, k, s):                   # un color con sus tonos vecinos
    return _mx(c(1), _mx(c(0), c(2), _ru(k + 3, s / 24)), .75 * _on(s, 48, k * .17))


_CV3 = (0, 1, 2)
_CM = {"cerca": (cq_cerca, "{A} cerca y {b} al fondo, que respira muy lento"), "util": (cq_util, "{A} en cuatro focos para ver bien; al fondo, {b} que pasa a {c}"),
       "pantalla": (cq_pantalla, "{A} detrás de la pantalla, y en más de un minuto pasa a {b}"), "lados": (cq_lados, "{A} a un lado y {b} al otro; la línea se corre muy lento"),
       "marea": (cq_marea, "{B} llega desde el fondo sobre {a}, y se devuelve"), "vuelta": (cq_vuelta, "{A}, {b} y {c} dan la vuelta por la pieza en más de un minuto"),
       "deriva": (cq_deriva, "Cada foco flota entre {a}, {b} y {c}"), "cambia": (cq_cambia, "Toda la pieza pasa de {a} a {b} y a {c}, medio minuto en cada uno"),
       "tonos": (cq_tonos, "{B} que va y viene entre sus tonos vecinos")}
GRUPOS_COMODAS, SUB_COMODAS = [], {}


def _comoda(grupo, nom, mov, cols, clave=None):
    clave = clave or "q_" + re.sub(r"[^a-z0-9]+", "_", nom.lower().translate(str.maketrans("áéíóúüñ", "aeiouun")))
    if clave in EFECTOS:
        return
    pal = [_CQ[x] for x in cols]
    d = {x: cols[j % len(cols)] for j, x in enumerate("abc")}
    d.update({x.upper(): v[0].upper() + v[1:] for x, v in list(d.items())})
    AJUSTE_REC[clave] = (100, 100)
    if mov == "=":
        k6 = pal if len(pal) == 6 else pal + pal[::-1]
        u = list(dict.fromkeys(cols))
        EFECTOS[clave] = (nom, "", grupo, "Quieta. " + (f"{d['A']} cerca, {cols[1]} al medio y {cols[2]} al fondo" if len(cols) == 3 and len(u) == 3 else (u[0][0].upper() + u[0][1:]) + " con " + u[1] if len(u) == 2 else "Un solo color, parejo"),
                          k6, hacer_fijo("012345", k6), 0.3, False)
        COREO_DE[clave] = ["012345", 0, 0, [list(x) for x in k6]]
        FIJOS.add(clave)
        return
    if mov.startswith("duerme"):
        n = int(mov[6:])
        e, txt = _Escena(_duerme(n), pal), f"Baja sola durante {n} minutos, de {cols[0]} a {cols[2]}, hasta apagarse"
        DURACION[clave] = n * 60
        BAJOS_500.add(clave)
    else:
        e, txt = _Variante(_CM[mov][0], pal), _CM[mov][1].format(**d)
        if set(cols) & set(_ES_LUZ):
            CON_BLANCO.add(clave)
        else:
            e.viva = max(e.viva, 0)
    EFECTOS[clave] = (nom, "", grupo, txt.replace(" y índigo", " e índigo"), pal, e, 0.1, False)


def _grupo_comodo(nom, sub):
    GRUPOS_COMODAS.append(nom)
    SUB_COMODAS[nom] = sub
    return nom


def _armar_comodas():                    # adentro de una función para no pisar nombres de los demás efectos
    _may = lambda t: t[0].upper() + t[1:]
    _g = _grupo_comodo("Parte por estas", "Las más cómodas, una para cada momento")
    for _l in """Noche tranquila en la pieza|cerca|ámbar violeta
Teléfono sin cansar los ojos|cerca|luz de velador azul
Serie en azul|pantalla|cobalto violeta
Estudiar con buena luz|util|luz clara cobalto turquesa
Pieza dorada|tonos|ámbar dorado naranjo
Rojo y azul de noche|lados|rojo azul
Atardecer que no se acaba|deriva|naranjo frambuesa dorado
Mar de noche en calma|marea|azul turquesa
Morado para relajarse|tonos|magenta morado violeta
Selva en silencio|deriva|verde turquesa lima
Conversar hasta tarde|cerca|luz cálida frambuesa
Quedarse dormido en media hora|duerme30|ámbar coral rojo""".splitlines():
        _n, _m, _c = _l.split("|")
        _cs, _r = [], _c
        while _r:
            _q = next((x for x in _ES_LUZ if _r.startswith(x)), _r.split(" ")[0])
            _cs.append(_q)
            _r = _r[len(_q):].strip()
        _comoda(_g, _n, _m, _cs)
    _VEC = {"dorado": "ámbar lima", "ámbar": "dorado naranjo", "naranjo": "ámbar coral", "coral": "naranjo rojo", "rojo": "coral frambuesa", "frambuesa": "rojo fucsia", "fucsia": "frambuesa magenta",
            "rosado": "fucsia coral", "magenta": "fucsia morado", "morado": "magenta violeta", "violeta": "morado azul", "azul": "violeta cobalto", "cobalto": "azul celeste", "celeste": "cobalto agua",
            "agua": "celeste turquesa", "turquesa": "agua menta", "menta": "turquesa verde", "verde": "menta lima", "lima": "verde dorado", "durazno": "ámbar rosado"}
    _FRIOS = "morado violeta azul cobalto celeste turquesa verde magenta fucsia frambuesa rojo coral".split()
    _g = _grupo_comodo("Teléfono en la cama", "Luz suave cerca, color al fondo, y nada que salte a la vista")
    for _b, _w in (("luz de velador", "Velador"), ("luz cálida", "Luz cálida")):
        for _c in _FRIOS:
            _comoda(_g, f"{_w} y fondo {_c}", "cerca", [_b, _c])
    for _a, _b in ("ámbar morado", "ámbar azul", "ámbar turquesa", "ámbar frambuesa", "naranjo violeta", "naranjo cobalto", "dorado azul", "dorado fucsia", "durazno violeta", "durazno celeste", "coral azul", "coral morado") and \
            [x.split() for x in ("ámbar morado", "ámbar azul", "ámbar turquesa", "ámbar frambuesa", "naranjo violeta", "naranjo cobalto", "dorado azul", "dorado fucsia", "durazno violeta", "durazno celeste", "coral azul", "coral morado")]:
        _comoda(_g, f"{_may(_a)} cerca, {_b} al fondo", "cerca", [_a, _b])
    _g = _grupo_comodo("Series y videos", "El color va detrás de la pantalla y cambia sin distraer")
    for _c, _d in (x.split() for x in """azul violeta|violeta magenta|morado frambuesa|cobalto turquesa|rojo frambuesa|frambuesa morado|naranjo coral|ámbar naranjo|turquesa cobalto|verde turquesa|celeste cobalto|magenta fucsia
coral fucsia|rojo azul|azul rojo|naranjo azul|turquesa morado|verde azul|dorado coral|fucsia azul""".replace("\n", "|").split("|")):
        _comoda(_g, f"Pantalla con {_c} y {_d}", "pantalla", [_c, _d])
    for _c, _d in (x.split() for x in "azul rojo|violeta ámbar|cobalto naranjo|turquesa coral|morado dorado|verde violeta|fucsia celeste|rojo violeta|magenta agua|azul verde".split("|")):
        _comoda(_g, f"Cine quieto, {_c} y {_d}", "=", [_d, _c, _c])
    _g = _grupo_comodo("Estudiar y computador", "Luz blanca potente para ver, y un fondo de color que acompaña")
    for _b, _w in (("luz clara", "Luz clara"), ("luz de día", "Luz de día"), ("luz cálida", "Luz de escritorio")):
        for _c in "cobalto turquesa verde violeta morado coral dorado frambuesa".split():
            _comoda(_g, f"{_w} con {_c} al fondo", "util", [_b, _c, _VEC[_c].split()[1]])
    for _b, _w in (("luz de día", "Toda la luz de día"), ("luz clara", "Toda la luz clara"), ("luz cálida", "Toda la luz cálida"), ("luz de velador", "Toda la luz de velador")):
        _comoda(_g, _w, "=", [_b] * 3)
    _g = _grupo_comodo("Un color con sus tonos", "Toda la pieza en la misma familia, que respira sin cambiar de color")
    for _c, _v in _VEC.items():
        _a, _b = _v.split()
        _comoda(_g, f"Todo en {_c}", "tonos", [_a, _c, _b])
    for _c, _v in _VEC.items():
        _a, _b = _v.split()
        _comoda(_g, f"{_may(_c)} quieto con {_a}", "=", [_c, _c, _a])
    _g = _grupo_comodo("Dos que combinan", "Un color a cada lado, o uno que llega como la marea")
    for _j, (_a, _b) in enumerate(x.split() for x in """dorado azul|dorado morado|dorado turquesa|ámbar fucsia|ámbar cobalto|naranjo azul|naranjo violeta|naranjo rosado|coral celeste|coral dorado|coral morado|rojo azul|rojo ámbar|rojo violeta|fucsia azul
fucsia naranjo|morado azul|morado rosado|morado turquesa|violeta celeste|turquesa azul|turquesa verde|verde azul|menta violeta|celeste rosado|lima turquesa|agua dorado|verde dorado|azul celeste|rosado durazno|magenta cobalto|frambuesa ámbar""".replace("\n", "|").split("|")):
        _comoda(_g, f"{_may(_a)} a un lado, {_b} al otro", "lados", [_a, _b])
        _comoda(_g, f"Marea {_b} sobre {_a}" if _j % 2 else f"Marea {_a} sobre {_b}", "marea", [_a, _b] if _j % 2 else [_b, _a])
    _g = _grupo_comodo("Para relajarse", "Tres colores que se pasean tan lento que casi no se nota")
    _TRES = """dorado coral morado|ámbar frambuesa violeta|naranjo rosado morado|rojo fucsia violeta|rojo morado azul|coral rosado dorado|fucsia violeta cobalto|magenta violeta celeste|morado azul turquesa|azul turquesa verde|cobalto agua menta
verde turquesa celeste|lima verde turquesa|turquesa cobalto violeta|menta celeste violeta|dorado naranjo rojo|ámbar coral fucsia|celeste violeta rosado|azul magenta coral|turquesa verde dorado""".replace("\n", "|").split("|")
    for _j, _l in enumerate(_TRES):
        _a, _b, _c = _l.split()
        _comoda(_g, f"{_may(_a)}, {_b} y {_c} flotando", "deriva", [_a, _b, _c])
        _comoda(_g, f"{_may(_a)}, {_b} y {_c} dando la vuelta" if _j % 2 else f"De {_a} a {_b} y a {_c}", "vuelta" if _j % 2 else "cambia", [_a, _b, _c])
    _g = _grupo_comodo("Quedarse dormido", "Bajan solas, sin que tengas que pararte a apagar")
    for _n in (10, 20, 30, 45, 60):
        for _c in "ámbar rojo morado azul turquesa rosado".split():
            _v = {"ámbar": "naranjo rojo", "rojo": "coral rojo", "morado": "frambuesa rojo", "azul": "violeta azul", "turquesa": "cobalto azul", "rosado": "coral rojo"}[_c].split()
            _comoda(_g, f"Dormir en {_n} minutos, {_c}", f"duerme{_n}", [_c, *_v])
    # Las de antes también bajan la velocidad, menos las hechas para la energía
    _CON_ENERGIA = {GRUPO_NOVA[x] for x in ("Locas", "Gamer", "Música", "Amigos")} | {"Juegos y duelos", "Entrenar juntos", "Concierto"}
    for _k, _v in EFECTOS.items():
        if _k[:2] in ("x_", "n_") and _k not in FIJOS and _k not in DURACION and _v[2] not in _CON_ENERGIA:
            CALMA[_k] = .4 if _k[0] == "x" else .6


_armar_comodas()


# MOMENTOS-INI
# ======================================================================
#  MOMENTOS: lo que se ve en la página.  5 pestañas, y en cada una lo que uno está haciendo.  Con la luz blanca propia
#  de los focos donde hace falta ver, que alumbra mucho más que el color.
# ======================================================================
def cq_capas(c, k, s):                   # un color por fila; se van corriendo de cerca al fondo
    return _fila(c, _FONDO[k] - s / 45)


def cq_cruce(c, k, s):                   # focos alternados que se van cambiando de color
    return _mx(c(0), c(1), suave(_on(s, 50, .5 * (k % 2)) * 1.3 - .15))


def cq_vela(c, k, s):                    # llama: la fuerza tiembla apenas, distinta en cada foco
    v = .5 + .25 * math.sin(s * 1.7 + k * 2.1) + .25 * math.sin(s * 2.9 + k * 4.7)
    return _lv(_mx(c(0), c(1), .65 * _ru(k, s / 9)), .9 + .1 * v)


def cq_alumbra(c, k, s):                 # cuatro focos de luz firme y dos de color: para ver de verdad
    return c(0) if _CER[k] > 0 else _lv(_mx(c(1), c(2), suave(_on(s, 80, .2 * _lado(k)))), 1)


_CM.update(capas=(cq_capas, "{A}, {b} y {c}, una fila cada uno, que se corren muy lento"), cruce=(cq_cruce, "{A} y {b} alternados, que se van cambiando de lugar"),
           vela=(cq_vela, "{A} y {b} que tiemblan apenas, como una vela"), alumbra=(cq_alumbra, "{A} en cuatro focos para ver bien; al fondo, {b} y {c}"))
_LUZ_CORTA = {"V": "luz de velador", "C": "luz cálida", "L": "luz clara", "D": "luz de día"}
MOMENTOS = {}
_LISTA_MOMENTOS = """
## Día
# Despertar | sol | La pieza se aclara contigo
Buenos días|alumbra|L dorado durazno
Abrir las cortinas|=|D L C
Sol en la ventana|cerca|C dorado
Café en la cama|cerca|C coral
Mañana celeste|alumbra|D celeste agua
Cinco minutos más|cerca|V durazno
Sol y jugo de naranja|cruce|dorado naranjo
Mañana de domingo|alumbra|C rosado durazno
# Estudiar | libro | Luz clara para leer, sin sueño
Estudiar con energía|alumbra|D turquesa celeste
Estudiar tranquilo|alumbra|L azul violeta
Última materia|alumbra|L coral dorado
Leer apuntes|alumbra|L verde turquesa
Repaso de noche|alumbra|C cobalto azul
Todo blanco y parejo|=|D D D
Concentrado|alumbra|D azul cobalto
Escribir a mano|=|L L C
# Computador | compu | Ves el teclado y la pantalla no cansa
Compu de día|alumbra|L cobalto celeste
Compu de tarde|alumbra|C naranjo coral
Compu de noche|cerca|V azul
Trabajar con foco|alumbra|D violeta azul
Videollamada|=|D L L
Editar fotos|=|L L L
Compu y música|cerca|C morado
Compu con verde|alumbra|L verde menta
# Ver tele | tele | El color detrás, sin reflejos molestos
Tele de día|alumbra|C cobalto azul
Tele y frazada|cerca|V naranjo
Maratón de series|marea|azul fucsia
Ver una peli|=|frambuesa azul cobalto
Tele con amigos|cruce|coral azul
Ver fútbol|alumbra|L verde lima
Noticias y café|cerca|C turquesa
Dibujos animados|capas|dorado coral celeste
# En la pieza | casa | Para hacer tus cosas
Día normal|alumbra|C celeste turquesa
Ordenar la pieza|alumbra|D lima verde
Vestirse|=|D D L
Arreglarse al espejo|=|L D L
Escuchar algo|deriva|turquesa celeste verde
Hacer ejercicio|alumbra|D naranjo rojo
Planchar y doblar|alumbra|L rosado coral
Pieza con vida|capas|dorado turquesa coral
# Grabar | camara | Cara pareja y un fondo bonito
Video a cara limpia|=|D D D
Espejo y outfit|=|L D L
Fondo de playa|alumbra|D turquesa celeste
Fondo de atardecer|alumbra|L naranjo fucsia
Reel de noche|alumbra|C azul fucsia
Contraluz azul y rojo|cerca|L azul
# Tranquilo | taza | Sin hacer nada
Siesta|cerca|V violeta
Tarde nublada|alumbra|C cobalto celeste
Regar las plantas|deriva|verde lima turquesa
Té caliente|vela|ámbar dorado
Mirar el techo|marea|celeste turquesa
Pensar un rato|tonos|azul cobalto celeste
Descansar los ojos|cerca|V verde
Lluvia afuera|cruce|cobalto celeste
## Atardecer
# Llegar a casa | llave | Dejar el día atrás
Ya llegué|cerca|C coral
Sacarse los zapatos|cerca|V frambuesa
Soltar el día|capas|dorado coral morado
Ducha y pijama|alumbra|C agua celeste
Poner música|deriva|naranjo fucsia dorado
Comer en la pieza|alumbra|C ámbar naranjo
# Sol bajando | atardecer | Los colores del cielo a esa hora
Sol en el agua|marea|naranjo azul
Cielo rosado|deriva|rosado coral durazno
Últimos rayos|capas|dorado naranjo frambuesa
Cielo en llamas|tonos|naranjo coral rojo
Arrebol|deriva|coral rosado violeta
Hora azul|marea|rosado cobalto
Sol entre edificios|lados|ámbar cobalto
Atardecer en la arena|cambia|dorado durazno coral
Cordillera rosada|capas|durazno rosado violeta
Cielo de verano|deriva|dorado rosado celeste
# Playa | ola | Como si la ventana diera al mar
Toalla y arena|cerca|dorado turquesa
Mar tibio|deriva|turquesa agua celeste
Fogata en la playa|vela|naranjo rojo
Palmeras|lados|lima naranjo
Barco a lo lejos|marea|agua coral
Helado en la costanera|capas|rosado menta dorado
Laguna al atardecer|marea|turquesa naranjo
Después del mar|cerca|C turquesa
# Mis playas | palma | Una luz por cada lugar
Punta Cana|=|turquesa celeste dorado
Bávaro en la mañana|alumbra|L turquesa agua
Outer Banks|capas|dorado durazno cobalto
Río desde el agua|lados|naranjo violeta
Ipanema a las siete|deriva|dorado rosado violeta
Florianópolis|capas|lima turquesa cobalto
Camboriú de noche|cruce|azul fucsia
Bocas del Toro|marea|verde turquesa
Beach club|deriva|coral dorado turquesa
Volver bronceado|cerca|ámbar coral
# Conversar | taza | Para estar sin mirar la hora
Tomar once|alumbra|C naranjo ámbar
Copa en la mano|cerca|ámbar frambuesa
Sobremesa|vela|dorado naranjo
Reírse fuerte|capas|coral dorado fucsia
Ponerse al día|cerca|C morado
Visita en la pieza|alumbra|C fucsia morado
## Noche
# Teléfono en la cama | telefono | Luz cerca y nada que encandile
Celu y velador|cerca|V violeta
Videos en la cama|cerca|V cobalto
Chatear tarde|cerca|ámbar fucsia
Audios largos|cerca|V turquesa
Última mirada al celu|cerca|naranjo rojo
Celu sin azul|tonos|ámbar naranjo coral
# Ver una serie | tele | La pieza acompaña a la pantalla
Serie de misterio|marea|violeta turquesa
Serie de acción|lados|rojo cobalto
Película de terror|=|rojo rojo violeta
Comedia|cruce|ámbar fucsia
Ciencia ficción|marea|agua morado
Documental del mar|deriva|azul cobalto turquesa
Capítulo final|marea|frambuesa morado
Peli romántica|cerca|coral frambuesa
# Leer | libro | Luz cálida sobre la página
Una novela|cerca|V coral
Leer bajo las sábanas|cerca|V azul
Cómic|alumbra|C violeta fucsia
Poesía|cerca|V morado
Un capítulo más|alumbra|C frambuesa coral
Leer con lluvia|cerca|C cobalto
# Relajarse | hoja | Todo baja de velocidad
Mar de noche|marea|cobalto turquesa
Cielo estrellado en calma|tonos|violeta azul cobalto
Aurora en el techo|deriva|verde turquesa violeta
Bosque de noche|deriva|verde turquesa azul
Música suave|deriva|morado fucsia azul
Respirar|tonos|violeta morado magenta
Brasas|vela|rojo naranjo
Luna llena|cerca|celeste azul
Terciopelo|capas|frambuesa morado violeta
Noche de neón lento|cruce|fucsia azul
# Noche de playa | palma | La última canción del verano
Final de la canción|deriva|violeta fucsia azul
Reggaetón suave|capas|morado fucsia cobalto
Parlante en la arena|marea|azul naranjo
Pies en el agua|marea|turquesa violeta
Luces del malecón|cruce|ámbar turquesa
Camino a la casa|cambia|fucsia morado azul
Nos quedamos hasta tarde|vela|naranjo fucsia
Luna en el mar|cerca|celeste cobalto
# Dormir | luna | Se apagan solas
Quedarse dormido en quince minutos|duerme15|ámbar coral rojo
Dormir con la luna|duerme20|celeste azul violeta
Dormir con brasas|duerme30|naranjo rojo rojo
Dormir con el mar|duerme45|turquesa cobalto azul
Dormir con lavanda|duerme30|rosado morado violeta
Dormir lento, una hora|duerme60|ámbar naranjo rojo
## Pololeo
# Regalonear | corazon | Muy juntos y sin apuro
Acurrucados|cerca|ámbar frambuesa
Bajo la frazada|vela|dorado coral
No te vayas|tonos|frambuesa fucsia morado
Cabeza en tu hombro|cerca|V rosado
Domingo los dos|cerca|C durazno
Piel con piel|tonos|coral rojo frambuesa
Quedarnos así|marea|rosado violeta
Abrazo largo|cambia|coral frambuesa morado
Cosquillas|cruce|coral dorado
Tu calor|vela|rojo ámbar
# Peli juntos | tele | Una pantalla para dos
Cabritas y peli|cerca|V rojo
Peli de los dos|marea|azul frambuesa
Serie que vemos juntos|cerca|ámbar azul
Elige tú|lados|coral cobalto
Nos quedamos dormidos|duerme45|coral frambuesa morado
Peli con manta|cerca|V morado
# Conversar de noche | taza | De esas que duran hasta tarde
Cuéntame todo|cerca|C frambuesa
Dos copas|cerca|ámbar rojo
Secretos|marea|morado azul
Planes de viaje|deriva|turquesa dorado coral
Reírnos en la cama|cruce|fucsia ámbar
Hacer las paces|cambia|azul violeta rosado
# Cita en casa | vela | Cuando es una noche especial
Cena con velas|vela|dorado naranjo
Brindis de los dos|cerca|dorado frambuesa
Bailar pegados|deriva|rojo fucsia morado
Aniversario en la pieza|capas|dorado coral frambuesa
Vino tinto para dos|tonos|rojo frambuesa fucsia
Postre|capas|rosado coral dorado
Noche importante|cerca|C rojo
Te estaba esperando|marea|rojo violeta
# Los dos | dos | Un color cada uno
Tú azul, yo rojo|lados|azul rojo
Tú mar, yo fuego|lados|turquesa naranjo
Tú noche, yo día|lados|violeta dorado
Tú y yo mezclados|cruce|cobalto coral
Siempre juntos|deriva|azul morado rojo
Lado a lado|lados|verde morado
Compañeros de vida|cruce|turquesa ámbar
El uno para el otro|marea|naranjo cobalto
## Gamer
# Azul y rojo | control | Los dos de siempre, tranquilos
Azul y rojo de frente|lados|azul rojo
Fondo rojo, frente azul|=|azul azul rojo
Fondo azul, frente rojo|=|rojo rojo azul
Filas azul y rojo|=|azul rojo azul
Marea roja|marea|azul rojo
Marea azul|marea|rojo azul
Azul y rojo alternados|cruce|azul rojo
De azul a rojo|cambia|azul morado rojo
Azul, violeta y rojo|capas|azul violeta rojo
Violeta al medio|=|azul violeta rojo
Cobalto y carmín|lados|cobalto frambuesa
Rojo que respira|cerca|azul rojo
# Jugar tranquilo | control | Acompaña la partida sin distraer
Partida larga|deriva|azul violeta rojo
Mundo abierto|deriva|azul cobalto violeta
Juego de terror|marea|rojo violeta
Juego de autos|cruce|rojo cobalto
Jugar hasta tarde|cerca|violeta rojo
Cooperativo|lados|cobalto rojo
Pausa|tonos|violeta azul cobalto
Pantalla de inicio|capas|azul morado frambuesa
# Escritorio gamer | compu | Ves el teclado, y el fondo se luce
Teclado a la vista|cerca|C azul
Setup rojo|cerca|C rojo
Setup azul y rojo|alumbra|L azul rojo
Streaming|alumbra|D violeta azul
Armar el compu|alumbra|D rojo azul
Setup violeta|cerca|C violeta
# Modo noche | luna | Rojo y azul hondos, para la pieza oscura
Nave en reposo|tonos|violeta azul cobalto
Base secreta|=|azul azul violeta
Modo sigilo|tonos|frambuesa rojo coral
Luces de neón bajas|marea|azul magenta
Fin de la partida|duerme20|rojo morado azul
Cabina|cerca|azul violeta
""".strip().splitlines()
# además, los de antes que calzan con cada momento
_MAS_DE_MOMENTO = {"Estudiar": "Estudiar y computador", "Ver una serie": "Series y videos", "Teléfono en la cama": None, "Tranquilo": "Un color con sus tonos", "Relajarse": "Para relajarse", "Dormir": "Quedarse dormido",
                   "Sol bajando": "Al atardecer", "Los dos": "Dos que combinan", "Playa": "Playa con estilo", "Regalonear": "Regalonear", "En la pieza": "Para el día a día", "Cita en casa": "Cena para dos", "Conversar de noche": "Promesas"}
GRUPOS_MOMENTOS, SUB_MOMENTOS = [], {}


def _armar_momentos():
    tab = g = None
    for l in _LISTA_MOMENTOS:
        if l.startswith("## "):
            tab = MOMENTOS.setdefault(l[3:], [])
        elif l.startswith("# "):
            g, ico, sub = [x.strip() for x in l[2:].split("|")]
            tab.append([g, ico, sub, []])
            grupo = g if g not in GRUPOS_COMODAS and not any(v[2] == g for v in EFECTOS.values()) else g + " ·"
            GRUPOS_MOMENTOS.append(grupo)
            SUB_MOMENTOS[grupo] = sub
        else:
            nom, mov, cs = l.split("|")
            clave = "mo_" + re.sub(r"[^a-z0-9]+", "_", nom.lower().translate(str.maketrans("áéíóúüñ", "aeiouun")))
            assert clave not in EFECTOS, nom
            _comoda(grupo, nom, mov, [_LUZ_CORTA.get(x, x) for x in cs.split()], clave=clave)
            tab[-1][3].append(clave)
    for ms in MOMENTOS.values():
        for m in ms:
            if _MAS_DE_MOMENTO.get(m[0]):
                m[3] += [k for k, v in EFECTOS.items() if v[2] == _MAS_DE_MOMENTO[m[0]] and not v[7] and k not in m[3]]


_armar_momentos()
# MOMENTOS-FIN


MOVS_MIO += list(CLASE_VIVA)


# ======================================================================
#  DJ QUE ENTIENDE LA CANCIÓN
#  1) Tipo de música: dobla los golpes sobre un compás de 16 pasos y los compara con ritmos conocidos.
#  2) Partes: compara el volumen, el bajo y los golpes de ahora con los del resto de la canción -> estrofa, subida, coro, pausa.
#  3) Canción nueva: hubo un silencio o cambió el tempo -> colores nuevos.  El coro vuelve siempre con sus mismos colores.
#  4) Los golpes de verdad (bombo, caja, platillos) y la melodía tocan focos encima del dibujo.
# ======================================================================
_x16 = lambda txt: [1.0 if c == "x" else .4 if c == "o" else 0.0 for c in txt]
RITMOS = {   # nombre: (graves, medios)
    "Reggaetón": (_x16("x...x...x...x..."), _x16("...x..x....x..x.")),
    "Electrónica": (_x16("x...x...x...x..."), _x16("..o.x.o...o.x.o.")),
    "Pop y rock": (_x16("x.......x.o....."), _x16("....x.......x...")),
    "Trap": (_x16("x.....x...x....."), _x16("........x.......")),
    "Cumbia": (_x16("x.....x.x.....x."), _x16("x.xxx.xxx.xxx.xx")),
}
# alegría, energía, colores de la estrofa, colores del coro.  Siempre varios colores que pelean entre ellos, nunca uno solo.
_PAL_CANCION = [(a, e, _P(v), _P(c)) for a, e, v, c in (
    (.2, .2, "3848e0 8038d0 20a0d8 e06890", "6040ff ff5890 30c8f0 ffa070"), (.3, .1, "28509c 7048c0 d87890 40b0c0", "4070ff c060ff ff90a0 60e0e0"),
    (.8, .15, "ff8890 ffb070 b080f0 70c8d8", "ff6088 ffa848 a868ff 50d8d0"), (.6, .2, "ff7060 9058e0 ffb868 4890e0", "ff4878 ffb040 7850ff 40c0ff"),
    (.2, .55, "d82060 3038c8 ff7030 20a0c0", "ff2060 4040ff ff9030 30e0e0"), (.4, .5, "a030e0 2070e8 ff5080 20c8b0", "e030ff 2890ff ff5060 40ffc0"),
    (.8, .5, "ff6050 20b8b0 ffb030 a050e0", "ff4070 20e0c0 ffc020 8050ff"), (.65, .6, "ff4890 ffa030 3090ff 30d0a0", "ff30a0 ffb010 20a0ff 40f080"),
    (.15, .9, "e01030 4020d0 ff6010 c020a0", "ff1030 3030ff ff8010 ff20c0"), (.4, .9, "c020e0 1060ff ff2070 10c0e0", "ff10d0 1080ff ff4030 10f0f0"),
    (.6, .9, "ff2080 2060ff ffa010 20d0b0", "ff1090 10b0ff ffc000 50ff60"), (.85, .85, "ff5020 ff20a0 ffc020 20b0f0", "ff3030 ff30c0 ffd000 10d0ff"))]
_FIGURAS = {   # parte tranquila y coro de cada tipo; mismos pasos que los estilos de club
    "Reggaetón": (["25a . . 1b . . 6b . 25a . . 3c . . 4c .", "25a . . 6b . . 1b . 25a . . 4c . . 16c ."],
                  ["25a/34c . . 16b . . 34b . 25a/16c . . 34b . . 16b .", "14a/36c . . 25b . . 25d . 36a/14c . . 25b . . 25d .",
                   "123a/456c . . 25b . . 16b . 456a/123c . . 25b . . 34b .", "25a . . 16b . . 34b . 135a . . 246b . 1w 4w 6w"]),
    "Electrónica": (["14a . 36b .", "25a . 14b .", "36a . 25b .", "14a 2c 36b 5c"],
                    ["135a 46b 246c 13b", "135a 46b 246c 13b", "14a/25c 36b 25a/36c 14b", "123a 456b 123c 1w 456d 5w 123a 3w"]),
    "Pop y rock": (["25a . 16b . 25a 3c 16b .", "25a . 34b . 25a 1c 34b ."],
                   ["25a/34c . 16b/34d . 25a/34c 25a 16b/34d .", "135a . 246b . 135a 135c 246b .", "123a . 456b . 123c 123a 456d .", "135a . 246b . 14c 25c 36c 14w"]),
    "Trap": (["25a . . . . . 3c . 16b . . . . . 4c .", "25a . . . . . 1c . 34b . . . . . 6c ."],
             ["123456a . . 3c . . 25c . 16b/34d . . 2c . 5c 2c 5c", "135a . . 2c . . 135a . 246b . . . 1w 3w 5w 6w"]),
    "Cumbia": (["25a . 1b 6b 34a . 1b 6b", "25a . 6c 1c 34a . 6c 1c"], ["25a/16c . 34b 34b 16a/34c . 25b 25b", "135a . 2b 4b 246a . 3b 5b"]),
}
_FIGURAS["Movida"] = (_FIGURAS["Pop y rock"][0], _FIGURAS["Electrónica"][1])


class _Maestro(_Club):
    def __init__(self):
        super().__init__(["."], None, .3, 1.15)

    def _partir(self):
        super()._partir()
        self.votos, self.genero, self.parte, self.cancion = {}, "", "", 0
        self.hist, self.t_hist, self.t_parte, self.silencio = [], 0.0, 0.0, 0.0
        self.P_cancion, self.t_cancion, self.figura, self.pal = 0.0, time.time(), 0, _PAL_CANCION[3]
        self.nota, self.foco_voz, self.col_voz, self.b_voz, self.nivel, self.corrido = -1, 2.5, NEGRO, 0.0, .5, [0, 0]
        self.tension, self.v_mudo, self.corre, self.pide = 0.0, 1.0, 0, [0, 0]

    def c(self, j):
        return getattr(self, "pal", _PAL_CANCION[3])[3 if getattr(self, "parte", "") == "Coro" else 2][int(j) % 4]

    # --- entender ---
    def _nueva(self, o, ahora):
        al, en = o.vibra()
        cerca = sorted(_PAL_CANCION, key=lambda p: (p[0] - al) ** 2 + .8 * (p[1] - en) ** 2 + (9 if p is self.pal else 0))
        self.pal, self.cancion = random.choice(cerca[:3]), self.cancion + 1
        self.votos, self.genero, self.parte, self.hist, self.t_cancion, self.P_cancion = {}, "", "", [], ahora, o.P
        self.tension = 0.0

    def _ritmo(self, o):
        """Los golpes de los últimos compases, doblados en uno de 16 pasos, contra cada ritmo conocido."""
        if not hasattr(o, "env_t"):
            return
        np = o.np
        ok = o.env_t > 0
        if ok.sum() < 250 or not o.P:
            return
        x = (o.env_t[ok] - .012 - o.t_ult) / o.P * 4 + 4 * (o.beat_n % 4)
        cual, peso = np.round(x).astype(int) % 16, np.exp(-((x - np.round(x)) / .3) ** 2)
        E = o.env[ok]
        E = np.minimum(E, np.percentile(E, 98, axis=0) + 1e-9)
        E = E / (E.mean(0) + 1e-9)
        cuenta = np.bincount(cual, weights=peso, minlength=16) + 1e-9
        G = np.bincount(cual, weights=peso * E[:, :2].mean(1), minlength=16) / cuenta
        M = np.bincount(cual, weights=peso * E[:, 2:5].mean(1), minlength=16) / cuenta
        zn = lambda v: (np.asarray(v) - np.mean(v)) / (np.std(v) + 1e-9)
        G, M = zn(G), zn(M)
        puntos = {}
        for nom, (g, m) in RITMOS.items():
            # lo medio también escucha el bombo (el chasquido), por eso se mira junto
            mm = zn(np.asarray(m) + .55 * np.asarray(g))
            puntos[nom] = max((.35 * float((G * np.roll(zn(g), rot)).mean()) + .65 * float((M * np.roll(mm, rot)).mean()), rot // 4) for rot in (0, 4, 8, 12))
        for nom, (p, rot) in puntos.items():
            v = self.votos.get(nom, 0.0)
            self.votos[nom] = v + .3 * (p * (.8 if nom == "Cumbia" else 1) - v)
        orden = sorted(self.votos, key=self.votos.get, reverse=True)
        a, b = self.votos[orden[0]], self.votos[orden[1]]
        if a > .6 and (a - b > .05 or orden[0] == self.genero):
            self.genero = orden[0]
        elif a < .5 and ahora_(self.t_cancion) > 14:
            self.genero = "Movida"                 # hay ritmo, pero no se parece tanto a ninguno: mejor no inventar
        self.corrido = [puntos[orden[0]][1], self.corrido[1] + 1 if puntos[orden[0]][1] == self.corrido[0] else 1]

    def _partes(self, o, ahora):
        """Cuatro veces por segundo: en qué parte de la canción vamos."""
        # silencio = mucho más bajo que lo normal de ESTA canción; para volver tiene que subir harto sobre ese silencio
        if self.parte == "Pausa" or not self.cancion:
            self.v_mudo = min(self.v_mudo * 1.004, max(o.vol, 1e-5))
            suena = o.vol > 1.7 * self.v_mudo and o.vol > .0004 or o.confianza > .5 and o.vol > 1.4 * self.v_mudo
        else:
            medio = sorted(x[0] for x in self.hist)[len(self.hist) // 2] if self.hist else -20
            suena = o.vol > .0004 and math.log(max(1e-5, o.vol)) > medio - .9
            self.v_mudo = max(o.vol, 1e-5)
        self.silencio = 0.0 if suena else self.silencio + .25
        callada = self.parte == "Pausa"
        if self.silencio >= 1.5:
            self.parte = "Pausa"
        if suena and (callada or not self.cancion or (o.confianza > .75 and self.P_cancion and min(abs(o.P / self.P_cancion / m - 1) for m in (.5, 1, 2)) > .07)):
            self._nueva(o, ahora)
        if not suena:
            return
        if not self.P_cancion and o.confianza > .4:
            self.P_cancion = o.P
        fuerza = math.log(max(1e-5, o.vol))
        self.hist = (self.hist + [(fuerza, float(o.reparto[0]), math.log(max(1e-12, o.bombo_lento)), float(o.reparto[2]))])[-480:]
        ult = [sum(x[j] for x in self.hist[-10:]) / len(self.hist[-10:]) for j in range(4)]
        cols = list(zip(*self.hist))
        lugar = lambda j: sum(v < ult[j] for v in cols[j]) / len(cols[j])          # 0 = lo más bajo de la canción, 1 = lo más alto
        rango = max(cols[0]) - min(cols[0])
        self.nivel = .6 * lugar(0) + .2 * lugar(1) + .2 * lugar(3)
        # subida: cada vez más fuerte, o sin bajo
        m = len(self.hist)
        crece = m > 40 and ult[0] - sum(x[0] for x in self.hist[-36:-24]) / 12 > .35 and ult[1] < .6 * sorted(cols[1])[m // 2]
        # sigue sonando, pero le sacaron el bombo: viene algo
        base = sorted(cols[2])[int(m * .4)]
        sin_bombo = m > 60 and o.confianza > .3 and ult[2] < base - .9 and sum(x[2] for x in self.hist[-4:]) / 4 < base - .9 and ult[0] > sorted(cols[0])[m // 20] - .1
        sin_bajo = o.confianza > .35 and o.bajo_base > .06 and o.bajo_corto < .45 * o.bajo_base
        self.tension += ((1.0 if sin_bajo or sin_bombo or (crece and self.parte != "Coro") else 0.0) - self.tension) * .16
        if m < 24:
            quiere = "Intro"
        elif self.tension > .55 and ahora - self.t_cancion > 12:
            quiere = "Subida"
        elif rango > .45 and (ahora - self.t_cancion > 20 or self.parte == "Subida") and self.nivel > (.5 if self.parte in ("Coro", "Subida") else .62):
            quiere = "Coro"
        else:
            quiere = "Estrofa"
        minimo = 2.0 if quiere == "Coro" and self.parte == "Subida" else 1.0 if self.parte in ("", "Pausa", "Intro") else 6.0
        if quiere != self.parte and ahora - self.t_parte > minimo:
            entra, self.parte, self.t_parte = quiere, quiere, ahora
            self.figura += 1
            if entra == "Coro":                    # entra el coro: una explosión desde el fondo hacia la puerta
                for j, f in enumerate(("34", "25", "16")):
                    self.golpe(f, entre(self.c(j), BLANCO, .6), 1.0, 2.2, en=j * .25)
            self.repartir(.5 if entra == "Coro" else 2.0)

    def repartir(self, dura=.4):
        """Cada foco toma su color de fondo: nunca todos iguales."""
        dib = ("011223", "010101", "012210", "001122", "023320", "031203")[(self.figura + int(self.b) // 16) % 6]
        for k in range(N):
            self.pintar(str(k + 1), self.c(int(dib[k])), dura=dura)

    # --- tocar ---
    def extra(self, o):
        ahora = time.time()
        if ahora - self.t_hist >= .25:
            self.t_hist = ahora
            self._partes(o, ahora)
            if o.confianza > .4 and int(ahora * 4) % 6 == 0:
                self._ritmo(o)
        self.piso = {"Coro": .5, "Estrofa": .3, "Subida": .16, "Pausa": .22}.get(self.parte, .34)
        if .3 < self.b % 1 < .7 and o.confianza > .35 and o.P and self.P < 1.5 * o.P:
            # cuántos beats correr el dibujo para que su primer tiempo caiga en el "uno" de la canción
            d = (o.pulso()[0] - int(self.b) - self.corrido[0]) % 4
            self.pide = [d, self.pide[1] + 1 if d == self.pide[0] else 1]
            if self.pide[1] > 60:
                self.corre = d
        # los golpes de verdad, encima del dibujo
        for que in ("bombo", "caja", "plat"):
            v = o.cuenta[que]
            if v != self.oi.get(que, v) and self.parte not in ("Pausa",):
                if que == "plat" and self.parte == "Coro":
                    libres = [k for k in range(N) if self.b - self.golpes[k][1] > .6 * self.golpes[k][3]]
                    if libres:
                        self.golpe(str(random.choice(libres) + 1), self.tono("w"), .8, .4)
                elif que == "caja" and o.confianza <= .35:
                    self.golpe(("16", "34")[v % 2], self.c(2), 1.0, .9)
                elif que == "bombo" and o.confianza <= .35:
                    self.golpe(("25", "14", "36")[v % 3], self.c(v), 1.0, 1.1)
            self.oi[que] = v
        # la melodía: cuando cambia la nota que manda, la luz que la sigue camina a otro foco y otro color
        n = o.notas
        j = int(max(range(12), key=lambda q: n[q]))
        if j != self.nota and float(n[j]) > .2 and self.b - self.b_voz > .45:
            self.nota, self.b_voz = j, self.b
            self.foco_voz = j * 5 / 11
            self.col_voz = entre(self.c(1 + j % 3), BLANCO, .25)

    def tocar(self, n):
        beat = n // 4
        if self.parte == "Pausa":
            return
        if n % 64 == 0:                            # cada 4 compases se reordenan los colores
            self.figura += beat % 32 == 0
            self.repartir()
        if self.parte == "Subida":                 # tensión: pocas luces, cada vez más rápido y más claras
            va = time.time() - self.t_parte
            paso = 4 if va < 4 else 2 if va < 9 else 1
            if n % paso == 0:
                k = n // paso
                self.golpe(str(k % 6 + 1), entre(self.c(k // 6), BLANCO, min(.7, va / 16)), 1.0, paso * .32)
                if va > 9:
                    self.golpe(str((k + 3) % 6 + 1), self.c(1 + k // 6), 1.0, paso * .32)
            return
        if OIDO.confianza <= .35:                  # sin ritmo claro mandan los golpes de verdad y la melodía
            return
        quieta = self.energia < .3 and self.genero not in ("Reggaetón", "Electrónica", "Cumbia")
        if quieta:                                 # balada: dos focos enfrentados se pasan la luz, uno por compás
            if n % 8 == 0:
                k = n // 8
                self.golpe(("14", "25", "36", "25")[k % 4], self.c(1 + k % 3), .9, 2.6)
            return
        suave_, fuerte = _FIGURAS.get(self.genero or "Movida", _FIGURAS["Movida"])
        lista = fuerte if self.parte == "Coro" else suave_
        # el "uno" del compás: lo dice el ritmo reconocido
        q = (n + 4 * self.corre) % 1024
        if self.parte == "Coro" and q % 128 >= 124:
            self.golpe(("16", "25", "34", "25")[q % 4], self.tono("w"), 1.0, .5)
            return
        comp = lista[(q // 16 // 2 + self.figura) % len(lista)].split()
        salto = 16 // len(comp)
        if q % salto == 0:
            x = comp[q % 16 // salto]
            if x != ".":
                for g in x.split("/"):
                    self.golpe(g[:-1], self.tono(g[-1]), 1.0, self.cola_pasos * (1.2 if self.parte == "Coro" else 1.0))

    def __call__(self, i, t):
        col = super().__call__(i, t)
        k, o = k_(i), OIDO
        x = (self.b - self.b_voz) / 3.2
        if 0 <= x < 1 and self.b_voz and self.parte != "Subida":       # la melodía pasa por encima, suave
            voz = (.75 if self.energia < .3 or o.confianza <= .35 else .4) * (1 - suave(x)) * math.exp(-((k - self.foco_voz) / .95) ** 2) * min(1.0, (self.b - self.b_voz) / .2)
            col = entre(col, self.col_voz, voz)
        return col

    def estado(self):
        c = self.c(0)
        en_silencio = self.parte == "Pausa" or not self.cancion or OIDO.confianza <= .35      # sin ritmo claro no se muestra nada
        gen = "Balada" if self.energia < .3 and self.genero in ("", "Movida", "Pop y rock", "Trap") and OIDO.confianza > .35 else self.genero
        return {"genero": "" if en_silencio else {"Movida": "Con ritmo"}.get(gen, gen), "parte": "" if en_silencio or self.parte == "Intro" else self.parte,
                "color": "#%02x%02x%02x" % tuple(int(255 * (v / 255) ** (1 / 2.2)) for v in c)}


ahora_ = lambda t: time.time() - t


MAESTRO = _Maestro()
EFECTOS["dj"] = ("DJ en vivo", "", "DJ en vivo", "Reconoce el ritmo, la estrofa, la subida y el coro, y cambia con la canción", _PAL_CANCION[10][3][:3], MAESTRO, 0.04, True)


# ---------- Pintar (cada foco del color que tú quieras) y Tocar (los focos responden al dedo) ----------
ARCHIVO_PINTURA = os.path.join(AQUI, "pintura.json")
PINTURA = [list(c) for c in ((255, 0, 0), (0, 0, 255), (255, 0, 0), (0, 0, 255), (255, 0, 0), (0, 0, 255))]
TOQUES = [[NEGRO, 0.0] for _ in range(N)]


def poner_pintura(cols):
    if len(cols) == N:
        PINTURA[:] = [[int(max(0, min(255, v))) for v in c] for c in cols]


def tocar(k, col):
    if 0 <= k < N:
        TOQUES[k] = [tuple(int(max(0, min(255, v))) for v in col), time.time()]


def e_tocar(i, t):
    col, t0 = TOQUES[k_(i)]
    e = time.time() - t0
    return tuple(int(v) for v in _mez([v * max(0.0, 1 - e / 1.5) ** 1.8 for v in col], BLANCO, .35 * max(0.0, 1 - e / .09)))


EFECTOS["pintar"] = ("Pintada por ti", "", "Creado por ti", "Cada foco con el color que le pusiste", [(255, 0, 0), (0, 0, 255)], lambda i, t: tuple(PINTURA[k_(i)]), 0.1, False)
EFECTOS["tocar"] = ("Tocando", "", "Creado por ti", "Los focos responden a tus dedos", [(255, 0, 120), (0, 200, 255)], e_tocar, 0.03, False)


# ---------- Según la hora: la pieza tiene el color del cielo de este minuto, siempre a toda su fuerza ----------
# (desde dónde se cuenta, minutos, nombre, color cerca, color al medio, color al fondo).  sale / pone = el sol de hoy
CIELO = [("dia", 0, "Noche", "0030ff", "5a00ff", "0050ff"), ("sale", -75, "Madrugada", "2000ff", "8000ff", "0060ff"), ("sale", -10, "Amanecer", "ff6a10", "ff2a5a", "a020ff"),
         ("sale", 60, "Mañana", "ffd1a3", "ffa030", "00b4ff"), ("dia", 750, "Mediodía", "ffe4ce", "ffe4ce", "00c8ff"), ("pone", -150, "Tarde", "ffd1a3", "ffa020", "00b8ff"),
         ("pone", -75, "Sol dorado", "ff9c10", "ff6400", "ffb420"), ("pone", -15, "Atardecer", "ff6a00", "ff1c10", "ff9000"), ("pone", 15, "Atardecer", "ff3000", "ff0068", "ff7000"),
         ("pone", 45, "Últimos colores", "ff0070", "9000ff", "ff3a00"), ("pone", 80, "Hora azul", "7000ff", "0040ff", "e000a0"), ("dia", 1410, "Noche", "0038ff", "8000ff", "ff0060"), ("dia", 1440, "Noche", "0030ff", "5a00ff", "0050ff")]


def sol_de_hoy(ahora=None):
    """(sale, se pone) en minutos del día, para Chile central."""
    h = time.localtime(ahora if ahora is not None else time.time())
    n, corre = getattr(h, "tm_yday", 1), (getattr(h, "tm_gmtoff", None) or -10800) / 60
    g = 2 * math.pi * (n - 81) / 365
    dec, eq = .4093 * math.sin(g), 9.87 * math.sin(2 * g) - 7.53 * math.cos(g) - 1.5 * math.sin(g)
    medio = 720 + 4 * 70.66 - eq + corre
    a = math.acos(max(-1, min(1, (-.01454 - math.sin(-.5838) * math.sin(dec)) / (math.cos(.5838) * math.cos(dec))))) * 720 / math.pi
    return (medio - a, medio + a) if 180 < medio - a < 600 else (390, 1200)


_CIELO = {"m": None, "c": None}


def colores_cielo():
    h = time.localtime(time.time())
    m = h.tm_hour * 60 + h.tm_min + getattr(h, "tm_sec", 0) / 60
    if _CIELO["m"] is not None and abs(_CIELO["m"] - m) < .05:
        return _CIELO["c"]
    sale, pone = sol_de_hoy()
    ps = [({"dia": 0, "sale": sale, "pone": pone}[d] + x, [[int(c[j:j + 2], 16) for j in (0, 2, 4)] for c in cs]) for d, x, _, *cs in CIELO]
    for (a, ca), (b, cb) in zip(ps, ps[1:]):
        if a <= m <= b:
            f = (m - a) / max(1e-6, b - a)
            f = f * f * (3 - 2 * f)
            _CIELO.update(m=m, c=[[x + (y - x) * f for x, y in zip(p, q)] for p, q in zip(ca, cb)])
            break
    return _CIELO["c"]


def e_cielo(i, t):
    cs, s = colores_cielo(), time.time()
    fondo, lado = ((0, 0), (1, 0), (2, 0), (2, 1), (1, 1), (0, 1), (2, 0))[i]
    u = max(0.0, min(2.0, fondo + .62 * math.sin(s / 11 + lado * 2.4 + fondo * .9)))        # los colores se van pasando de un foco al otro, muy lento
    a = min(1, int(u))
    f = max(0.0, min(1.0, (u - a - .5) * 1.9 + .5))
    c = [x + (y - x) * f * f * (3 - 2 * f) for x, y in zip(cs[a], cs[a + 1])]
    k = 255 / max(c)
    return tuple(v * k for v in c)


EFECTOS["cielo"] = ("Según la hora", "", "Creado por ti", "El color del cielo de este minuto", [(255, 106, 0), (255, 0, 104), (112, 0, 255)], e_cielo, 0.1, False)
CON_BLANCO |= {"cielo", "pintar"}             # los blancos salen con la luz blanca propia, que alumbra mucho más


# ======================================================================
#  LA COLECCIÓN: escenas pensadas para ESTA pieza.  No pasan por el "todo a tope" de a_la_pieza: cada una reparte la
#  luz en el espacio (cerca / centro / fondo, izquierda / derecha), con zonas fuertes y zonas hondas.
#  La fuerza se piensa como la ve el ojo (0..1), no como la recibe la ampolleta, y el color y la fuerza van por separado.
# ======================================================================
# La pieza de verdad, mirando la tele desde la cama: 1 al lado de la tele, 2 en la ventana, 3 y 4 sobre la cama, 5 en la puerta, 6 en el clóset.
# El fondo (el horizonte, por donde se pone el sol) es la pared de la tele.  Cerca es la cabecera.
LADO, HONDO = (-1, -1, -1, 1, 1, 1, 0), (2, 1, 0, 0, 1, 2, 2.2)          # foco -> lado, qué tan al fondo
ESCRITORIO = (0, 1, 2, 2, 1, 0, 2.2)                                      # para estudiar manda el mueble de la tele: ahí va la luz blanca
VUELTA = (0, 1, 2, 3, 4, 5, 2.5)                                          # foco -> puesto al dar la vuelta a la pieza
TINTE = {n: tuple(int(h[j:j + 2], 16) for j in (0, 2, 4)) for n, h in (x.split(":") for x in """rojo:ff0800 brasa:ff2200 naranjo:ff4c00 ambar:ff7c00 oro:ffa000 miel:ff9238
coral:ff2c1c rosa:ff0c4c fucsia:ff0084 magenta:f000c8 violeta:9000ff indigo:4400ff azul:0014ff cobalto:0048ff cielo:0090ff hielo:40b8ff celeste:00c8ff agua:00ffd0 turquesa:00ffa0
menta:00ff70 verde:00ff24 pasto:50ff00 lima:a0f000 vino:d00030 ciruela:a000a0 luna:90b8ff""".split())}
_t = lambda txt: [TINTE[x] for x in txt.split()]


def tinta(pal, u, anillo=False):
    """Color de una paleta en el punto u (0..1).  Se funde sin pasar por el gris y siempre sale a toda su fuerza."""
    n = len(pal)
    if anillo:
        u = u % 1 * n
        j = int(u) % n
        a, b, f = pal[j], pal[(j + 1) % n], u - int(u)
    else:
        u = max(0.0, min(1.0, u)) * (n - 1)
        j = min(n - 2, int(u)) if n > 1 else 0
        a, b, f = pal[j], pal[min(n - 1, j + 1)], u - j
    f = f * f * (3 - 2 * f)
    c = [(math.sqrt(x) * (1 - f) + math.sqrt(y) * f) ** 2 for x, y in zip(a, b)]
    m, q = max(c), min(c)
    tope = min(a) / max(a) * (1 - f) + min(b) / max(b) * f               # no más blanco que los dos colores que se mezclan
    q = max(0.0, (q - tope * m) / (1 - tope))
    return tuple((v - q) * 255 / (m - q) for v in c)


def luz(c, f):
    """El color c con una fuerza f como la ve el ojo."""
    f = max(0.0, min(1.0, f))
    return tuple(v * f * f for v in c)


def funde(a, b, f):
    return tuple((math.sqrt(x) * (1 - f) + math.sqrt(y) * f) ** 2 for x, y in zip(a, b)) if f > 0 else a


def nz(s, x):
    """Vaivén natural 0..1, sin repetirse."""
    return .68 * ruido(s, x) + .32 * ruido(s + "'", x * 2.3)


def suceso(s, t, cada, dura):
    """Algo que pasa de vez en cuando: (cuánto va 0..1, azar propio) o (None, None)."""
    r = azar(s, int(t // cada))
    x = (t % cada - r.random() * max(0.0, cada - dura)) / dura
    return (x, r) if 0 <= x < 1 else (None, None)


cerca_de = lambda a, b, ancho: math.exp(-((a - b) / ancho) ** 2)


def ob_horizonte(o, i, t):                 # el sol al fondo, el cielo hacia la puerta; todo se corre muy lento
    v = .5 + .5 * math.sin(t / 10)
    u = 1 - HONDO[i] / 2.2 + .22 * math.sin(t / 7.5 + LADO[i] * .9) - .16 * v
    brillo = cerca_de(HONDO[i], 2 - .9 * v, 1.2)
    return luz(tinta(o.pal, u), .62 + .30 * brillo + .10 * math.sin(t / 3.4 + i * 1.7) * .6)


def ob_tormenta(o, i, t):                  # nubes pesadas y un relámpago que se ve a lo lejos
    c = tinta(o.pal[:3], .5 + .5 * math.sin(t / 8 + HONDO[i] * .8 + LADO[i] * .6))
    f = .52 + .28 * nz(f"nube{i}", t / 3.2) + .05 * math.sin(t * 2.6 + i * 2.1)
    x, r = suceso("rayo", t, 9.5, 1.7)
    if x is None:
        return luz(c, f)
    s, donde = x * 1.7, r.randrange(6)
    d = min(abs(VUELTA[i] - donde), 6 - abs(VUELTA[i] - donde))
    s -= d * .05                           # el resplandor viaja por la pieza
    pulso = (.65 * math.exp(-((s - .10) / .055) ** 2) + (math.exp(-(s - .32) / .34) if s > .32 else math.exp(-((s - .32) / .06) ** 2))) if s > 0 else 0
    w = min(1.0, pulso) * math.exp(-d * .48)
    return luz(funde(c, o.pal[3], w), f + (1 - f) * w)


def ob_bosque(o, i, t):                    # capas de hojas, y el sol que se cuela entre medio
    c = tinta(o.pal[:3], .5 + .5 * math.sin(t / 9 + HONDO[i] * 1.2 + LADO[i]))
    f = .50 + .24 * nz(f"hoja{i}", t / 2.4)
    p = t / 14 * 6 + .6 * math.sin(t / 5)
    d = abs((VUELTA[i] - p + 3) % 6 - 3)
    w = math.exp(-(d / .95) ** 2) * (.72 + .28 * nz("sol", t / 1.8))
    return luz(funde(c, o.pal[3], w), f + (1 - f) * w)


def ob_olas(o, i, t):                      # vienen desde el fondo, revientan cerca y se recogen
    x = (t - .25 * LADO[i]) / 9
    p = 3.2 - (x % 1) * 6                # por dónde va la ola
    atras = HONDO[i] - p                   # cuánto hace que pasó
    f = .50 + .07 * math.sin(t / 2.3 + i)
    c = tinta(o.pal[:3], .5 + .34 * math.sin(t / 8 + HONDO[i]) + .16 * LADO[i])
    cola = math.exp(-atras / 1.1) if atras > 0 else math.exp(-(atras / .5) ** 2)
    cola *= 1 - (x % 1) ** 6
    c = funde(c, o.pal[3], .85 * math.exp(-((atras - .1) / .5) ** 2) * (.7 + .3 * nz("esp", x)))
    return luz(c, f + (1 - f) * cola)


def ob_agua(o, i, t):                      # la luz del sol moviéndose en el fondo de una laguna
    a = math.sin(t / 2.6 + HONDO[i] * 1.9 + LADO[i] * .8) + math.sin(t / 3.7 - HONDO[i] * 1.3 + LADO[i] * 1.6)
    w = max(0.0, a / 2) ** 1.5
    c = tinta(o.pal[:3], .5 + .5 * math.sin(t / 11 + HONDO[i] * .9 - LADO[i] * .5))
    return luz(funde(c, o.pal[3], .7 * w), .56 + .16 * nz(f"ag{i}", t / 3) + .34 * w)


def ob_aurora(o, i, t):                    # cortinas de luz que se doblan
    u = t / 34 + VUELTA[i] / 13 + .10 * math.sin(t / 6 + HONDO[i])
    f = .5 + .5 * math.sin(t / 4.2 - VUELTA[i] * 1.05 + 1.2 * math.sin(t / 9))
    return luz(tinta(o.pal, u, True), .42 + .58 * f ** 1.4)


def ob_brasas(o, i, t):                    # carbón encendido: respira, y a ratos una llama lo cruza
    f = nz(f"bra{i}", t / 1.9)
    c = tinta(o.pal, .15 + .62 * f)
    x, r = suceso("llama", t, 5.5, 3.2)
    w = 0.0
    if x is not None:
        p = r.uniform(0, 6) + 2.6 * x
        w = math.sin(math.pi * x) * math.exp(-(abs((VUELTA[i] - p + 3) % 6 - 3) / 1.0) ** 2)
    return luz(funde(c, o.pal[-1], .6 * w), .44 + .38 * f + .24 * w)


def ob_velas(o, i, t):                     # cada foco es una vela distinta
    f = .50 + .40 * nz(f"ve{i}", t * .8) + .10 * nz(f"vf{i}", t * 3)
    return luz(tinta(o.pal, .25 + .5 * nz(f"vc{i}", t / 4) + .12 * HONDO[i]), f)


def ob_ruta(o, i, t):                      # manejar de noche: las luces de la calle pasan una tras otra
    p = (t / 6) % 1 * 5.8 - 1.5
    w = math.exp(-((HONDO[i] - (2.9 - p)) / .7) ** 2)
    otro = math.exp(-((HONDO[i] - ((t / 11.5) % 1 * 6 - 1.5)) / .5) ** 2) if LADO[i] < 0 else 0.0    # uno que viene en sentido contrario
    c = tinta(o.pal[:2], .5 + .5 * math.sin(t / 9 + HONDO[i] * .7 + LADO[i]))
    c = funde(funde(c, o.pal[2], .95 * w), o.pal[3], .8 * otro)
    return luz(c, .48 + .52 * max(w, .8 * otro))


def ob_dos(o, i, t):                       # dos colores frente a frente; la frontera va y viene
    b = .95 * math.sin(t / 6.5) + .35 * math.sin(t / 2.9 + HONDO[i] * 1.4)
    u = .5 + .5 * math.tanh(1.5 * (LADO[i] * 1.0 + (HONDO[i] - 1) * .55 * math.sin(t / 9) - b * .8))
    c = tinta(o.pal, u)
    return luz(c, .60 + .40 * (.5 + .5 * math.sin(t / 3.6 - HONDO[i] * 1.1 + (LADO[i] > 0) * math.pi)))


def ob_orbita(o, i, t):                    # una luz fuerte da la vuelta a la pieza, muy lento, y deja una estela
    d = (t / 15 * 6 - VUELTA[i]) % 6
    w = math.exp(-d / 1.5) if d < 5.2 else (d - 5.2) / .8
    u = min(1.0, d / 5.2) if d < 5.2 else (6 - d) / .8
    return luz(tinta(o.pal, u), .40 + .60 * w + .05 * math.sin(t / 2 + i))


def ob_seda(o, i, t):                      # una tela de colores que pasa en diagonal
    u = t / 40 + HONDO[i] * .13 + LADO[i] * .07 + .05 * math.sin(t / 5 + i)
    f = .5 + .5 * math.sin(t / 4.4 - HONDO[i] * 1.0 - LADO[i] * .8)
    return luz(tinta(o.pal, u, True), .60 + .40 * f)


def ob_bichos(o, i, t):                    # oscuridad con color, y lucecitas que aparecen solas
    c = tinta(o.pal[:2], .5 + .5 * math.sin(t / 10 + HONDO[i] + LADO[i]))
    x, _ = suceso(f"bi{i}", t, 5.2, 2.8)
    w = math.sin(math.pi * x) ** 2 if x is not None else 0.0
    return luz(funde(c, o.pal[2], w), .40 + .08 * nz(f"b{i}", t / 3) + .5 * w)


def ob_lluvia(o, i, t):                    # gotas que corren por el vidrio, con las luces de la calle atrás
    c = tinta(o.pal[:3], t / 30 + .28 * HONDO[i] + .12 * LADO[i], True)
    w = 0.0
    for j in range(2):
        x, r = suceso(f"go{j}{LADO[i]}", t, 3.4 + j, 2.4)
        if x is not None:
            w = max(w, math.exp(-((3.2 - x * 4.8 - HONDO[i]) / .5) ** 2) * (.6 + .4 * r.random()))
    return luz(funde(c, o.pal[3], .75 * w), .42 + .26 * nz(f"ll{i}", t / 2.2) + .10 * (HONDO[i] >= 1) + .40 * w)


def ob_hondo(o, i, t):                     # un respiro grande que nace al fondo
    a = .5 + .5 * math.sin(t / 3.6 + HONDO[i] * .8)
    return luz(tinta(o.pal, .5 + .5 * math.sin(t / 12 + HONDO[i] * .75 + LADO[i] * .4)), .50 + .50 * a * a * (3 - 2 * a))


def ob_neon(o, i, t):                      # letreros: cada uno su color; de a poco se van cambiando de lugar
    paso = t / 8 + VUELTA[i] * .06
    j, f = int(paso), suave(max(0.0, min(1.0, (paso % 1 - .62) / .38)))
    n = len(o.pal)
    a, b = o.pal[(i + j * (1 + n // 3)) % n], o.pal[(i + (j + 1) * (1 + n // 3)) % n]
    c = tinta([a, b], f)
    x, _ = suceso(f"ne{i}", t, 15, 1.2)    # el tubo baja apenitas, una vez cada tanto
    return luz(c, (.80 + .20 * math.sin(t / 2.8 + i * 2)) * (1 - .2 * math.sin(math.pi * x) ** 2 if x is not None else 1))


def ob_eclipse(o, i, t):                   # casi todo oscuro, y una corona de fuego que se corre
    a = t / 13 * 2 * math.pi
    w = (.5 + .5 * math.cos(VUELTA[i] / 6 * 2 * math.pi - a)) ** 3
    return luz(tinta(o.pal, w), .38 + .62 * w)


def ob_galaxia(o, i, t):                   # dos brazos que giran en sentidos distintos
    a, b = VUELTA[i] / 6 * 2 * math.pi, t / 11
    x, y = .5 + .5 * math.sin(2 * a - b * 2), .5 + .5 * math.sin(a + b * 1.3 + 1)
    e, _ = suceso(f"es{i}", t, 8, 1.6)
    w = .7 * math.sin(math.pi * e) ** 2 if e is not None else 0.0
    return luz(funde(tinta(o.pal[:4], .6 * x + .4 * y), o.pal[4], w), .46 + .34 * x + .15 * y + .25 * w)


class _Obra:
    def __init__(self, mov, pal, extra=''):
        self.mov, self.pal, self.extra = mov, [tuple(c) for c in pal], extra

    def __call__(self, i, t):
        return self.mov(self, i, t)

    def con(self, cols):
        """La misma escena con los colores que pidieron."""
        cols = [tuple(c) for c in cols]
        return _Obra(self.mov, [cols[j % len(cols)] for j in range(max(len(self.pal), len(cols) if self.mov in (ob_seda, ob_aurora, ob_neon, ob_puesta, ob_amanece, ob_llamas) else 0))], self.extra)


# clave: (nombre, cómo se mueve, colores, qué es, palabras con que la puedes pedir)
OBRAS = {
    "tormenta": ("Tormenta", ob_tormenta, "indigo azul cobalto luna", "Nubes azules y relámpagos a lo lejos", "tormenta trueno truenos rayo rayos relampago relampagos tempestad"),
    "bosque": ("Bosque", ob_bosque, "verde menta turquesa oro", "Hojas verdes y el sol que se cuela", "bosque arbol arboles hojas naturaleza sur verde parque jardin"),
    "bora": ("Bora Bora", ob_agua, "turquesa agua celeste hielo", "El sol moviéndose en el fondo de la laguna", "bora laguna arrecife caribe piscina agua paradisiaco polinesia maldivas turquesa"),
    "surf": ("Buena ola", ob_olas, "cobalto cielo agua luna", "Las olas entran desde el fondo y revientan cerca", "ola olas surf mar oceano pichilemu playa"),
    "ipanema": ("Atardecer en Ipanema", ob_horizonte, "oro naranjo rosa violeta", "El sol al fondo y el cielo violeta encima", "atardecer ipanema rio brasil ocaso sunset crepusculo janeiro"),
    "miami": ("Miami de noche", ob_neon, "fucsia celeste violeta rosa cobalto", "Letreros que se cambian de color de a poco", "miami neon ochenta ochentas letrero letreros retro"),
    "whisky": ("Copa de vino", ob_hondo, "brasa ambar vino", "Ámbar y cobre, oscuro y elegante", "whisky bar elegante ambar cobre masculino hombre cuero habano"),
    "orquidea": ("Orquídea", ob_seda, "fucsia magenta violeta rosa", "Fucsia y violeta que pasan como seda", "orquidea flor flores femenino mujer fucsia sensual"),
    "duelo": ("Rojo y azul", ob_dos, "rojo fucsia azul", "Frente a frente, tranquilo", "gamer rojo azul juego videojuego jugar play consola"),
    "aurora": ("Aurora", ob_aurora, "menta turquesa cobalto violeta magenta", "Cortinas de luz que se doblan", "aurora boreal polar noruega islandia"),
    "fogata": ("Fogata", ob_brasas, "rojo brasa naranjo oro", "Brasas que respiran y una llama que cruza", "fogata fuego chimenea brasa brasas camping lena cabana"),
    "ruta": ("Ruta de noche", ob_ruta, "indigo azul ambar rojo", "Las luces de la calle pasan mientras manejas", "ruta auto manejar carretera calle camino moto"),
    "angeles": ("Los Ángeles", ob_horizonte, "ambar coral fucsia indigo", "Hora dorada en California", "angeles california venice malibu palmeras hollywood"),
    "medianoche": ("Medianoche", ob_hondo, "azul cobalto indigo", "Azul profundo que respira", "medianoche noche azul madrugada profundo"),
    "lluvia": ("Lluvia en la ventana", ob_lluvia, "cobalto indigo cielo miel", "Gotas que corren con la calle atrás", "lluvia gotas ventana invierno llover agua"),
    "luciernagas": ("Luciérnagas", ob_bichos, "verde turquesa oro", "Noche verde con lucecitas que aparecen solas", "luciernagas bichitos campo magia magico hada"),
    "beachclub": ("Beach club", ob_seda, "naranjo rosa turquesa celeste", "Naranjo y turquesa, tarde con amigos", "beach club tulum ibiza verano tropical amigos trago playero"),
    "eclipse": ("Eclipse", ob_eclipse, "indigo violeta brasa oro", "Una corona de fuego sobre la oscuridad", "eclipse sol luna misterio oscuro"),
    "rosas": ("Rosas", ob_dos, "vino rosa fucsia", "Rojo vino y rosado intenso", "rosas rosa romantico romantica amor cita beso pasion rojo"),
    "galaxia": ("Galaxia", ob_galaxia, "azul indigo violeta magenta luna", "Dos brazos que giran y estrellas sueltas", "galaxia espacio universo estrellas estrella planeta cosmos"),
    "marnoche": ("Mar que brilla", ob_olas, "azul indigo cobalto agua", "Olas oscuras que se encienden al reventar", "bioluminiscencia brilla plancton nocturno"),
    "velas": ("Velas", ob_velas, "naranjo ambar miel", "Seis velas, cada una a su ritmo", "velas vela calido calida acogedor cosy hogar"),
    "selva": ("Selva", ob_agua, "verde pasto turquesa lima", "Verde intenso que se mueve con el viento", "selva jungla amazonas tropical planta plantas"),
    "tokio": ("Tokio con lluvia", ob_lluvia, "magenta indigo cobalto celeste", "Neones mojados, magenta y azul", "tokio japon cyberpunk asia futuro futurista"),
    "lava": ("Lava", ob_orbita, "oro brasa rojo vino", "Un río de fuego que da la vuelta", "lava volcan volcanico infierno calor"),
    "hielo": ("Hielo", ob_agua, "cobalto cielo celeste luna", "Azul frío y cristalino", "hielo nieve frio glaciar antartica fresco"),
    "amatista": ("Amatista", ob_orbita, "magenta violeta indigo azul", "Violeta que gira alrededor tuyo", "amatista morado violeta purpura lila cristal"),
    "desierto": ("Desierto", ob_horizonte, "brasa ambar rosa ciruela", "Arena caliente y noche que llega", "desierto atacama arena duna dunas marte"),
}
COLECCION = {"Ambientes": [], "Música": [], "Mi día": []}
PALABRAS = {}
for _k2, (_n, _m, _c, _d, _w) in OBRAS.items():
    _clave = "ob_" + _k2
    EFECTOS[_clave] = (_n, "", "Ambientes", _d, _t(_c)[:4], _Obra(_m, _t(_c)), .05, False)
    COLECCION["Ambientes"].append(_clave)
    PALABRAS[_clave] = _w


# ======================================================================
#  LOS DJ: cada uno tiene su carácter (colores y pasos).  Siguen el ritmo como se mueve alguien que está escuchando
#  música tranquilo: sin parpadeos, sin apagones.  PULSO: 1 = apenas, 2 = con ritmo, 3 = fiesta.
# ======================================================================
PULSO = {"n": 1}
_HONDURA, _DEMORA = {1: .34, 2: .56, 3: .84}, {1: .20, 2: .10, 3: .045}

PASOS = {   # foco, beats, oído -> 0..1
    "marea": lambda s, i, b: cerca_de(HONDO[i], 1 - 1.15 * math.cos(2 * math.pi * b / 8), .95),
    "vaiven": lambda s, i, b: .5 + .5 * (LADO[i] or .3) * math.sin(math.pi * b / 2 - HONDO[i] * .35),
    "vuelta": lambda s, i, b: (.5 + .5 * math.cos(2 * math.pi * (VUELTA[i] / 6 - b / 8))) ** 1.4,
    "respira": lambda s, i, b: .5 + .5 * math.cos(math.pi * b / 2 - HONDO[i] * .6),
    "eco": lambda s, i, b: math.exp(-(((b - HONDO[i] * .34) % 2) / .95) ** 1.3),
    "cruce": lambda s, i, b: .5 + .5 * math.tanh(2.2 * math.sin(math.pi * b / 2)) * (1 if i % 2 else -1),
    "bajo": lambda s, i, b: min(1.0, .18 + s.grave * (.45 + .27 * HONDO[i])),
    "voz": lambda s, i, b: .15 + .85 * math.exp(-(abs((VUELTA[i] - s.donde + 3) % 6 - 3) / 1.15) ** 2) * (.45 + .55 * s.en),
    "espejo": lambda s, i, b: cerca_de(HONDO[i], 2 * abs((b / 4) % 2 - 1), .8),
}


class _DJ:
    def __init__(self, pasos, *pals):
        self.pasos, self.pals = pasos.split(), [_t(p) for p in pals]
        self._partir()

    def _partir(self):
        self.t, self.b, self.sal, self.cols = 0.0, 0.0, None, [NEGRO] * (N + 1)
        self.en = self.grave = self.agudo = self.hay = self.arriba = self.donde = 0.0
        self.media, self.mudo, self.p, self.gira, self.corre, self.pide = .4, 0.0, 0, 0.0, 0, [0, 0.0]

    def _oir(self, dt):
        o = OIDO
        va = lambda de, a, sube, baja: de + (a - de) * (1 - math.exp(-dt / (sube if a > de else baja)))
        self.en, self.grave, self.agudo = va(self.en, o.energia, .10, .55), va(self.grave, o.bajo, .07, .42), va(self.agudo, o.agudo, .05, .30)
        suena = o.largo > .045 and o.energia > .03
        self.mudo = 0.0 if suena else self.mudo + dt
        self.hay = va(self.hay, 0.0 if self.mudo > 2.5 else 1.0, .6, 2.0)
        self.media += (o.lenta - self.media) * dt / 25
        self.arriba = va(self.arriba, max(0.0, min(1.0, (o.lenta - self.media) * 4)), 1.2, 3.0)
        n, d, P = o.pulso()
        if o.confianza > .35 and P:
            while P < .42:                     # la música muy rápida se sigue a la mitad
                n, d, P = n / 2, d, P * 2
            self.b += dt / P
            err = (n + d / P - self.b + .5) % 1 - .5
            self.b += err * min(1.0, dt * 3.5)     # se acomoda al ritmo sin saltos
            q = (o.compas() - int(self.b)) % 4
            self.pide = [q, self.pide[1] + dt if q == self.pide[0] else 0.0]
            if self.pide[1] > 5:
                self.corre = q
        else:
            self.b += dt / 1.05                    # sin ritmo claro: un vaivén lento
        notas = getattr(o, "notas", None)
        if notas is not None and o.energia > .08:
            j = max(range(12), key=lambda x: notas[x])
            self.donde += ((j / 2 - self.donde + 3) % 6 - 3) * (1 - math.exp(-dt / .45))
        self.gira += dt * (1 + 1.4 * self.arriba) / 60

    def _quiere(self):
        """(color, fuerza) de cada foco, antes de suavizar."""
        b, largo = self.b + self.corre, 32
        j, x = int(b // largo), b % largo
        a, sig = PASOS[self.pasos[j % len(self.pasos)]], PASOS[self.pasos[(j + 1) % len(self.pasos)]]
        mez = suave(max(0.0, (x - largo + 4) / 4))                    # cada 8 compases cambia de paso, fundiéndose
        honda = _HONDURA[PULSO["n"]] * (.25 + .75 * self.hay) * (.72 + .28 * self.arriba)
        pal = self.pals[self.p % len(self.pals)]
        sal = []
        for i in range(N + 1):
            h = a(self, i, b) * (1 - mez) + (sig(self, i, b) * mez if mez else 0)
            h = .72 * h + .28 * (self.grave if HONDO[i] >= 1 else self.en)
            c = tinta(pal, self.gira + VUELTA[i] / 9 + .07 * math.sin(math.pi * b / 16 + HONDO[i]), True)
            chispa = self.agudo * (.10, .2, .35)[PULSO["n"] - 1] * ((int(b * 2) * 5 + i * 3) % 7 < 2)
            sal.append((funde(c, BLANCO, chispa * .5), 1 - honda * (1 - max(0.0, min(1.0, h)))))
        return sal

    def paso(self, ahora):
        dt = ahora - self.t
        if not 0 <= dt < 1.5:
            self._partir()
            dt = .05
        elif dt < .012:
            return
        self.t = ahora
        self._oir(min(dt, .2))
        if self.mudo > 1.6 and not getattr(self, "espera", False):
            self.espera = True
        elif self.mudo == 0 and getattr(self, "espera", False):       # partió otra canción: otros colores del mismo DJ
            self.espera, self.p = False, self.p + 1
        q = self._quiere()
        if self.sal is None:
            self.sal = [[list(c), f] for c, f in q]
        fc, ff = 1 - math.exp(-dt / .9), 1 - math.exp(-dt / _DEMORA[PULSO["n"]])
        for s, (c, f) in zip(self.sal, q):
            s[0] = [x + (y - x) * fc for x, y in zip(s[0], c)]
            s[1] += (f - s[1]) * ff
        self.cols = [luz(tuple(v * 255 / max(1, max(c)) for v in c), f) for c, f in self.sal]

    def __call__(self, i, t):
        self.paso(time.time())
        return self.cols[i]


# clave: (nombre, descripción, DJ, alegría, energía, palabras)
DJS = {
    "sunset": ("Sunset", "Deep house mirando el mar", _DJ("marea respira vaiven", "naranjo rosa violeta ambar", "ambar coral fucsia indigo"), .65, .45, "house deep sunset ibiza"),
    "noche": ("Medianoche", "Azul profundo que se mueve con el bajo", _DJ("bajo respira vuelta", "azul indigo cobalto violeta", "cobalto celeste indigo azul"), .25, .4, "techno melodico noche"),
    "rio": ("Río", "Reggaetón y funk, con sabor", _DJ("vaiven cruce eco", "fucsia naranjo turquesa violeta", "verde oro fucsia celeste"), .8, .8, "reggaeton perreo funk latino rio brasil bad bunny"),
    "lofi": ("Lo-fi", "Para estudiar o no hacer nada", _DJ("voz respira marea", "violeta cobalto rosa indigo", "ambar rosa violeta coral"), .5, .12, "lofi estudiar chill tranquilo suave"),
    "neon": ("Neón", "Pop y synth, rosado con celeste", _DJ("vuelta vaiven espejo", "fucsia celeste violeta cobalto", "magenta cobalto rosa agua"), .6, .6, "pop synth ochentas neon"),
    "seda": ("Terciopelo", "R&B y baladas, rojo vino", _DJ("voz marea respira", "vino fucsia ciruela rosa", "rojo rosa violeta vino"), .35, .2, "rnb balada romantico sensual soul"),
    "techno": ("Berlín", "Techno elegante, frío y preciso", _DJ("eco vuelta bajo", "cobalto agua indigo cielo", "rojo indigo azul vino"), .2, .8, "techno electronica berlin minimal"),
    "selva": ("Selva", "Orgánico, verde con dorado", _DJ("bajo voz vuelta", "verde oro turquesa pasto", "turquesa ambar menta verde"), .7, .35, "organico afro afrobeat selva bosque"),
    "acustico": ("Acústico", "Guitarra y voz, a luz de vela", _DJ("voz respira", "ambar naranjo miel coral", "miel oro naranjo brasa"), .75, .1, "acustico guitarra voz folk piano jazz"),
    "duelo": ("Rojo y azul", "Dos lados que se contestan", _DJ("vaiven cruce espejo", "rojo azul fucsia indigo", "brasa cobalto rojo azul"), .35, .65, "gamer trap rap rojo azul"),
}


class _DJAuto(_DJ):                            # escucha la canción y le pasa la pieza al DJ que más le pega
    def __init__(self):
        super().__init__("respira", "violeta cobalto fucsia indigo")
        self.cual, self.t_cambio = None, 0.0

    def paso(self, ahora):
        if .012 <= ahora - self.t < 1.5 and ahora - self.t_cambio > (7 if self.cual is None else 25):
            al, en = OIDO.vibra()
            pto = {k: (v[3] - al) ** 2 + (v[4] - en) ** 2 for k, v in DJS.items()}
            mejor = min(pto, key=pto.get)
            if self.mudo > 1.5 and self.cual is not None:
                pass                           # en silencio se queda donde está
            elif self.cual is None or pto[mejor] < pto[self.cual] - .035:
                self.cual, self.t_cambio = mejor, ahora
                self.pasos, self.pals = DJS[mejor][2].pasos, DJS[mejor][2].pals
        super().paso(ahora)


DJ_AUTO = _DJAuto()
EFECTOS["djx_auto"] = ("DJ inteligente", "", "DJ", "Escucha la canción y elige solo los colores y los pasos", _t("violeta cobalto fucsia"), DJ_AUTO, .04, True)
COLECCION["Música"].append("djx_auto")
PALABRAS["djx_auto"] = "dj musica inteligente automatico cancion spotify"
for _k2, (_n, _d, _dj2, _a, _e, _w) in DJS.items():
    EFECTOS["djx_" + _k2] = ("DJ " + _n, "", "DJ", _d, _dj2.pals[0][:3], _dj2, .04, True)
    COLECCION["Música"].append("djx_" + _k2)
    PALABRAS["djx_" + _k2] = "dj musica " + _w


# ---------- Mi día: luces que sirven para algo ----------
_hx = lambda h: tuple(int(h[j:j + 2], 16) for j in (0, 2, 4))
VELA_, CALIDA_, SUAVE_, DIA_ = map(_hx, ("ff9357", "ffc489", "ffd1a3", "ffece0"))


def md_buenos(i, t):                           # el sol sale en 20 segundos, desde el fondo, y queda luz de día
    x = t / 20 * 1.5 - (2 - min(2, HONDO[i])) * .25
    if x >= 1:
        return DIA_ if HONDO[i] < 2 else tinta(_t("cielo celeste"), .5 + .5 * math.sin(t / 9 + LADO[i]))
    x = max(0.0, x)
    return luz(tinta([TINTE["rojo"], TINTE["naranjo"], TINTE["oro"], CALIDA_], x), .25 + .75 * suave(x))


def md_despertar(i, t):                        # lo mismo en 10 minutos, para que te despierte la luz
    x = max(0.0, min(1.0, t / 600 * 1.2 - (2 - min(2, HONDO[i])) * .1))
    return DIA_ if x >= 1 else luz(tinta([TINTE["rojo"], TINTE["brasa"], TINTE["ambar"], VELA_, SUAVE_], x), .10 + .90 * x)


ENTRADA = (3, 4, 2, 1, 0, 1, 2.5)                                          # qué tan lejos queda cada foco de la puerta
def md_llegue(i, t):                           # la luz entra contigo por la puerta, recorre la pieza y se queda con el color de la hora
    s = t - ENTRADA[i] * .6
    if s <= 0:
        return luz(TINTE["indigo"], .22)
    ola = math.exp(-((s - 1.1) / 1.0) ** 2)
    otra = math.exp(-((t - 5.2 - (4 - ENTRADA[i]) * .3) / .9) ** 2)
    c = funde(tinta(_t("indigo fucsia naranjo"), min(1.0, s / 2.4)), TINTE["oro"], max(ola, .9 * otra))
    c = luz(c, .30 + .40 * suave(min(1.0, s / 2)) + .30 * max(ola, otra))
    return funde(c, e_cielo(i, t), suave(max(0.0, min(1.0, (t - 7) / 4))))


def md_dormir(i, t):                           # 15 minutos: se va poniendo el sol dentro de la pieza, de la puerta hacia el fondo
    x = max(0.0, min(1.0, t / 900))
    f = .62 * (1 - x) ** 1.25 - .06 * (2 - min(2, HONDO[i])) * min(1.0, x * 4)
    return luz(tinta(_t("ambar naranjo brasa rojo"), x * 1.3 + .05 * math.sin(t / 8 + i)), max(0.0, f * (.94 + .06 * math.sin(t / 5 + HONDO[i])) if x < 1 else 0))


def md_siesta(i, t):                           # baja en 3 minutos, te deja dormir, y a los 20 vuelve de a poco
    if t < 1080:
        x = min(1.0, t / 180)
        return luz(tinta(_t("ambar violeta indigo"), x), .7 - .5 * suave(x))
    x = min(1.0, (t - 1080) / 180)
    return luz(tinta([TINTE["indigo"], TINTE["coral"], TINTE["ambar"], CALIDA_], x), .2 + .8 * suave(x))


_quieto = lambda *c: (lambda i, t: c[(0, 1, 2, 2, 1, 0, 2)[i]])
MI_DIA = {   # clave: nombre, para qué, función, segundos que dura (0 = se queda), colores de muestra, palabras
    "md_buenos": ("Buenos días", "Sale el sol en la pieza y queda luz de día", md_buenos, 0, (TINTE["naranjo"], CALIDA_, TINTE["celeste"]), "buenos dias manana levantarse"),
    "md_llegue": ("Llegué", "La luz te recibe desde la puerta", md_llegue, 0, _t("oro fucsia indigo"), "llegue bienvenida hola casa llegar volvi"),
    "md_dormir": ("Buenas noches", "Baja en 15 minutos y se apaga sola", md_dormir, 900, _t("ambar brasa rojo"), "buenas noches dormir acostarme sueno"),
    "md_listo": ("Arreglarme", "Luz pareja y fuerte para vestirte", _quieto(DIA_, DIA_, DIA_), 0, (DIA_, SUAVE_), "arreglarme vestirme espejo maquillaje ropa afeitarme ordenar limpiar"),
    "md_foco": ("Concentrarme", "Blanco para ver bien y azul al fondo", lambda i, t: SUAVE_ if ESCRITORIO[i] < 2 else tinta(_t("cobalto cielo"), .5 + .5 * math.sin(t / 8 + LADO[i])), 0, (SUAVE_, TINTE["cobalto"]), "concentrarme estudiar trabajar computador leer tarea"),
    "md_leer": ("Leer", "Cálida cerca, suave al fondo", lambda i, t: CALIDA_ if HONDO[i] == 0 else VELA_ if HONDO[i] == 1 else luz(TINTE["ambar"], .55), 0, (CALIDA_, TINTE["ambar"]), "leer libro lectura"),
    "md_peli": ("Ver una peli", "Oscura cerca y color detrás de la pantalla", lambda i, t: luz(tinta(_t("indigo cobalto violeta"), .5 + .5 * math.sin(t / 11 + LADO[i])), (.24, .42, .80)[int(min(2, HONDO[i]))]), 0, _t("indigo cobalto violeta"), "peli pelicula serie netflix cine tele television"),
    "md_camara": ("Cámara", "Cara bien iluminada y color de fondo", lambda i, t: SUAVE_ if HONDO[i] == 0 else luz(tinta(_t("fucsia violeta cobalto"), .5 + .4 * math.sin(t / 10) + .3 * LADO[i]), .62 + .3 * (HONDO[i] > 1)), 0, (SUAVE_, TINTE["fucsia"], TINTE["violeta"]), "camara foto fotos selfie video grabar tiktok videollamada historia"),
    "md_siesta": ("Siesta", "20 minutos, y te despierta de a poco", md_siesta, 1260, _t("ambar violeta indigo"), "siesta descansar descanso"),
    "md_despertar": ("Despertar lento", "El sol sale en 10 minutos", md_despertar, 600, (TINTE["rojo"], TINTE["ambar"], SUAVE_), "despertar alarma amanecer despertador"),
}
for _clave, (_n, _d, _f, _s, _c, _w) in MI_DIA.items():
    EFECTOS[_clave] = (_n, "", "Mi día", _d, list(_c), _f, .1, False)
    COLECCION["Mi día"].append(_clave)
    PALABRAS[_clave] = _w
    if _s:
        DURACION[_clave] = _s
DURACION["md_llegue"] = 12
CON_BLANCO |= {"md_buenos", "md_listo", "md_foco", "md_leer", "md_camara", "md_despertar"}
SE_APAGA = {"md_dormir": 15}                   # al terminar, se apagan de verdad
# ---------- Segunda tanda: cielos que cuentan una historia, tormentas y bosques ----------
def _nube(i, t, s="nub"):                  # una nube que pasa por delante y tapa un foco a la vez
    x, r = suceso(s, t, 11, 8)
    if x is None:
        return 0.0
    p = r.uniform(0, 6) + (r.random() < .5 and -3 or 3) * x
    return math.sin(math.pi * x) * math.exp(-(abs((VUELTA[i] - p + 3) % 6 - 3) / .8) ** 2)


def _relampago(s, i, t, cada, dura=1.6, prob=1.0, ancho=.55):
    """Fuerza 0..1 del relámpago en este foco: un aviso, el golpe y el resplandor que se va."""
    x, r = suceso(s, t, cada, dura)
    if x is None or r.random() > prob:
        return 0.0
    donde, va = r.randrange(6), r.choice((-1, 1))
    d = (VUELTA[i] - donde) * va % 6       # la descarga corre hacia un lado
    d = min(d, (6 - d) * 1.5)
    s_ = x * dura - d * .06
    if s_ <= 0:
        return 0.0
    golpe = math.exp(-(s_ - .36) / .38) if s_ > .36 else math.exp(-((s_ - .36) / .07) ** 2)
    return min(1.0, .55 * math.exp(-((s_ - .10) / .06) ** 2) + golpe) * math.exp(-d * ancho)


def ob_puesta(o, i, t):                    # el sol baja de verdad: dorado, naranjo, rojo, fucsia, violeta.  Después vuelve
    s = .5 - .5 * math.cos(2 * math.pi * t / 84 + .9)
    atras = min(2.0, HONDO[i]) / 2         # al fondo está el horizonte: ahí el color cálido dura más
    u = s * 1.02 + .26 * (1 - atras) - .20 * atras * (1 - s) + .05 * math.sin(t / 6 + LADO[i] * 1.3)
    c = tinta(o.pal, u)
    sol = cerca_de(LADO[i], .7 * math.sin(t / 27), 1.1) * atras
    f = .66 + .34 * sol * (1 - .5 * s) + .08 * math.sin(t / 3.8 + i * 1.9)
    if o.extra == "verde":                 # el rayo verde: un segundo, justo cuando el sol se esconde
        k = t % 84
        w = math.exp(-((k - 31) / 1.1) ** 2) * (.25 + .75 * atras)
        c, f = funde(c, TINTE["menta"], w), f + (1 - f) * w
    return luz(c, f * (1 - .30 * _nube(i, t)))


def ob_amanece(o, i, t):                   # noche, una línea de color al fondo, y el sol que sube hasta llenar la pieza
    s = .5 - .5 * math.cos(2 * math.pi * t / 90 + .5)
    atras = min(2.0, HONDO[i]) / 2
    u = s * 1.25 - .34 * (1 - atras) + .05 * math.sin(t / 5 + LADO[i])
    sol = cerca_de(u, 1.0, .38)
    return luz(tinta(o.pal, u), (.50 + .24 * s + .28 * sol + .06 * math.sin(t / 3.5 + i * 2)) * (1 - .22 * _nube(i, t, "nua")))


def ob_llamas(o, i, t):                    # todo el cielo prendido: las nubes ardiendo por debajo
    a = nz(f"lla{i}", t / 4.5)
    ola = .5 + .5 * math.sin(t / 4.8 - HONDO[i] * 1.25 + LADO[i] * .5)
    return luz(tinta(o.pal, .62 * a + .38 * ola + .12 * math.sin(t / 13)), .66 + .34 * ola ** 1.3 - .10 * a)


def ob_sol_tormenta(o, i, t):              # el sol se cuela por abajo mientras arriba se arma la tormenta
    atras = min(2.0, HONDO[i]) / 2
    u = atras * .95 + .16 * math.sin(t / 8 + LADO[i]) * (1 - .5 * atras)
    c, f = tinta(o.pal[:4], u), .56 + .34 * atras * (.75 + .25 * math.sin(t / 5 + LADO[i])) + .12 * nz(f"st{i}", t / 3)
    w = _relampago("sto", i, t, 10) * (1 - .55 * atras)
    return luz(funde(c, o.pal[4], w), f + (1 - f) * w)


def ob_electrica(o, i, t):                 # se arma, revienta y se calma; las descargas corren de foco en foco
    e = .5 - .5 * math.cos(2 * math.pi * t / 52 + 1.6)
    c = tinta(o.pal[:3], .5 + .5 * math.sin(t / 6 + HONDO[i] * .9 + LADO[i] * .7))
    f = .50 + .24 * nz(f"el{i}", t / (3.4 - 1.4 * e)) - .08 * e
    a = _relampago("ela", i, t, 6.5, 1.6, .35 + .65 * e, .42)
    b = _relampago("elb", i, t, 9, 1.5, .25 + .6 * e, .7)
    lejos = .30 * e * max(0.0, math.sin(t * .9) * math.sin(t * .37 + 1)) ** 2 * (HONDO[i] >= 1)      # resplandor adentro de la nube
    w = min(1.0, a + (1 - a) * .8 * b)
    c = funde(funde(c, o.pal[3], lejos), o.pal[3] if b > a else o.pal[4], w)
    f += lejos * .3
    return luz(c, f + (1 - f) * w)


def ob_granizo(o, i, t):                   # golpecitos de hielo por toda la pieza; a ratos se deja caer con todo
    e = .5 - .5 * math.cos(2 * math.pi * t / 26 + 2)
    c = tinta(o.pal[:3], .5 + .5 * math.sin(t / 7 + HONDO[i] + LADO[i] * .6))
    f, w = .44 + .14 * nz(f"gr{i}", t / 2.5), 0.0
    for j, cada in enumerate((1.0, 1.7)):
        n = t / cada + .37 * i + j * .5
        r = azar(f"pi{i}{j}", int(n))
        if r.random() < .25 + .7 * e:
            s = (n % 1) * cada - r.random() * cada * .35
            if s > -.12:
                w = max(w, (math.exp(-((s) / .06) ** 2) if s < 0 else math.exp(-s / .24)) * (.30 + .45 * r.random()))
    g = _relampago("gra", i, t, 15) * .85
    w = max(w, g)
    return luz(funde(c, o.pal[3], w), f + (1 - f) * w)


def ob_nieve(o, i, t):                     # copos grandes que bajan lento, desde el fondo hasta la puerta
    c, w = tinta(o.pal[:3], .5 + .5 * math.sin(t / 12 + HONDO[i] * .8 + LADO[i])), 0.0
    for j in range(3):
        x, r = suceso(f"ni{j}", t, 5 + j * 1.3, 4.6)
        if x is not None:
            lado = r.choice((-1, 1)) * math.cos(x * 3)
            w = max(w, cerca_de(HONDO[i], 3.1 - 4.4 * x, .6) * cerca_de(LADO[i], lado, 1.2))
    return luz(funde(c, o.pal[3], .9 * w), .50 + .12 * nz(f"nv{i}", t / 4) + .38 * w)


def ob_huracan(o, i, t):                   # el viento da vueltas, con rachas
    racha = nz("rac", t / 4)
    a = 2 * math.pi * (VUELTA[i] / 6 - t / 9 - .25 * math.sin(t / 7))
    b = (.5 + .5 * math.cos(a)) ** 1.5
    w = _relampago("hur", i, t, 13) * .9
    f = .42 + (.36 + .22 * racha) * b
    return luz(funde(tinta(o.pal[:3], .75 * b + .25 * nz(f"hu{i}", t / 2)), o.pal[3], w), f + (1 - f) * w)


def ob_escampa(o, i, t):                   # tormenta, se abre el cielo, sale el sol y aparece el arcoíris
    k = (t / 72) % 1
    atras = min(2.0, HONDO[i]) / 2
    abre, arco = suave(max(0.0, min(1.0, (k - .34 + .10 * atras) / .12))), suave(max(0.0, min(1.0, (k - .56) / .10)))
    fin = suave(max(0.0, min(1.0, (k - .90) / .10)))
    w = _relampago("esc", i, t, 8) * (1 - abre)
    gris = luz(funde(tinta(o.pal[:2], .5 + .5 * math.sin(t / 7 + i)), TINTE["luna"], w), .50 + .18 * nz(f"ec{i}", t / 2.5) + .3 * w)
    sol = luz(tinta(_t("ambar oro miel"), .5 + .5 * math.sin(t / 5 + i)), .80 + .20 * math.sin(t / 3 + HONDO[i]) ** 2)
    iris = luz(tinta(_t("rojo naranjo oro verde celeste violeta"), VUELTA[i] / 6 + t / 60, True), .92 + .08 * math.sin(t / 2.6 + i))
    return funde(funde(funde(gris, sol, abre), iris, arco), gris, fin)


def ob_cascada(o, i, t):                   # agua que cae sin parar, del fondo hacia la puerta
    a = nz(f"ca{LADO[i]}", t * 1.15 + HONDO[i] * 1.2)
    b = nz(f"cb{LADO[i]}", t * .5 + HONDO[i] * .6)
    return luz(funde(tinta(o.pal[:3], .6 * b + .25 * HONDO[i] / 2), o.pal[3], .75 * a ** 2), .48 + .46 * a ** 1.3)


def ob_niebla(o, i, t):                    # la niebla avanza entre los árboles y al fondo aparece el sol
    a = nz("nie", t / 5 + HONDO[i] * .55 + LADO[i] * .2)
    w = cerca_de(HONDO[i], 2, .9) * (.5 + .5 * math.sin(t / 9)) ** 2
    return luz(funde(tinta(o.pal[:3], a), o.pal[3], .85 * w), .48 + .32 * a + .20 * w)


def ob_volcan(o, i, t):                    # la tierra late, y cada tanto hace erupción
    x, r = suceso("vol", t, 17, 8)
    c, f = tinta(o.pal[:3], .15 + .5 * nz(f"vo{i}", t / 2.2)), .44 + .22 * nz(f"vp{i}", t / 2.6) + .08 * math.sin(t * 1.1) ** 2
    if x is not None:
        s = x * 8 - (2 - min(2.0, HONDO[i])) * .55
        w = math.exp(-((s - .6) / .42) ** 2) if 0 < s < .6 else math.exp(-(s - .6) / 2.1) * (.75 + .25 * nz(f"vq{i}", t * 2)) if s >= .6 else 0.0
        c, f = funde(c, o.pal[3], w), f + (1 - f) * w
    return luz(c, f)


def ob_estrellas(o, i, t):                 # noche de cerro: estrellas que titilan y una fugaz que cruza la pieza
    c = tinta(o.pal[:3], .5 + .5 * math.sin(t / 13 + HONDO[i] * .9 - LADO[i] * .5))
    x, _ = suceso(f"tt{i}", t, 6, 2.2)
    w = .45 * math.sin(math.pi * x) ** 2 if x is not None else 0.0
    x, r = suceso("fug", t, 8, 3)
    if x is not None:
        d = (VUELTA[i] - r.randrange(6)) * r.choice((-1, 1)) % 6 * .16
        s = x * 3 - d
        if d < .7 and s > 0:
            w = max(w, math.exp(-((s - .25) / .12) ** 2) if s < .25 else math.exp(-(s - .25) / .5))
    return luz(funde(c, o.pal[3], w), .44 + .08 * nz(f"es{i}", t / 4) + .46 * w)


OBRAS2 = {
    # atardeceres y amaneceres
    "llamas": ("Cielo en llamas", ob_llamas, "fucsia rojo brasa naranjo oro", "Todas las nubes prendidas, rojo y naranjo", "llamas cielo fuego arrebol nubes atardecer fuerte"),
    "mar": ("Atardecer en el mar", ob_puesta, "oro naranjo rojo fucsia violeta indigo", "El sol baja de dorado a violeta", "atardecer mar puesta sol ocaso playa"),
    "rosado": ("Mar rosado", ob_puesta, "ambar coral rosa fucsia magenta violeta", "Un atardecer completo en rosados", "rosado rosada atardecer pink"),
    "tropical": ("Atardecer tropical", ob_puesta, "oro coral fucsia violeta cobalto turquesa", "Coral, fucsia y al final turquesa", "tropical atardecer caribe isla hawaii"),
    "rayoverde": ("Rayo verde", ob_puesta, "oro ambar naranjo rojo ciruela indigo", "Justo al esconderse el sol, un destello verde", "verde atardecer raro magia", "verde"),
    "solrojo": ("Sol rojo", ob_puesta, "naranjo brasa rojo vino ciruela", "Rojo intenso hasta que anochece", "rojo atardecer intenso sangre"),
    "soltormenta": ("Sol y tormenta", ob_sol_tormenta, "indigo violeta coral ambar luna", "Naranjo al fondo, relámpagos encima", "atardecer tormenta nubes dramatico"),
    "cordillera": ("Amanecer en la cordillera", ob_amanece, "indigo violeta rosa naranjo oro", "La luz asoma detrás de los cerros", "amanecer cordillera andes cerro montana santiago"),
    "alba": ("Amanecer en el mar", ob_amanece, "azul cobalto fucsia coral ambar", "Del azul de la noche al sol saliendo", "amanecer mar alba aurora manana"),
    "primera": ("Primera luz", ob_amanece, "cobalto celeste rosa miel oro", "Celeste, rosado y sol suave", "amanecer primera luz suave temprano"),
    # tormentas y naturaleza
    "electrica": ("Tormenta eléctrica", ob_electrica, "indigo azul violeta luna hielo", "Crece, revienta en rayos y se calma", "electrica tormenta rayos rayo relampagos truenos fuerte"),
    "granizo": ("Tormenta de granizo", ob_granizo, "cobalto indigo cielo luna", "Golpecitos de hielo que caen cada vez más", "granizo tormenta hielo piedras granizada"),
    "tbosque": ("Tormenta en el bosque", ob_tormenta, "verde turquesa cobalto luna", "Hojas verdes y rayos entre los árboles", "tormenta bosque lluvia sur"),
    "huracan": ("Huracán", ob_huracan, "azul cobalto agua luna", "Viento que da vueltas, con rachas", "huracan viento ciclon tornado temporal"),
    "nevazon": ("Nevazón", ob_nieve, "azul cobalto hielo luna", "Copos grandes que bajan lento", "nieve nevazon nevar copos invierno navidad"),
    "escampa": ("Después de la lluvia", ob_escampa, "cobalto indigo", "Tormenta, sol y arcoíris", "arcoiris escampa despues lluvia sol"),
    "bosquealba": ("Bosque al amanecer", ob_bosque, "menta turquesa verde ambar", "Rayos de sol entre los árboles", "bosque amanecer rayos sol manana"),
    "cascada": ("Cascada", ob_cascada, "turquesa agua celeste luna", "Agua que cae sin parar", "cascada catarata agua rio salto"),
    "niebla": ("Niebla", ob_niebla, "turquesa menta hielo miel", "Avanza entre los árboles y asoma el sol", "niebla neblina bruma chiloe"),
    "volcan": ("Volcán", ob_volcan, "vino rojo brasa oro", "La tierra late y hace erupción", "volcan erupcion villarrica lava explosion"),
    # mar y noche
    "arrecife": ("Arrecife", ob_agua, "celeste turquesa fucsia oro", "Agua turquesa con peces de colores", "arrecife coral corales peces snorkel buceo"),
    "fondo": ("Bajo el agua", ob_agua, "azul cobalto cielo agua", "Rayos de sol que bajan por el azul", "bajo agua fondo buceo profundo azul"),
    "estrellas": ("Lluvia de estrellas", ob_estrellas, "azul indigo violeta luna", "Titilan, y de repente cruza una fugaz", "estrellas fugaz fugaces cielo elqui noche"),
}
for _k2, (_n, _m, _c, _d, _w, *_x) in OBRAS2.items():
    _clave = "ob_" + _k2
    EFECTOS[_clave] = (_n, "", "Ambientes", _d, _t(_c)[:4], _Obra(_m, _t(_c), *_x), .05, False)
    COLECCION["Ambientes"].append(_clave)
    PALABRAS[_clave] = _w
# Una escena por foto: los colores salen de la foto misma.  grupo | foto | cuadro | nombre | movimiento | colores | qué es
OBRAS3 = """A|2168|0|Playa dorada|puesta|oro naranjo rojo rosa violeta indigo|El sol baja de dorado a rosa
A|1191|0|Palmera al sol|puesta|oro ambar naranjo coral fucsia violeta|El sol baja de dorado a coral
A|1170|0|Palmeras al atardecer|puesta|oro ambar naranjo rojo magenta indigo|El sol baja de dorado a rojo
A|3100|0|Orilla al atardecer|puesta|oro ambar naranjo rosa magenta azul|El sol baja de dorado a rosa
A|38948|0|Mar abierto|puesta|oro ambar naranjo coral ciruela indigo|El sol baja de dorado a coral
A|44496|0|Playa tranquila|puesta|oro ambar naranjo rojo vino violeta|El sol baja de dorado a rojo
A|4999|0|Bahía desde el aire|llamas|ambar naranjo brasa rojo oro|El cielo prendido en ámbar y naranjo
A|4695|0|Nubes sobre los cerros|amanece|cielo celeste rosa ambar oro|De azul cielo a dorado, despacito
A|4998|0|Lago encendido|puesta|oro ambar lima fucsia violeta indigo|El sol baja de dorado a fucsia
A|28339|1|Neblina al amanecer|amanece|turquesa menta cobalto ambar oro|De turquesa a dorado, despacito
A|31746|0|Rocas y espuma|puesta|oro ambar coral rosa agua cobalto|El sol baja de dorado a rosa
A|31629|0|Antes del amanecer|amanece|azul indigo cobalto rosa naranjo|De azul a naranjo, despacito
A|19243|0|Amanecer con nieve|amanece|cobalto cielo rosa naranjo oro|De cobalto a dorado, despacito
A|3981|0|El faro|puesta|oro ambar naranjo rosa violeta azul|El sol baja de dorado a rosa
A|30468|0|Amanecer en la ciudad|amanece|cobalto violeta coral ambar oro|De cobalto a dorado, despacito
A|3394|1|Pinos al atardecer|puesta|oro ambar naranjo rosa violeta indigo|El sol baja de dorado a rosa
A|4357|3|Cerros al amanecer|amanece|azul indigo violeta fucsia ambar|De azul a ámbar, despacito
A|27028|0|Valle al amanecer|amanece|cobalto menta pasto ambar oro|De cobalto a dorado, despacito
A|5372|0|Golfo escondido|puesta|oro ambar coral fucsia violeta|El sol baja de dorado a fucsia
A|5031|0|Sabana|llamas|vino rojo naranjo ambar oro|El cielo prendido en rojo vino y rojo
A|31607|0|Sol sobre el bosque|amanece|cobalto cielo coral naranjo ambar|De cobalto a ámbar, despacito
A|15169|0|Océano de fuego|llamas|rojo brasa naranjo ambar oro|El cielo prendido en rojo y rojo brasa
A|11038|0|Golden Gate|puesta|oro ambar naranjo coral violeta cobalto|El sol baja de dorado a coral
A|44370|0|Volando sobre el mar|puesta|oro ambar rojo magenta indigo|El sol baja de dorado a magenta
A|44500|0|Terraza al mar|puesta|oro ambar naranjo rosa magenta azul|El sol baja de dorado a rosa
A|5002|0|Lago rojo|llamas|vino rojo brasa naranjo ambar|El cielo prendido en rojo vino y rojo
A|4204|0|Desde el avión|puesta|rosa fucsia violeta cobalto azul indigo|El sol baja de dorado a cobalto
A|3133|0|El sol se esconde|puesta|oro ambar naranjo rojo vino violeta|El sol baja de dorado a rojo
A|28844|0|Cordillera al atardecer|puesta|oro naranjo rosa magenta violeta azul|El sol baja de dorado a magenta
A|34363|0|Reflejo en el agua|olas|cobalto violeta naranjo oro|Olas en cobalto que revientan en dorado
A|1183|0|Sol sobre las colinas|puesta|oro ambar naranjo fucsia violeta cobalto|El sol baja de dorado a fucsia
A|21168|0|Otoño dorado|amanece|cielo violeta brasa naranjo oro|De azul cielo a dorado, despacito
P|51500|0|Olas turquesa|olas|agua celeste cobalto luna|Olas en aguamarina que revientan en blanco luna
P|1564|0|Arena blanca|agua|cielo celeste turquesa oro|Reflejos en azul cielo y celeste
P|5369|0|Isla tropical|agua|agua celeste cielo turquesa|Reflejos en aguamarina y celeste
P|5016|0|Ola tras ola|olas|celeste cielo cobalto agua|Olas en celeste que revientan en aguamarina
P|4645|0|Bajo la palmera|bosque|turquesa celeste cielo oro|Hojas en turquesa y sol que se cuela
P|4078|0|Rompiente|olas|menta turquesa celeste oro|Olas en menta que revientan en dorado
P|1954|0|Caleta|agua|turquesa menta agua oro|Reflejos en turquesa y menta
P|4157|0|Fuegos en la playa|estrellas|indigo azul violeta oro|Titilan, y a veces cruza una
P|1085|0|Rocas al sol|olas|cobalto celeste agua oro|Olas en cobalto que revientan en dorado
P|44391|0|Islote|agua|cobalto menta turquesa lima|Reflejos en cobalto y menta
P|42498|0|Península|agua|agua celeste cielo turquesa|Reflejos en aguamarina y celeste
P|4692|0|Isla perdida|agua|agua celeste oro turquesa|Reflejos en aguamarina y celeste
P|5371|0|Playa escondida|agua|turquesa menta agua oro|Reflejos en turquesa y menta
P|44397|0|Roqueríos|olas|menta turquesa celeste oro|Olas en menta que revientan en dorado
P|44974|0|Peces de colores|agua|celeste cobalto fucsia oro|Reflejos en celeste y cobalto
P|2091|0|Espuma turquesa|olas|celeste turquesa menta luna|Olas en celeste que revientan en blanco luna
P|44372|0|Mar profundo|agua|agua celeste cielo turquesa|Reflejos en aguamarina y celeste
P|48527|0|Olas gigantes|olas|azul cobalto celeste luna|Olas en azul que revientan en blanco luna
P|5363|0|Muelle y lanchas|agua|agua celeste turquesa cobalto|Reflejos en aguamarina y celeste
P|4291|0|Cardumen|orbita|celeste cielo cobalto azul|Celeste y azul cielo dando la vuelta
P|7194|0|La gran ola|olas|agua celeste cobalto luna|Olas en aguamarina que revientan en blanco luna
P|25163|0|Sol en el agua|agua|celeste turquesa agua oro|Reflejos en celeste y turquesa
P|4466|0|El cielo desde abajo|agua|celeste cielo cobalto turquesa|Reflejos en celeste y azul cielo
P|4045|0|Piscina|agua|cielo oro turquesa celeste|Reflejos en azul cielo y dorado
P|5008|0|Bahía turquesa|agua|menta turquesa celeste oro|Reflejos en menta y turquesa
P|4465|0|Tortuga marina|agua|azul cobalto turquesa oro|Reflejos en azul y cobalto
B|572|0|Salto escondido|cascada|verde pasto turquesa luna|Agua que cae en verde y verde pasto
B|41574|0|Sendero|bosque|pasto verde menta ambar|Hojas en verde pasto y sol que se cuela
B|5040|1|Árboles gigantes|bosque|verde menta pasto oro|Hojas en verde y sol que se cuela
B|51110|0|Destellos entre hojas|bosque|turquesa verde celeste oro|Hojas en turquesa y sol que se cuela
B|41575|0|Camino al anochecer|bosque|cobalto turquesa menta ambar|Hojas en cobalto y sol que se cuela
B|32977|0|Entre palmeras|bosque|verde pasto menta oro|Hojas en verde y sol que se cuela
B|6806|0|Aguacero tropical|lluvia|verde menta turquesa lima|Gotas sobre verde y menta
B|2187|0|Mañana de niebla|niebla|celeste turquesa menta miel|Bruma en celeste que avanza
B|2846|0|Ventana con lluvia|lluvia|cobalto indigo cielo ambar|Gotas sobre cobalto y índigo
B|20311|0|Lluvia en el auto|lluvia|menta agua celeste cobalto|Gotas sobre menta y aguamarina
B|18310|1|Hojas mojadas|bosque|verde menta turquesa miel|Hojas en verde y sol que se cuela
B|25106|0|Nevada lenta|nieve|celeste cielo cobalto azul|Copos que bajan lento
B|18354|0|Copos azules|nieve|celeste cielo cobalto azul|Copos que bajan lento
B|48402|0|Hielo ártico|agua|cobalto cielo celeste luna|Reflejos en cobalto y azul cielo
B|46384|0|Niágara|cascada|turquesa menta agua luna|Agua que cae en turquesa y menta
B|11060|0|Iguazú|cascada|verde menta celeste luna|Agua que cae en verde y menta
B|50566|0|Cascada al sol|cascada|verde turquesa celeste oro|Agua que cae en verde y turquesa
B|48407|0|Cascada con arcoíris|escampa|cobalto indigo|Agua, sol y arcoíris
B|539|0|Agua que cae|cascada|ambar miel celeste luna|Agua que cae en ámbar y miel
B|9598|0|Hojas de otoño|seda|brasa naranjo ambar oro|Rojo brasa y naranjo que pasan suave
B|1168|0|Flores rosadas|seda|fucsia magenta rosa celeste|Fucsia y magenta que pasan suave
B|4881|0|Campo de girasoles|bosque|verde pasto celeste oro|Hojas en verde y sol que se cuela
B|1186|0|Flores silvestres|seda|celeste cielo menta rosa|Celeste y azul cielo que pasan suave
T|4422|0|Tormenta nocturna|electrica|indigo magenta coral ambar luna|Crece, revienta y se calma
T|45239|0|Mar bravo|olas|turquesa agua cobalto luna|Olas en turquesa que revientan en blanco luna
T|47698|1|Dentro de la nube|tormenta|azul indigo cobalto violeta|Nubes en azul y relámpagos lejos
T|9681|0|Frente de tormenta|electrica|cobalto turquesa azul hielo luna|Crece, revienta y se calma
T|4423|0|Tormenta en la montaña|tormenta|indigo cobalto cielo coral|Nubes en índigo y relámpagos lejos
T|48524|0|Olas contra las rocas|olas|turquesa agua celeste miel|Olas en turquesa que revientan en miel
N|4455|0|Tokio desde arriba|neon|ambar oro rojo cobalto brasa|Ámbar, dorado y rojo que se turnan
N|41375|3|Ciudad al anochecer|neon|rojo indigo rosa azul naranjo|Rojo, índigo y rosa que se turnan
N|1238|0|Luz de neón|neon|indigo violeta fucsia celeste azul|Índigo, violeta y fucsia que se turnan
N|5399|0|Autopista neón|neon|agua celeste fucsia cobalto violeta|Aguamarina, celeste y fucsia que se turnan
N|18146|0|Partículas moradas|bichos|violeta magenta fucsia|Lucecitas que aparecen solas
N|14166|0|Túnel de luz|orbita|celeste cobalto agua violeta|Celeste y cobalto dando la vuelta
N|31600|0|Estructuras de luz|galaxia|azul cobalto agua violeta luna|Brazos en azul y cobalto que giran
N|4331|0|Tráfico con lluvia|lluvia|indigo oro cobalto cielo|Gotas sobre índigo y dorado
N|4332|0|Nueva York con lluvia|neon|rojo rosa indigo cobalto ambar|Rojo, rosa y índigo que se turnan
N|4338|0|Esquina de noche|ruta|indigo azul oro brasa|Luces que pasan una tras otra
N|4067|0|Túnel|ruta|azul rosa fucsia rojo|Luces que pasan una tras otra
N|4150|0|Rueda de Londres|neon|fucsia ambar cobalto oro violeta|Fucsia, ámbar y cobalto que se turnan
N|1773|0|Chicago|neon|cobalto ambar celeste naranjo azul|Cobalto, ámbar y celeste que se turnan
N|4148|0|Vía Láctea|galaxia|azul indigo violeta cobalto luna|Brazos en azul y índigo que giran
N|4040|0|Aurora al amanecer|aurora|cobalto violeta rosa naranjo ambar|Cortinas en cobalto y violeta
N|4036|0|Aurora amarilla|aurora|lima verde indigo violeta|Cortinas en verde lima y verde
N|4033|0|Aurora verde|aurora|pasto verde menta violeta|Cortinas en verde pasto y verde
N|4034|0|Aurora rosada|aurora|rosa magenta violeta menta lima|Cortinas en rosa y magenta
N|4038|0|Aurora azul|aurora|agua celeste cobalto violeta|Cortinas en aguamarina y celeste
N|1704|0|Estrellas sobre el lago|estrellas|azul cobalto violeta miel|Titilan, y a veces cruza una
N|4124|0|Mil estrellas|estrellas|azul indigo cobalto luna|Titilan, y a veces cruza una
N|1610|0|Espacio|galaxia|azul indigo violeta magenta luna|Brazos en azul y índigo que giran
N|4433|3|Luna llena|hondo|azul cobalto miel|Azul profundo que respira
N|4064|0|Fuegos artificiales|estrellas|indigo violeta rojo oro|Titilan, y a veces cruza una
N|683|3|Chispas|brasas|vino brasa ambar oro|Brasas que respiran
N|38|0|Luces de fiesta|bichos|cobalto violeta oro|Lucecitas que aparecen solas
E|1243|0|Leña|brasas|rojo brasa naranjo oro|Brasas que respiran
E|48299|3|Brasas al viento|brasas|rojo brasa naranjo oro|Brasas que respiran
E|514|3|Noche de camping|brasas|vino brasa naranjo ambar|Brasas que respiran
E|44562|0|Luces de Navidad|bichos|rojo verde oro|Lucecitas que aparecen solas
E|4403|0|Templo en Japón|dos|rojo brasa cobalto|Rojo y cobalto, frente a frente
E|4691|0|Venecia|agua|cobalto turquesa ambar oro|Reflejos en cobalto y turquesa
E|4149|0|Dunas del Sahara|seda|naranjo ambar coral cielo|Naranjo y ámbar que pasan suave
E|4049|0|Cactus al atardecer|puesta|ambar naranjo rojo vino cobalto indigo|El cielo rojo y la noche que llega"""
FOTOS, DE_FOTO = {}, {}
for _l in OBRAS3.split("\n"):
    _g, _id, _cu, _n, _m, _c, _d = _l.split("|")
    _clave = "ob_f" + _id
    EFECTOS[_clave] = (_n, "", "Ambientes", _d, _t(_c)[:4], _Obra(globals()["ob_" + _m], _t(_c)), .05, False)
    COLECCION["Ambientes"].append(_clave)
    PALABRAS[_clave] = _n.lower().translate(str.maketrans("áéíóúñ", "aeioun"))
    FOTOS[_clave] = [int(_id), int(_cu)]
    DE_FOTO.setdefault(_g, []).append("f" + _id)
EN_ORDEN = [(g, ["ob_" + x for x in v.split() + sum((DE_FOTO[y] for y in z), [])]) for g, v, z in (
    ("Atardeceres y amaneceres", "llamas mar rosado cordillera tropical soltormenta ipanema alba angeles rayoverde solrojo primera desierto", "A"),
    ("Bosques y tormentas", "electrica bosque granizo tbosque bosquealba tormenta volcan huracan escampa cascada nevazon niebla aurora selva fogata luciernagas lava", "TB"),
    ("Playa y mar", "bora surf arrecife fondo beachclub marnoche hielo", "P"),
    ("Noche y ciudad", "miami estrellas tokio medianoche ruta galaxia lluvia eclipse", "N"),
    ("Elegantes", "whisky orquidea duelo rosas velas amatista", "E"))]


# ---------- Estudiar: cuánta luz y de qué color el fondo.  Lo blanco no se mueve, para no distraer ----------
ESTUDIO = {}
for _nivel, (_cer, _med, _fon) in {"poca": ((VELA_, .60), (VELA_, .36), .40), "media": ((CALIDA_, .86), (SUAVE_, .80), .66), "harta": ((DIA_, 1), (DIA_, 1), 1)}.items():
    for _col, _pal in {"blanco": None, "azul": "cobalto cielo", "verde": "turquesa menta", "violeta": "violeta indigo", "ambar": "ambar naranjo", "rosado": "fucsia rosa"}.items():
        def _est(i, t, a=_cer, b=_med, f=_fon, p=_pal):
            h = ESCRITORIO[i]
            return luz(*a) if h == 0 else luz(*b) if h == 1 else luz(tinta(_t(p), .5 + .5 * math.sin(t / 14 + LADO[i])), f) if p else luz(a[0], f)
        _clave = f"est_{_nivel}_{_col}"
        ESTUDIO[_clave] = 1
        EFECTOS[_clave] = ("Estudiar", "", "Mi día", {"poca": "Poca luz", "media": "Luz media", "harta": "Harta luz"}[_nivel] + (f", fondo {_col.replace('ambar', 'ámbar')}" if _pal else ", todo blanco"),
                           [_cer[0], _t(_pal)[0] if _pal else _med[0]], _est, .1, False)
CON_BLANCO |= set(ESTUDIO)
DIRECTO = {k for l in COLECCION.values() for k in l} | set(ESTUDIO) | {"pintar"}
PALABRAS["cielo"] = "hora automatico ahora sol"


def es_directo(modo):
    r = MIO.get("receta") if modo == "mi_efecto" else None
    return modo in DIRECTO or bool(r and r.get("clave") in DIRECTO) or (modo == "mi_efecto" and MIO["mov"] == "Fijo")


def ajuste_recomendado(k):
    """(velocidad, brillo) con que parte cada efecto.  Todos parten a tope; los de dormir ya vienen bajos (ver BAJITOS)."""
    return AJUSTE_REC.get(k, (100, 100))[0], 100


# ---------- De la pantalla a la pieza ----------
# En la página los colores se ven más intensos y más claros de lo que llegaban a la pieza.  Aquí se arregla:
#  - el color de cada foco se hace un poco más puro, sin bajarle la fuerza;
#  - los focos a media fuerza suben (lo apagado sigue apagado), y si todo el efecto es bajito, sube entero.
# Los que son para dormir no se tocan: esos tienen que ser bajos.
BAJITOS = {"p_buenas_noches": 100, "p_despertar": 100, "es_dormirse": 70, "es_celu_f": 70, "es_bano_f": 60, "es_peli_f": 85, "es_hora": 100, "cielo": 100, **dict.fromkeys(BAJOS_500, 100)}   # clave -> fuerza %
POT = {}


def _puro(c):
    """En la ampolleta los colores con algo de blanco se ven pálidos: se les saca, sin cambiar el tono ni la fuerza.  Los blancos se quedan."""
    m, n = max(c), min(c)
    if m <= 0 or n / m > .5:
        return c
    q = .85 * n * min(1.0, (.5 - n / m) / .12)
    return tuple((v - q) * m / (m - q) for v in c)


def _fuerte(x):
    """Cuánto de su tope da un foco.  Lo apagado sigue apagado, pero lo que está a media fuerza sale casi entero: .1 -> .27, .2 -> .49, .5 -> .88 (con 6 quedaba todo parejo y sin gracia)"""
    return 1 - (1 - max(0.0, min(1.0, x))) ** 3


def _azul(c):
    """Deja cada color con toda la luz que puede dar la ampolleta, sin ponerlo pálido: sube el color del medio y le da cuerpo al azul."""
    r, g, b = _azul_puro(c)
    m, n = max(r, g, b), min(r, g, b)
    if m <= 0 or n / m > .5:
        return (r, g, b)
    return tuple(m * (v / m) ** .84 if n < v < m else v for v in (r, g, b))


def _azul_puro(c):
    """El azul puro es el color que menos alumbra en una ampolleta.  Con una pizca de verde se ve igual de azul y bastante más fuerte."""
    r, g, b = c
    if b <= 0 or b < g or r > .35 * b:
        return c
    return (r, max(g, .13 * b * (1 - r / (.35 * b))), b)


LUZ = {"si": 0}                            # "Más luz": 1 = los dos focos de cerca pasan a luz blanca, 2 = los cuatro de cerca, sea cual sea el efecto
LUZ_CERCA = {1: dict.fromkeys((2, 3), (255, 196, 137)), 2: dict.fromkeys((1, 2, 3, 4), (255, 209, 163))}


def a_la_pieza(cols, modo):
    """Los colores de los focos (todos juntos) -> lo que se le manda a cada ampolleta."""
    if es_directo(modo):                                               # la colección ya viene con su luz bien repartida
        return [_azul(c) for c in cols]
    if modo in BAJITOS:
        return [escala(c, BAJITOS[modo] / 100) for c in cols]
    if modo in CON_SOMBRA:
        return [_azul(_puro(tuple(255 * _fuerte(max(c) / 255) * (max(0.0, v) / max(c)) ** 1.15 for v in c))) if max(c) > 0 else NEGRO for c in cols]
    ahora, tope = time.time(), max(max(c) for c in cols) / 255
    antes, t0 = POT.get(modo, (0.0, 0.0))                              # cada efecto lleva su cuenta, así se pueden mezclar dos
    if not 0 <= ahora - t0 < 2:
        antes = 0.0
    tope = max(tope, .4, antes * math.exp(-max(0.0, min(1.0, ahora - t0)) / 12))      # recuerda lo más fuerte de los últimos segundos
    POT[modo] = (tope, ahora)
    sube, g = 1 / tope, 1.0 if EFECTOS[modo][2] == "Para el día a día" or EFECTOS[modo][2] in GRUPOS_DIA else 1.2
    e = .8 if EFECTOS[modo][7] else .25
    limpio = (lambda c: c) if g == 1.0 or modo in CON_BLANCO else _puro
    sale = []
    for c in cols:
        m = max(c)
        p = min(1.0, m / 255 * sube) ** e * min(1.0, m / 4) if m > 0 else 0
        if not EFECTOS[modo][7]:                                       # los de música sí necesitan subir y bajar
            p = _fuerte(m / 255 * sube)
        sale.append(_azul(limpio(tuple(255 * p * (max(0.0, v) / m) ** (1 if modo in CON_BLANCO else g) for v in c))) if m > 0 else NEGRO)
    return sale


FOCOS = {"on": "1111111"}                      # los focos que la persona quiere prendidos (6 focos y la tele), con cualquier efecto


def poner_focos(x):
    if re.match("[01]{7}$", x or "") and "1" in x:
        FOCOS["on"] = x


def colores_pieza(modo, t, brillo):
    """Los 7 colores (6 focos y la tele) calculados en el MISMO instante."""
    def crudos(fn, t, modo):
        cols = []
        for k in range(N + 1):
            try:
                cols.append(tuple(max(0, min(255, v)) for v in fn(k, t)))
            except Exception as e:
                print("  error en el efecto:", e, flush=True)
                cols.append(NEGRO)
        return a_la_pieza(cols, modo)
    r = MIO.get("receta") if modo == "mi_efecto" else None
    cols = colores_receta(r, t, crudos) if r else crudos(EFECTOS[modo][5], t, modo)
    if LUZ["si"] and modo not in ("pintar", "tocar") and modo not in DURACION and not (r and (r["tipo"] == "turnos" or r.get("clave") in DURACION)):
        cols = [LUZ_CERCA[LUZ["si"]].get(i, c) for i, c in enumerate(cols)]
    cols = [c if FOCOS["on"][i] == "1" else NEGRO for i, c in enumerate(cols)]
    return [tuple(int(max(0, min(255, round(v * brillo)))) for v in c) for c in cols]


# ======================================================================
#  PERFECCIONAR Y MEZCLAR: una "receta" es un texto que va en el movimiento de "mi efecto"
#    =clave;r1;f1.4;x101111     la luz de esa clave con tus colores (r = al revés, f = contraste, x = focos prendidos)
#    mitad|A|B                  la A a la izquierda y la B a la derecha
#    turnos|1|A:0.2|B:0.2       minutos de cada una; con 1 vuelve a empezar, con 0 se queda en la última ("_" = apagada)
# ======================================================================
def _clave_ok(k):
    return k in EFECTOS and not EFECTOS[k][7] and EFECTOS[k][2] != "Creado por ti"


def leer_receta(mov):
    """texto -> dict, o None si no es una receta válida"""
    try:
        if mov.startswith("="):
            k, *ops = mov[1:].split(";")
            r = {"tipo": "=", "clave": k, "revez": False, "fuerza": 1.0, "focos": "111111"}
            for o in ops:
                if o[0] == "r":
                    r["revez"] = o[1:] == "1"
                elif o[0] == "f":
                    r["fuerza"] = max(.3, min(3.0, float(o[1:])))
                elif o[0] == "x" and re.match("[01]{6}$", o[1:]):
                    r["focos"] = o[1:]
            return r if _clave_ok(k) or (k[:1] == "@" and k[1:] in MOVS_MIO) else None
        q, *p = mov.split("|")
        if q == "mitad" and len(p) == 2 and all(map(_clave_ok, p)):
            return {"tipo": "mitad", "claves": p}
        if q == "turnos" and 2 <= len(p) <= 13:
            pasos = [(x.split(":")[0], max(.05, min(600.0, float(x.split(":")[1])))) for x in p[1:]]
            return {"tipo": "turnos", "vuelve": p[0] == "1", "pasos": pasos} if all(k == "_" or _clave_ok(k) for k, _ in pasos) else None
    except Exception:
        pass
    return None


def paleta_de(k):
    """Los colores con que se puede editar un efecto"""
    v = EFECTOS[k]
    if k in COREO_DE:
        c = COREO_DE[k]
        return [tuple(c[3][int(x)]) for x in c[0]] if not c[1] else [tuple(x) for x in c[3]]
    return [tuple(x) for x in v[4]][:8]


def con_colores(k, cols):
    """El efecto k, con otra paleta -> función (foco, segundos)"""
    fn, viejos = EFECTOS[k][5], paleta_de(k)
    cols = [tuple(c) for c in cols] or viejos
    if cols == viejos:
        return fn
    if k in COREO_DE and not COREO_DE[k][1]:
        return lambda i, t: cols[k_(i) % len(cols)]
    if isinstance(fn, _Obra):
        return fn.con(cols)
    if isinstance(fn, _Variante):
        otra = _Variante(fn.mov, cols)
        otra.vel, otra.des, otra.orden = fn.vel, fn.des, fn.orden
        return otra
    if isinstance(fn, _Escena):
        return _Escena(fn.mov, cols)
    # los demás no tienen paleta propia: a cada color que sale se le busca el más parecido de antes y se cambia por el nuevo
    puro = lambda c: tuple(v / max(max(c), 1) for v in c)
    pares = [(puro(a), puro(cols[j % len(cols)]), max(cols[j % len(cols)]) / max(1, max(a))) for j, a in enumerate(viejos) if max(a) > 0]

    def otra(i, t):
        c = fn(i, t)
        m = max(c)
        if m <= 0 or not pares:
            return c
        p = puro(c)
        w = [1 / (.01 + sum((x - y) ** 2 for x, y in zip(p, a))) ** 2 for a, _, _ in pares]
        z = sum(w)
        sal = [sum(q * b[j] * min(1.5, f) for q, (_, b, f) in zip(w, pares)) / z for j in range(3)]
        return tuple(min(255, m * x) for x in sal)
    return otra


def fabricar_receta(r, colores):
    if r["tipo"] != "=":
        def muestra(i, t):                                              # para dibujarla en la página
            t = max(0.0, t - (r.get("t0") or 0))
            if r["tipo"] == "mitad":
                k = r["claves"][0 if k_(i) < 3 else 1]
            else:
                k, t, _, _ = _turno(r, t)
            return NEGRO if k == "_" else EFECTOS[k][5](i, t * rapidez_modo(k))
        return muestra
    k = r["clave"]
    base = _fabricar_mio(colores, k[1:]) if k[0] == "@" else con_colores(k, colores)
    apura = (2.5 if k[1:] in MOV_TRANQUILOS else .5 if k[1:] in CLASE_VIVA else 1.0) if k[0] == "@" else rapidez_modo(k)

    def fn(i, t):
        f = k_(i)
        if r["focos"][f] == "0":
            return NEGRO
        c = base(5 - f if r["revez"] else f, t * apura)
        m = max(c) / 255
        return c if r["fuerza"] == 1 or m <= 0 else tuple(v * min(1.0, m) ** (r["fuerza"] - 1) for v in c)
    return fn


def _turno(r, t):
    """(clave, segundos adentro, siguiente, cuánto falta)"""
    total = sum(m for _, m in r["pasos"]) * 60
    if r["vuelve"]:
        t %= total
    for j, (k, m) in enumerate(r["pasos"]):
        if t < m * 60 or (j == len(r["pasos"]) - 1 and not r["vuelve"]):
            ultimo = j == len(r["pasos"]) - 1
            return k, t, None if ultimo and not r["vuelve"] else r["pasos"][(j + 1) % len(r["pasos"])][0], m * 60 - t
        t -= m * 60


def colores_receta(r, t, crudos):
    """Los colores de la pieza para una receta; cada luz se calcula igual que cuando está sola."""
    if r.get("t0") is None or t < r["t0"]:
        r["t0"] = t
    t -= r["t0"]
    de = lambda k, s: [NEGRO] * (N + 1) if k == "_" else crudos(EFECTOS[k][5], s * rapidez_modo(k), k)
    if r["tipo"] == "mitad":
        a, b = de(r["claves"][0], t), de(r["claves"][1], t)
        return [a[j] if k_(j) < 3 else b[j] for j in range(N + 1)]
    if r["tipo"] == "turnos":
        k, s, sigue, falta = _turno(r, t)
        cols, funde = de(k, s), min(4.0, max(1.0, s + falta) / 4)
        if sigue and falta < funde:
            cols = [entre(x, y, suave(1 - falta / funde)) for x, y in zip(cols, de(sigue, 0.0))]
        return cols
    return crudos(MIO["fn"], t, r["clave"] if r["clave"][0] != "@" else "mi_efecto")


# Además de mezclar colores, la ampolleta tiene luz blanca propia, que alumbra más.  Se usa en los efectos quietos y en
# los del día a día, cuando el color es un blanco (cálido o frío).  Grados medidos con los mismos números de la ampolleta.
_BLANCOS = [(2200, 255, 147, 44), (2700, 255, 169, 87), (3000, 255, 180, 107), (3500, 255, 196, 137), (4000, 255, 209, 163),
            (4500, 255, 219, 186), (5000, 255, 228, 206), (5500, 255, 236, 224), (6500, 255, 249, 253)]


def grados_blanco(modo, rgb):
    """(grados, fuerza %) si ese color se puede hacer con la luz blanca; si no, (0, 100)"""
    m = max(rgb)
    if modo == "mi_efecto" and (MIO.get("receta") or {}).get("clave") in EFECTOS:
        modo = MIO["receta"]["clave"]                                  # una luz perfeccionada usa el blanco igual que la original
    if m < 12 or not (modo in FIJOS or modo in CON_BLANCO or EFECTOS[modo][2] == "Para el día a día" or LUZ["si"]):
        return 0, 100
    r, g, b = [v * 255 / m for v in rgb]
    mejor = (99, 0)
    for (ka, _, ga, ba), (kb, _, gb, bb) in zip(_BLANCOS, _BLANCOS[1:]):
        for f in (0, .25, .5, .75, 1):
            mejor = min(mejor, (math.hypot(g - ga - (gb - ga) * f, .7 * (b - ba - (bb - ba) * f)) + (255 - r), round((ka + (kb - ka) * f) / 50) * 50))
    return (mejor[1], max(1, round(m / 2.55))) if mejor[0] < 16 else (0, 100)


# ---------- Bluetooth ----------
def paquete(datos):
    p = bytes(datos) + bytes(19 - len(datos))
    x = 0
    for b in p:
        x ^= b
    return p + bytes([x])


def paquete_color(r, g, b):
    """El único formato que entienden las ampolletas H600D (medido: contestan y cambian solo con 0x0D)."""
    return paquete([0x33, 0x05, 0x0D, r, g, b])


def paquete_blanco(grados):
    """Luz blanca propia de la ampolleta (medido: contesta los grados que le pidieron)."""
    return paquete([0x33, 0x05, 0x0D, 255, 255, 255, grados >> 8, grados & 255, 255, 255, 255])


def paquete_brillo(pct):
    return paquete([0x33, 0x04, max(1, min(100, int(pct)))])


def paquetes_color(r, g, b):
    """Para la luz de la tele, que nunca contesta: se le mandan los tres formatos conocidos."""
    return [paquete([0x33, 0x05, 0x02, r, g, b]),
            paquete([0x33, 0x05, 0x0D, r, g, b]),
            paquete([0x33, 0x05, 0x15, 0x01, r, g, b, 0, 0, 0, 0, 0, 0xFF, 0x7F])]


ENCENDER = paquete([0x33, 0x01, 0x01])
VIVO = paquete([0xAA, 0x01])
# brillo propio de la ampolleta al máximo: si alguien la bajó desde Casa/Siri, los colores se ven apagados
BRILLO_MAX = paquete([0x33, 0x04, 0x64])

ESTADO = {"modo": None, "t_modo": 0.0, "t_base": 0.0, "t_ref": time.time(), "vel": 1.0, "brillo": 1.0}
ARCHIVO_AJUSTES = os.path.join(AQUI, "ajustes.json")


# los efectos tranquilos van 2,5 veces más rápido que como los diseñé (al usuario le parecían muy lentos)
GRUPOS_TRANQUILOS = {"Mi pieza", "Vivos y alegres", "Tiernos", "Atardeceres suaves", "Noches tranquilas", "Pastel", "Océano y bosque", "Cálido y acogedor"}
SIN_APURAR = {"p_buenas_noches", "p_despertar"}


def rapidez_modo(m):
    if m == "mi_efecto":
        return 2.5 if MIO["mov"] in MOV_TRANQUILOS else .5 if MIO["mov"] in CLASE_VIVA else 1.0
    if m in EFECTOS and EFECTOS[m][2] in GRUPOS_TRANQUILOS and m not in SIN_APURAR:
        return 2.5
    return CALMA.get(m, 1.0)


def tiempo_efecto():
    """Tiempo del efecto, acelerado o frenado según la velocidad elegida (o congelado si está en Quieto)."""
    if ESTADO.get("quieto"):
        return ESTADO["t_base"]
    return ESTADO["t_base"] + (time.time() - ESTADO["t_ref"]) * ESTADO["vel"] * rapidez_modo(ESTADO["modo"])


def leer_ajustes():
    import json
    try:
        a = json.load(open(ARCHIVO_AJUSTES))
    except Exception:
        return
    vel = max(0.2, min(3.0, float(a.get("velocidad", 100)) / 100))
    if abs(vel - ESTADO["vel"]) > 1e-3:
        ESTADO["t_base"], ESTADO["t_ref"] = tiempo_efecto(), time.time()
        ESTADO["vel"] = vel
    ESTADO["brillo"] = max(0.03, min(1.0, float(a.get("brillo", 100)) / 100))
    ESTADO["mic"] = (a.get("mic", "mac"), a.get("mic_t", 0))
    quieto = bool(a.get("quieto", False))
    PULSO["n"] = max(1, min(3, int(a.get("pulso", 1))))
    LUZ["si"] = max(0, min(2, int(a.get("luz", 0))))
    poner_focos(a.get("focos", "1111111"))
    if quieto != bool(ESTADO.get("quieto")):
        ESTADO["t_base"], ESTADO["t_ref"] = tiempo_efecto(), time.time()
        ESTADO["quieto"] = quieto
    leer_mio()


CANDADO_CONEXION = None


APAGAR = paquete([0x33, 0x01, 0x00])
CHAR_AVISOS = CHAR.replace("2b11", "2b10")     # por aquí la ampolleta contesta si está prendida o apagada


class Luz:
    def __init__(self, nombre, direccion, lugar):
        self.nombre, self.direccion, self.lugar = nombre, direccion, lugar
        self.cliente = None
        self.ultimo = None                     # último color mandado
        self.estaba = False
        self.prendida = None                   # lo que contestó la ampolleta
        self.ajena = False                     # True = la apagaron desde el HomePod, la app Casa o el interruptor
        self.t_ajena = 0.0
        self.gracia = 0.0                      # hasta esta hora no se hace caso (recién la prendimos nosotros)
        self.desde, self.modo = NEGRO, None
        self.ordenes, self.t_orden, self.ultimo_pulso, self.fallas = 0, 0.0, 0.0, 0
        self.nivel, self.fundia = 100, False   # brillo propio de la ampolleta
        self.anota = 0.0
        self.mandados = self.llegaron = 0      # para saber si se están perdiendo colores

    async def asegurar(self):
        global CANDADO_CONEXION
        if ESTADO.get("celular"):              # las maneja el iPhone: el Mac las suelta y no las persigue
            if self.cliente:
                try:
                    await asyncio.wait_for(self.cliente.disconnect(), 5)
                except Exception:
                    pass
            self.cliente, self.estaba = None, False
            return False
        if self.cliente and self.cliente.is_connected:
            return True
        if self.estaba:
            print(f"  {self.nombre}: se desconectó, la reconecto", flush=True)
            self.estaba = False
        if CANDADO_CONEXION is None:
            CANDADO_CONEXION = asyncio.Lock()
        try:
            from bleak import BleakClient
            async with CANDADO_CONEXION:  # de a una: macOS se enreda si se conectan varias a la vez
                self.cliente = BleakClient(self.direccion, timeout=15, services=[SERVICIO])
                await asyncio.wait_for(self.cliente.connect(), 25)
            self.estaba = True
            try:
                await asyncio.wait_for(self.cliente.start_notify(CHAR_AVISOS, self._aviso), 5)
            except Exception:
                pass
            print(f"  {self.nombre} conectada", flush=True)
            self.ultimo, self.nivel = None, 0  # OJO: conectarse no prende nada; solo prende un efecto
            return True
        except Exception as e:
            print(f"  {self.nombre}: no conecta ({type(e).__name__}), reintento luego", flush=True)
            self.cliente = None
            return False

    def _aviso(self, _, datos):
        if time.time() < self.anota and not (datos[1] == 0x01 or datos[0] == 0x33 and datos[1] == 0x05):
            print(f"  {self.nombre} contesta: {bytes(datos).hex(' ')}", flush=True)
        if len(datos) > 1 and datos[0] == 0x33 and datos[1] == 0x05:
            self.llegaron += 1                 # la ampolleta confirma cada color que recibe
        if len(datos) < 3 or datos[0] != 0xAA or datos[1] != 0x01:
            return
        self.prendida = datos[2] == 1
        if ESTADO["modo"] not in EFECTOS or self.modo != ESTADO["modo"] or time.time() < self.gracia:
            return
        if not self.prendida and not self.ajena:
            self.ajena, self.t_ajena = True, time.time()
            print(f"  {self.nombre}: la apagaron desde afuera, la dejo apagada", flush=True)
            revisar_apagado()
        elif self.prendida and self.ajena and time.time() - self.t_ajena > 3:
            self.ajena, self.ultimo = False, None       # la volvieron a prender: se suma al efecto
            print(f"  {self.nombre}: la volvieron a prender", flush=True)

    async def mandar(self, *paquetes):
        try:
            for p in paquetes:
                await self.cliente.write_gatt_char(CHAR, p, response=False)
            return True
        except Exception as e:
            print(f"  {self.nombre}: se cortó ({type(e).__name__}: {e})", flush=True)
            self.cliente = None
            return False

    def libre(self):
        """¿La conexión ya despachó lo anterior?  Si no, se salta este cuadro: mejor el color de ahora que uno atrasado."""
        try:
            return bool(self.cliente._backend._peripheral.canSendWriteWithoutResponse())
        except Exception:
            return True

    async def poner(self, rgb, fundiendo=False):
        # primero pregunta y después manda el color: contesta cómo estaba ANTES, así se nota si otro la apagó
        if (rgb == self.ultimo and fundiendo == self.fundia) or not self.libre():
            return
        if self.lugar == TV:
            color = paquetes_color(*rgb)
        else:
            grados, nivel = grados_blanco(ESTADO["modo"], rgb) if ESTADO["modo"] in EFECTOS and not fundiendo else (0, 100)
            color = [paquete_blanco(grados)] if grados else [paquete_color(*rgb)]
            if nivel != self.nivel:            # la luz blanca se baja con el brillo propio de la ampolleta
                color.insert(0, paquete_brillo(nivel))
                self.nivel = nivel
        if await self.mandar(VIVO, *color):
            self.ultimo, self.ultimo_pulso, self.fundia = rgb, time.time(), fundiendo
            self.mandados += 1


LUCES = []


def revisar_apagado():
    """Dos o más focos apagados casi juntos = dijeron "apaga las luces": se apaga todo y se suelta el efecto."""
    ahora, focos = time.time(), [l for l in LUCES if l.lugar != TV]
    juntas = [l for l in focos if l.ajena and ahora - l.t_ajena < 4]
    if len(juntas) >= 2 or all(l.ajena for l in focos):
        print("  Apagaron las luces desde afuera: suelto el efecto", flush=True)
        with open(ARCHIVO_MODO, "w") as f:
            f.write("apagar")


async def atender(luz, cols, ahora):
    """Un cuadro de una luz: prenderla si eligieron otro efecto, darle su color, o apagarla."""
    modo = ESTADO["modo"]
    if modo != luz.modo:
        luz.modo, luz.ordenes = modo, 0
        luz.desde = luz.ultimo if luz.ultimo and not luz.ajena and luz.prendida is not False else NEGRO
        if modo in EFECTOS:                    # eligieron un efecto: aquí sí se prende
            luz.ajena, luz.ultimo, luz.gracia = False, None, ahora + 1.5
            luz.nivel = 100
            await luz.mandar(ENCENDER, BRILLO_MAX)
            return
    if cols and not luz.ajena:
        rgb = cols[luz.lugar]
        fundiendo = modo in FIJOS and ahora - ESTADO["t_modo"] < 1.6
        if fundiendo:          # los fijos entran fundiéndose con lo que había
            rgb = entre(luz.desde, rgb, suave((ahora - ESTADO["t_modo"]) / 1.5))
        await luz.poner(tuple(int(max(0, min(255, x))) for x in rgb), fundiendo)
    elif modo == "apagar" and luz.ordenes < 4 and ahora - luz.t_orden > 0.4:   # varias veces, por si quedó un color en camino
        luz.ordenes, luz.t_orden, luz.ultimo = luz.ordenes + 1, ahora, None
        await luz.mandar(APAGAR)


CUADROS = 20      # por segundo.  Medido: a 20 llegan todos a las seis; desde 25 se empiezan a perder, y distinto en cada foco


async def director():
    """Un solo compás para todos: calcula los colores en un mismo instante y los manda juntos."""
    n, prox, t_tele = 0, time.monotonic(), 0.0
    while True:
        prox = max(prox + 1 / CUADROS, time.monotonic())
        await asyncio.sleep(prox - time.monotonic())
        n += 1
        ahora, modo = time.time(), ESTADO["modo"]
        try:
            cols = colores_pieza(modo, tiempo_efecto(), ESTADO["brillo"]) if modo in EFECTOS else None
            for j in range(len(LUCES)):
                luz = LUCES[(j + n) % len(LUCES)]              # parte cada vez por otra, para que ninguna vaya siempre al final
                if not (luz.cliente and luz.estaba and luz.cliente.is_connected):
                    continue
                if luz.lugar == TV:                            # la tele se desconecta si le mandamos demasiado
                    if ahora - t_tele < 0.8:
                        continue
                    t_tele = ahora
                await atender(luz, cols, ahora)
            if n % (CUADROS * 300) == 0 and cols:
                print("  colores recibidos / mandados:", "  ".join(f"{l.llegaron}/{l.mandados}" for l in LUCES if l.lugar != TV), flush=True)
                for l in LUCES:
                    l.llegaron = l.mandados = 0
        except Exception as e:
            print("  error en el director:", repr(e), flush=True)
            await asyncio.sleep(0.3)


async def cuidar(luz):
    """Mantiene la conexión viva, sin frenar los colores."""
    ultimo_vivo = 0.0
    while True:
        if not await luz.asegurar():
            await asyncio.sleep(2)
            continue
        ahora = time.time()
        if ahora - luz.ultimo_pulso > 0.7:
            # "sigo aquí" y de paso pregunta si está prendida.  No cambia nada en la ampolleta
            luz.ultimo_pulso = ahora
            await luz.mandar(VIVO)
        if luz.cliente and ahora - ultimo_vivo > 6:
            # pregunta con respuesta: si no contesta, la conexión quedó pegada
            try:
                await asyncio.wait_for(luz.cliente.write_gatt_char(CHAR, VIVO, response=True), 3)
                luz.fallas = 0
            except Exception as e:
                luz.fallas += 1
                if luz.fallas >= 2:
                    print(f"  {luz.nombre}: no responde ({type(e).__name__}), la reconecto", flush=True)
                    try:
                        await asyncio.wait_for(luz.cliente.disconnect(), 5)
                    except Exception:
                        pass
                    luz.cliente = None
                    luz.fallas = 0
            ultimo_vivo = time.time()
        await asyncio.sleep(0.2)


async def vigilar_modo():
    """Lee modo.txt y cambia de efecto al instante."""
    ultimo, t_cambio = object(), 0.0
    while True:
        leer_ajustes()
        try:
            m = open(ARCHIVO_MODO).read().strip()
        except OSError:
            m = "parar"
        if m == "apagar" and type(ultimo) is object:
            ultimo = m                         # recién partiendo no se toca nada
        if m != ultimo:
            antes_m, ultimo = ultimo, m
            t_cambio = time.time() if type(antes_m) is str else 0.0
            if m in EFECTOS:
                ESTADO.update(modo=m, t_base=0.0, t_ref=time.time(), t_modo=time.time())
                print(f"{EFECTOS[m][1]} {EFECTOS[m][0]}", flush=True)
            else:
                ESTADO["modo"] = m if m == "apagar" else None      # "parar" solo suelta las luces; "apagar" las apaga
                print("Apagadas" if m == "apagar" else "Luces sueltas", flush=True)
        # sin un efecto prendido, el Mac suelta los focos: si se los queda, la app Govee y el iPhone los ven desconectados
        ESTADO["celular"] = m == "celular" or (m not in EFECTOS and time.time() - t_cambio > 20)
        await asyncio.sleep(0.15)


PUERTO_ORDENES, PUERTO_VIVO = 8092, 8091


class _Ordenes(asyncio.DatagramProtocol):
    def datagram_received(self, datos, _):
        import json
        try:
            d = json.loads(datos)
            if "pintar" in d:
                poner_pintura(d["pintar"])
            if "tocar" in d:
                tocar(int(d["tocar"][0]), d["tocar"][1])
            if "preguntar" in d:               # para medir: manda algo a una luz y anota lo que contesta
                for l in LUCES:
                    if l.lugar == d["luz"] and l.cliente:
                        l.anota = time.time() + 3
                        asyncio.ensure_future(l.mandar(*[paquete(bytes.fromhex(x)) for x in d["preguntar"]]))
        except Exception:
            pass


async def canal():
    """Órdenes rápidas de la página, y 15 veces por segundo le cuenta los colores para que los dibuje."""
    import json, socket
    try:
        poner_pintura(json.load(open(ARCHIVO_PINTURA)))
    except Exception:
        pass
    await asyncio.get_running_loop().create_datagram_endpoint(_Ordenes, local_addr=("127.0.0.1", PUERTO_ORDENES))
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    while True:
        await asyncio.sleep(1 / 15)
        modo = ESTADO["modo"]
        if modo not in EFECTOS:
            continue
        try:
            t, fn = tiempo_efecto(), EFECTOS[modo][5]
            cols = [[int(v) for v in (NEGRO if LUCES and LUCES[k].ajena else escala(fn(k, t), ESTADO["brillo"]))] for k in range(N)]
            s.sendto(json.dumps(cols).encode(), ("127.0.0.1", PUERTO_VIVO))
        except Exception:
            pass


MIC = {"usa": None, "pedido": None}     # usa: "mac" / "iphone" (el que está sonando)   pedido: lo último que pidió la página


def _abrir_mic(cual):
    """Abre el micrófono pedido. Vuelve a mirar los aparatos, porque el iPhone aparece y desaparece."""
    import sounddevice as sd
    sd._terminate()
    sd._initialize()
    aparato = None
    for n, d in enumerate(sd.query_devices()):
        es_iphone = "iphone" in d["name"].lower() or "ipad" in d["name"].lower()
        if d["max_input_channels"] and es_iphone == (cual == "iphone"):
            aparato = n
            break
    if aparato is None:
        raise RuntimeError("no lo encuentro")
    return Oido(aparato=aparato)


def _iphone_cerca():
    """¿El Mac ve el micrófono del iPhone? (sin cortar el que está sonando)"""
    import subprocess
    try:
        r = subprocess.run(["/usr/sbin/system_profiler", "SPAudioDataType"], capture_output=True, text=True, timeout=10)
        return "iphone" in r.stdout.lower()
    except Exception:
        return False


async def cuidar_mic():
    """Prende el micrófono solo cuando hay un efecto con música. Si el iPhone falla, sigue con el del Mac."""
    global OIDO
    bloques, t_bloque, t_busca = -1, 0.0, 0.0
    while True:
        await asyncio.sleep(0.3)
        m = ESTADO["modo"]
        hace_falta = m in EFECTOS and EFECTOS[m][7]
        pedido = ESTADO.get("mic", ("mac", 0))
        abierto = not isinstance(OIDO, SinOido)
        if abierto and not hace_falta:
            viejo, OIDO = OIDO, SinOido()
            await asyncio.to_thread(viejo.cerrar)
            MIC.update(usa=None, pedido=None)
            print("  🎤 micrófono apagado", flush=True)
            continue
        if not hace_falta:
            continue
        cual = None
        if not abierto or pedido != MIC["pedido"]:
            cual = pedido[0]
        elif OIDO.n_cb != bloques:
            bloques, t_bloque = OIDO.n_cb, time.time()
        elif time.time() - t_bloque > 4:         # dejó de llegar sonido (se fue el iPhone, por ejemplo)
            print(f"  🎤 dejó de sonar el micrófono ({MIC['usa']})", flush=True)
            cual = "mac"
            t_busca = time.time()
        elif pedido[0] == "iphone" and MIC["usa"] == "mac" and time.time() - t_busca > 12:
            t_busca = time.time()                # pidieron el iPhone y no estaba: cuando aparezca, me cambio solo
            if await asyncio.to_thread(_iphone_cerca):
                cual = "iphone"
        if not cual:
            continue
        MIC["pedido"] = pedido
        if abierto:
            viejo, OIDO = OIDO, SinOido()
            await asyncio.to_thread(viejo.cerrar)
        for c in dict.fromkeys((cual, "mac")):
            try:
                nuevo = await asyncio.wait_for(asyncio.to_thread(_abrir_mic, c), 12)
                OIDO, MIC["usa"] = nuevo, c
                bloques, t_bloque = -1, time.time()
                print(f"  🎤 escuchando por: {c}", flush=True)
                break
            except Exception as e:
                print(f"  🎤 no pude usar el micrófono ({c}): {type(e).__name__} {e}", flush=True)
                MIC["usa"] = None
                t_busca = time.time()
        else:
            await asyncio.sleep(5)


async def reporte_mic():
    import json
    n = 0
    while True:
        await asyncio.sleep(1)
        n += 1
        o = OIDO
        if ESTADO["modo"] in EFECTOS and EFECTOS[ESTADO["modo"]][7]:
            d = estado_dj()
            d["t"] = time.time()
            d["oye"] = MIC["usa"]
            try:
                with open(os.path.join(AQUI, "oido.json"), "w") as f:
                    json.dump(d, f)
            except OSError:
                pass
            if n % 10 == 0:
                print(f"  🎤 energia={o.energia:.2f} bajo={o.bajo:.2f} golpes={o.golpes} bpm={o.bpm()} "
                      f"animo={o.animo()} dj={MAESTRO.genero or '?'}/{MAESTRO.parte or '?'} cancion={MAESTRO.cancion} vibra={VIBRA['nombre']} "
                      f"conf={o.confianza:.2f} modo={o.modo:+.2f} golpeado={getattr(o, 'golpeado', 0):.2f} "
                      f"nivel={getattr(o, 'e_med', 0):.4f}", flush=True)


async def main():
    luces = [Luz(n, d, i) for i, (n, d) in enumerate(CIRCULO)] + [Luz(TELE[0], TELE[1], TV)]
    LUCES[:] = luces
    await asyncio.gather(canal(), director(), vigilar_modo(), cuidar_mic(), reporte_mic(), *(cuidar(l) for l in luces))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        if sys.argv[1] not in EFECTOS and sys.argv[1] != "parar":
            sys.exit(f"No conozco el efecto '{sys.argv[1]}'. Opciones: {', '.join(EFECTOS)}")
        open(ARCHIVO_MODO, "w").write(sys.argv[1])
    print("💡 Motor de luces conectado. Cierra la ventana para apagarlo.", flush=True)
    while True:  # nunca para: si algo falla, vuelve a empezar
        try:
            asyncio.run(main())
        except KeyboardInterrupt:
            break
        except Exception as e:
            print("Reiniciando por un error:", e, flush=True)
            time.sleep(3)
