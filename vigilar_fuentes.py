"""
Avisa (abriendo una issue en GitHub) si una de las webs de las que se sacan los eventos
deja de dar datos, y la cierra sola cuando vuelve a funcionar.

Lee estado_fuentes.json, que escribe recoger_eventos.py en cada ejecución con las fuentes
que no han dado ningún evento y cuántas ejecuciones seguidas llevan así. Un fallo suelto
es normal (una web caída un rato); solo se avisa cuando dura EJECUCIONES_PARA_AVISAR.

La issue se asigna al dueño del repositorio, así que solo le llega a él la notificación
(por email y en la app de GitHub). No se manda nada a los suscriptores de los avisos.

Lo ejecuta el robot de GitHub después de recoger_eventos.py. Necesita las variables que
GitHub pone solas: GITHUB_TOKEN, GITHUB_REPOSITORY y GITHUB_REPOSITORY_OWNER.

Uso:
    python3 vigilar_fuentes.py            # lo que hace el robot
    python3 vigilar_fuentes.py --simular  # solo muestra lo que haría, sin tocar GitHub
"""

import json
import os
import sys
from pathlib import Path

import requests

CARPETA = Path(__file__).parent
ARCHIVO_ESTADO = CARPETA / "estado_fuentes.json"

# El robot pasa cada 3 horas: 8 ejecuciones seguidas ≈ 1 día sin datos.
# Algo menos daría avisos falsos cuando una web está caída unas horas.
EJECUCIONES_PARA_AVISAR = 8

API = "https://api.github.com"
MARCA = "<!-- vigilar_fuentes: {fuente} -->"  # para reconocer la issue de cada fuente

QUE_MIRAR = {
    "esmadrid.com": "el sitemap (`ESMADRID_SITEMAP`, ahora en madridcitytourism.com), si las fichas siguen en "
                    "`/agenda/…metropolitano` y si traen los datos estructurados y los apartados \"Cuándo\" y \"Horarios\"",
    "espn.com": "la API de calendarios (`ESPN_CALENDARIO`); fuera de temporada puede no haber partidos en casa",
    "livenation.es": "la página del estadio (`LIVENATION_ESTADIO`) y los selectores `li[data-testid=\"aedp-event\"]`; "
                     "si no hay conciertos anunciados es normal que salga vacía",
}


def cliente():
    s = requests.Session()
    s.headers.update({
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    return s


def issues_abiertas(s, repo):
    """{fuente: número de issue} de las issues abiertas por este script."""
    abiertas = {}
    pagina = 1
    while True:
        r = s.get(f"{API}/repos/{repo}/issues",
                  params={"state": "open", "per_page": 100, "page": pagina}, timeout=30)
        r.raise_for_status()
        lote = r.json()
        for issue in lote:
            cuerpo = issue.get("body") or ""
            for fuente in QUE_MIRAR:
                if MARCA.format(fuente=fuente) in cuerpo:
                    abiertas[fuente] = issue["number"]
        if len(lote) < 100:
            return abiertas
        pagina += 1


def texto_issue(fuente, datos):
    return (
        f"El robot lleva **{datos['ejecuciones']} ejecuciones seguidas** (desde el {datos['desde']}, "
        f"hora de Madrid) sin sacar ningún evento de **{fuente}**.\n\n"
        f"**Motivo:** {datos['motivo']}.\n\n"
        "Mientras tanto la web sigue funcionando con las demás fuentes y con los eventos que ya "
        "estaban guardados.\n\n"
        f"**Qué revisar en `recoger_eventos.py`:** {QUE_MIRAR.get(fuente, 'la función que lee esa web')}.\n"
        "En el registro de la última ejecución (pestaña **Actions**) se ve el error concreto.\n\n"
        "Esta issue se cierra sola cuando la fuente vuelva a dar eventos.\n\n"
        + MARCA.format(fuente=fuente)
    )


def main():
    simular = "--simular" in sys.argv
    estado = json.loads(ARCHIVO_ESTADO.read_text(encoding="utf-8")) if ARCHIVO_ESTADO.exists() else {}
    caidas = {f: d for f, d in estado.items() if d["ejecuciones"] >= EJECUCIONES_PARA_AVISAR}

    for fuente, datos in estado.items():
        print(f"{fuente}: {datos['ejecuciones']} ejecuciones sin datos ({datos['motivo']}).")
    if not estado:
        print("Todas las fuentes dan datos.")

    if simular:
        for fuente, datos in caidas.items():
            print(f"\n[simulación] Se abriría (si no está ya abierta) la issue de {fuente}:\n")
            print(texto_issue(fuente, datos))
        return

    repo, dueno = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_REPOSITORY_OWNER"]
    s = cliente()
    abiertas = issues_abiertas(s, repo)

    for fuente, datos in caidas.items():
        if fuente in abiertas:
            continue  # ya avisado: no se repite
        r = s.post(f"{API}/repos/{repo}/issues", timeout=30, json={
            "title": f"La fuente {fuente} ha dejado de dar eventos",
            "body": texto_issue(fuente, datos),
            "assignees": [dueno],
        })
        r.raise_for_status()
        print(f"Abierta la issue #{r.json()['number']} para {fuente}.")

    for fuente, numero in abiertas.items():
        if fuente in estado:
            continue  # sigue fallando (o ha fallado otra vez hace poco): se deja abierta
        s.post(f"{API}/repos/{repo}/issues/{numero}/comments", timeout=30,
               json={"body": f"{fuente} vuelve a dar eventos. Cierro la issue."}).raise_for_status()
        s.patch(f"{API}/repos/{repo}/issues/{numero}", timeout=30,
                json={"state": "closed", "state_reason": "completed"}).raise_for_status()
        print(f"Cerrada la issue #{numero}: {fuente} vuelve a funcionar.")


if __name__ == "__main__":
    main()
