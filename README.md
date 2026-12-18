# Estación de aves · aves.selvinmejia.com

Una sonda acústica (un Android con su micrófono) escucha afuera. Cada noche BirdNET (Cornell Lab of Ornithology + TU Chemnitz) identifica los cantos
y se publica un diario con la foto de cada ave: *"Hoy cantaron 11 especies. La primera fue un cenzontle a las 5:42."*

El sitio está en español (/) y en inglés (/en/), con modo claro u oscuro (un botón que alterna, como el del idioma; la primera vez sigue al sistema). Los nombres en inglés vienen de BirdNET (`nombres_en.json`).

Además del día: cada especie tiene su ficha (`/especie/<nombre-cientifico>/`: a qué hora canta, calendario de los
días en que se oyó, rachas) y cada año su resumen estilo *Wrapped* (`/resumen/AAAA/`, enlazado desde el Archivo).
El clima de cada día (temperatura, lluvia, cielo y viento, hora por hora) viene de Open-Meteo, sin clave.

**Panel privado:** https://aves.selvinmejia.com/panel/ (no sale en buscadores ni en el menú). Entra con la clave del botón
«Escuchar lo de hoy ahora» y muestra un resumen del periodo, visitas por día, un mapa de países con banderas y el
top 10, qué secciones y qué aves interesan, cantos escuchados, a qué hora entran, el embudo de «Apoya la estación» →
PayPal, **los minutos de GitHub Actions del mes** (de los 2,000 gratis: automáticas, botón, cambios y vigilancia, con
la proyección al cierre) y lo que escuchó la sonda en el mismo periodo. El sitio cuenta de forma anónima (sin cookies
ni IP; respeta *No rastrear*) en una base D1 (`aves-panel`) que crea `publicar.sh`. Al entrar al panel, tus visitas
en ese navegador dejan de contarse.

No depende de ninguna computadora encendida: solo de la sonda. Su salud (memoria, CPU, almacenamiento,
temperatura, señal Wi-Fi o de datos, micrófono, subida, audio por revisar) se ve en https://aves.selvinmejia.com/sonda/

```
Teléfono (IP Webcam + Termux)        Cloudflare (Worker + R2)              GitHub Actions (9:07 a.m. y p.m.)
 graba las 24 h, bloques de 10 min ──► /api/subir ──► R2 crudo/ ─────────► BirdNET v2.4 + filtro geográfico
                                                                          fotos de iNaturalist (CC, con crédito)
 aves.selvinmejia.com ◄── Worker ◄── R2 sitio/ + clips/ ◄──────────────── diario JSON (en git) + sitio
```

## Qué hay en el repo

| Archivo | Qué hace |
|---|---|
| `publicar.sh` | **Puesta en marcha desde la Mac** (una vez; repetir si cambia el Worker) |
| `invitar.sh` | Invitaciones para estaciones invitadas (otros teléfonos desde el navegador) |
| `telefono/` | `instalar.sh` y `estacion.sh` para Termux: graba, corta en bloques Opus de 96 kbps y sube con reintentos |
| `worker/` | Worker de Cloudflare: recibe el audio, lo guarda en R2, sirve el sitio, los clips y las fotos, y guarda el conteo anónimo del panel (D1) |
| `analisis/diario.py` | Baja el audio pendiente, corre BirdNET, junta detecciones, corta clips, pide el clima y escribe `data/dias/AAAA-MM-DD.json` |
| `analisis/fotos.py` | Una foto y un canto por especie desde iNaturalist, solo con licencias CC que permiten reutilizarlos con crédito. Usa el taxón actual aunque haya cambiado de nombre o se haya dividido (se queda con el que vive cerca de la estación); si ninguna foto del taxón tiene licencia abierta, toma la de una observación. Una especie sin foto se vuelve a buscar en cada corrida. También junta la **galería** de cada ficha: hasta 4 fotos más (`data/fotos/<especie>-2.jpg` … `-5.jpg`, con su crédito), 25 especies por corrida, renovadas cada 6 meses |
| `analisis/info.py` | La ficha de cada especie (`data/info.json`): descripción corta de Wikipedia (CC BY-SA 4.0), países con registros en GBIF (el mapa del mundo) y datos curiosos de iNaturalist (familia, orden, estado UICN, observaciones). Lo llama `fotos.py` al final: hasta 40 especies por corrida y renueva cada 90 días |
| `analisis/alimento.py` | Qué come cada especie, dónde busca la comida, si es nocturna y cuánto pesa (`data/alimento.json`, para «Sobre esta ave» en la ficha): los datos de [EltonTraits 1.0](https://doi.org/10.1890/13-1917.1) (CC0) para las ~10 000 aves del mundo, con los nombres que cambiaron de taxonomía en `SINONIMOS`. Se corre una sola vez (la tabla no cambia); si BirdNET usa un nombre que no está, se agrega a `SINONIMOS` |
| `analisis/sitio.py` | Genera el sitio estático desde los JSON: día, archivo, especies (y una página por especie), resumen anual y el panel privado |
| `analisis/publicar_sitio.py` | Sube a R2 solo los archivos del sitio que cambiaron |
| `config.json` | Ubicación, umbrales de confianza, horario |
| `nombres_locales.json` | Nombres de Guatemala (cenzontle, zanate, cristofué…) |

## 1. Publicar (Mac, una vez)

```sh
bash ~/Documents/Proyectos_SGMC/aves/publicar.sh
```

Usa tu sesión de wrangler (la de amigo-secreto; si expiró, abre el navegador para entrar) y `gh`
(si no lo tienes lo instala con brew y te pide autorizarlo en el navegador). Hace:

1. Genera los tokens de la estación en `.tokens` (fuera de git).
2. Crea el bucket R2 `aves-estacion` y la base D1 `aves-panel`, publica el Worker en `aves.selvinmejia.com` y le pone los tokens.
3. Publica la primera versión del sitio.
4. Crea el repo privado `bird` en GitHub, guarda el secreto `AVES_ADMIN_TOKEN` y sube el código.

Al final muestra el comando para el teléfono y su token. GitHub Actions no necesita ningún token de Cloudflare:
publica el sitio a través del Worker con `AVES_ADMIN_TOKEN`.

## 2. El teléfono

Ya tienes Termux y Termux:Boot (de F-Droid). Falta:

1. **IP Webcam** (Play Store): en sus ajustes activa el audio, deja que siga con la pantalla apagada y baja el
   video a la resolución mínima. Toca **Iniciar servidor**.
2. En **Termux**:
   ```sh
   curl -fsSLo instalar.sh https://aves.selvinmejia.com/telefono/instalar.sh && bash instalar.sh
   ```
   Pega el token de subida cuando lo pida. Al final prueba el micrófono y el token.
3. Arranca: `nohup ~/aves/estacion.sh >/dev/null 2>&1 &` · Ver cómo va: `~/aves/estacion.sh estado`.
   Otros comandos: `prueba`, `clave` (usuario/contraseña de IP Webcam), `abrir` (intenta abrir IP Webcam; hoy Android no lo deja), `token`, `reiniciar`, `detener`.
4. HyperOS: Ajustes → Aplicaciones → **IP Webcam**, **Termux**, **Termux:API** y **Termux:Boot** → *Inicio automático* activado y
   *Ahorro de batería: Sin restricciones*. En recientes, mantén presionado IP Webcam y Termux y toca el candado.
5. **Si Android cierra IP Webcam** (20, 24 y 27 nov, 4 dic a las 13:11 y 10 dic a las 13:09: casi siempre de día,
   sospecha: calor + cámara), la estación lo detecta y al minuto, y luego cada 5 min, pide reabrirla: primero con el
   aviso propio de IP Webcam (`com.pas.webcam.CONTROL`) y luego con el aviso `com.selvinmejia.aves.ABRIR_IPWEBCAM`,
   que recibe una macro de **MacroDroid** (enciende la pantalla, abre IP Webcam, toca «Iniciar servidor» y vuelve al
   inicio; Termux solo no puede: Android responde *not exported*). Probarlo: `~/aves/estacion.sh abrir`.
   IP Webcam debe estar en **Modo de audio → Solo audio** (sin cámara: menos calor y batería).
   **Ubicación:** cada 3 h y por la red (sin GPS). **Modo viaje** automático: si se movió más de 1 km, la lee cada
   15 min mientras se mueva y 6 h más; usa el GPS si la red no da nada o su margen pasa de 2 km. Al salir de casa
   puede tardar hasta 3 h en notarlo (esas horas se analizan con la ubicación anterior).
   La sonda reporta además la salud de la batería, la corriente, si está enchufada y cómo estaba el teléfono en la
   última caída; el Worker guarda 7 días de eso (`GET /api/admin/historial` con ADMIN_TOKEN).
   - Para que pase menos, la estación pone IP Webcam en **solo audio** por su API (sin cámara: menos memoria, CPU y
     calor) y apaga detección de movimiento, grabación de video y visión nocturna. Si en solo audio no llegara el audio,
     lo regresa como estaba y no insiste. Se apaga con `"audio_solo": false` en `config.json` (`telefono`).
   - Cada caída queda anotada (`~/aves/.caidas`) con cómo estaba el teléfono en ese momento (memoria, temperatura,
     batería, conexión) y si la app se cerró (nadie en el puerto) o se congeló (no contesta). `estado` las lista y
     la tarjeta Estabilidad de la página Sonda dice cuántas hubo en 7 días.
   - **Por qué la cerró Android** lo sabe solo Android: desde la Mac, con `adb` y la depuración inalámbrica del teléfono,
     `adb shell dumpsys activity exit-info com.pas.webcam` da el motivo de cada cierre (memoria, ahorro de batería,
     actualización, error de la app…).
6. **Si la grabación se traba** (IP Webcam abierta pero sin entregar audio, como el 24 nov 2026: ffmpeg se quedó 23 min
   «reconectando» sin grabar), la estación lo nota sola: si el bloque que se graba no crece en 2 minutos
   (`VIGIA_S=120` en config), reinicia ffmpeg con una conexión nueva. ffmpeg ya no intenta reconectar a media transmisión.

Puede ser el mismo teléfono del dashboard de la red: no chocan (IP Webcam usa el puerto 8080; el dashboard, 8787).

**Dónde ponerlo:** conectado a la corriente, a la sombra, protegido de la lluvia (un recipiente plástico con la
abertura hacia abajo funciona), lejos del compresor del aire o de la calle, y donde llegue el WiFi.

**Con datos móviles:** también funciona. Si no hay Wi-Fi, la sonda sube por datos y baja la calidad a 64 kbps
(`BITRATE_DATOS`) para gastar menos: ≈ 30 MB por hora, ≈ 470 MB por día de 16 horas, ≈ 14 GB al mes. Si se queda
sin señal, guarda los bloques en la cola (hasta 3 GB) y los sube cuando vuelve.

**Ubicación y mapa:** con Termux:API y el permiso de ubicación *Permitir todo el tiempo*, cada bloque lleva su lugar
GPS. Cada detección conserva el lugar donde se grabó (no se sobrescribe), el filtro geográfico de BirdNET usa ese lugar
y https://aves.selvinmejia.com/mapa/ acumula todos los sitios. El mapa público redondea a zonas de ~1 km
(`precision_mapa_m` en `config.json`).

## Manejarlo a distancia (sin tocar el teléfono)

- **Ajustes:** el horario (`horario` en `config.json`) y la calidad (`telefono` en `config.json`) se publican en
  `/telefono/estacion.env`. El teléfono los revisa cada 15 minutos y, si cambiaron, reinicia la grabación.
- **Código:** si cambia `telefono/estacion.sh`, el teléfono baja la versión nueva (cada 15 min), revisa que sea
  un script válido, se reemplaza y se reinicia solo. Para apagar esto: `AUTOACTUALIZAR=0` en `~/aves/config`.
- **Salud:** cada 10 minutos la sonda reporta memoria, CPU, almacenamiento, temperatura, nivel del micrófono,
  cola de subida, fallos de la última hora y formato del audio. Batería, señal (Wi-Fi o datos), ubicación y datos
  gastados necesitan la app Termux:API (F-Droid), `pkg install termux-api` y sus permisos de Ubicación y Teléfono. Se ve en https://aves.selvinmejia.com/sonda/ (datos en `/api/estado`).
- Para publicar un cambio: editar en la Mac y `git push` (GitHub Actions publica el sitio en ~3 min).

Lo que no se puede cambiar a distancia son los ajustes del propio Android/HyperOS (batería, inicio automático):
Android no deja que una app como Termux los modifique.

## Estaciones invitadas (otros teléfonos, desde el navegador)

Cualquiera puede sumar su teléfono sin instalar nada: abre un enlace de invitación, toca «Empezar a escuchar» y la
página (`/sumate/`, `analisis/estatico/sumate.js`) graba con el micrófono del navegador en bloques de 10 min y los sube
al Worker (`/api/invitada/…`). Lo que no se pudo subir espera en el teléfono (IndexedDB) y se reintenta. La pantalla
debe quedar encendida con la página abierta (Wake Lock; «Pantalla en reposo» la deja negra). Sirve en Chrome de
Android y en Safari de iPhone.

```bash
bash invitar.sh "Casa de Ana"    # crea la invitación y muestra el enlace para mandárselo
bash invitar.sh lista            # cómo va cada una (último audio, bloques de hoy, batería)
bash invitar.sh clave <id>       # enlace nuevo (el anterior deja de servir)
bash invitar.sh baja <id>        # la da de baja (lo ya escuchado queda en el diario)
```

- La clave va después del `#` del enlace (nunca llega a un servidor en la dirección); el Worker guarda solo su SHA-256
  en `estaciones/registro.json` (R2). Máximo 170 bloques por día por estación.
- Su audio va a `crudo/<fecha>/inv-<id>/…` y `diario.py` lo analiza con todo lo demás (WebM/MP4 se pasan a FLAC con
  ffmpeg). Sus aves entran **al mismo diario**: cada invitada tiene sus propios `lugares` (anotados en
  `lugar_estacion`) y sus bloques van en `invitadas`, aparte de los de la estación principal (no cambian sus horas).
  El sitio marca las aves que oyó una invitada («Escuchada por la estación invitada «…»») y la página Estación muestra
  cómo va cada una. Los nombres salen de `data/estaciones.json` (lo escribe `diario.py`).
- Ubicaciones: el diario guarda los lugares con 2 decimales (~1 km), porque el repositorio es público.

## Seguridad

- **IP Webcam con contraseña:** en la app, *Usuario/contraseña* (solo letras, números, `.` `_` `-`). Luego en
  Termux `~/aves/estacion.sh clave` con los mismos datos y `~/aves/estacion.sh reiniciar`. Tapa el lente:
  solo se usa el micrófono.
- **Tokens:** `SUBIDA_TOKEN` (teléfono → Worker) y `ADMIN_TOKEN` (GitHub Actions → Worker) viven en `.tokens`,
  en los secretos del Worker y, el de admin, en GitHub. Para cambiarlos: `bash publicar.sh --rotar` y en el
  teléfono `~/aves/estacion.sh token`. No los pegues en chats.
- El teléfono guarda su configuración con permisos privados y nunca muestra la contraseña de IP Webcam en
  pantalla ni la envía al Worker.

## Botón "Escuchar lo de hoy ahora"

Está en la página **Sonda** (con candado): pide a GitHub Actions procesar ya el audio que el teléfono ha subido (el
mismo workflow de las 9:07). Tarda de 10 a 30 minutos según cuántas horas haya pendientes y avisa ahí mismo cuando
termina. A las 9:07 a. m. y p. m. se actualiza solo, se presione o no el botón. Tocarlo no repite trabajo (cada corrida
revisa solo el audio nuevo); lo que suma son los 3 a 5 minutos de preparación de cada corrida.

- La clave del botón la muestra `publicar.sh` al final (se escribe una vez por navegador).
- El Worker usa un token de GitHub que solo puede correr el workflow del repo `bird` (Actions: read/write).
  Para cambiarlo: `NUEVO_TOKEN_GITHUB=1 bash publicar.sh`.
- Entre un pedido y otro hay que esperar 10 minutos, y 10 claves malas bloquean el botón una hora.

## Cada día

- **9:07 a. m.** — *Diario de Aves* (GitHub Actions) procesa la noche y el coro del amanecer, y con eso cierra el día
  anterior: BirdNET, fotos nuevas, clima, commit de `data/` y sitio publicado.
- **9:07 p. m.** — lo mismo con el día y el atardecer, para no esperar hasta la mañana.
- Quien dispara esas dos corridas es el **Worker de Cloudflare** (`triggers` en `worker/wrangler.jsonc`), no el
  horario de GitHub, que se atrasa horas o se salta corridas. Usa el mismo token del botón.
- **Cada 30 min** — el Worker vigila: si no llega audio (35 min sin bloques, dos revisiones seguidas) o el diario
  lleva más de 13 horas sin publicarse, corre *Vigilar la estación* con el motivo; ese workflow falla a propósito y
  GitHub te manda el correo (repite cada 6 h mientras siga el problema). Mientras todo va bien no gasta minutos de
  Actions. **Al celular:** el mismo aviso llega también por **Telegram** (y por WhatsApp si se configura), y otro
  cuando todo vuelve a la normalidad. Telegram: crea un bot con @BotFather, escríbele «hola» y, en `worker/`,
  `npx wrangler secret put TELEGRAM_TOKEN`; tu chat sale en `GET /api/admin/telegram-chats` y va en
  `npx wrangler secret put TELEGRAM_CHAT`. WhatsApp (CallMeBot, a veces sin cupo): `WHATSAPP_TELEFONO` (con +502) y
  `WHATSAPP_CLAVE` (la apikey que manda el bot). Prueba de ambos: `curl -XPOST -H "authorization: Bearer <ADMIN_TOKEN>"
  https://aves.selvinmejia.com/api/admin/probar-aviso`. **Avisos rápidos** (con cada reporte del teléfono, cada 10 min):
  IP Webcam cerrada 5 min o más (repite cada 2 h; avisa cuando vuelve) y batería al 20 % y al 10 % sin cargador.
  Conectarla casi vacía cierra IP Webcam unos 15 min después (13 y 18 dic 2026): mejor dejarla siempre conectada. Además *Vigilar la estación* corre solo una vez al día (8:23 a. m.) por si el Worker dejara de vigilar.
- A mano: Actions → *Diario de Aves* → Run workflow (con *solo sitio* para republicar sin procesar audio).

## Ajustes

- `config.json` → `confianza_minima` (0.6), `confianza_sola` (0.8: una sola detección basta si supera esto),
  y las «muy raras» según BirdNET (menos de 6 % de probabilidad ahí): entran solo si alguna vez tuvieron una detección
  de `confianza_muy_rara` (0.85) o más, o `muy_rara_repeticiones` (3) de `muy_rara_confianza_repetida` (0.70) o más
  en momentos distintos (15 min o más entre la primera y la última); si no, se descartan, ni como visita fugaz,
  ubicación y `horario` (el que muestra el sitio; el real se cambia en `~/aves/config` del teléfono).
- `nombres_locales.json` → nombres guatemaltecos. Si no hay, se usa el nombre en español de iNaturalist, y si
  tampoco, el de BirdNET (español de España).
- Fotos: la principal de cada especie en iNaturalist (a veces es de una hembra: la piranga roja hembra es
  amarilla). Para volver a elegir la foto de una especie: `python analisis/fotos.py --rehacer "Piranga rubra"`.
- Calidad del audio: **no bajar de 64 kbps**. Probado con BirdNET: a 32–48 kbps pierde especies y aparecen
  falsos positivos por la compresión.
- Portada: la especie más rara del día, pero una que ya salió descansa 7 días (`PAUSA_PORTADA` en `sitio.py`) y las
  «residentes» (oídas en la mitad o más de los últimos 14 días, como la Tórtola Turca) no cuentan como hallazgo
  aunque BirdNET las marque como raras (`RESIDENTE`). Si no queda ninguna rara, sale la más escuchada.
- Fotos que no muestran al ave (huevos, pollitos, nidos): su id de iNaturalist va en `FOTOS_VETADAS` de
  `fotos.py` y luego `python analisis/fotos.py --rehacer "<especie>"` (necesita Pillow).
- «Me gusta» (pulgar arriba): en cada ficha, cada ave de Hoy y Especies, la portada y el resumen (`/api/megusta`,
  tabla `megusta` de D1). Sin IP ni cookies: el navegador recuerda
  a qué aves les diste; cada especie suma como mucho 40 por día. Se ven en el panel y en el resumen del año
  («Las favoritas del público»).
- Cambios al Worker (`worker/`): `bash publicar.sh` otra vez. Cambios al sitio o al análisis: solo `git push`.

## Privacidad y créditos

El audio crudo se borra después de guardarse el diario (y R2 lo borra solo a los 14 días si algo falla).
Cualquier clip donde BirdNET detecte voz humana se descarta. Las fotos son de iNaturalist con licencias
Creative Commons (CC0, BY, BY-SA, BY-NC, BY-NC-SA); cada una muestra autor, licencia y enlace al original.
El clima es de [Open-Meteo](https://open-meteo.com/) (CC BY 4.0): se le manda el punto redondeado a ~1 km.

## Probar en local

```sh
pip install -r analisis/requirements.txt
python analisis/diario.py --fuente carpeta --carpeta ./bloques   # bloques AAAAMMDDTHHMMSSZ.opus
python analisis/fotos.py && python analisis/sitio.py             # sitio en ./site
cd worker && npm i && npx wrangler dev                           # API local en http://localhost:8787
```
