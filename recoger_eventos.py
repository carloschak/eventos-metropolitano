"""
Recoge los próximos eventos del Estadio Riyadh Air Metropolitano (Madrid)
y los guarda en eventos.json, sin duplicados.

Fuentes:
  - esmadrid.com, ahora madridcitytourism.com (web oficial de turismo de Madrid):
    partidos, conciertos y otros eventos.
  - ESPN (su API pública de calendarios): partidos del Atlético en casa, con la hora
    oficial en cuanto se confirma.
  - livenation.es (promotora de los conciertos del estadio): conciertos, con cada día
    por separado y su hora.
Si una fuente falla, se usan las demás.

Uso:
    python3 recoger_eventos.py
"""

import hashlib
import json
import re
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

# ---------------------------------------------------------------------------
# Configuración (lo que más probablemente quieras cambiar algún día)
# ---------------------------------------------------------------------------

CARPETA = Path(__file__).parent
ARCHIVO_SALIDA = CARPETA / "eventos.json"
ARCHIVO_CALENDARIO = CARPETA / "eventos.ics"

# esmadrid.com redirige desde diciembre de 2026 a madridcitytourism.com. Su buscador ya
# no funciona sin navegador, así que se usa el sitemap (la lista de páginas para Google).
ESMADRID = "https://www.madridcitytourism.com"
ESMADRID_SITEMAP = ESMADRID + "/sitemap.xml"

# ESPN: calendario del Atlético (equipo 1068) en cada competición
ESPN_CALENDARIO = "https://site.api.espn.com/apis/site/v2/sports/soccer/{liga}/teams/1068/schedule?fixture=true"
ESPN_COMPETICIONES = {
    "esp.1": "LaLiga",
    "uefa.champions": "UEFA Champions League",
    "uefa.europa": "UEFA Europa League",
    "uefa.europa.conf": "UEFA Conference League",
    "esp.copa_del_rey": "Copa del Rey",
    "esp.super_cup": "Supercopa de España",
}

# Live Nation: página del estadio con todos sus conciertos
LIVENATION = "https://www.livenation.es"
LIVENATION_ESTADIO = LIVENATION + "/riyadh-air-metropolitano-tickets-vdp1067490"

# Fuentes cuya hora es la oficial: si dan una hora, manda sobre la de las demás
FUENTES_HORA_OFICIAL = {"espn.com", "livenation.es"}

MADRID = ZoneInfo("Europe/Madrid")

# Palabra que debe aparecer en el lugar del evento para aceptarlo
LUGAR_CLAVE = "metropolitano"

# Nos presentamos como un navegador normal; algunas webs rechazan lo demás
CABECERAS = {"User-Agent": "Mozilla/5.0 (compatible; eventos-metropolitano/1.0)"}

PAUSA_ENTRE_PETICIONES = 0.5  # segundos, para no saturar las webs


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------

def descargar(url, intentos=3):
    """Descarga una página y devuelve su HTML como texto.
    Si la conexión falla o la web da un error temporal, lo reintenta."""
    for intento in range(1, intentos + 1):
        try:
            respuesta = requests.get(url, headers=CABECERAS, timeout=30)
            if respuesta.status_code < 500 or intento == intentos:
                respuesta.raise_for_status()  # si la web responde con error, lanza excepción
                time.sleep(PAUSA_ENTRE_PETICIONES)
                return respuesta.text
        except (requests.ConnectionError, requests.Timeout):
            if intento == intentos:
                raise
        time.sleep(5 * intento)  # espera 5 s, luego 10 s… antes de reintentar


def normalizar(texto):
    """Pasa a minúsculas y quita tildes y signos, para comparar títulos."""
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", texto.lower()).strip()


def eventos_jsonld(sopa):
    """
    Muchas webs incluyen 'datos estructurados' (formato JSON-LD de schema.org)
    pensados para buscadores. Esta función los busca y devuelve los que son
    eventos.
    """
    encontrados = []
    for bloque in sopa.find_all("script", type="application/ld+json"):
        try:
            datos = json.loads(bloque.string or "")
        except json.JSONDecodeError:
            continue
        elementos = datos if isinstance(datos, list) else datos.get("@graph", [datos])
        for el in elementos:
            if isinstance(el, dict) and "Event" in str(el.get("@type", "")):
                encontrados.append(el)
    return encontrados


def tipo_desde_texto(texto):
    """Decide si algo es 'partido', 'concierto' u 'otro' según palabras clave."""
    t = normalizar(texto)
    if any(p in t for p in ("futbol", "deporte", "laliga", "champions", "copa del rey")):
        return "partido"
    if any(p in t for p in ("musica", "concierto", "pop", "rock", "festival")):
        return "concierto"
    return "otro"


# ---------------------------------------------------------------------------
# Fuente 1: esmadrid.com
# ---------------------------------------------------------------------------

def enlaces_esmadrid():
    """Fichas de eventos del sitemap cuya dirección menciona el Metropolitano
    (p. ej. /agenda/karol-g-estadio-riyadh-air-metropolitano). El sitemap también trae
    eventos ya pasados: se descartan después, al leer su fecha."""
    sitemap = descargar(ESMADRID_SITEMAP)
    enlaces = re.findall(r"<loc>\s*(" + re.escape(ESMADRID) + r"/agenda/[^<\s]+)\s*</loc>", sitemap)
    return list(dict.fromkeys(u for u in enlaces if LUGAR_CLAVE in u.lower()))


def datos_next(html):
    """La web está hecha con Next.js, que mete los datos de la página en trozos
    self.__next_f.push([1, "..."]). Devuelve todos esos trozos unidos como texto."""
    trozos = re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', html)
    texto = []
    for t in trozos:
        try:
            texto.append(json.loads('"' + t + '"'))
        except json.JSONDecodeError:
            continue
    return "".join(texto)


def subcategorias_esmadrid(html, url):
    """Subcategorías del evento ("deporte", "musica"…), que vienen en los datos de Next.js
    justo después del nombre de la página del evento."""
    slug = url.rstrip("/").rsplit("/", 1)[-1]
    m = re.search(r'"slug":"' + re.escape(slug) + r'","subcategories":\[(.*?)\],"', datos_next(html))
    return re.findall(r'"slug":"([^"]+)"', m.group(1)) if m else []


MESES = {m: i for i, m in enumerate(["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                     "septiembre", "octubre", "noviembre", "diciembre"], 1)}


def dias_cuando(texto, referencia):
    """Lee los días del apartado "Cuándo" de esmadrid, que es más fiable que sus datos
    estructurados (p. ej. Karol G: "24, 25, 26 y 27 de junio de 2027" frente a 23–26).
      "Domingo 6 de diciembre"                    -> [6 dic]
      "30 y 31 de julio y 2 de agosto de 2027"    -> [30 jul, 31 jul, 2 ago]
    'referencia' es la fecha de inicio de los datos estructurados: da el año si el texto
    no lo dice y sirve para comprobar que el resultado tiene sentido.
    Devuelve una lista de fechas, o [] si el texto no se entiende (p. ej. "del 3 al 7 de
    marzo", que es un rango): entonces se usan los datos estructurados."""
    t = normalizar(texto)
    if re.search(r"\b(al|hasta|desde|todos|cada)\b", t):
        return []
    anio = re.search(r"\b(20\d\d)\b", t)
    anio = int(anio.group(1)) if anio else referencia.year
    fechas, pendientes = [], []
    for palabra in re.findall(r"[a-z]+|\d+", re.sub(r"\b20\d\d\b", " ", t)):
        if palabra.isdigit():
            pendientes.append(int(palabra))
        elif palabra in MESES:
            for d in pendientes:
                # Sin año escrito: un mes anterior al de referencia es del año siguiente (dic -> ene)
                a = anio + (1 if not re.search(r"20\d\d", t) and MESES[palabra] < referencia.month else 0)
                try:
                    fechas.append(date(a, MESES[palabra], d))
                except ValueError:
                    return []
            pendientes = []
    if pendientes or not fechas or fechas != sorted(fechas):
        return []
    if abs((fechas[0] - referencia).days) > 3:  # no cuadra con los datos estructurados
        return []
    return fechas


def leer_evento_esmadrid(url):
    """Abre la página de un evento de esmadrid y extrae sus datos. Devuelve una lista
    de eventos (uno por día si el evento tiene varios días sueltos)."""
    html = descargar(url)
    sopa = BeautifulSoup(html, "html.parser")
    datos = eventos_jsonld(sopa)
    if not datos:
        return []
    ev = datos[0]

    lugar = (ev.get("location") or {}).get("name", "")
    if LUGAR_CLAVE not in normalizar(lugar):
        return []  # no es en el Metropolitano

    # Hora: va justo después del apartado "Horarios", p. ej. "21:00 h" o "Por confirmar"
    lineas = [l.strip() for l in sopa.get_text("\n").split("\n") if l.strip()]
    hora = None
    if "Horarios" in lineas:
        i = lineas.index("Horarios")
        m = re.search(r"(\d{1,2}):(\d{2})", " ".join(lineas[i + 1:i + 3]))
        if m:
            hora = f"{int(m.group(1)):02d}:{m.group(2)}"

    # Tipo: según sus subcategorías ("deporte" -> partido, "musica" -> concierto)
    tipo = tipo_desde_texto(" ".join(subcategorias_esmadrid(html, url)) or ev.get("name", ""))

    # Título: el de la página si solo añade la competición, p. ej.
    # "Atlético de Madrid - Real Betis (LALIGA EA SPORTS)"
    titulo = ev.get("name", "").strip()
    og = sopa.find("meta", property="og:title")
    if og and re.fullmatch(re.escape(titulo) + r"\s*\(.+\)", og.get("content", "").strip()):
        titulo = og["content"].strip()

    inicio = (ev.get("startDate") or "")[:10]  # nos quedamos con AAAA-MM-DD
    fin = (ev.get("endDate") or "")[:10] or inicio
    if not inicio:
        return []

    base = {"fecha": inicio, "fecha_fin": fin if fin != inicio else None,
            "hora": hora,  # None = hora por confirmar
            "tipo": tipo, "titulo": titulo, "lugar": lugar, "url": url,
            "fuente": "esmadrid.com", "ids": ["esmadrid:" + url]}

    # Días según el texto "Cuándo" (si se entiende); si no, el rango de los datos estructurados
    dias = []
    if "Cuándo" in lineas:
        i = lineas.index("Cuándo")
        dias = dias_cuando(lineas[i + 1] if i + 1 < len(lineas) else "", date.fromisoformat(inicio))
    if not dias:
        return [base]
    return [{**base, "fecha": d.isoformat(), "fecha_fin": None} for d in dias]


def recoger_esmadrid():
    """Devuelve (eventos, completa). 'completa' es False si alguna página no se pudo leer."""
    print("esmadrid.com (madridcitytourism.com): buscando eventos…")
    try:
        enlaces = enlaces_esmadrid()
    except requests.RequestException as e:
        print(f"  Aviso: no se pudo leer el sitemap de esmadrid ({e}).")
        return [], False
    print(f"  {len(enlaces)} fichas con 'metropolitano' en el sitemap; revisando cada una…")
    eventos, completa = [], True
    for url in enlaces:
        try:
            eventos += leer_evento_esmadrid(url)
        except requests.RequestException as e:
            print(f"  Aviso: no se pudo leer {url} ({e})")
            completa = False
    print(f"  {len(eventos)} eventos en el Metropolitano.")
    return eventos, completa


# ---------------------------------------------------------------------------
# Fuente 2: ESPN (partidos del Atlético, con la hora oficial)
# ---------------------------------------------------------------------------

def leer_partido_espn(ev, competicion):
    """Convierte un partido del calendario de ESPN; None si no es en el Metropolitano."""
    partido = ev["competitions"][0]
    estadio = (partido.get("venue") or {}).get("fullName", "")
    if LUGAR_CLAVE not in normalizar(estadio):
        return None
    estado = ((partido.get("status") or {}).get("type") or {}).get("name", "")
    if estado in ("STATUS_POSTPONED", "STATUS_CANCELED"):
        return None  # aplazado o suspendido: sin fecha válida

    # ESPN da la hora en UTC. Mientras LaLiga no la fija, pone una hora de relleno
    # y marca timeValid = false: en ese caso solo nos fiamos del día.
    inicio = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(MADRID)
    hora = inicio.strftime("%H:%M") if ev.get("timeValid") else None

    rival = next((c["team"]["displayName"] for c in partido["competitors"]
                  if c.get("homeAway") == "away"), "")
    url = next((l["href"] for l in ev.get("links", []) if l.get("href")), None)
    return {
        "fecha": inicio.date().isoformat(),
        "fecha_fin": None,
        "hora": hora,
        "tipo": "partido",
        "titulo": f"Atlético de Madrid - {rival} ({competicion})",
        "lugar": "Estadio Riyadh Air Metropolitano",
        "url": url,
        "fuente": "espn.com",
        "ids": [f"espn:{ev['id']}"],  # el número del partido no cambia aunque cambie la fecha
    }


def recoger_espn():
    """Devuelve (eventos, completa). 'completa' es False si alguna competición no se pudo leer."""
    print("ESPN: buscando partidos del Atlético en casa…")
    eventos, completa = [], True
    for liga, competicion in ESPN_COMPETICIONES.items():
        try:
            datos = json.loads(descargar(ESPN_CALENDARIO.format(liga=liga)))
        except (requests.RequestException, ValueError) as e:
            print(f"  Aviso: no se pudo leer el calendario de {competicion} ({e}).")
            completa = False
            continue
        for ev in datos.get("events", []):
            try:
                partido = leer_partido_espn(ev, competicion)
            except (KeyError, IndexError, ValueError) as e:
                print(f"  Aviso: partido de ESPN con un formato inesperado ({e}).")
                continue
            if partido:
                eventos.append(partido)
    print(f"  {len(eventos)} partidos en el Metropolitano.")
    return eventos, completa


# ---------------------------------------------------------------------------
# Fuente 3: livenation.es (conciertos, cada día por separado)
# ---------------------------------------------------------------------------

def hora_12_a_24(texto):
    """'Friday: 8:45 PM' -> '20:45'; None si no hay hora."""
    m = re.search(r"(\d{1,2}):(\d{2})\s*([AP]M)?", texto or "", re.I)
    if not m:
        return None
    h = int(m.group(1)) % 12 if m.group(3) else int(m.group(1))
    if m.group(3) and m.group(3).upper() == "PM":
        h += 12
    return f"{h:02d}:{m.group(2)}"


def recoger_livenation():
    print("livenation.es: buscando conciertos…")
    try:
        sopa = BeautifulSoup(descargar(LIVENATION_ESTADIO), "html.parser")
    except requests.RequestException as e:
        print(f"  Aviso: no se pudo leer la página del estadio ({e}).")
        return [], False
    eventos = []
    for li in sopa.select('li[data-testid="aedp-event"]'):
        fecha = li.find("time")
        titulo = li.select_one('[data-testid="aedp-event-information-block-venuedetails"]')
        if not (fecha and fecha.get("datetime") and titulo):
            continue
        # Solo el artista: "ESTOPA: GIRA LA MKT" -> "Estopa", "KAROL G - VIAJANDO…" -> "Karol G"
        titulo = re.split(r"\s*(?::| - )\s*", titulo.get_text(" ", strip=True))[0]
        if titulo.isupper():
            titulo = titulo.title()
        horario = li.select_one('[data-testid="aedp-event-information-block-times"]')
        enlace = li.find("a", href=True)
        url = LIVENATION + enlace["href"] if enlace and enlace["href"].startswith("/") else None
        eventos.append({
            "fecha": fecha["datetime"][:10],
            "fecha_fin": None,
            "hora": hora_12_a_24(horario.get_text() if horario else ""),
            "tipo": "concierto",
            "titulo": titulo,
            "lugar": "Estadio Riyadh Air Metropolitano",
            "url": url,
            "fuente": "livenation.es",
            "ids": ["livenation:" + (url or fecha["datetime"][:10])],
        })
    print(f"  {len(eventos)} conciertos.")
    return eventos, True


# ---------------------------------------------------------------------------
# Unir, quitar duplicados y guardar
# ---------------------------------------------------------------------------

def clave(ev):
    """Dos eventos son el mismo si coinciden tipo y fecha.
    En el estadio no caben dos partidos ni dos conciertos el mismo día, y cada web
    titula el mismo evento a su manera ("Karol G" / "KAROL G - VIAJANDO POR EL MUNDO…"),
    así que el título no se usa salvo para los eventos de tipo 'otro'."""
    if ev["tipo"] in ("partido", "concierto"):
        return (ev["tipo"], ev["fecha"])
    return (ev["tipo"], ev["fecha"], normalizar(ev["titulo"]))


def _fuentes(ev):
    return set((ev.get("fuente") or "").split(" + ")) - {""}


def combinar(listas):
    """Junta varias listas de eventos; si uno se repite, completa los huecos
    (p. ej. la hora) con los datos del otro. La hora de una fuente oficial
    (FUENTES_HORA_OFICIAL) sustituye a la de las demás."""
    resultado = {}
    for lista in listas:
        for ev in lista:
            k = clave(ev)
            if k not in resultado:
                resultado[k] = dict(ev)
                continue
            existente = resultado[k]
            for campo, valor in ev.items():
                if campo in ("fuente", "ids"):
                    continue
                if existente.get(campo) is None and valor is not None:
                    existente[campo] = valor
            # Si el título no dice la competición y el de la otra web sí, se le añade:
            # "Atlético de Madrid - Valencia CF" + "(LaLiga)"
            comp = re.search(r"\s(\([^()]+\))$", ev.get("titulo") or "")
            if comp and not re.search(r"\)$", existente.get("titulo") or ""):
                existente["titulo"] = f"{existente['titulo']} {comp.group(1)}"
            hora_oficial = _fuentes(ev) & FUENTES_HORA_OFICIAL
            if ev.get("hora") and hora_oficial and not (_fuentes(existente) & FUENTES_HORA_OFICIAL):
                existente["hora"] = ev["hora"]
            ids = [i for i in ev.get("ids", []) if i not in existente.get("ids", [])]
            if ids:
                existente["ids"] = existente.get("ids", []) + ids
            nuevas = sorted(_fuentes(ev) - _fuentes(existente))
            if nuevas:
                existente["fuente"] = " + ".join([existente["fuente"], *nuevas])
    return separar_dias(list(resultado.values()))


def separar_dias(eventos):
    """esmadrid da los conciertos de varios días como un rango (p. ej. 30 jul – 2 ago),
    pero no todos los días del rango tienen por qué tener concierto. Si otra fuente da
    días sueltos dentro del rango, el rango se queda solo en su primer día y los días
    sueltos toman su título y enlace (es la misma gira)."""
    for ev in eventos:
        if not ev.get("fecha_fin"):
            continue
        dentro = [o for o in eventos if o is not ev and o["tipo"] == ev["tipo"]
                  and not o.get("fecha_fin") and ev["fecha"] < o["fecha"] <= ev["fecha_fin"]]
        if dentro:
            ev["fecha_fin"] = None
            for o in dentro:
                o["titulo"], o["url"] = ev["titulo"], ev["url"] or o["url"]
                o["hora"] = o["hora"] or ev["hora"]
    return eventos


# ---------------------------------------------------------------------------
# Afluencia estimada y franja en la que la zona está complicada
# (pensado para los vecinos: cuándo es mejor no mover el coche)
# ---------------------------------------------------------------------------

# No hay datos reales de asistencia: es una estimación con reglas sencillas.
# Nivel 1 = afluencia normal de partido, 2 = mucha gente, 3 = lleno total.
NIVELES = {1: "Afluencia normal", 2: "Mucha gente", 3: "Lleno total"}

# Rivales que llenan el estadio (o casi). Se buscan en el título sin tildes.
RIVALES_LLENO = ["real madrid", "barcelona", "barca"]
RIVALES_MUCHA_GENTE = ["athletic", "sevilla", "betis", "valencia", "real sociedad", "villarreal"]

# Rondas de eliminatoria (Champions, Europa League, Copa...)
RONDAS_GRANDES = ["final", "semifinal", "semifinales", "cuartos"]
RONDAS_ELIMINATORIA = ["octavos", "dieciseisavos", "playoff", "play off", "eliminatoria"]

# Horas antes y después de la hora de inicio en las que la zona está complicada
# (llegada de público, cortes, aparcamiento lleno y salida). Se puede ajustar.
ANTES_HORAS = {"partido": 2.5, "concierto": 4, "otro": 2}
DESPUES_HORAS = {"partido": 2.75, "concierto": 4, "otro": 2.5}
ANTES_EXTRA_LLENO = 0.5  # si se espera lleno total, la gente llega antes


def _contiene(texto, palabras):
    return any(re.search(r"\b" + re.escape(p) + r"\b", texto) for p in palabras)


def estimar_afluencia(ev):
    """Devuelve (nivel, motivo) a partir del tipo de evento y su título."""
    t = normalizar(ev["titulo"])
    if ev["tipo"] == "concierto":
        return 3, "Concierto: estadio lleno y colas desde la tarde"
    if _contiene(t, RIVALES_LLENO):
        return 3, "Partido grande contra un rival de máxima rivalidad"
    if _contiene(t, RONDAS_ELIMINATORIA):  # va antes que "final" por "octavos de final"
        return 2, "Eliminatoria europea o de Copa"
    if _contiene(t, RONDAS_GRANDES):
        return 3, "Final" if re.search(r"(?<!de )\bfinal\b", t) and "semifinal" not in t else "Eliminatoria en ronda decisiva"
    if "champions" in t:
        return 2, "Partido de Champions League"
    if _contiene(t, RIVALES_MUCHA_GENTE):
        return 2, "Rival con mucha afición"
    if "copa" in t:
        return 1, "Copa en ronda temprana"
    if ev["tipo"] == "partido":
        return 1, "Partido de liga habitual"
    return 1, "Evento"


def _sumar_horas(hora, horas):
    h, m = map(int, hora.split(":"))
    total = (h * 60 + m + round(horas * 60)) % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def zona_complicada(ev, nivel):
    """Franja aproximada en la que la zona está complicada, o None si no hay hora."""
    if not ev.get("hora"):
        return None
    antes = ANTES_HORAS.get(ev["tipo"], 2) + (ANTES_EXTRA_LLENO if nivel == 3 and ev["tipo"] == "partido" else 0)
    despues = DESPUES_HORAS.get(ev["tipo"], 2.5)
    return {"desde": _sumar_horas(ev["hora"], -antes), "hasta": _sumar_horas(ev["hora"], despues)}


def completar_estimaciones(ev):
    """Añade (o recalcula) los campos 'afluencia' y 'zona_complicada' del evento."""
    nivel, motivo = estimar_afluencia(ev)
    ev["afluencia"] = {"nivel": nivel, "texto": NIVELES[nivel], "motivo": motivo}
    ev["zona_complicada"] = zona_complicada(ev, nivel)
    return ev


def resumen_vecinos(ev):
    """Texto corto con la afluencia y la franja, para el calendario y los avisos."""
    if "afluencia" not in ev:
        completar_estimaciones(ev)
    texto = f"Afluencia estimada: {ev['afluencia']['texto']} ({ev['afluencia']['motivo']})."
    z = ev.get("zona_complicada")
    if z:
        texto += f" Zona complicada aprox. de {z['desde']} a {z['hasta']}."
    else:
        texto += " Franja complicada: cuando se confirme la hora."
    return texto


# ---------------------------------------------------------------------------
# Calendario (.ics): el formato estándar que entienden Google, Apple y Outlook
# ---------------------------------------------------------------------------

DURACION_HORAS = {"partido": 2, "concierto": 3, "otro": 2}  # duración aproximada

ZONA_MADRID = """BEGIN:VTIMEZONE
TZID:Europe/Madrid
BEGIN:DAYLIGHT
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
TZNAME:CEST
DTSTART:19700329T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
TZNAME:CET
DTSTART:19701025T030000
RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU
END:STANDARD
END:VTIMEZONE""".splitlines()


def _escapar(texto):
    return (texto.replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\n", "\\n"))


def _plegar(linea):
    """El formato .ics pide líneas de 75 bytes como máximo; las largas se parten."""
    datos = linea.encode("utf-8")
    trozos = []
    while len(datos) > 74:
        corte = 74
        while (datos[corte] & 0xC0) == 0x80:  # no partir una letra con tilde por la mitad
            corte -= 1
        trozos.append(datos[:corte])
        datos = datos[corte:]
    trozos.append(datos)
    return "\r\n ".join(t.decode("utf-8") for t in trozos)


def _alarma(titulo, texto, minutos):
    """Aviso del calendario. 'minutos' es respecto al inicio del evento:
    negativo = antes, positivo = después (sirve para los de día completo)."""
    signo = "-" if minutos < 0 else ""
    return ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_escapar(texto + ': ' + titulo)}",
            f"TRIGGER:{signo}PT{abs(minutos)}M", "END:VALARM"]


def alarmas(ev, con_hora):
    """Dos avisos: 24 horas antes y 3 horas antes si hay hora;
    si es de día completo, a las 10:00 del día anterior y del mismo día."""
    if con_hora:
        dia_antes = -24 * 60                      # 24 horas antes
        mismo_dia = -180
    else:                                         # empieza a las 00:00
        dia_antes = -14 * 60                      # 10:00 del día anterior
        mismo_dia = 10 * 60                       # 10:00 del mismo día
    return (_alarma(ev["titulo"], "Mañana en el Metropolitano", dia_antes)
            + _alarma(ev["titulo"], "Hoy en el Metropolitano", mismo_dia))


def generar_ics(eventos, actualizado):
    sello = actualizado.replace("-", "") + "T000000Z"  # fecha del último cambio, no de hoy
    lineas = [
        "BEGIN:VCALENDAR", "VERSION:2.0",
        "PRODID:-//eventos-metropolitano//ES", "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:Riyadh Air Metropolitano", "X-WR-TIMEZONE:Europe/Madrid",
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H",
        *ZONA_MADRID,
    ]
    for ev in eventos:
        inicio = date.fromisoformat(ev["fecha"])
        uid = hashlib.md5("|".join(clave(ev)).encode()).hexdigest()
        lineas += ["BEGIN:VEVENT", f"UID:{uid}@eventos-metropolitano", f"DTSTAMP:{sello}"]
        con_hora = bool(ev.get("hora") and not ev.get("fecha_fin"))
        if con_hora:
            h, m = map(int, ev["hora"].split(":"))
            comienzo = datetime(inicio.year, inicio.month, inicio.day, h, m)
            final = comienzo + timedelta(hours=DURACION_HORAS.get(ev["tipo"], 2))
            lineas += [f"DTSTART;TZID=Europe/Madrid:{comienzo:%Y%m%dT%H%M%S}",
                       f"DTEND;TZID=Europe/Madrid:{final:%Y%m%dT%H%M%S}"]
        else:
            # Sin hora (o varios días): evento de día completo
            fin = date.fromisoformat(ev.get("fecha_fin") or ev["fecha"]) + timedelta(days=1)
            lineas += [f"DTSTART;VALUE=DATE:{inicio:%Y%m%d}", f"DTEND;VALUE=DATE:{fin:%Y%m%d}"]
        nota = f"Hora: {ev['hora']} h" if ev.get("hora") else "Hora por confirmar"
        nota += "\n" + resumen_vecinos(ev)
        lineas += [
            f"SUMMARY:{_escapar(ev['titulo'])}",
            f"LOCATION:{_escapar(ev.get('lugar') or 'Estadio Riyadh Air Metropolitano')}",
            f"DESCRIPTION:{_escapar(nota)}",
            f"CATEGORIES:{ev['tipo'].capitalize()}",
            *alarmas(ev, con_hora),
            "END:VEVENT",
        ]
    lineas.append("END:VCALENDAR")
    return "\r\n".join(_plegar(l) for l in lineas) + "\r\n"


# ---------------------------------------------------------------------------
# Eventos guardados que ya no salen en las webs (cambios de día, cancelaciones)
# ---------------------------------------------------------------------------

# Un evento guardado que ya no da ninguna fuente se borra tras este número de
# ejecuciones seguidas sin verlo (el robot pasa cada 3 horas: 3 ejecuciones ≈ 9 horas).
# Así un fallo pasajero de una web no borra nada.
EJECUCIONES_PARA_BORRAR = 3


def _oficial(ev):
    return bool(_fuentes(ev) & FUENTES_HORA_OFICIAL)


def quitar_fechas_desfasadas(recientes, anteriores):
    """Si ESPN o Live Nation mueven un evento de día pero esmadrid aún lo da en la fecha
    antigua, se hace caso a la fuente oficial.

    Se sabe que son el mismo evento porque en una ejecución anterior se guardaron juntos
    sus identificadores (p. ej. el número del partido de ESPN y la página de esmadrid).
    La copia de esmadrid se descarta y su identificador se pasa al evento bueno, para
    seguir reconociéndola en las próximas ejecuciones mientras esmadrid no se corrija."""
    grupos = [set(ev.get("ids", [])) for ev in anteriores if ev.get("ids")]
    descartar = set()
    for grupo in grupos:
        del_grupo = [e for e in recientes if grupo & set(e.get("ids", []))]
        oficiales = [e for e in del_grupo if _oficial(e)]
        if not oficiales:
            continue
        for e in del_grupo:
            if _oficial(e) or any(clave(e) == clave(o) for o in oficiales):
                continue
            print(f"  esmadrid aún da {e['titulo']} el {e['fecha']}, pero ya es el "
                  f"{oficiales[0]['fecha']}. Se ignora esa fecha.")
            descartar.add(id(e))
            oficiales[0]["ids"] += [i for i in e.get("ids", []) if i not in oficiales[0]["ids"]]
    return [e for e in recientes if id(e) not in descartar]


def depurar_anteriores(anteriores, recientes, completas):
    """Decide qué eventos guardados de ejecuciones anteriores se conservan.

    - Si una fuente da el mismo evento (mismo número de partido de ESPN, misma página
      de esmadrid o Live Nation) en otra fecha, es que ha cambiado de día: la fecha
      antigua se borra en el momento.
    - Si ninguna fuente lo da ya, se cuenta en 'no_visto' cuántas ejecuciones seguidas
      lleva sin aparecer, pero solo si alguna de sus fuentes se ha leído entera
      ('completas'); si sus fuentes han fallado, no se sabe nada y se conserva tal cual.
      Al llegar a EJECUCIONES_PARA_BORRAR se borra (partido aplazado, concierto cancelado…)."""
    claves_recientes = {clave(e) for e in recientes}
    # En qué fechas sale ahora cada identificador (una gira puede compartir enlace entre días)
    donde_esta = {}
    for e in recientes:
        for i in e.get("ids", []):
            donde_esta.setdefault(i, set()).add(clave(e))
    conservados = []
    for ev in anteriores:
        ev = dict(ev)
        k = clave(ev)
        movido = next((i for i in ev.get("ids", []) if i in donde_esta and k not in donde_esta[i]), None)
        if movido:
            nuevas = ", ".join(sorted(c[1] for c in donde_esta[movido]))
            print(f"  Cambia de día: {ev['titulo']} ({ev['fecha']} → {nuevas}). Se borra la fecha antigua.")
            continue
        if k in claves_recientes:
            ev.pop("no_visto", None)  # vuelve a salir: se reinicia la cuenta
            conservados.append(ev)
            continue
        if _fuentes(ev) & completas:
            ev["no_visto"] = ev.get("no_visto", 0) + 1
            if ev["no_visto"] >= EJECUCIONES_PARA_BORRAR:
                print(f"  Ya no sale en ninguna web: {ev['titulo']} ({ev['fecha']}). Se borra.")
                continue
            print(f"  No sale en esta ejecución ({ev['no_visto']}/{EJECUCIONES_PARA_BORRAR}): "
                  f"{ev['titulo']} ({ev['fecha']}).")
        conservados.append(ev)
    return conservados


# ---------------------------------------------------------------------------
# Estado de las fuentes: cuántas ejecuciones seguidas lleva cada una sin dar datos
# (lo lee vigilar_fuentes.py para abrir una issue en GitHub si una deja de funcionar)
# ---------------------------------------------------------------------------

ARCHIVO_ESTADO = CARPETA / "estado_fuentes.json"


def actualizar_estado_fuentes(resultados, ahora):
    """'resultados' es {fuente: (eventos, completa)}. Solo se guardan las fuentes que
    están fallando, así el archivo no cambia (ni se sube) mientras todo va bien."""
    anterior = {}
    if ARCHIVO_ESTADO.exists():
        anterior = json.loads(ARCHIVO_ESTADO.read_text(encoding="utf-8"))
    estado = {}
    for fuente, (eventos, completa) in resultados.items():
        if eventos:
            continue
        previo = anterior.get(fuente, {})
        estado[fuente] = {
            "desde": previo.get("desde", ahora),
            "ejecuciones": previo.get("ejecuciones", 0) + 1,
            "motivo": ("no se pudo descargar la web" if not completa
                       else "la web responde, pero no se ha encontrado ningún evento"),
        }
    ARCHIVO_ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    hoy = date.today().isoformat()

    # Eventos guardados de ejecuciones anteriores (por si una web falla hoy)
    previo = {}
    if ARCHIVO_SALIDA.exists():
        previo = json.loads(ARCHIVO_SALIDA.read_text(encoding="utf-8"))
    anteriores = previo.get("eventos", [])
    # Copia exacta de cómo estaban, para saber al final si ha cambiado algo
    eventos_antes = json.dumps(anteriores, ensure_ascii=False, sort_keys=True)

    resultados = {
        "esmadrid.com": recoger_esmadrid(),
        "espn.com": recoger_espn(),
        "livenation.es": recoger_livenation(),
    }
    actualizar_estado_fuentes(resultados, datetime.now(MADRID).strftime("%Y-%m-%d %H:%M"))
    # Solo sirven para borrar eventos las webs leídas enteras y que han dado algo: una web
    # que de repente no da ningún evento probablemente ha cambiado de diseño, no es que
    # se hayan cancelado todos (para eso está el aviso de vigilar_fuentes.py).
    completas = {f for f, (eventos, completa) in resultados.items() if completa and eventos}

    recientes = combinar([eventos for eventos, _ in resultados.values()])
    if not recientes:
        # Ninguna web ha respondido: no tocamos los archivos y avisamos con un error
        print("\nERROR: no se ha podido recoger ningún evento. Se conservan los datos anteriores.")
        sys.exit(1)

    print("\nRevisando los eventos guardados…")
    recientes = quitar_fechas_desfasadas(recientes, anteriores)
    anteriores = depurar_anteriores(anteriores, recientes, completas)

    # Los datos nuevos van primero para que tengan prioridad sobre los viejos
    eventos = combinar([recientes, anteriores])

    # Solo eventos que no han terminado
    eventos = [e for e in eventos if (e.get("fecha_fin") or e["fecha"]) >= hoy]
    eventos.sort(key=lambda e: (e["fecha"], e["hora"] or "99:99"))

    # Afluencia estimada y franja complicada (se recalculan siempre, por si cambian las reglas)
    for ev in eventos:
        completar_estimaciones(ev)

    # "actualizado" es el día en que cambiaron los eventos por última vez. Si hoy no ha
    # cambiado nada, se deja la fecha anterior: así los archivos quedan idénticos y el robot
    # no hace un commit solo por la fecha. (La web muestra el día de la última comprobación:
    # el robot lo pone al publicarla, sin guardarlo en el repositorio.)
    sin_cambios = previo.get("actualizado") and json.dumps(eventos, ensure_ascii=False, sort_keys=True) == eventos_antes
    actualizado = previo["actualizado"] if sin_cambios else hoy

    salida = {"actualizado": actualizado, "eventos": eventos}
    ARCHIVO_SALIDA.write_text(json.dumps(salida, ensure_ascii=False, indent=2), encoding="utf-8")
    ARCHIVO_CALENDARIO.write_bytes(generar_ics(eventos, actualizado).encode("utf-8"))
    print(f"\nGuardados {len(eventos)} eventos en {ARCHIVO_SALIDA.name} y {ARCHIVO_CALENDARIO.name}"
          + (" (sin cambios desde el " + actualizado + ")" if sin_cambios else ""))


if __name__ == "__main__":
    main()
