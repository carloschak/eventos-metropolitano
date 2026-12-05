"""
Envía los avisos al móvil (notificaciones push) el día antes y el mismo día de cada evento.

Se ejecuta después de recoger_eventos.py, que deja los eventos en eventos.json.
El envío en sí lo hace avisos_push.py, que explica las variables de entorno que necesita
(en GitHub son los Secrets y Variables de Actions).

Uso:
    python3 avisar.py               # avisa ya si hay algún evento hoy o mañana (lanzado a mano)
    python3 avisar.py --prueba      # envía además los dos avisos de ejemplo (mañana y hoy)
    python3 avisar.py --automatico  # lo usa el robot de GitHub en cada actualización:
                                    # solo avisa si son las 10:00 o más (hora de Madrid)
                                    # y todavía no se ha avisado hoy

Para no avisar dos veces el mismo día, la fecha del último envío se guarda en
avisos_enviados.txt (el robot la sube al repositorio). Así, si GitHub retrasa o se salta
la ejecución de las 10:00, los avisos salen en la siguiente actualización, y si se
lanzan a mano no se repiten después.
"""

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import avisos_push

CARPETA = Path(__file__).parent
MARCA = CARPETA / "avisos_enviados.txt"
MADRID = ZoneInfo("Europe/Madrid")
# Franja en la que el robot puede enviar los avisos del día (hora de Madrid).
# Más tarde ya no tiene sentido avisar de lo de "hoy"; se espera al día siguiente.
HORA_DESDE, HORA_HASTA = 10, 22
# Si la publicación de la web falla, WEB_URL llega vacía: se usa la dirección de siempre.
WEB = os.environ.get("WEB_URL") or "https://eventosmadridmetropolitano.es/"


def ahora():
    return datetime.now(MADRID)


def cargar_eventos():
    ruta = CARPETA / "eventos.json"
    return json.loads(ruta.read_text(encoding="utf-8"))["eventos"] if ruta.exists() else []


def eventos_del_dia(eventos, dias_desde_hoy):
    """Eventos que empiezan hoy (0) o mañana (1), según la hora de Madrid."""
    dia = ahora().date() + timedelta(days=dias_desde_hoy)
    return [e for e in eventos if e["fecha"] == dia.isoformat()]


def ultimo_envio():
    return MARCA.read_text(encoding="utf-8").strip() if MARCA.exists() else ""


def marcar_enviado():
    MARCA.write_text(ahora().date().isoformat() + "\n", encoding="utf-8")


def toca_avisar():
    """En las ejecuciones automáticas: ¿hay que enviar ya los avisos de hoy?"""
    momento = ahora()
    if ultimo_envio() == momento.date().isoformat():
        print("Los avisos de hoy ya se enviaron.")
        return False
    if not HORA_DESDE <= momento.hour < HORA_HASTA:
        print(f"Fuera de la franja de avisos ({HORA_DESDE}:00–{HORA_HASTA}:00, hora de Madrid).")
        return False
    return True


def main():
    prueba = "--prueba" in sys.argv
    if "--automatico" in sys.argv and not toca_avisar():
        return
    try:
        eventos = cargar_eventos()
        # Para la prueba se usa como ejemplo el próximo evento con hora (o uno inventado si no hay ninguno)
        ejemplo = next((e for e in eventos if e.get("hora")), None) or (eventos[0] if eventos else
                   {"titulo": "Atlético de Madrid - Rival", "fecha": "2026-01-01", "hora": "21:00"})
        # La marca se pone en cuanto empieza el envío: aunque luego falle algún aviso suelto,
        # los demás ya han llegado y no se deben repetir en la siguiente actualización.
        avisos_push.enviar(eventos_del_dia(eventos, 1), eventos_del_dia(eventos, 0), WEB,
                           prueba=prueba, ejemplo=ejemplo, al_empezar=marcar_enviado)
    except Exception as e:
        print(f"Error al enviar los avisos: {e}")
        sys.exit(1)  # así la ejecución sale en rojo en GitHub y te enteras


if __name__ == "__main__":
    main()
