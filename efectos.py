"""Motor de efectos para las 6 luces del círculo + la luz de la tele (Bluetooth Govee).

Queda SIEMPRE conectado a las luces y cambia de efecto al instante leyendo modo.txt
(lo escribe control_luces.py, la página del celular).
Uso directo:  python3 efectos.py <efecto>"""
import asyncio, builtins, colorsys, math, os, random, sys, time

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
            # adelanto de 80 ms: lo que se demora el Bluetooth en llegar a la ampolleta
            d = max(0.0, time.time() + 0.08 - self.t_ult)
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


def leer_mio():
    import json
    try:
        d = json.load(open(ARCHIVO_MIO))
        colores = [tuple(int(x) for x in c) for c in d["colores"]][:6] or MIO["colores"]
        mov = d["mov"] if d.get("mov") in MOVS_MIO else "Ola"
    except Exception:
        colores, mov = MIO["colores"], MIO["mov"]
    firma = (tuple(colores), mov)
    if firma != MIO["firma"]:
        MIO.update(colores=colores, mov=mov, firma=firma, fn=_fabricar_mio(list(colores), mov))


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
            "a_tiempo": o.confianza > 0.35, "modo": round(o.modo, 2)}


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
MOVS_MIO += list(CLASE_VIVA)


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


def ajuste_recomendado(k):
    """(velocidad, brillo) con que parte cada efecto."""
    return AJUSTE_REC.get(k, (100, 100))


# ---------- Bluetooth ----------
def paquete(datos):
    p = bytes(datos) + bytes(19 - len(datos))
    x = 0
    for b in p:
        x ^= b
    return p + bytes([x])


def paquetes_color(r, g, b):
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
        return 2.5 if MIO["mov"] in MOV_TRANQUILOS else 1.0
    if m in EFECTOS and EFECTOS[m][2] in GRUPOS_TRANQUILOS and m not in SIN_APURAR:
        return 2.5
    return 1.0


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

    async def asegurar(self):
        global CANDADO_CONEXION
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
            self.ultimo = None                 # OJO: conectarse no prende nada; solo prende un efecto
            return True
        except Exception as e:
            print(f"  {self.nombre}: no conecta ({type(e).__name__}), reintento luego", flush=True)
            self.cliente = None
            return False

    def _aviso(self, _, datos):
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

    async def poner(self, rgb):
        # primero pregunta y después manda el color: contesta cómo estaba ANTES, así se nota si otro la apagó
        if rgb != self.ultimo and await self.mandar(VIVO, *paquetes_color(*rgb)):
            self.ultimo = rgb


LUCES = []


def revisar_apagado():
    """Dos o más focos apagados casi juntos = dijeron "apaga las luces": se apaga todo y se suelta el efecto."""
    ahora, focos = time.time(), [l for l in LUCES if l.lugar != TV]
    juntas = [l for l in focos if l.ajena and ahora - l.t_ajena < 4]
    if len(juntas) >= 2 or all(l.ajena for l in focos):
        print("  Apagaron las luces desde afuera: suelto el efecto", flush=True)
        with open(ARCHIVO_MODO, "w") as f:
            f.write("apagar")


async def cuidar(luz):
    ultimo_vivo = t_orden = 0.0
    ordenes = 0
    while True:
        if not await luz.asegurar():
            await asyncio.sleep(2)
            continue
        modo, ahora = ESTADO["modo"], time.time()
        cuadro = 0.3
        if modo != luz.modo:
            luz.modo, ordenes = modo, 0
            luz.desde = luz.ultimo if luz.ultimo and not luz.ajena and luz.prendida is not False else NEGRO
            if modo in EFECTOS:                # eligieron un efecto: aquí sí se prende
                luz.ajena, luz.ultimo, luz.gracia = False, None, ahora + 1.5
                await luz.mandar(ENCENDER, BRILLO_MAX)
                continue
        if modo in EFECTOS and not luz.ajena:
            fn, cuadro = EFECTOS[modo][5], EFECTOS[modo][6]
            t = tiempo_efecto()
            try:
                rgb = escala(fn(luz.lugar, t), ESTADO["brillo"])
                if modo in FIJOS and ahora - ESTADO["t_modo"] < 1.6:      # los fijos entran fundiéndose con lo que había
                    rgb, cuadro = entre(luz.desde, rgb, suave((ahora - ESTADO["t_modo"]) / 1.5)), 0.06
            except Exception as e:
                print("  error en el efecto:", e, flush=True)
                rgb = NEGRO
            await luz.poner(tuple(int(max(0, min(255, x))) for x in rgb))
        elif modo == "apagar" and ordenes < 4 and ahora - t_orden > 0.4:   # varias veces, por si quedó un color en camino
            ordenes, t_orden, luz.ultimo = ordenes + 1, ahora, None
            await luz.mandar(APAGAR)
        if not luz.cliente:
            continue
        if ahora - getattr(luz, "ultimo_pulso", 0) > 0.7:
            # "sigo aquí" y de paso pregunta si está prendida.  No cambia nada en la ampolleta
            await luz.mandar(VIVO)
            luz.ultimo_pulso = ahora
        if luz.cliente and ahora - ultimo_vivo > 6:
            # pregunta con respuesta: si no contesta, la conexión quedó pegada
            try:
                await asyncio.wait_for(luz.cliente.write_gatt_char(CHAR, VIVO, response=True), 3)
                luz.fallas = 0
            except Exception as e:
                luz.fallas = getattr(luz, "fallas", 0) + 1
                if luz.fallas >= 2:
                    print(f"  {luz.nombre}: no responde ({type(e).__name__}), la reconecto", flush=True)
                    try:
                        await asyncio.wait_for(luz.cliente.disconnect(), 5)
                    except Exception:
                        pass
                    luz.cliente = None
                    luz.fallas = 0
            ultimo_vivo = time.time()
        # la tele se desconecta si le mandamos demasiado: a ella le vamos más lento
        await asyncio.sleep(max(0.25, min(cuadro, 0.3)) if luz.lugar == TV else min(cuadro, 0.3))


async def vigilar_modo():
    """Lee modo.txt y cambia de efecto al instante."""
    ultimo = object()
    while True:
        leer_ajustes()
        try:
            m = open(ARCHIVO_MODO).read().strip()
        except OSError:
            m = "parar"
        if m == "apagar" and type(ultimo) is object:
            ultimo = m                         # recién partiendo no se toca nada
        if m != ultimo:
            ultimo = m
            if m in EFECTOS:
                ESTADO.update(modo=m, t_base=0.0, t_ref=time.time(), t_modo=time.time())
                print(f"{EFECTOS[m][1]} {EFECTOS[m][0]}", flush=True)
            else:
                ESTADO["modo"] = m if m == "apagar" else None      # "parar" solo suelta las luces; "apagar" las apaga
                print("Apagadas" if m == "apagar" else "Luces sueltas", flush=True)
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
                      f"animo={o.animo()} dj={DJ['animo']}/{DJ['estilo']} vibra={VIBRA['nombre']} "
                      f"conf={o.confianza:.2f} modo={o.modo:+.2f} golpeado={getattr(o, 'golpeado', 0):.2f} "
                      f"nivel={getattr(o, 'e_med', 0):.4f}", flush=True)


async def main():
    luces = [Luz(n, d, i) for i, (n, d) in enumerate(CIRCULO)] + [Luz(TELE[0], TELE[1], TV)]
    LUCES[:] = luces
    await asyncio.gather(canal(), vigilar_modo(), cuidar_mic(), reporte_mic(), *(cuidar(l) for l in luces))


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
