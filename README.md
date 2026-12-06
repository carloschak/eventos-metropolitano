# Eventos del Riyadh Air Metropolitano

Recoge los próximos partidos y conciertos del estadio y los muestra en una página web.

## Archivos

| Archivo | Qué es |
|---|---|
| `recoger_eventos.py` | El script que lee las webs y crea `eventos.json` |
| `eventos.json` | Los eventos guardados (se regenera cada vez; `actualizado` es el día del último cambio) |
| `eventos.ics` | Los mismos eventos en formato calendario (Google, Apple, Outlook) |
| `estado_fuentes.json` | Qué webs llevan varias ejecuciones sin dar eventos (lo escribe el robot; vacío = todo bien) |
| `vigilar_fuentes.py` | Abre una issue en GitHub si una web deja de dar eventos, y la cierra cuando vuelve |
| `avisar.py` | Elige los eventos de hoy y de mañana y manda los avisos al móvil |
| `avisos_enviados.txt` | Fecha del último día en que se mandaron los avisos (la escribe el robot; evita repetirlos) |
| `index.html` | La página que muestra los eventos |
| `manifest.json`, `sw.js`, `iconos/` | Lo que convierte la web en una app instalable (PWA) |
| `privacidad.html` | Política de privacidad (enlazada al pie de la página) |
| `contacto.html` | Página de contacto y publicidad con el email (enlazada al pie de la página) |
| `compartir.png` | La imagen que sale al compartir el enlace en WhatsApp, Instagram, X… (1200×630) |
| `404.html` | La página que sale si alguien abre una dirección que no existe |
| `robots.txt`, `sitemap.xml` | Le dicen a Google qué páginas hay para que la encuentre antes |
| `avisos_push.py` | Envía los avisos al móvil (lo llama `avisar.py`) |
| `generar_claves_vapid.py` | Crea las claves de los avisos al móvil (solo una vez) |
| `worker/` | El pequeño servidor (Cloudflare) que guarda quién quiere avisos |
| `requirements.txt` | Librerías de Python que necesita el script |

## Cómo usarlo

Abre una terminal en esta carpeta.

1. **Solo la primera vez**, instala las librerías:

   ```bash
   pip install -r requirements.txt
   ```

2. **Actualizar los eventos** (cuando quieras):

   ```bash
   python3 recoger_eventos.py
   ```

3. **Ver la página**: arranca un pequeño servidor y abre http://localhost:8000 en el navegador.

   ```bash
   python3 -m http.server 8000
   ```

   (Hace falta porque, por seguridad, el navegador no deja que una página abierta con
   doble clic lea otros archivos como `eventos.json`.) Para pararlo: `Ctrl + C`.

## Cómo funciona

El script lee tres fuentes y las junta. Si una falla, se usan las demás (y si fallan
todas, se conservan los eventos que ya estaban guardados).

- **esmadrid.com** (web oficial de turismo de Madrid; desde diciembre de 2026 redirige a
  **madridcitytourism.com**): su buscador ya no se puede leer sin navegador, así que se usa
  el **sitemap** (la lista de páginas que la web da a Google) y se abren las fichas de
  `/agenda/` cuya dirección dice "metropolitano". De cada una se leen los datos
  estructurados (título, lugar), los días del apartado "Cuándo" (más fiable que los datos
  estructurados, que a veces van un día desfasados), la hora de "Horarios" y el tipo de sus
  subcategorías. Es la única fuente de eventos que no son del Atlético ni conciertos (p. ej.
  la final de la Champions). Si un evento nuevo no lleva "metropolitano" en su dirección, no
  se encontrará por esta vía (los partidos y conciertos sí llegan por ESPN y Live Nation).
- **ESPN** (API pública de calendarios, sin clave): partidos del Atlético en LaLiga,
  Champions, Europa League, Conference, Copa del Rey y Supercopa; se queda con los que se
  juegan en el Metropolitano. Da la **hora oficial** en cuanto se confirma; mientras no lo
  está, solo se usa el día.
- **livenation.es** (promotora de los conciertos del estadio): lee la página del estadio,
  con **cada día de concierto por separado** y su hora.
- La web del club no se usa: tiene una protección anti-robots que impide la lectura
  automática.
- **Sin duplicados**: en el estadio no caben dos partidos ni dos conciertos el mismo día,
  así que dos partidos (o dos conciertos) en la misma fecha cuentan como uno, aunque cada
  web los titule distinto. Los datos se combinan: el título y el enlace son los de
  esmadrid si lo tiene, y la hora de ESPN o Live Nation manda sobre la de esmadrid.
- **Cambios de día y cancelaciones**: cada evento guarda en `ids` el identificador que le da
  cada web (el número de partido de ESPN, la página de esmadrid o de Live Nation). Si una web
  da el mismo evento en otra fecha, la fecha antigua se borra en el momento. Si ESPN o Live
  Nation lo mueven pero esmadrid aún lo tiene en el día antiguo, manda la fuente oficial. Si un
  evento deja de salir en todas sus webs (y estas se han leído sin errores), se borra tras
  3 ejecuciones seguidas sin verlo (unas 9 horas; la cuenta va en `no_visto`), para que un
  fallo pasajero no borre nada.
- **Conciertos de varios días**: esmadrid solo da el rango (p. ej. 30 jul – 2 ago). Si
  Live Nation da los días sueltos, el rango se sustituye por esos días (en ese ejemplo, el
  1 de agosto no hay concierto).

## Limitaciones conocidas

- Muchas horas de LaLiga salen como "por confirmar": la Liga las fija pocas semanas antes.
  El robot vuelve a mirar cada 3 horas, así que aparecen poco después de anunciarse.
- Si una de las webs cambia su diseño o su API, esa fuente podría dejar de dar datos (el
  registro de Actions muestra cuántos eventos ha sacado de cada una). Si pasa durante unas
  8 ejecuciones seguidas (un día), el robot **abre una issue** en el repositorio asignada al
  dueño (le llega por email y en la app de GitHub) y la cierra sola cuando la web vuelve a
  dar eventos. El umbral es `EJECUCIONES_PARA_AVISAR` en `vigilar_fuentes.py`. Ojo: el
  repositorio es público, así que la issue la puede ver cualquiera (no lleva datos privados).
  Si una web no tiene eventos anunciados (p. ej. Live Nation sin conciertos), también avisa:
  en ese caso basta con cerrar la issue.

## Actualización automática (GitHub)

El archivo `.github/workflows/actualizar.yml` le dice a GitHub que, **cada 3 horas**, ejecute
el script, guarde el `eventos.json` nuevo y vuelva a publicar la web en GitHub Pages.
Los **avisos al móvil** se envían una vez al día, **a partir de las 10:00 (hora de Madrid,
también en verano)**. GitHub suele retrasar las tareas programadas (a veces más de una hora)
y alguna vez se las salta: por eso el robot, en cada actualización entre las 10:00 y las 22:00,
mira en `avisos_enviados.txt` si ya ha avisado ese día y, si no, avisa. Así, si falla la
de las 10:00, los avisos salen en la siguiente (como mucho, unas 3 horas después).

Al subir cambios de código, el robot actualiza la web pero **no** envía avisos.

El robot **solo hace commit cuando cambian los eventos** (una hora confirmada, un evento nuevo…).
En `eventos.json`, `actualizado` es el día del último cambio; la web publicada muestra en su
lugar el día de la última comprobación, que el robot pone al publicar sin guardarlo en el
repositorio. Así el historial no se llena de commits que solo cambian la fecha.

- **Ver si ha funcionado**: pestaña **Actions** del repositorio. Verde = bien, rojo = error.
- **Actualizar ahora mismo**: Actions → "Actualizar eventos y publicar web" → **Run workflow**
  (esto también envía los avisos del día, aunque ya se hayan enviado; después no se repiten
  automáticamente ese día).
- **Cambiar la frecuencia**: la línea `cron: "30 */3 * * *"` (cada 3 horas, en hora UTC).
- **Cambiar la hora de los avisos**: hay dos líneas `cron` (van en hora UTC, sin horario de
  verano): `0 8` es las 10:00 de Madrid en verano y `0 9` en invierno. Si las cambias,
  cambia también `HORA_DESDE` en `avisar.py`.

## Calendario

En la web, el recuadro **"Suscríbete al calendario"** añade todos los eventos a tu
calendario y los mantiene al día solos (Google Calendar puede tardar hasta un día en
refrescar). Cada evento tiene además botones para añadirlo suelto.

Cada evento lleva **dos avisos**: 24 horas antes y 3 horas antes. Si la hora está por
confirmar, a las 10:00 del día anterior y a las 10:00 del mismo día. Apple Calendar los respeta; Google
Calendar suele ignorar los avisos de calendarios suscritos (en ese caso, ponlos a mano en
la configuración de ese calendario dentro de Google Calendar).

## Dominio

La web se publica en **https://eventosmadridmetropolitano.es** (GitHub Pages con dominio propio).

- **DNS (en Hostalia):** 4 registros A (`185.199.108.153` … `185.199.111.153`) y 4 AAAA
  (`2606:50c0:8000::153` … `8003::153`) en el dominio principal, un CNAME `www` →
  `<tu-usuario>.github.io`, y el TXT `_github-pages-challenge-<tu-usuario>` que verifica el dominio
  en GitHub (no lo borres). Los registros MX, SPF y `mx` son del correo.
- **GitHub:** Settings → Pages → Custom domain = `eventosmadridmetropolitano.es`, con
  **Enforce HTTPS** marcado. `www` y la dirección antigua de `github.io` redirigen solas.
- **No lo cambies más:** las apps instaladas y las suscripciones a los avisos van ligadas al
  dominio; si cambia, todos tendrían que volver a instalar y a activar los avisos.

## App en el móvil y avisos push

La web se puede **instalar como una app** (icono en la pantalla de inicio, se abre a pantalla
completa y funciona sin conexión con los últimos eventos guardados):

- **Android (Chrome):** aparece el botón **"Instalar app"** en la portada.
- **iPhone (Safari):** Apple no permite un botón; sale un aviso que explica
  **Compartir → Añadir a pantalla de inicio**. Desaparece al instalarla o al cerrarlo con la ×.

Con la app instalada (en Android también desde el navegador) aparece **"Activar avisos"**, y en la
barra superior una **campana** que indica si están activados (roja con punto verde) o no (tachada).
Si están sin activar, pulsar la campana los activa:
cada día a las 10:00 se manda a los suscriptores un aviso por cada evento del día siguiente y otro
por cada evento de ese mismo día, p. ej.:

- *Mañana en el Metropolitano* — *Atlético de Madrid - Viking FK · Mañana, miércoles 2 de diciembre, a las 21:00*
- *Hoy en el Metropolitano* — *Atlético de Madrid - Viking FK · Hoy, miércoles 2 de diciembre, a las 21:00*
En iPhone hace falta **iOS 16.4 o posterior** y abrir la web **desde su icono**.

### Cómo funciona

```
Móvil ──"Activar avisos"──▶ Worker de Cloudflare (guarda la suscripción en KV)
                                     ▲
GitHub Actions 10:00 ── avisar.py ───┘ pide la lista, envía con las claves VAPID
                                       y borra las suscripciones que dan error 404/410
```

Qué eventos se avisan lo decide `avisar.py`;
`avisos_push.py` solo se encarga de enviarlos.

### Ponerlo en marcha (una sola vez)

**1. Claves VAPID.** En tu ordenador, en esta carpeta:

```bash
pip install -r requirements.txt
```

```bash
python3 generar_claves_vapid.py
```

Muestra dos claves. No las guardes en ningún archivo del proyecto.

**2. El servidor de suscripciones (Cloudflare Worker, gratis).** Crea una cuenta en
https://dash.cloudflare.com y, en la carpeta `worker`:

```bash
cd worker
```

```bash
npx wrangler login
```

```bash
npx wrangler kv namespace create SUSCRIPCIONES
```

Copia el `id` que te da y pégalo en `worker/wrangler.toml` (en `PEGA_AQUI_EL_ID`).
Después inventa una contraseña larga para que GitHub pueda leer la lista (por ejemplo, la que
genera `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`) y guárdala en el Worker:

```bash
npx wrangler secret put ADMIN_TOKEN
```

Y publícalo:

```bash
npx wrangler deploy
```

Te dirá su dirección, algo como `https://eventos-metropolitano-avisos.TU-CUENTA.workers.dev`.
(Si cambias de dominio, cambia `ALLOWED_ORIGINS` en `wrangler.toml`
y vuelve a hacer `deploy`.)

**3. En GitHub** (**Settings → Secrets and variables → Actions**):

| Dónde | Nombre | Valor |
|---|---|---|
| Secrets | `VAPID_PRIVATE_KEY` | la clave privada del paso 1 |
| Secrets | `PUSH_ADMIN_TOKEN` | la misma contraseña que pusiste en `ADMIN_TOKEN` |
| Variables | `VAPID_PUBLIC_KEY` | la clave pública del paso 1 |
| Variables | `PUSH_API` | la dirección del Worker del paso 2 |

**4.** Actions → "Actualizar eventos y publicar web" → **Run workflow** para publicar la web con
el botón de avisos. El botón solo aparece cuando `PUSH_API` y `VAPID_PUBLIC_KEY` están puestas.

### Probarlo en tu móvil

**Android (Chrome):**
1. Abre la web en Chrome → pulsa **Instalar app** (o menú ⋮ → *Instalar aplicación*).
2. Abre la app desde el icono → **Activar avisos** → **Permitir**.
3. En GitHub: Actions → Run workflow → marca **"Enviar un mensaje de prueba"**. En un par de
   minutos llegan los dos avisos de ejemplo («Prueba · Mañana en el Metropolitano» y
   «Prueba · Hoy en el Metropolitano»), con el próximo evento.

**iPhone (iOS 16.4 o posterior):**
1. Abre la web en **Safari** → botón **Compartir** (cuadrado con flecha) → **Añadir a pantalla
   de inicio** → Añadir.
2. Abre la app **desde el icono** (no desde Safari) → **Activar avisos** → **Permitir**.
3. Lanza la prueba desde GitHub igual que en Android.

Ojo: la prueba llega a **todos** los suscriptores.

**Si no llega:** en el móvil, revisa que las notificaciones de "Metropolitano" estén permitidas
(Ajustes → Notificaciones) y que el modo Concentración/No molestar no las oculte. En GitHub, el
paso "Enviar avisos" muestra cuántos avisos se enviaron y si hubo errores. Para ver o borrar las
suscripciones guardadas: panel de Cloudflare → Storage & Databases → KV → SUSCRIPCIONES.

**Para darse de baja:** botón **Desactivar** en la propia web, o quitar el permiso de
notificaciones, o borrar la app (en esos dos casos la suscripción se borra sola en el siguiente
envío, cuando el servicio de push responde 404/410).

Si el servidor de suscripciones no contesta en 15 segundos, la web lo da por fallido y lo dice:
- al **activar**, quita también la suscripción del móvil, para no enseñar "Avisos activados" si el
  servidor no la tiene; si la app se cerró antes de terminar, la reenvía la próxima vez que se abre;
- al **desactivar**, la quita del móvil igualmente, y la del servidor se borra en el siguiente envío.

## Contador de visitas

La web usa [GoatCounter](https://www.goatcounter.com), gratuito y sin cookies (no hace falta banner de consentimiento).
Está en `index.html`, `contacto.html` y `privacidad.html` (una línea al final del `<head>`). La política de privacidad no lo menciona.

Las visitas se ven en https://eventos-metropolitano.goatcounter.com. En *Settings* puedes hacer públicas las estadísticas para enseñárselas a anunciantes.

## Contacto

`contacto.html` (enlazada al pie, «Contacto y publicidad») solo tiene enlaces `mailto:` a
`contacto@eventosmadridmetropolitano.es`: al pulsarlos se abre el correo del visitante con el asunto
ya puesto («Contacto desde la web» o «Quiero anunciarme en la web»).

## Afluencia y zona complicada

Cada evento lleva una **afluencia estimada** (🟢 normal, 🟠 mucha gente, 🔴 lleno total) y la
**franja en la que la zona está complicada** para aparcar o circular. Es una estimación con reglas
sencillas (rival, competición, ronda, concierto), no un dato oficial. Las reglas y las horas antes y
después están al principio de la sección «Afluencia estimada» de `recoger_eventos.py`, por si
quieres ajustarlas (por ejemplo, añadir un rival a `RIVALES_LLENO`).
