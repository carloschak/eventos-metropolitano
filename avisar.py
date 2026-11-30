"""
Envía los avisos al móvil (notificaciones push) el día antes y el mismo día de cada evento.

Se ejecuta después de recoger_eventos.py, que deja los eventos en eventos.json.
El envío en sí lo hace avisos_push.py, que explica las variables de entorno que necesita
(en GitHub son los Secrets y Variables de Actions).

Uso:
    python3 avisar.py            # avisa si hay algún evento hoy o mañana
    python3 avisar.py --prueba   # envía además los dos avisos de ejemplo (mañana y hoy)
"""

import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import avisos_push

CARPETA = Path(__file__).parent
# Si la publicación de la web falla, WEB_URL llega vacía: se usa la dirección de siempre.
WEB = os.environ.get("WEB_URL") or "https://eventosmadridmetropolitano.es/"


def cargar_eventos():
    ruta = CARPETA / "eventos.json"
    return json.loads(ruta.read_text(encoding="utf-8"))["eventos"] if ruta.exists() else []


def eventos_del_dia(eventos, dias_desde_hoy):
    """Eventos que empiezan hoy (0) o mañana (1), según la hora de Madrid."""
    dia = datetime.now(ZoneInfo("Europe/Madrid")).date() + timedelta(days=dias_desde_hoy)
    return [e for e in eventos if e["fecha"] == dia.isoformat()]


def main():
    prueba = "--prueba" in sys.argv
    try:
        eventos = cargar_eventos()
        # Para la prueba se usa como ejemplo el próximo evento con hora (o uno inventado si no hay ninguno)
        ejemplo = next((e for e in eventos if e.get("hora")), None) or (eventos[0] if eventos else
                   {"titulo": "Atlético de Madrid - Rival", "fecha": "2026-01-01", "hora": "21:00"})
        avisos_push.enviar(eventos_del_dia(eventos, 1), eventos_del_dia(eventos, 0), WEB,
                           prueba=prueba, ejemplo=ejemplo)
    except Exception as e:
        print(f"Error al enviar los avisos: {e}")
        sys.exit(1)  # así la ejecución sale en rojo en GitHub y te enteras


if __name__ == "__main__":
    main()
