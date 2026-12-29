// Estación de aves — Worker de Cloudflare para aves.selvinmejia.com
//
//   PUT    /api/subir/<AAAAMMDDTHHMMSSZ>.opus   el teléfono sube un bloque de audio   (SUBIDA_TOKEN)
//   GET    /api/verificar                       el teléfono comprueba su token        (SUBIDA_TOKEN)
//   PUT    /api/telefono                        la sonda reporta su salud (memoria, CPU…) (SUBIDA_TOKEN)
//   GET    /api/estado                          última subida, teléfono y actualización (público)
//   GET    /api/invitada                        una estación invitada comprueba su clave (clave de la invitada)
//   PUT    /api/invitada/subir/<AAAAMMDDTHHMMSSZ>.webm  una estación invitada sube un bloque (clave de la invitada)
//   POST   /api/solicitud                       la app pide sumarse: clave propia, nombre y GPS (la aprueba Selvin)
//   GET    /api/solicitud                       cómo va su solicitud: pendiente, aprobada, rechazada o ninguna
//   PUT    /api/invitada/estado                 una estación invitada reporta cómo va  (clave de la invitada)
//   PUT    /api/invitada/perfil                 su nombre, emoji y frase públicos       (clave de la invitada)
//   PUT    /api/invitada/foto                   su foto (JPEG 256×256, en vez del emoji) (clave de la invitada)
//   GET    /foto-estacion/<id>.jpg              la foto de una estación invitada (pública)
//   GET    /api/admin/estaciones                lista de estaciones invitadas           (ADMIN_TOKEN)
//   POST   /api/admin/estaciones                crea una invitación {"nombre": "…"}     (ADMIN_TOKEN)
//   POST   /api/admin/estaciones/<id>/clave     le da una clave nueva (la vieja deja de servir) (ADMIN_TOKEN)
//   DELETE /api/admin/estaciones/<id>           la da de baja: su clave deja de servir  (ADMIN_TOKEN)
//   GET    /api/sesion                          ¿hay sesión de Google? (y el ID de cliente para el botón)
//   POST   /api/sesion  {credential}            entrar con Google (solo ADMIN_EMAIL) → cookie aves_admin
//   DELETE /api/sesion                          salir
//   POST   /api/actualizar                      botón del panel: procesar el audio ya   (sesión de Google)
//   GET    /api/actualizar                      cómo va el último pedido del botón      (público)
//   POST   /api/admin/probar-aviso              manda un aviso de prueba (Telegram/WhatsApp) (ADMIN_TOKEN)
//   GET    /api/admin/historial                 7 días de batería, temperatura y grabación (ADMIN_TOKEN)
//   GET    /api/admin/telegram-chats            chats que le escribieron al bot de Telegram  (ADMIN_TOKEN)
//   GET    /api/admin/pendientes                audio por procesar, agrupado por fecha (ADMIN_TOKEN)
//   GET    /api/admin/crudo/<clave>             baja un bloque                         (ADMIN_TOKEN)
//   DELETE /api/admin/crudo/<clave>             borra un bloque ya procesado           (ADMIN_TOKEN)
//   PUT    /api/admin/clips/<fecha>/<archivo>   sube un clip o espectrograma           (ADMIN_TOKEN)
//   GET    /api/admin/sitio                     lista los archivos publicados (md5)    (ADMIN_TOKEN)
//   PUT    /api/admin/sitio/<ruta>              publica un archivo del sitio           (ADMIN_TOKEN)
//   DELETE /api/admin/sitio/<ruta>              retira un archivo del sitio            (ADMIN_TOKEN)
//   GET    /clips/<fecha>/<archivo>             clips públicos (con soporte de Range)
//   todo lo demás                               el sitio, guardado en R2 bajo sitio/
//
// El sitio vive en R2 (no como assets del Worker) para que GitHub Actions lo publique cada
// noche solo con ADMIN_TOKEN, sin necesitar un token de Cloudflare.

import { WorkerEntrypoint } from "cloudflare:workers";

const BLOQUE = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z\.(opus|ogg|wav|flac|mp3|m4a|webm)$/;
// el audio de las estaciones invitadas va en su propia carpeta: crudo/<fecha>/inv-<id>/<bloque>
const CLAVE_CRUDO = /^crudo\/\d{4}-\d{2}-\d{2}\/(inv-[a-z0-9]{6}\/)?\d{8}T\d{6}Z\.(opus|ogg|wav|flac|mp3|m4a|webm)$/;
const CLIP = /^\d{4}-\d{2}-\d{2}\/[a-z0-9-]+\.(mp3|webp)$/;
const RUTA_SITIO = /^(?!.*\.\.)[A-Za-z0-9._\-\/]+$/;
const MAX_BLOQUE = 60 * 1024 * 1024;
const TIPOS = {
  html: "text/html; charset=utf-8",
  css: "text/css; charset=utf-8",
  js: "text/javascript; charset=utf-8",
  json: "application/json; charset=utf-8",
  xml: "application/xml; charset=utf-8",
  webmanifest: "application/manifest+json; charset=utf-8",
  svg: "image/svg+xml",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  webp: "image/webp",
  mp3: "audio/mpeg",
  sh: "text/plain; charset=utf-8",
  env: "text/plain; charset=utf-8",
  txt: "text/plain; charset=utf-8",
};

// Encabezados de seguridad en todas las respuestas. La CSP solo deja cargar lo que el sitio usa: lo suyo, las fuentes
// de Google, los mapas de Esri, el botón de Google del panel y las estadísticas de Cloudflare. Los scripts dentro de la
// página se permiten ('unsafe-inline') porque Cloudflare mete uno distinto en cada respuesta (su detección de bots) y no
// se puede fijar por huella; ningún script de otro dominio puede cargar.
// El panel de selvinmejia.com (NocPanel) quita estos encabezados y pone los suyos.
const CSP = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/client https://static.cloudflareinsights.com",
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://accounts.google.com/gsi/style",
  "font-src 'self' https://fonts.gstatic.com",
  "img-src 'self' data: blob: https://server.arcgisonline.com https://*.googleusercontent.com",
  "media-src 'self' blob:",
  "connect-src 'self' https://accounts.google.com/gsi/ https://cloudflareinsights.com",
  "frame-src https://accounts.google.com/gsi/",
  "object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'self'", "upgrade-insecure-requests",
].join("; ");
const SEGURIDAD = {
  "strict-transport-security": "max-age=31536000; includeSubDomains",
  "x-content-type-options": "nosniff",
  "referrer-policy": "strict-origin-when-cross-origin",
  // micrófono y ubicación solo para /sumate/ (las estaciones invitadas); nada más
  "permissions-policy": "microphone=(self), geolocation=(self), camera=(), payment=(), usb=(), interest-cohort=()",
  "cross-origin-opener-policy": "same-origin-allow-popups",
};
function conSeguridad(res) {
  const r = new Response(res.body, res);  // copia: las de Response.redirect no se pueden cambiar
  for (const [k, v] of Object.entries(SEGURIDAD)) r.headers.set(k, v);
  if ((r.headers.get("content-type") || "").includes("text/html")) r.headers.set("content-security-policy", CSP);
  return r;
}

// %-escapes mal formados (p. ej. /%E0%A4%A) no son un error del servidor: no existe esa página
function decodificar(x) {
  try {
    return decodeURIComponent(x);
  } catch {
    return null;
  }
}

// Para reportar fallas de seguridad (https://securitytxt.org)
const SECURITY_TXT = `Contact: mailto:info@selvinmejia.com
Expires: 2027-12-31T23:59:59Z
Preferred-Languages: es, en
Canonical: https://aves.selvinmejia.com/.well-known/security.txt
`;

async function responder(req, env, ctx) {
  const url = new URL(req.url);
  const p = url.pathname;
  // http:// → https:// (HSTS solo protege después de la primera visita segura)
  if (url.protocol === "http:" && url.hostname !== "localhost" && url.hostname !== "127.0.0.1") {
    url.protocol = "https:";
    return Response.redirect(url.toString(), 301);
  }
  if (p === "/.well-known/security.txt") {
    return new Response(SECURITY_TXT, { headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "public, max-age=86400" } });
  }
  try {
    if (p.startsWith("/api/subir/")) return await subir(req, env, p.slice("/api/subir/".length));
    if (p === "/api/estado") return await estado(env);
    if (p === "/api/telefono") return await telefono(req, env, ctx);
    if (p === "/api/invitada" || p.startsWith("/api/invitada/")) return await invitada(req, env, p.slice("/api/invitada".length));
    if (p === "/api/solicitud") return await solicitud(req, env, ctx);
    if (p === "/api/actualizar") return await actualizar(req, env);
    if (p === "/api/evento") return await evento(req, env);
    if (p === "/api/megusta") return await meGusta(req, env);
    if (p === "/api/panel") return await panel(req, env, ctx);
    if (p === "/api/sesion") return await sesion(req, env);
    if (p === "/api/verificar") {
      return (await autorizado(req, env.SUBIDA_TOKEN)) ? json({ ok: true }) : json({ error: "token inválido" }, 401);
    }
    if (p.startsWith("/api/admin/")) {
      const ruta = decodificar(p.slice("/api/admin/".length));
      return ruta == null ? json({ error: "no existe" }, 404) : await admin(req, env, ruta);
    }
    if (p.startsWith("/api/")) return json({ error: "no existe" }, 404);
    if (p.startsWith("/foto-estacion/")) {
      const m = /^\/foto-estacion\/([a-z0-9]{6})\.jpg$/.exec(p);
      if (!m) return new Response("No encontrado", { status: 404 });
      return await servir(req, env, `estaciones/${m[1]}/foto.jpg`, "public, max-age=86400");
    }
    if (p.startsWith("/clips/")) {
      const ruta = p.slice("/clips/".length);
      if (!CLIP.test(ruta)) return new Response("No encontrado", { status: 404 });
      return await servir(req, env, "clips/" + ruta, "public, max-age=86400");
    }
    const ruta = decodificar(p);
    return ruta == null ? await noEncontrado(env) : await sitio(req, env, ruta);
  } catch (e) {
    if (e instanceof ConflictoRegistro) return json({ error: "se cruzó con otro cambio: intenta de nuevo" }, 409);
    console.error(e);
    return json({ error: "error interno" }, 500);
  }
}

const worker = {
  async fetch(req, env, ctx) {
    return conSeguridad(await responder(req, env, ctx));
  },

  // Un solo cron (wrangler.jsonc, "7,37 * * * *"): cada 30 minutos vigila la estación, y cada 2 horas (desde que el repo
  // es público, 18 dic 2026: GitHub Actions no cobra minutos) pide la actualización del diario. Antes: a las 9:07 a. m. y
  // p. m. (15:07 y 3:07 UTC) además pide la actualización del diario. Lo dispara Cloudflare porque es puntual:
  // el horario de GitHub Actions se atrasa, a veces horas, y hasta se salta corridas.
  async scheduled(evento, env, ctx) {
    const d = new Date(evento.scheduledTime || Date.now());
    const tareas = [vigilarEstacion(env).catch((e) => console.error("vigilancia", e)),
      avisarEspeciesNuevas(env).catch((e) => console.error("especies nuevas", e)),
      usoActions(env).catch((e) => console.error("minutos de Actions", e))];  // así el panel los encuentra listos
    if (d.getUTCHours() % 2 === 1 && d.getUTCMinutes() < 30) {  // cada 2 horas: 1:07, 3:07… 23:07 de Guatemala
      tareas.push(actualizacionProgramada(env, evento.cron));
    }
    ctx.waitUntil(Promise.all(tareas));
  },
};
export default worker;

// Canal privado para el panel de selvinmejia.com (service binding con entrypoint "NocPanel").
// No tiene URL pública: solo otro Worker de la cuenta lo puede llamar, y ese Worker ya exige su propio
// inicio de sesión. Deja ver el sitio y el panel (/api/panel) sin la clave, y el estado público; nada más de /api.
export class NocPanel extends WorkerEntrypoint {
  async fetch(req) {
    const p = new URL(req.url).pathname;
    const lectura = req.method === "GET" || req.method === "HEAD";
    const permitido = (lectura && (!p.startsWith("/api/") || p === "/api/estado" || p === "/api/actualizar")) || (req.method === "POST" && p === "/api/panel");
    if (!permitido) return json({ error: "no permitido desde el panel central" }, 403);
    return worker.fetch(req, { ...this.env, NOC_PANEL: "1" }, this.ctx);
  }
}

// ------------------------------------------------------------------ teléfono

async function subir(req, env, nombre) {
  if (req.method !== "PUT") return json({ error: "usa PUT" }, 405);
  if (!(await autorizado(req, env.SUBIDA_TOKEN))) return json({ error: "token inválido" }, 401);
  const m = BLOQUE.exec(nombre);
  if (!m) return json({ error: "nombre inválido, se espera AAAAMMDDTHHMMSSZ.opus" }, 400);
  const largo = Number(req.headers.get("content-length") || 0);
  if (!largo) return json({ error: "falta Content-Length" }, 411);
  if (largo > MAX_BLOQUE) return json({ error: "bloque demasiado grande" }, 413);

  const inicio = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]));
  const ahora = Date.now();
  if (inicio.getTime() > ahora + 36e5 || inicio.getTime() < ahora - 30 * 864e5) {
    return json({ error: "la hora del teléfono parece incorrecta", hora_bloque: inicio.toISOString() }, 422);
  }
  const fecha = fechaLocal(inicio, env.ZONA_HORARIA);
  const clave = `crudo/${fecha}/${nombre}`;
  // "lat,lon,precisión,epoch" de cuando se grabó el bloque (privado: solo lo lee el análisis)
  const ubicacion = req.headers.get("x-ubicacion") || "";
  const ubicacionValida = /^-?\d{1,2}(\.\d+)?,-?\d{1,3}(\.\d+)?,\d+(\.\d+)?,\d{9,11}$/.test(ubicacion);
  await env.BUCKET.put(clave, req.body, {
    httpMetadata: { contentType: req.headers.get("content-type") || "audio/ogg" },
    customMetadata: ubicacionValida ? { ubicacion } : {},
  });
  const hoy = fechaLocal(new Date(ahora), env.ZONA_HORARIA);
  const previo = await env.BUCKET.get("estado/latido.json");
  const p = previo ? await previo.json().catch(() => ({})) : {};
  const subidos_hoy = p.fecha === hoy ? (p.subidos_hoy || 0) + 1 : 1;
  const bytes_hoy = (p.fecha === hoy ? p.bytes_hoy || 0 : 0) + largo;
  // bloques de hoy por hora local de grabación (la tira de horas de /sonda/)
  const hBloque = horaLocal(inicio, env.ZONA_HORARIA);
  let horas = p.fecha === hoy && Array.isArray(p.horas) && p.horas.length === 24 ? p.horas : null;
  // primer día con este conteo: lo anterior de hoy no se sabe (null), no es "sin audio"
  if (!horas) horas = Array.from({ length: 24 }, (_, h) => (p.fecha === hoy && h < hBloque ? null : 0));
  if (fecha === hoy) horas[hBloque] = (horas[hBloque] || 0) + 1;
  await env.BUCKET.put(
    "estado/latido.json",
    JSON.stringify({ ts: new Date(ahora).toISOString(), bloque: nombre, bytes: largo, fecha: hoy, subidos_hoy, bytes_hoy, horas }),
    { httpMetadata: { contentType: "application/json" } },
  );
  return json({ ok: true, clave }, 201);
}

async function estado(env) {
  const [obj, tel, act, gen] = await Promise.all([
    env.BUCKET.get("estado/latido.json"),
    env.BUCKET.get("estado/telefono.json"),
    env.BUCKET.get("estado/actualizacion.json"),
    env.BUCKET.get("sitio/datos/actualizado.json"),
  ]);
  const hace = (ts) => Math.round((Date.now() - Date.parse(ts)) / 6e4);
  const salida = { ultima_subida: null };
  if (obj) {
    const lat = await obj.json();
    const hoy = fechaLocal(new Date(), env.ZONA_HORARIA);
    Object.assign(salida, {
      ultima_subida: lat.ts,
      minutos: hace(lat.ts),
      bloque: lat.bloque,
      subidos_hoy: lat.fecha === hoy ? lat.subidos_hoy || 0 : 0,
      mb_hoy: lat.fecha === hoy ? Math.round((lat.bytes_hoy || 0) / 104857.6) / 10 : 0,  // con un decimal: 0.4 MB no es "0 MB"
      horas_hoy: lat.fecha === hoy && Array.isArray(lat.horas) ? lat.horas : null,
    });
  }
  if (tel) {
    // la ubicación de la sonda no sale en el estado público (el mapa ya muestra zonas aproximadas), ni la compañía
    // del teléfono ni cuánto lleva encendido: no hacen falta para ver si escucha
    const { lat: _lat, lon: _lon, precision_m: _p, ubicacion_s: _u, operador: _o, uptime_s: _up, sistema: _s, motivo_encendido: _m, arranques: _a, ...t } = await tel.json();
    salida.telefono = { ...t, minutos: hace(t.ts) };
  }
  // de las invitadas, solo quién es y si está escuchando: ni su batería ni a qué hora subió audio (eso dice cuándo hay
  // alguien en su casa). El detalle completo lo ve solo el panel.
  salida.invitadas = (await resumenInvitadas(env).catch(() => [])).map((x) => ({
    id: x.id, nombre: x.nombre, emoji: x.emoji, frase: x.frase, foto: x.foto,
    estado: x.minutos == null ? "nueva" : x.minutos <= 25 ? "escuchando" : x.minutos <= 180 ? "pausa" : "sin_audio",
  }));
  salida.actualizacion = {
    pedida: act ? (await act.json()).pedida : null,
    publicada: gen ? gen.uploaded.toISOString() : null,
    atendida: gen ? ((await gen.json().catch(() => ({}))).pedido ?? null) : null,
  };
  // audio que ya llegó a la nube y espera a BirdNET (se revisa cada 2 horas, o con el botón)
  const crudo = await env.BUCKET.list({ prefix: "crudo/", limit: 1000 });
  salida.por_revisar = {
    bloques: crudo.objects.length,
    mb: Math.round(crudo.objects.reduce((a, o) => a + o.size, 0) / 1048576),
    // claves "crudo/AAAA-MM-DD/AAAAMMDDTHHMMSSZ.opus": la primera es la más vieja
    desde: crudo.objects.length ? crudo.objects[0].key.split("/").pop().slice(0, 16) : null,
    mas: crudo.truncated,
  };
  return json(salida, 200, { "cache-control": "no-store" });
}

async function telefono(req, env, ctx) {
  if (req.method !== "PUT") return json({ error: "usa PUT" }, 405);
  if (!(await autorizado(req, env.SUBIDA_TOKEN))) return json({ error: "token inválido" }, 401);
  const texto = await req.text();
  if (texto.length > 4000) return json({ error: "demasiado grande" }, 413);
  let d;
  try {
    d = JSON.parse(texto);
  } catch {
    return json({ error: "JSON inválido" }, 400);
  }
  const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  const txt = (v) => (typeof v === "string" && v ? v.slice(0, 40) : null);
  const NUMEROS = ["cola", "cola_mb", "libre_mb", "total_mb", "mem_total_mb", "mem_disp_mb", "carga", "nucleos",
    "cpu_audio", "temp_cpu", "bateria", "temperatura", "wifi_dbm", "uptime_s", "estacion_s", "nivel_db",
    "fallos_1h", "reinicios_1h", "bloque_s", "senal_dbm", "senal_nivel", "precision_m", "ubicacion_s",
    "sin_fuente_s", "reaperturas_1h", "caidas_7d", "ultima_caida_ts", "ultima_caida_s",
    "corriente_ma", "capacidad_pct", "ciclos", "cargador_ts"];
  const TEXTOS = ["version", "estado_bateria", "horario", "bitrate", "fuente", "conexion", "operador", "red_movil",
    "api_error", "audio_solo", "salud_bateria", "enchufe", "video_ipw", "cargador", "sistema", "motivo_encendido"];
  const limpio = { ts: new Date().toISOString(), grabando: d.grabando === true, termux_api: d.termux_api === true };
  for (const k of NUMEROS) limpio[k] = num(d[k]);
  for (const k of TEXTOS) limpio[k] = txt(d[k]);
  limpio.caida_contexto = typeof d.caida_contexto === "string" && d.caida_contexto ? d.caida_contexto.slice(0, 120) : null;
  limpio.arranques = typeof d.arranques === "string" && d.arranques ? d.arranques.slice(0, 120) : null;
  // la ubicación pública va redondeada (~1 km): el sitio es público y la sonda puede estar en tu casa
  for (const k of ["lat", "lon"]) limpio[k] = num(d[k]) == null ? null : Math.round(d[k] * 100) / 100;
  const historial = await guardarHistorial(env, limpio).catch((e) => { console.error("historial", e); return null; });
  // cuánto le dura la batería sin cargador (para la tarjeta Batería de /sonda/)
  if (historial) Object.assign(limpio, ritmoBateria(historial, limpio));
  await env.BUCKET.put("estado/telefono.json", JSON.stringify(limpio), {
    httpMetadata: { contentType: "application/json" },
  });
  // avisos rápidos al celular (IP Webcam cerrada, batería baja): después de responderle al teléfono
  const avisos = avisosRapidos(env, limpio).catch((e) => console.error("avisos rápidos", e));
  if (ctx?.waitUntil) ctx.waitUntil(avisos);
  else await avisos;
  return json({ ok: true });
}

// Avisos rápidos al celular, con cada reporte del teléfono (cada 10 min), antes que la vigilancia de 30 min:
//   - IP Webcam se cerró (lleva 5 min o más sin responder): para abrirla ya, sin esperar casi una hora sin audio.
//     Repite cada 2 h mientras siga cerrada, y avisa cuando vuelve (si la vigilancia no avisó ya por su cuenta).
//   - batería al 20 % o menos sin cargador (y otra vez al 10 %): conectarla casi vacía es lo que cierra IP Webcam
//     (13 y 18 dic 2026: se cerró 16-18 min después de conectarla al 15 % y al 5 %).
// Lo ya avisado se guarda en estado/avisos_rapidos.json.
const URL_ESTACION = "https://aves.selvinmejia.com/sonda/";
async function avisosRapidos(env, t) {
  if (!env.TELEGRAM_TOKEN && !env.WHATSAPP_TELEFONO) return;
  const o = await env.BUCKET.get("estado/avisos_rapidos.json");
  const st = o ? await o.json().catch(() => ({})) : {};
  const antes = JSON.stringify(st);
  const ahora = Date.now();
  const lapso = (min) => (min < 90 ? `${Math.round(min)} min` : `${Math.round(min / 60)} h`);

  // IP Webcam cerrada
  if (t.sin_fuente_s != null && t.sin_fuente_s >= 300) {
    const desde = ahora - t.sin_fuente_s * 1000;
    if (!st.ipw_aviso || ahora - st.ipw_aviso >= 2 * 36e5) {
      const cargador = t.cargador_ts && t.cargador && (ahora / 1000 - t.cargador_ts) < 3600
        ? ` Se ${t.cargador === "conectado" ? "conectó" : "desconectó"} el cargador hace ${lapso((ahora / 1000 - t.cargador_ts) / 60)}.` : "";
      const ok = await avisarCelular(env, `📵 Estación de aves: IP Webcam se cerró hace ${lapso(t.sin_fuente_s / 60)} y no llega audio.`
        + `${cargador} Abre IP Webcam y toca «Iniciar servidor». ${URL_ESTACION}`);
      if (ok) Object.assign(st, { ipw_aviso: ahora, ipw_desde: st.ipw_desde || desde });
    }
  } else if (t.sin_fuente_s == null && st.ipw_aviso) {
    const v = await env.BUCKET.get("estado/vigilancia.json");
    const vig = v ? await v.json().catch(() => null) : null;
    // si la vigilancia también avisó, ella manda «todo volvió a la normalidad»: no se repite
    if (!vig?.avisado) {
      const min = st.ipw_desde ? (ahora - st.ipw_desde) / 6e4 : null;
      await avisarCelular(env, `✅ Estación de aves: IP Webcam volvió y la estación graba de nuevo`
        + `${min ? ` (estuvo cerrada unos ${lapso(min)})` : ""}.`);
    }
    delete st.ipw_aviso;
    delete st.ipw_desde;
  }

  // batería baja sin cargador
  const sinCargador = t.cargador === "desconectado" || /DISCHARGING|NOT_CHARGING/.test(t.estado_bateria || "");
  if (t.bateria != null && sinCargador && t.bateria <= 20) {
    const nivel = t.bateria <= 10 ? 10 : 20;
    if (!st.bateria_aviso || st.bateria_aviso > nivel) {
      const ok = await avisarCelular(env, `🔋 Estación de aves: la batería está al ${t.bateria}% y sin cargador. `
        + `Conéctala pronto: si se apaga deja de grabar, y al conectarla casi vacía IP Webcam suele cerrarse unos 15 min `
        + `después (revisa que siga abierta). Mejor déjala siempre conectada. ${URL_ESTACION}`);
      if (ok) st.bateria_aviso = nivel;
    }
  } else if (st.bateria_aviso && (!sinCargador || (t.bateria != null && t.bateria > 30))) {
    delete st.bateria_aviso;
  }

  if (JSON.stringify(st) !== antes) {
    await env.BUCKET.put("estado/avisos_rapidos.json", JSON.stringify(st), { httpMetadata: { contentType: "application/json" } });
  }
}

// Historial de la salud de la sonda (7 días, un punto cada 10 min): para ver a qué hora se calienta, si la batería
// baja estando enchufada y cómo estaba el teléfono cuando se cerró IP Webcam. Lo lee /api/admin/historial.
const HISTORIAL = ["bateria", "estado_bateria", "enchufe", "corriente_ma", "temperatura", "temp_cpu", "grabando",
  "mem_disp_mb", "sin_fuente_s", "salud_bateria", "cargador", "cargador_ts", "uptime_s"];
async function guardarHistorial(env, t) {
  const o = await env.BUCKET.get("estado/historial.json");
  const lista = o ? await o.json().catch(() => []) : [];
  const punto = { ts: t.ts };
  for (const k of HISTORIAL) if (t[k] != null) punto[k] = t[k];
  lista.push(punto);
  const desde = Date.now() - 7 * 864e5;
  const recortada = lista.filter((p) => Date.parse(p.ts) >= desde).slice(-1200);
  await env.BUCKET.put("estado/historial.json", JSON.stringify(recortada), {
    httpMetadata: { contentType: "application/json" },
  });
  return recortada;
}

// A qué ritmo baja la batería sin cargador (% por hora) y cuántas horas le quedan. Usa el tramo actual sin cargador si
// ya lleva 2 h o más y bajó al menos 3 puntos; si no, el promedio de los tramos sin cargador de los últimos 7 días.
const descargando = (p) => /DISCHARGING|NOT_CHARGING/.test(p.estado_bateria || "") || p.enchufe === "UNPLUGGED";
function ritmoBateria(lista, t) {
  const tramos = [];
  let actual = [];
  for (const p of lista) {
    if (p.bateria != null && descargando(p)) actual.push(p);
    else { if (actual.length > 1) tramos.push(actual); actual = []; }
  }
  if (actual.length > 1) tramos.push(actual);
  const medir = (tr) => ({ horas: (Date.parse(tr.at(-1).ts) - Date.parse(tr[0].ts)) / 36e5, baja: tr[0].bateria - tr.at(-1).bateria });
  const enCurso = descargando(t) && tramos.length && tramos.at(-1).at(-1).ts === t.ts ? medir(tramos.at(-1)) : null;
  let ritmo = null, fuente = null;
  if (enCurso && enCurso.horas >= 2 && enCurso.baja >= 3) [ritmo, fuente] = [enCurso.baja / enCurso.horas, "ahora"];
  else {
    const buenos = tramos.map(medir).filter((m) => m.horas >= 1 && m.baja > 0);
    const horas = buenos.reduce((a, m) => a + m.horas, 0);
    if (horas >= 2) [ritmo, fuente] = [buenos.reduce((a, m) => a + m.baja, 0) / horas, "semana"];
  }
  if (!ritmo || ritmo < 0.2 || ritmo > 30) return { bateria_ritmo: null, bateria_horas: null, bateria_ritmo_de: null };
  return {
    bateria_ritmo: Math.round(ritmo * 10) / 10,
    bateria_horas: descargando(t) && t.bateria != null ? Math.round((t.bateria / ritmo) * 10) / 10 : null,
    bateria_ritmo_de: fuente,
  };
}

// ------------------------------------------------------------------ botón "escuchar ahora"
// Pide a GitHub Actions que procese ya el audio recibido (el mismo workflow de las 9 a. m. y p. m.).
// Protegido con una clave y con espera entre pedidos, para que nadie gaste los minutos de Actions.

const ESPERA_MIN = 10;

async function actualizar(req, env) {
  if (req.method === "GET") return await estadoActualizacion(env);
  if (req.method !== "POST") return json({ error: "usa POST" }, 405);
  if (!env.GITHUB_TOKEN) return json({ error: "el botón no está configurado" }, 503);
  let pedido = {};
  try {
    pedido = await req.json();
  } catch {}
  const negado = await permisoPanel(req, env, pedido);
  if (negado) return negado;

  const previa = await env.BUCKET.get("estado/actualizacion.json");
  if (previa) {
    const { pedida } = await previa.json();
    const min = (Date.now() - Date.parse(pedida)) / 6e4;
    if (min < ESPERA_MIN) return json({ error: "ya se pidió hace poco", pedida, esperar_min: Math.ceil(ESPERA_MIN - min) }, 429);
  }
  const hay = await env.BUCKET.list({ prefix: "crudo/", limit: 1 });
  if (!hay.objects.length) return json({ error: "no hay audio nuevo desde la última vez" }, 409);

  const { r, pedida } = await correrDiario(env);
  if (!r.ok) {
    console.error("GitHub", r.status, await r.text());
    return json({ error: `GitHub respondió ${r.status}` }, 502);
  }
  return json({ ok: true, pedida }, 202);
}

// Pide a GitHub Actions una corrida del diario. La marca "pedido" vuelve en datos/actualizado.json,
// así el sitio sabe cuándo terminó (y muestra el progreso abajo de Hoy mientras tanto).
async function correrDiario(env) {
  const pedida = new Date().toISOString();
  const disparar = (inputs) =>
    github(env, `/actions/workflows/diario.yml/dispatches`, {
      method: "POST",
      body: JSON.stringify({ ref: "main", inputs }),
    });
  let r = await disparar({ solo_sitio: false, pedido: pedida });
  if (r.status === 422) r = await disparar({ solo_sitio: false }); // workflow viejo, sin la entrada "pedido"
  if (r.ok) await env.BUCKET.put("estado/actualizacion.json", JSON.stringify({ pedida }));
  return { r, pedida };
}

async function actualizacionProgramada(env, cron) {
  if (!env.GITHUB_TOKEN) return console.error("actualización programada: falta el secreto GITHUB_TOKEN");
  const hay = await env.BUCKET.list({ prefix: "crudo/", limit: 1 });
  if (!hay.objects.length) return console.log(`actualización programada (${cron}): no hay audio nuevo`);
  const { r, pedida } = await correrDiario(env);
  if (!r.ok) return console.error("actualización programada: GitHub respondió", r.status, await r.text());
  console.log(`actualización programada (${cron}) pedida ${pedida}`);
}

async function estadoActualizacion(env) {
  const [act, gen] = await Promise.all([
    env.BUCKET.get("estado/actualizacion.json"),
    env.BUCKET.get("sitio/datos/actualizado.json"),
  ]);
  const salida = {
    pedida: act ? (await act.json()).pedida : null,
    atendida: gen ? ((await gen.json().catch(() => ({}))).pedido ?? null) : null,
    corrida: null,
  };
  if (env.GITHUB_TOKEN) {
    const r = await github(env, `/actions/workflows/diario.yml/runs?event=workflow_dispatch&per_page=1`);
    if (r.ok) {
      const c = (await r.json()).workflow_runs?.[0];
      if (c) salida.corrida = { estado: c.status, resultado: c.conclusion, creada: c.created_at, url: c.html_url };
    }
  }
  return json(salida, 200, { "cache-control": "no-store" });
}

// ------------------------------------------------------------------ vigilancia (antes: workflow cada 2 horas)
// Cada 30 minutos el Worker revisa que llegue audio y que el diario se publique. Si algo falla en dos revisiones
// seguidas, corre el workflow "vigilar" de GitHub con el motivo: el workflow falla a propósito y GitHub manda el
// correo (y, si están configurados, también llega por Telegram o WhatsApp). Así no se gastan minutos de Actions mientras todo va bien, y el aviso llega en 1 a 1.5 horas.

function enHorarioSonda(horario, zona) {  // "HHMM-HHMM" del teléfono; sin dato: siempre
  const m = /^(\d{4})-(\d{4})$/.exec(horario || "");
  if (!m) return true;
  const hhmm = new Intl.DateTimeFormat("en-GB", { timeZone: zona || "America/Guatemala", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
    .format(new Date()).replace(":", "");
  const [i, f] = [m[1], m[2] === "2400" ? "2400" : m[2]];
  return i < f ? hhmm >= i && hhmm < f : hhmm >= i || hhmm < f;
}

async function vigilarEstacion(env) {
  const leer = async (clave) => {
    const o = await env.BUCKET.get(clave);
    return o ? o.json().catch(() => null) : null;
  };
  const [lat, tel, gen, previo] = await Promise.all([
    leer("estado/latido.json"), leer("estado/telefono.json"), leer("sitio/datos/actualizado.json"), leer("estado/vigilancia.json"),
  ]);
  if (!lat) return;  // la estación todavía no ha empezado
  const ahora = Date.now();
  const minutos = (ts) => (ts ? (ahora - Date.parse(ts)) / 6e4 : Infinity);
  const lapso = (m) => (m < 120 ? `${Math.round(m)} min` : `${Math.round(m / 60)} h`);
  const problemas = [];
  const sinAudio = minutos(lat.ts), sinReporte = minutos(tel?.ts);
  // Los domingos 20 y 27 dic 2026, hacia las 3 a. m., se calló con batería de sobra: el 27 el teléfono se había reiniciado
  // y Termux:Boot no arranca hasta que alguien lo desbloquea con su PIN.
  const pista = tel?.bateria > 25
    ? `Tenía ${tel.bateria}% de batería: quizá se reinició y espera tu PIN. Desbloquéalo, abre IP Webcam, toca Iniciar servidor y revisa Termux.`
    : "Revisa batería, Wi-Fi y Termux.";
  if (sinAudio > 35 && enHorarioSonda(tel?.horario, env.ZONA_HORARIA)) {
    problemas.push(sinReporte <= 30
      ? `IP Webcam no entrega audio: la sonda está en línea, pero sin audio desde hace ${lapso(sinAudio)}. Abre IP Webcam y toca Iniciar servidor.`
      : `La sonda no responde: sin reportes desde hace ${lapso(sinReporte)} y sin audio desde hace ${lapso(sinAudio)}. ${pista}`);
  }
  const horasDiario = gen?.generado ? (ahora - Date.parse(gen.generado)) / 36e5 : null;
  if (horasDiario != null && horasDiario > 6) problemas.push(`El diario no se publica desde hace ${Math.round(horasDiario)} h.`);
  const guardar = (v) => env.BUCKET.put("estado/vigilancia.json", JSON.stringify(v));
  if (!problemas.length) {
    if (previo?.pendiente || previo?.avisado) await guardar({ resuelto: new Date(ahora).toISOString() });
    if (previo?.avisado) await avisarCelular(env, "✅ *Estación de aves*: todo volvió a la normalidad. https://aves.selvinmejia.com/sonda/");
    return;
  }
  const motivo = problemas.join(" ");
  // la primera vez solo se anota: puede ser pasajero (la sonda vaciando su cola, un corte de un minuto)
  if (!previo?.pendiente) return guardar({ pendiente: new Date(ahora).toISOString(), motivo });
  if (previo.avisado && ahora - Date.parse(previo.avisado) < 6 * 36e5) return;  // ya avisó: repite cada 6 h
  // canales independientes: Telegram y WhatsApp (si están configurados) y el correo de GitHub; basta con que salga uno
  const porCelular = await avisarCelular(env, `⚠️ *Estación de aves*: ${motivo} https://aves.selvinmejia.com/sonda/`);
  let porCorreo = false;
  if (!env.GITHUB_TOKEN) console.error("vigilancia: falta GITHUB_TOKEN para avisar por correo");
  else {
    const r = await github(env, "/actions/workflows/vigilar.yml/dispatches", {
      method: "POST",
      body: JSON.stringify({ ref: "main", inputs: { motivo: motivo.slice(0, 300) } }),
    });
    porCorreo = r.ok;
    if (!r.ok) console.error("vigilancia: GitHub respondió", r.status, await r.text());
  }
  if (!porCelular && !porCorreo) return;
  await guardar({ ...previo, avisado: new Date(ahora).toISOString(), motivo });
  console.log("vigilancia: aviso enviado", porCelular ? "(celular)" : "", porCorreo ? "(correo)" : "", motivo);
}

// ------------------------------------------------------------------ aviso de especies nuevas (Telegram)
// Cada 30 minutos: si el diario publicado (sitio/datos/panel.json) tiene especies que nunca se han avisado, manda una
// foto por Telegram con su nombre, rareza y quién la descubrió. Solo especies nuevas para el diario: las que ya
// estaban no se repiten. La lista de avisadas vive en estado/especies-avisadas.json; la primera vez se llena sin
// mandar nada (si no, llegarían las 57 de golpe).
const RAREZAS = { "muy-rara": "◆◆◆◆◆ muy rara", rara: "◆◆◆◆ rara", "poco-comun": "◆◆◆ poco común", comun: "◆◆ común", "muy-comun": "◆ muy común" };
const fechaLarga = (iso) => new Date(`${iso}T12:00:00Z`).toLocaleDateString("es-GT", { day: "numeric", month: "long", timeZone: "UTC" });
async function avisarEspeciesNuevas(env) {
  if (!env.TELEGRAM_TOKEN || !env.TELEGRAM_CHAT) return;
  const datos = await leerJson(env, "sitio/datos/panel.json");
  if (!datos?.especies?.length) return;
  const previo = await leerJson(env, "estado/especies-avisadas.json");
  if (previo?.generado === datos.generado) return;  // el diario no ha cambiado desde la última revisión
  const avisadas = new Set(previo?.slugs || []);
  const nuevas = previo ? datos.especies.filter((x) => !avisadas.has(x.s)) : [];
  const sitio = env.SITIO_URL || "https://aves.selvinmejia.com";
  const enviadas = [];
  for (const x of nuevas.slice(0, 5)) {  // más de 5 de golpe sería raro: las demás van en un solo mensaje
    const texto = [`🐦 Especie nueva en el diario: ${x.n}`, x.c ? `(${x.c})` : "",
      x.k && RAREZAS[x.k] ? `\n${RAREZAS[x.k]}` : "", x.e ? `\nLa descubrió la estación «${x.e}»` : "\nLa descubrió la estación principal",
      x.p ? ` el ${fechaLarga(x.p)}` : "", `\n${sitio}/especie/${x.s}/`].join(" ").replace(/ \n/g, "\n");
    const r = x.f
      ? await telegram(env, "sendPhoto", { chat_id: env.TELEGRAM_CHAT, photo: `${sitio}/${x.f}`, caption: texto.slice(0, 1000) }).catch(() => ({ ok: false }))
      : { ok: false };
    const ok = r.ok || (await avisarTelegram(env, texto));
    if (ok) enviadas.push(x.s);
  }
  if (nuevas.length > 5) {
    const resto = nuevas.slice(5);
    if (await avisarTelegram(env, `🐦 Y ${resto.length} especies nuevas más: ${resto.map((x) => x.n).join(", ")}. ${sitio}/especies/`)) {
      enviadas.push(...resto.map((x) => x.s));
    }
  }
  // las que no se pudieron avisar se reintentan en la próxima revisión (no se anotan)
  const fallaron = new Set(nuevas.map((x) => x.s).filter((s_) => !enviadas.includes(s_)));
  const slugs = previo ? [...avisadas, ...enviadas] : datos.especies.map((x) => x.s);
  await env.BUCKET.put("estado/especies-avisadas.json",
    JSON.stringify({ generado: fallaron.size ? null : datos.generado, slugs }), { httpMetadata: { contentType: "application/json" } });
  if (enviadas.length) console.log("especies nuevas avisadas:", enviadas.join(", "));
}

// Avisos al celular: manda por cada canal configurado; true si salió por alguno.
async function avisarCelular(env, texto) {
  const r = await Promise.all([avisarTelegram(env, texto), avisarWhatsApp(env, texto)]);
  return r.some(Boolean);
}

// Telegram: un bot propio (de @BotFather). Secretos del Worker: TELEGRAM_TOKEN (el del bot) y TELEGRAM_CHAT
// (tu chat con el bot; /api/admin/telegram-chats lo encuentra después de que le escribas al bot).
async function avisarTelegram(env, texto) {
  if (!env.TELEGRAM_TOKEN || !env.TELEGRAM_CHAT) return false;
  try {
    const r = await telegram(env, "sendMessage", {
      chat_id: env.TELEGRAM_CHAT, text: texto.replace(/\*/g, "").slice(0, 4000), disable_web_page_preview: true,
    });
    if (!r.ok) console.error("telegram: respondió", r.status, JSON.stringify(r.datos).slice(0, 300));
    return r.ok;
  } catch (e) {
    console.error("telegram: no se pudo enviar", e);
    return false;
  }
}

async function telegram(env, metodo, cuerpo) {
  const api = env.TELEGRAM_API || "https://api.telegram.org";
  const r = await fetch(`${api}/bot${env.TELEGRAM_TOKEN}/${metodo}`, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(cuerpo || {}),
    signal: AbortSignal.timeout(20000),
  });
  const datos = await r.json().catch(() => ({}));
  return { ok: r.ok && datos.ok === true, status: r.status, datos };
}

// WhatsApp por CallMeBot (gratis, uso personal). Secretos del Worker: WHATSAPP_TELEFONO (con código de país,
// p. ej. +502…) y WHATSAPP_CLAVE (la apikey que manda el bot). Sin ellos no hace nada y queda solo el correo.
async function avisarWhatsApp(env, texto) {
  if (!env.WHATSAPP_TELEFONO || !env.WHATSAPP_CLAVE) return false;
  const url = new URL(env.CALLMEBOT_API || "https://api.callmebot.com/whatsapp.php");
  url.searchParams.set("phone", env.WHATSAPP_TELEFONO);
  url.searchParams.set("text", texto.slice(0, 900));
  url.searchParams.set("apikey", env.WHATSAPP_CLAVE);
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(20000) });
    const cuerpo = await r.text();
    // CallMeBot a veces responde 200 con un error en el texto (clave inválida, número sin activar)
    const ok = r.ok && !/error|invalid|not (been )?activated|apikey is not/i.test(cuerpo);
    if (!ok) console.error("whatsapp: CallMeBot respondió", r.status, cuerpo.slice(0, 300));
    return ok;
  } catch (e) {
    console.error("whatsapp: no se pudo enviar", e);
    return false;
  }
}

// ------------------------------------------------------------------ minutos de GitHub Actions (para el panel)
// Se estiman con la duración de cada corrida del mes (desde el 18 dic 2026 el repo es público y no hay tope)
// (GitHub cobra cada job por minuto completo, redondeando hacia arriba). Se guarda 15 minutos en R2.

// El panel no espera a GitHub (son varias páginas de corridas, una tras otra): muestra lo último guardado y, si ya
// pasaron 15 minutos, lo recalcula por detrás. Solo espera si no hay nada guardado o si quedó con más de 3 horas.
async function usoActions(env, ctx) {
  const g = await leerJson(env, "estado/actions.json");
  const edad = g ? Date.now() - Date.parse(g.calculado) : NaN;
  if (edad < 15 * 6e4) return g;
  if (edad < 3 * 36e5 && ctx) {
    ctx.waitUntil(calcularActions(env).catch((e) => console.error("minutos de Actions", e)));
    return g;
  }
  return await calcularActions(env);
}

async function calcularActions(env) {
  if (!env.GITHUB_TOKEN) return { error: "falta GITHUB_TOKEN" };
  const ahora = new Date();
  const mes = ahora.toISOString().slice(0, 7);
  const corridas = [];
  for (let pagina = 1; pagina <= 8; pagina++) {
    const r = await github(env, `/actions/runs?created=%3E%3D${mes}-01&per_page=100&page=${pagina}`);
    if (!r.ok) return { error: `GitHub respondió ${r.status}` };
    const lote = (await r.json()).workflow_runs || [];
    corridas.push(...lote);
    if (lote.length < 100) break;
  }
  const tipos = { automatica: { n: 0, min: 0 }, boton: { n: 0, min: 0 }, cambios: { n: 0, min: 0 }, vigilancia: { n: 0, min: 0 } };
  const porDia = {};
  const hechas = [];  // [cuándo se creó, minutos] para el ritmo de los últimos días
  let enCurso = 0;
  // Los minutos de cada corrida se anotan la primera vez que se ve terminada (estado/actions-corridas.json, {id: min}):
  // después GitHub cambia su updated_at si se borran sus registros (como el 21 dic 2026), y fin − inicio daría días.
  const anotadas = (await leerJson(env, "estado/actions-corridas.json")) || {};
  let nuevas = 0;
  for (const c of corridas) {
    if (c.status !== "completed") { enCurso++; continue; }
    let min = anotadas[c.id];
    if (min == null) {
      const inicio = Date.parse(c.run_started_at || c.created_at), fin = Date.parse(c.updated_at);
      min = anotadas[c.id] = Math.max(1, Math.ceil((fin - inicio) / 6e4));
      nuevas++;
    }
    const creada = new Date(c.created_at);
    let tipo;
    if ((c.path || "").endsWith("vigilar.yml")) tipo = "vigilancia";
    else if (c.event === "push") tipo = "cambios";
    else if (creada.getUTCHours() % 2 === 1 && creada.getUTCMinutes() >= 6 && creada.getUTCMinutes() <= 15) tipo = "automatica";
    else tipo = "boton";
    tipos[tipo].n++;
    tipos[tipo].min += min;
    const dia = fechaLocal(creada, env.ZONA_HORARIA);
    porDia[dia] = (porDia[dia] || 0) + min;
    hechas.push([creada.getTime(), min]);
  }
  // Corridas que ya no están en GitHub (se borraron el 18 dic 2026, al hacer público el repo): sus minutos por día,
  // sacados una vez del reporte de facturación de GitHub, en estado/actions-historial.json ({mes, por_dia: {dia: min}}).
  const hist = await env.BUCKET.get("estado/actions-historial.json").then((o) => (o ? o.json() : null)).catch(() => null);
  if (hist && hist.mes === mes) {
    tipos.anteriores = { n: 0, min: 0 };
    for (const [dia, min] of Object.entries(hist.por_dia || {})) {
      tipos.anteriores.min += min;
      porDia[dia] = (porDia[dia] || 0) + min;
    }
  }
  if (nuevas) {
    // solo las del mes: el archivo no crece para siempre
    const delMes = new Set(corridas.map((c) => String(c.id)));
    await env.BUCKET.put("estado/actions-corridas.json",
      JSON.stringify(Object.fromEntries(Object.entries(anotadas).filter(([id]) => delMes.has(id)))),
      { httpMetadata: { contentType: "application/json" } });
  }
  const usados = Object.values(tipos).reduce((a, x) => a + x.min, 0);
  const diasDelMes = new Date(Date.UTC(ahora.getUTCFullYear(), ahora.getUTCMonth() + 1, 0)).getUTCDate();
  // proyección: el ritmo de los últimos 7 días (o desde la primera corrida del mes) hasta fin de mes
  const finDeMes = Date.UTC(ahora.getUTCFullYear(), ahora.getUTCMonth() + 1, 1);
  const desdeRitmo = Math.max(ahora.getTime() - 7 * 864e5, Math.min(...hechas.map((x) => x[0]), ahora.getTime()));
  const diasRitmo = (ahora.getTime() - desdeRitmo) / 864e5;
  const ritmo = diasRitmo >= 1 ? hechas.filter((x) => x[0] >= desdeRitmo).reduce((a, x) => a + x[1], 0) / diasRitmo : null;
  const salida = {
    // el repo es público (18 dic 2026): sin límite de minutos. Con ACTIONS_MINUTOS el panel vuelve a mostrar un tope
    calculado: ahora.toISOString(), mes, incluidos: Number(env.ACTIONS_MINUTOS) || 0, usados, en_curso: enCurso,
    ritmo_diario: ritmo == null ? null : Math.round(ritmo),
    proyeccion: ritmo == null ? null : Math.round(usados + ritmo * ((finDeMes - ahora.getTime()) / 864e5)),
    // un mes completo a este ritmo (lo que importa para el mes que viene)
    mes_completo: ritmo == null ? null : Math.round(ritmo * 30), dias_del_mes: diasDelMes,
    tipos, por_dia: Object.entries(porDia).sort().map(([dia, min]) => ({ dia, min })),
    // corridas que fallaron en las últimas 48 horas (para las alertas del panel)
    fallidas: corridas.filter((c) => c.conclusion === "failure" && Date.now() - Date.parse(c.created_at) < 48 * 36e5)
      .slice(0, 5).map((c) => ({ nombre: c.name, creada: c.created_at, url: c.html_url, vigilancia: (c.path || "").endsWith("vigilar.yml") })),
  };
  await env.BUCKET.put("estado/actions.json", JSON.stringify(salida));
  return salida;
}

function github(env, ruta, opciones = {}) {
  const api = env.GITHUB_API || "https://api.github.com";
  return fetch(`${api}/repos/${env.GITHUB_REPO}${ruta}`, {
    ...opciones,
    headers: {
      authorization: `Bearer ${env.GITHUB_TOKEN}`,
      accept: "application/vnd.github+json",
      "user-agent": "estacion-aves",
      "x-github-api-version": "2022-11-28",
    },
  });
}

// ------------------------------------------------------------------ conteo anónimo y panel privado
// El sitio cuenta visitas y clics sin cookies, sin IP y sin nada que identifique a nadie (si el navegador pide
// no rastrear, no manda nada). Se guarda en D1 (binding DB, lo crea publicar.sh). El panel (/panel/) lo lee
// con la sesión de Google (ver permisoPanel).

const EVENTOS = new Set(["visita", "pagina", "escuchar", "apoyo_ver", "apoyo_clic", "mapa_zona", "filtro", "compartir"]);
const ESQUEMA = [
  `CREATE TABLE IF NOT EXISTS eventos (ts INTEGER NOT NULL, dia TEXT NOT NULL, hora INTEGER NOT NULL, tipo TEXT NOT NULL,
     detalle TEXT, origen TEXT, pais TEXT, disp TEXT, idioma TEXT)`,
  `CREATE INDEX IF NOT EXISTS eventos_dia ON eventos (dia, tipo)`,
  // «Me gusta» de cada especie: un +1 o −1 por clic (el navegador recuerda si ya le dio), sin IP ni cookies
  `CREATE TABLE IF NOT EXISTS megusta (ts INTEGER NOT NULL, dia TEXT NOT NULL, especie TEXT NOT NULL, d INTEGER NOT NULL)`,
  `CREATE INDEX IF NOT EXISTS megusta_especie ON megusta (especie, dia)`,
];
let esquemaListo = false;
async function prepararDB(env) {
  if (esquemaListo) return;
  await env.DB.batch(ESQUEMA.map((q) => env.DB.prepare(q)));
  // quién votó, como huella del día (ver visitante()): se agregó después, en las tablas viejas falta la columna
  await env.DB.prepare("ALTER TABLE megusta ADD COLUMN quien TEXT").run().catch(() => {});
  esquemaListo = true;
}

// Una huella del visitante que cambia cada día: SHA-256 de su IP, la fecha y un secreto. No se puede volver a la IP
// ni seguir a nadie de un día a otro; sirve para que una misma persona no vote 40 veces por un ave.
async function visitante(req, env) {
  const ip = req.headers.get("cf-connecting-ip") || "";
  const dia = fechaLocal(new Date(), env.ZONA_HORARIA);
  return (await sha256(`${ip}|${dia}|${env.SESION_SECRETO || env.ADMIN_TOKEN || ""}`)).slice(0, 24);
}

// Límite de pedidos por minuto (bindings LIMITE_* de wrangler.jsonc). Sin el binding (p. ej. al probar), no limita.
async function limite(binding, req, env) {
  if (!binding) return true;
  try {
    return (await binding.limit({ key: await visitante(req, env) })).success;
  } catch {
    return true;
  }
}

async function evento(req, env) {
  if (req.method !== "POST") return json({ error: "usa POST" }, 405);
  const ua = req.headers.get("user-agent") || "";
  if (!env.DB || !ua || /bot|crawl|spider|slurp|preview|facebookexternalhit|headless|lighthouse/i.test(ua)) {
    return new Response(null, { status: 204 });
  }
  let d = {};
  try {
    d = JSON.parse((await req.text()).slice(0, 2000));
  } catch {
    return new Response(null, { status: 204 });
  }
  const tipo = String(d.t || "");
  if (!EVENTOS.has(tipo)) return new Response(null, { status: 204 });
  if (!(await limite(env.LIMITE_EVENTOS, req, env))) return new Response(null, { status: 204 });  // sin avisar: no cuenta
  const limpio = (x, n) => String(x ?? "").replace(/[\u0000-\u001f<>]/g, "").slice(0, n);
  const ahora = new Date();
  try {
    await prepararDB(env);
    await env.DB.prepare(
      "INSERT INTO eventos (ts, dia, hora, tipo, detalle, origen, pais, disp, idioma) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
    ).bind(ahora.getTime(), fechaLocal(ahora, env.ZONA_HORARIA), horaLocal(ahora, env.ZONA_HORARIA), tipo,
      limpio(d.d, 90), limpio(d.o, 20), limpio(req.cf?.country, 4),
      /mobi|android|iphone|ipad/i.test(ua) ? "movil" : "compu", d.i === "en" ? "en" : "es").run();
  } catch (e) {
    console.error("evento", e);
  }
  return new Response(null, { status: 204 });
}

// ------------------------------------------------------------------ «Me gusta» de las especies
// POST {e: "slug", v: 1 | -1} suma o quita uno; GET devuelve los totales ({slug: n}), de siempre o de un año (?anio=).
// De quien vota solo guarda una huella que cambia cada día (visitante()): cada visitante puede dar un «Me gusta» por
// ave al día, o quitar uno que dio antes. El navegador recuerda a qué aves les dio «Me gusta».
const MAX_MEGUSTA_DIA = 300;  // tope de todos juntos, de respaldo: lo que limita de verdad es uno por visitante
const SLUG = /^[a-z0-9]+(?:-[a-z0-9]+){1,6}$/;
async function meGusta(req, env) {
  if (!env.DB) return json({ error: "sin base de datos" }, 503);
  await prepararDB(env);
  if (req.method === "GET") {
    const anio = new URL(req.url).searchParams.get("anio") || "";
    const r = /^20\d\d$/.test(anio)
      ? await env.DB.prepare("SELECT especie AS k, SUM(d) AS n FROM megusta WHERE dia >= ? AND dia <= ? GROUP BY especie")
        .bind(`${anio}-01-01`, `${anio}-12-31`).all()
      : await env.DB.prepare("SELECT especie AS k, SUM(d) AS n FROM megusta GROUP BY especie").all();
    const totales = Object.fromEntries((r.results || []).filter((x) => x.n > 0).map((x) => [x.k, x.n]));
    return json({ totales }, 200, { "cache-control": "public, max-age=30" });
  }
  if (req.method !== "POST") return json({ error: "usa GET o POST" }, 405);
  const ua = req.headers.get("user-agent") || "";
  if (!ua || /bot|crawl|spider|slurp|preview|headless|lighthouse/i.test(ua)) return json({ error: "no" }, 403);
  if (!(await limite(env.LIMITE_MEGUSTA, req, env))) return json({ error: "demasiados, espera un momento" }, 429);
  let d = {};
  try {
    d = JSON.parse((await req.text()).slice(0, 300));
  } catch {}
  const especie = String(d.e || "");
  const v = Number(d.v) === -1 ? -1 : 1;
  if (!SLUG.test(especie) || !(await env.BUCKET.head(`sitio/especie/${especie}/index.html`))) {
    return json({ error: "especie desconocida" }, 404);
  }
  const ahora = new Date();
  const dia = fechaLocal(ahora, env.ZONA_HORARIA);
  const quien = await visitante(req, env);
  // cada visitante, por ave y por día: lo neto queda entre −1 (quitó uno de otro día) y 1 (dio uno)
  const suyo = await env.DB.prepare("SELECT COALESCE(SUM(d), 0) AS n FROM megusta WHERE especie = ? AND dia = ? AND quien = ?")
    .bind(especie, dia, quien).first();
  const neto = (suyo?.n || 0) + v;
  const hoy = await env.DB.prepare("SELECT COUNT(*) AS n FROM megusta WHERE especie = ? AND dia = ? AND d = ?")
    .bind(especie, dia, v).first();
  if (neto >= -1 && neto <= 1 && (hoy?.n || 0) < MAX_MEGUSTA_DIA) {
    await env.DB.prepare("INSERT INTO megusta (ts, dia, especie, d, quien) VALUES (?, ?, ?, ?, ?)")
      .bind(ahora.getTime(), dia, especie, v, quien).run();
  }
  const total = await env.DB.prepare("SELECT SUM(d) AS n FROM megusta WHERE especie = ?").bind(especie).first();
  return json({ n: Math.max(0, total?.n || 0) }, 200, { "cache-control": "no-store" });
}

// ------------------------------------------------------------------ entrar con Google (panel y botón)
// Como en PacketLens y selvinmejia.com: el botón «Iniciar sesión con Google» da un token firmado por Google; aquí se
// verifica (firma, emisor, destinatario, vigencia, correo verificado) y, si el correo está en ADMIN_EMAIL, se abre una
// sesión en una cookie firmada con SESION_SECRETO. Secretos: bash configurar-panel.sh. Mientras falten, el panel y el
// botón siguen con la clave de antes (ACTUALIZAR_CLAVE).

const SESION_DIAS = 7;
const COOKIE_SESION = "aves_admin";
const COOKIE_OPC = "Path=/; HttpOnly; Secure; SameSite=Strict";
const conGoogle = (env) => Boolean(env.GOOGLE_CLIENT_ID && env.ADMIN_EMAIL && env.SESION_SECRETO);
const admins = (env) => String(env.ADMIN_EMAIL || "").toLowerCase().split(/[,\s]+/).filter(Boolean);
const b64url = (bytes) => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const desdeB64url = (x) => Uint8Array.from(atob(x.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(x.length / 4) * 4, "=")), (c) => c.charCodeAt(0));
let clavesGoogle = null, clavesVencen = 0;

async function clavesDeGoogle(forzar) {
  if (!forzar && clavesGoogle && Date.now() < clavesVencen) return clavesGoogle;
  const r = await fetch("https://www.googleapis.com/oauth2/v3/certs");
  const j = await r.json();
  const edad = /max-age=(\d+)/.exec(r.headers.get("cache-control") || "");
  clavesGoogle = j.keys || [];
  clavesVencen = Date.now() + (edad ? Number(edad[1]) * 1000 : 36e5);
  return clavesGoogle;
}

async function verificarGoogle(token, env) {
  const partes = String(token || "").split(".");
  if (partes.length !== 3) throw new Error("token");
  const [h, p, f] = partes;
  const dec = new TextDecoder();
  const cab = JSON.parse(dec.decode(desdeB64url(h)));
  if (cab.alg !== "RS256") throw new Error("alg");
  let jwk = (await clavesDeGoogle(false)).find((k) => k.kid === cab.kid);
  if (!jwk) jwk = (await clavesDeGoogle(true)).find((k) => k.kid === cab.kid);
  if (!jwk) throw new Error("kid");
  const clave = await crypto.subtle.importKey("jwk", { kty: jwk.kty, n: jwk.n, e: jwk.e, alg: "RS256", ext: true },
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
  if (!(await crypto.subtle.verify("RSASSA-PKCS1-v1_5", clave, desdeB64url(f), new TextEncoder().encode(`${h}.${p}`)))) throw new Error("firma");
  const c = JSON.parse(dec.decode(desdeB64url(p)));
  if (c.iss !== "accounts.google.com" && c.iss !== "https://accounts.google.com") throw new Error("iss");
  if (c.aud !== env.GOOGLE_CLIENT_ID) throw new Error("aud");
  if (!c.exp || c.exp * 1000 < Date.now() - 60e3) throw new Error("exp");
  if (c.email_verified !== true && c.email_verified !== "true") throw new Error("correo sin verificar");
  return String(c.email).toLowerCase();
}

const claveSesion = (env) => crypto.subtle.importKey("raw", new TextEncoder().encode(env.SESION_SECRETO),
  { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);

async function crearSesion(email, env) {
  const datos = b64url(new TextEncoder().encode(JSON.stringify({ e: email, i: Date.now(), x: Date.now() + SESION_DIAS * 864e5 })));
  const firma = new Uint8Array(await crypto.subtle.sign("HMAC", await claveSesion(env), new TextEncoder().encode(datos)));
  return `${datos}.${b64url(firma)}`;
}

// el correo de la sesión, o null
async function sesionDe(req, env) {
  if (!conGoogle(env)) return null;
  const m = new RegExp(`(?:^|;\\s*)${COOKIE_SESION}=([^;]+)`).exec(req.headers.get("cookie") || "");
  const [datos, firma] = (m ? m[1] : "").split(".");
  if (!datos || !firma) return null;
  try {
    if (!(await crypto.subtle.verify("HMAC", await claveSesion(env), desdeB64url(firma), new TextEncoder().encode(datos)))) return null;
    const x = JSON.parse(new TextDecoder().decode(desdeB64url(datos)));
    if (!(x.x > Date.now() && admins(env).includes(x.e))) return null;
    // «Salir en todos lados» (DELETE /api/sesion?todas=1) invalida las sesiones abiertas antes de ese momento
    const cerradas = (await leerJson(env, "estado/sesiones.json"))?.cerradas || 0;
    return !cerradas || (x.i || 0) > cerradas ? x.e : null;
  } catch {
    return null;
  }
}

// un POST con la cookie tiene que venir del propio sitio
const mismoOrigen = (req) => {
  const o = req.headers.get("origin");
  return !o || o === new URL(req.url).origin;
};

async function sesion(req, env) {
  if (req.method === "GET") {
    const email = await sesionDe(req, env);
    return json({ google: conGoogle(env), client_id: env.GOOGLE_CLIENT_ID || null, email }, 200, { "cache-control": "no-store" });
  }
  if (!conGoogle(env)) return json({ error: "falta configurar Google (bash configurar-panel.sh)" }, 503);
  if (!mismoOrigen(req)) return json({ error: "origen no permitido" }, 403);
  if (req.method === "DELETE") {
    // ?todas=1: cierra también las sesiones de otros dispositivos (un teléfono perdido, una compu prestada)
    if (new URL(req.url).searchParams.get("todas") === "1") {
      if (!(await sesionDe(req, env))) return json({ error: "inicia sesión con Google" }, 401);
      await env.BUCKET.put("estado/sesiones.json", JSON.stringify({ cerradas: Date.now() }),
        { httpMetadata: { contentType: "application/json" } });
    }
    return json({ ok: true }, 200, { "set-cookie": `${COOKIE_SESION}=; ${COOKIE_OPC}; Max-Age=0` });
  }
  if (req.method !== "POST") return json({ error: "usa GET, POST o DELETE" }, 405);
  let email;
  try {
    email = await verificarGoogle((await req.json()).credential, env);
  } catch (e) {
    console.log("entrar con Google falló:", e.message);
    return json({ error: "no se pudo verificar la cuenta de Google" }, 401);
  }
  if (!admins(env).includes(email)) return json({ error: "esa cuenta de Google no tiene acceso", email }, 403);
  return json({ ok: true, email }, 200, {
    "set-cookie": `${COOKIE_SESION}=${await crearSesion(email, env)}; ${COOKIE_OPC}; Max-Age=${SESION_DIAS * 86400}`,
  });
}

// Quién puede usar el panel, las invitaciones y el botón: null si puede, o la respuesta de error.
// Desde el panel de selvinmejia.com (NocPanel) ya se inició sesión allá.
async function permisoPanel(req, env, pedido) {
  if (env.NOC_PANEL === "1") return null;
  if (conGoogle(env)) {
    if (!mismoOrigen(req)) return json({ error: "origen no permitido" }, 403);
    return (await sesionDe(req, env)) ? null : json({ error: "inicia sesión con Google", google: true }, 401);
  }
  // sin Google configurado: la clave de antes, con 10 intentos malos por hora
  if (!env.ACTUALIZAR_CLAVE) return json({ error: "falta configurar el acceso (bash configurar-panel.sh)" }, 503);
  const intentosObj = await env.BUCKET.get("estado/intentos.json");
  const intentos = intentosObj ? await intentosObj.json() : { n: 0, desde: Date.now() };
  if (Date.now() - intentos.desde > 36e5) Object.assign(intentos, { n: 0, desde: Date.now() });
  if (intentos.n >= 10) return json({ error: "demasiados intentos; prueba en una hora" }, 429);
  if (!(await iguales(String(pedido.clave || ""), env.ACTUALIZAR_CLAVE))) {
    intentos.n += 1;
    await env.BUCKET.put("estado/intentos.json", JSON.stringify(intentos));
    return json({ error: "clave incorrecta" }, 401);
  }
  return null;
}

async function panel(req, env, ctx) {
  if (req.method !== "POST") return json({ error: "usa POST" }, 405);
  let pedido = {};
  try {
    pedido = await req.json();
  } catch {}
  const negado = await permisoPanel(req, env, pedido);
  if (negado) return negado;
  if (pedido.accion) return await accionPanel(env, pedido);
  if (!env.DB) return json({ error: "sin base de datos: corre publicar.sh para crearla" }, 503);
  await prepararDB(env);

  const dias = [7, 30, 90, 365].includes(Number(pedido.dias)) ? Number(pedido.dias) : 30;
  const hoy = new Date();
  const desde = fechaLocal(new Date(hoy.getTime() - (dias - 1) * 864e5), env.ZONA_HORARIA);
  const antes = fechaLocal(new Date(hoy.getTime() - (2 * dias - 1) * 864e5), env.ZONA_HORARIA);
  const q = (sql, ...args) => env.DB.prepare(sql).bind(...args);
  const grupo = (tipo, campo, limite = 12) =>
    q(`SELECT ${campo} AS k, COUNT(*) AS n FROM eventos WHERE dia >= ? AND tipo = ? GROUP BY k ORDER BY n DESC LIMIT ${limite}`, desde, tipo);
  const r = await env.DB.batch([
    q("SELECT tipo AS k, COUNT(*) AS n FROM eventos WHERE dia >= ? GROUP BY tipo", desde),
    q("SELECT tipo AS k, COUNT(*) AS n FROM eventos WHERE dia >= ? AND dia < ? GROUP BY tipo", antes, desde),
    q(`SELECT dia, SUM(tipo = 'visita') AS visitas, SUM(tipo = 'pagina') AS paginas, SUM(tipo = 'escuchar') AS cantos,
       SUM(tipo = 'apoyo_ver') AS apoyos, SUM(tipo = 'apoyo_clic') AS paypal FROM eventos WHERE dia >= ? GROUP BY dia ORDER BY dia`, desde),
    grupo("visita", "origen"),
    grupo("pagina", "detalle", 400),
    grupo("escuchar", "detalle", 400),
    grupo("visita", "pais", 80),
    grupo("visita", "disp"),
    grupo("visita", "idioma"),
    grupo("apoyo_clic", "detalle"),
    q("SELECT hora AS k, COUNT(*) AS n FROM eventos WHERE dia >= ? AND tipo = 'visita' GROUP BY hora", desde),
    grupo("mapa_zona", "detalle"),
    grupo("filtro", "detalle"),
    q("SELECT MIN(dia) AS primero, COUNT(*) AS n FROM eventos"),
    grupo("apoyo_ver", "detalle"),
    grupo("compartir", "detalle", 30),
    q("SELECT especie AS k, SUM(d) AS n FROM megusta WHERE dia >= ? GROUP BY especie HAVING n > 0 ORDER BY n DESC", desde),
    q("SELECT especie AS k, SUM(d) AS n FROM megusta GROUP BY especie HAVING n > 0 ORDER BY n DESC"),
    q("SELECT SUM(d) AS n FROM megusta WHERE dia >= ? AND dia < ?", antes, desde),
  ]);
  const filas = (i) => r[i].results || [];
  const conteo = (i) => Object.fromEntries(filas(i).map((x) => [x.k, x.n]));
  const [actions, vigilancia] = await Promise.all([
    usoActions(env, ctx).catch((e) => ({ error: String(e).slice(0, 120) })),
    leerJson(env, "estado/vigilancia.json").catch(() => null),
  ]);
  return json({
    actions, vigilancia,
    dias, desde, hasta: fechaLocal(hoy, env.ZONA_HORARIA),
    totales: conteo(0), anteriores: conteo(1), por_dia: filas(2),
    origenes: filas(3), paginas: filas(4), cantos: filas(5), paises: filas(6), dispositivos: filas(7), idiomas: filas(8),
    apoyo_montos: filas(9), horas: filas(10), zonas: filas(11), filtros: filas(12),
    desde_siempre: filas(13)[0] || null, apoyo_botones: filas(14), compartidos: filas(15),
    megusta: filas(16), megusta_siempre: filas(17), megusta_antes: filas(18)[0]?.n || 0,
  }, 200, { "cache-control": "no-store" });
}

// ------------------------------------------------------------------ análisis nocturno

async function admin(req, env, ruta) {
  if (!(await autorizado(req, env.ADMIN_TOKEN))) return json({ error: "token inválido" }, 401);

  if (ruta === "estaciones" || ruta.startsWith("estaciones/")) return await adminEstaciones(req, env, ruta.slice("estaciones".length));

  if (ruta === "historial" && req.method === "GET") {
    const o = await env.BUCKET.get("estado/historial.json");
    return json(o ? await o.json().catch(() => []) : []);
  }

  if (ruta === "probar-aviso" && req.method === "POST") {
    // opcional: {"texto": "..."} para ver cómo se ve un aviso; si no, el mensaje de prueba de siempre
    const pedido = await req.json().catch(() => ({}));
    const texto = typeof pedido?.texto === "string" && pedido.texto.trim()
      ? pedido.texto.slice(0, 1000)
      : "🐦 *Estación de aves*: mensaje de prueba. Así llegarán los avisos de la sonda.";
    const [telegramOk, whatsappOk] = await Promise.all([avisarTelegram(env, texto), avisarWhatsApp(env, texto)]);
    return json({ telegram: telegramOk, whatsapp: whatsappOk }, telegramOk || whatsappOk ? 200 : 502);
  }

  if (ruta === "telegram-chats" && req.method === "GET") {  // quién le ha escrito al bot (para TELEGRAM_CHAT)
    if (!env.TELEGRAM_TOKEN) return json({ error: "falta TELEGRAM_TOKEN" }, 503);
    const r = await telegram(env, "getUpdates", { allowed_updates: ["message"] });
    if (!r.ok) return json({ error: "Telegram respondió " + r.status }, 502);
    const chats = {};
    for (const u of r.datos.result || []) {
      const c = u.message?.chat;
      if (c) chats[c.id] = { id: String(c.id), nombre: [c.first_name, c.last_name].filter(Boolean).join(" ") || c.title || "" };
    }
    const yo = await telegram(env, "getMe");
    return json({ bot: yo.ok ? "@" + yo.datos.result.username : null, chats: Object.values(chats) });
  }

  if (ruta === "pendientes" && req.method === "GET") {
    const fechas = {};
    for (const o of await listar(env, "crudo/")) {
      const fecha = o.key.split("/")[1];
      (fechas[fecha] ||= []).push(o.key);
    }
    return json({ fechas });
  }

  if (ruta.startsWith("crudo/")) {
    if (!CLAVE_CRUDO.test(ruta)) return json({ error: "clave inválida" }, 400);
    if (req.method === "GET") {
      const obj = await env.BUCKET.get(ruta);
      if (!obj) return json({ error: "no existe" }, 404);
      return new Response(obj.body, {
        headers: {
          "content-type": "application/octet-stream",
          "content-length": String(obj.size),
          "x-ubicacion": obj.customMetadata?.ubicacion || "",
        },
      });
    }
    if (req.method === "DELETE") {
      await env.BUCKET.delete(ruta);
      return json({ ok: true });
    }
  }

  if (ruta.startsWith("clips/") && req.method === "PUT") {
    if (!CLIP.test(ruta.slice("clips/".length))) return json({ error: "ruta de clip inválida" }, 400);
    await env.BUCKET.put(ruta, req.body, { httpMetadata: { contentType: tipo(ruta) } });
    return json({ ok: true }, 201);
  }

  if (ruta === "sitio" && req.method === "GET") {
    const archivos = {};
    for (const o of await listar(env, "sitio/")) archivos[o.key.slice("sitio/".length)] = o.etag;
    return json({ archivos });
  }

  if (ruta.startsWith("sitio/")) {
    const archivo = ruta.slice("sitio/".length);
    if (!RUTA_SITIO.test(archivo)) return json({ error: "ruta inválida" }, 400);
    if (req.method === "PUT") {
      await env.BUCKET.put(ruta, req.body, { httpMetadata: { contentType: tipo(archivo) } });
      return json({ ok: true }, 201);
    }
    if (req.method === "DELETE") {
      await env.BUCKET.delete(ruta);
      return json({ ok: true });
    }
  }

  return json({ error: "no existe" }, 404);
}

async function listar(env, prefijo) {
  const todos = [];
  let cursor;
  do {
    const lista = await env.BUCKET.list({ prefix: prefijo, cursor, limit: 1000 });
    todos.push(...lista.objects);
    cursor = lista.truncated ? lista.cursor : undefined;
  } while (cursor);
  return todos;
}

// ------------------------------------------------------------------ estaciones invitadas
// Cualquiera con un teléfono puede sumarse: Selvin crea una invitación (POST /api/admin/estaciones) y le manda
// el enlace https://aves.selvinmejia.com/sumate/#<clave>. La página graba con el micrófono del navegador en bloques
// de 10 min y los sube aquí. La clave va después del "#", así que nunca llega a un servidor en la dirección; aquí
// solo se guarda su SHA-256. Su audio entra al mismo diario (analisis/diario.py), marcado con la estación.

const REGISTRO = "estaciones/registro.json";
const ID_ESTACION = /^[a-z0-9]{6}$/;
const MAX_BLOQUES_INVITADA_DIA = 170;  // 24 h en bloques de 10 min son 144

async function leerRegistro(env) {
  const o = await env.BUCKET.get(REGISTRO);
  const leido = o ? await o.json().catch(() => null) : null;
  const r = leido && Array.isArray(leido.estaciones) ? leido : { estaciones: [] };
  // con qué versión se leyó: guardarRegistro no pisa un cambio que otro hizo entre medio
  Object.defineProperty(r, "_etag", { value: o ? o.etag : null, enumerable: false });
  return r;
}

// Escribe el registro solo si nadie lo cambió desde que se leyó (p. ej. una invitada guarda su perfil mientras
// Selvin la da de baja): si se cruzan, el segundo recibe un 409 y lo intenta de nuevo, en vez de revertir al otro.
async function guardarRegistro(env, r) {
  const ok = await env.BUCKET.put(REGISTRO, JSON.stringify(r), {
    httpMetadata: { contentType: "application/json" },
    ...(r._etag ? { onlyIf: { etagMatches: r._etag } } : {}),
  });
  if (!ok) throw new ConflictoRegistro();
}

class ConflictoRegistro extends Error {}

// Pide a GitHub regenerar el sitio (perfil o foto de una invitada). Si ya hay una corrida esperando en la cola, no
// pide otra: GitHub cancelaría la que espera (concurrency "diario"), que puede ser el análisis del audio, y esa
// corrida ya lee el perfil nuevo al empezar.
async function pedirSitio(env) {
  if (!env.GITHUB_TOKEN) return false;
  try {
    const r = await github(env, "/actions/workflows/diario.yml/runs?per_page=10");
    if (!r.ok) return false;
    const { workflow_runs = [] } = await r.json();
    if (workflow_runs.some((x) => ["queued", "pending", "waiting", "requested"].includes(x.status))) return true;
    const d = await github(env, "/actions/workflows/diario.yml/dispatches", {
      method: "POST", body: JSON.stringify({ ref: "main", inputs: { solo_sitio: true } }),
    });
    return d.ok;
  } catch {
    return false;
  }
}

// La foto tal como la publica el sitio: sin EXIF (ubicación GPS, modelo del teléfono…) ni comentarios. Copia los
// segmentos del JPEG salvo APP1–APP15 y COM; null si no es un JPEG bien formado.
function jpegSinMetadatos(b) {
  if (b.length < 4 || b[0] !== 0xff || b[1] !== 0xd8) return null;
  const partes = [b.subarray(0, 2)];
  let i = 2;
  while (i + 4 <= b.length) {
    if (b[i] !== 0xff) return null;
    const m = b[i + 1];
    if (m === 0xff) { i++; continue; }  // relleno
    if (m === 0xda) {  // empieza la imagen: el resto va tal cual
      partes.push(b.subarray(i));
      const sal = new Uint8Array(partes.reduce((n, x) => n + x.length, 0));
      let k = 0;
      for (const x of partes) { sal.set(x, k); k += x.length; }
      return sal;
    }
    const fin = i + 2 + ((b[i + 2] << 8) | b[i + 3]);
    if (fin > b.length) return null;
    if (!((m >= 0xe1 && m <= 0xef) || m === 0xfe)) partes.push(b.subarray(i, fin));
    i = fin;
  }
  return null;
}

async function sha256(texto) {
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(texto));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function aleatorio(n, alfabeto) {
  const b = crypto.getRandomValues(new Uint8Array(n));
  return [...b].map((x) => alfabeto[x % alfabeto.length]).join("");
}

const nuevaClave = () => "inv_" + aleatorio(32, "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789");

async function estacionDe(req, env) {
  const clave = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!/^inv_[A-Za-z0-9]{32}$/.test(clave)) return null;
  const h = await sha256(clave);
  return (await leerRegistro(env)).estaciones.find((e) => e.activa && e.clave_sha === h) || null;
}

async function leerJson(env, clave) {
  const o = await env.BUCKET.get(clave);
  return o ? o.json().catch(() => null) : null;
}

// ---------- nombres y frases de las invitadas: sin groserías, insultos, contenido sexual ni nombres que se hagan
// pasar por la estación. Se normaliza (minúsculas, sin tildes, 0→o, 1→i, 3→e, 4→a, 5→s, 7→t, @→a, $→s, letras
// repetidas una vez) para que no se cuele «P.u.t.0» ni «mieeerda». Tres listas, para no tachar palabras
// inocentes: EXACTAS (la palabra entera), RAICES (palabras que empiezan así) y JUNTAS (aunque las escriban
// separadas o pegadas a otras letras: solo raíces largas que no aparecen dentro de palabras normales).
const PROHIBIDAS_EXACTAS = new Set(("puta puto putas putos pta hdp hp ctm vrg vrga verga vergas vergon culo culos " +
  "pija pijas polla pollas pene penes vagina zorra zorras perra perras mamon mamona mamada pajero paja chucha " +
  "pisado pisada mierda caca cerote cerotes idiota imbecil estupido estupida baboso babosa tarado tarada mongol " +
  "sexo sexy sex xxx porno porn nazi nazis kkk hitler fuck fucker fucking shit bitch bitches cunt dick dicks cock " +
  "pussy whore slut fag faggot nigga nigger retard bastard asshole anal orgasmo semen droga drogas cocaina marihuana " +
  "admin administrador moderador oficial soporte selvin").split(" "));
const PROHIBIDAS_RAICES = ["put", "pendej", "cabron", "verg", "mierd", "culer", "chingad", "chingar", "chingon",
  "jodid", "joder", "maric", "malparid", "gonorre", "hijueput", "hijoeput", "pajer", "idiot", "imbecil", "estupid",
  "prostitut", "violad", "violac", "pedofil", "porn", "fuck", "shit", "bitch", "nigg", "fagg", "asshol", "retard",
  "nazi", "hitler", "cerot", "culon", "tetas", "tetona", "sexual", "masturb", "orgia"];
const PROHIBIDAS_JUNTAS = ["hijodeputa", "hijueputa", "pendejo", "pendeja", "cabron", "mierda", "culero", "chingada",
  "malparido", "gonorrea", "maricon", "prostituta", "pedofilo", "violador", "fuck", "shit", "bitch", "asshole",
  "faggot", "nigger", "nigga", "porno", "hitler", "puta", "verga"];
// las raíces cortas tocan palabras normales: estas sí se permiten
const PERMITIDAS = new Set(["computadora", "computo", "puteria", "putumayo", "diputado", "diputada", "reputacion",
  "disputa", "imputado", "vergel", "vergara", "pisadas"]);

function normalizar(texto) {
  return String(texto).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .replace(/[0134578@$!|]/g, (c) => ({ 0: "o", 1: "i", 3: "e", 4: "a", 5: "s", 7: "t", 8: "b", "@": "a", $: "s", "!": "i", "|": "i" })[c])
    .replace(/([a-z])\1+/g, "$1");
}

function textoProhibido(texto) {
  const palabras = normalizar(texto).split(/[^a-z]+/).filter(Boolean);
  for (const p of palabras) {
    if (PERMITIDAS.has(p) || PERMITIDAS.has(p.replace(/e?s$/, ""))) continue;
    if (PROHIBIDAS_EXACTAS.has(p)) return true;
    if (PROHIBIDAS_RAICES.some((r) => p.startsWith(r))) return true;
    // pegada a otras letras dentro de la misma palabra («elputo», «superpendejo»)
    if (PROHIBIDAS_JUNTAS.some((r) => p.includes(r))) return true;
  }
  // letras sueltas («p u t o», «p.u.t.a»): se juntan las de una sola letra
  const sueltas = palabras.filter((p) => p.length === 1).join("");
  return sueltas.length >= 3 && (PROHIBIDAS_EXACTAS.has(sueltas) || PROHIBIDAS_JUNTAS.some((r) => sueltas.includes(r)));
}

// El nombre público de una estación: {nombre} limpio, o {error, codigo}. «otros»: los que ya están tomados.
function revisarNombre(texto, otros) {
  const nombre = String(texto ?? "").replace(/[\u0000-\u001f<>"]/g, "").replace(/\s+/g, " ").trim();
  const mal = (error, codigo = 400) => ({ error, codigo });
  if (nombre.length < 2 || [...nombre].length > 10) return mal("el nombre debe tener de 2 a 10 caracteres");
  if (!/\p{L}/u.test(nombre)) return mal("el nombre necesita al menos una letra");
  if (/https?:|www\.|\.(com|net|org|gt|io|me|app|xyz)\b|@/i.test(nombre)) return mal("el nombre no puede llevar enlaces ni correos");
  if (textoProhibido(nombre)) return mal("ese nombre no está permitido: elige otro sin groserías ni insultos");
  const igual = (a) => normalizar(a).replace(/[^a-z0-9]/g, "");
  if (otros.some((x) => igual(x) === igual(nombre))) return mal("ya hay una estación con ese nombre: elige otro", 409);
  return { nombre };
}

// ---------- solicitudes: quien no tiene invitación pide sumarse desde la app de Android. El teléfono inventa su
// propia clave (inv_…) y la manda en Authorization; aquí solo se guarda su SHA-256, en un objeto por solicitud (así no
// se pisan entre sí). Al aprobarla, esa misma clave pasa a ser la de la estación. La ubicación se guarda con 2
// decimales (~1 km), solo para que Selvin decida, y se borra al aprobar o rechazar.
const SOLICITUDES = "estaciones/solicitudes/";
const ID_SOLICITUD = /^[0-9a-f]{20}$/;
const MAX_SOLICITUDES = 30;      // pendientes en total
const MAX_SOLICITUDES_DIA = 3;   // por conexión y día
const DIAS_SOLICITUD = 30;       // las viejas se borran solas

async function leerSolicitudes(env) {
  const { objects } = await env.BUCKET.list({ prefix: SOLICITUDES, limit: 500 });
  const vence = Date.now() - DIAS_SOLICITUD * 864e5;
  const viejas = objects.filter((o) => o.uploaded.getTime() < vence).map((o) => o.key);
  if (viejas.length) await env.BUCKET.delete(viejas);
  const leidas = await Promise.all(objects.filter((o) => !viejas.includes(o.key)).map((o) => leerJson(env, o.key)));
  return leidas.filter(Boolean).sort((a, b) => (a.creada < b.creada ? 1 : -1));
}

async function solicitud(req, env, ctx) {
  const clave = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!/^inv_[A-Za-z0-9]{32}$/.test(clave)) return json({ error: "clave inválida" }, 401);
  const clave_sha = await sha256(clave);
  const id = clave_sha.slice(0, 20), objeto = `${SOLICITUDES}${id}.json`;
  const reg = await leerRegistro(env);
  const est = reg.estaciones.find((e) => e.clave_sha === clave_sha);
  if (est) return json(est.activa ? { estado: "aprobada", id: est.id, nombre: est.nombre } : { estado: "baja" });

  if (req.method === "GET") {
    const x = await leerJson(env, objeto);
    return json(x ? { estado: x.estado, nombre: x.nombre || "" } : { estado: "ninguna" });
  }
  if (req.method !== "POST") return json({ error: "método no permitido" }, 405);
  if (!(await limite(env.LIMITE_SOLICITUDES, req, env))) return json({ error: "demasiados intentos: espera un minuto" }, 429);
  const texto = await req.text();
  if (texto.length > 1000) return json({ error: "demasiado grande" }, 413);
  let d = null;
  try { d = JSON.parse(texto); } catch {}
  if (!d || typeof d !== "object") return json({ error: "JSON inválido" }, 400);
  const { lat, lon, precision } = d;
  const enRango = (v, max) => typeof v === "number" && Number.isFinite(v) && Math.abs(v) <= max;
  if (!enRango(lat, 90) || !enRango(lon, 180) || (lat === 0 && lon === 0)) return json({ error: "falta la ubicación del GPS", campo: "gps" }, 400);
  // el diario tampoco usa puntos con más de 5 km de error (diario.py, leer_ubicacion)
  if (!enRango(precision, 5000) || precision < 0) return json({ error: "la ubicación es muy imprecisa: activa el GPS y acércate a una ventana", campo: "gps" }, 400);

  const todas = await leerSolicitudes(env);
  const previa = todas.find((x) => x.id === id);
  if (previa?.estado === "rechazada") return json({ estado: "rechazada" });
  const otras = todas.filter((x) => x.id !== id), pendientes = otras.filter((x) => x.estado === "pendiente");
  const v = revisarNombre(d.nombre, [...reg.estaciones, ...pendientes].map((x) => x.nombre));
  if (v.error) return json({ error: v.error, campo: "nombre" }, v.codigo);
  const quien = await visitante(req, env);  // huella que cambia cada día: no se guarda la IP
  if (otras.filter((x) => x.quien === quien).length >= MAX_SOLICITUDES_DIA) return json({ error: "ya mandaste varias solicitudes hoy: prueba mañana" }, 429);
  if (pendientes.length >= MAX_SOLICITUDES) return json({ error: "hay muchas solicitudes en espera: prueba en unos días" }, 429);

  const x = {
    id, estado: "pendiente", nombre: v.nombre, clave_sha, quien, creada: previa?.creada || new Date().toISOString(),
    lat: Math.round(lat * 100) / 100, lon: Math.round(lon * 100) / 100, precision: Math.round(precision),
    simulada: d.simulada === true, modelo: String(d.modelo || "").replace(/[^\p{L}\p{N} ._()+-]/gu, "").slice(0, 50),
  };
  await env.BUCKET.put(objeto, JSON.stringify(x), { httpMetadata: { contentType: "application/json" } });
  if (!previa) {
    ctx.waitUntil(avisarTelegram(env, `📱 «${x.nombre}» quiere sumarse como estación de aves${x.modelo ? ` (${x.modelo})` : ""}.\n`
      + "Apruébala o recházala en https://aves.selvinmejia.com/panel/"));
  }
  return json({ estado: "pendiente", nombre: x.nombre }, previa ? 200 : 201);
}

// Desde el panel. Aprobar: primero queda en el registro y luego se borra la solicitud; si algo falla entre medio, al
// repetirlo no se crea otra. Rechazar: queda solo la marca (sin nombre ni ubicación) para que la app lo sepa.
async function resolverSolicitud(env, id, aprobar) {
  if (!ID_SOLICITUD.test(id)) return json({ error: "falta la solicitud" }, 400);
  const objeto = `${SOLICITUDES}${id}.json`;
  const x = await leerJson(env, objeto);
  if (!x || x.estado !== "pendiente") return json({ error: "esa solicitud ya no está pendiente" }, 404);
  if (!aprobar) {
    await env.BUCKET.put(objeto, JSON.stringify({ id, estado: "rechazada", quien: x.quien, creada: x.creada }),
      { httpMetadata: { contentType: "application/json" } });
    return json({ ok: true });
  }
  const reg = await leerRegistro(env);
  let e = reg.estaciones.find((y) => y.clave_sha === x.clave_sha);
  if (!e) {
    e = { id: idNuevo(reg), nombre: x.nombre, clave_sha: x.clave_sha, creada: new Date().toISOString(), activa: true, origen: "app" };
    reg.estaciones.push(e);
    await guardarRegistro(env, reg);
  }
  await env.BUCKET.delete(objeto);
  return json({ ok: true, id: e.id, nombre: e.nombre });
}

function idNuevo(reg) {
  let id;
  do id = aleatorio(6, "abcdefghijkmnpqrstuvwxyz23456789"); while (reg.estaciones.some((e) => e.id === id));
  return id;
}

async function invitada(req, env, ruta) {
  const est = await estacionDe(req, env);
  if (!est) return json({ error: "invitación inválida o dada de baja" }, 401);

  if (ruta === "" && req.method === "GET") {
    return json({ id: est.id, nombre: est.nombre, emoji: est.emoji || "", frase: est.frase || "", foto: est.foto || "",
      bloque_s: 600, bitrate: 64000 });
  }

  // su foto de la galería (en vez del emoji): sumate.js la recorta y la achica a 256×256 en el teléfono
  if (ruta === "/foto" && req.method === "PUT") {
    const largo = Number(req.headers.get("content-length") || 0);
    if (!largo || largo > 200 * 1024) return json({ error: "la foto es muy grande" }, 413);
    const crudo = new Uint8Array(await req.arrayBuffer());
    const bytes = crudo.length <= 200 * 1024 ? jpegSinMetadatos(crudo) : null;
    if (!bytes) return json({ error: "la foto no es válida" }, 400);
    const reg = await leerRegistro(env);
    const e = reg.estaciones.find((x) => x.id === est.id);
    const hoy = fechaLocal(new Date(), env.ZONA_HORARIA);
    const cambios = e.perfil_dia === hoy ? (e.perfil_cambios || 0) + 1 : 1;
    if (cambios > 20) return json({ error: "ya cambiaste tu perfil muchas veces hoy: prueba mañana" }, 429);
    await env.BUCKET.put(`estaciones/${est.id}/foto.jpg`, bytes, { httpMetadata: { contentType: "image/jpeg" } });
    Object.assign(e, { foto: String(Date.now()), perfil_dia: hoy, perfil_cambios: cambios });
    await guardarRegistro(env, reg);
    return json({ ok: true, foto: e.foto, sitio: await pedirSitio(env) });
  }

  // su perfil público: un emoji y una frase corta (sale en su página, en la red y en la portada tras la próxima revisión)
  if (ruta === "/perfil" && req.method === "PUT") {
    const d = await req.json().catch(() => null);
    if (!d) return json({ error: "JSON inválido" }, 400);
    const emoji = String(d.emoji || "").trim();
    const frase = String(d.frase || "").replace(/[\u0000-\u001f<>]/g, "").replace(/\s+/g, " ").trim().slice(0, 40).trim();
    // un solo emoji (con sus modificadores): nada de texto ni enlaces
    if (emoji && (!/^\p{Extended_Pictographic}/u.test(emoji) || [...new Intl.Segmenter().segment(emoji)].length !== 1)) {
      return json({ error: "el emoji no es válido" }, 400);
    }
    if (/https?:|www\.|\.[a-z]{2,}\//i.test(frase)) return json({ error: "la frase no puede llevar enlaces" }, 400);
    if (textoProhibido(frase)) return json({ error: "esa frase no está permitida: escribe algo sin groserías ni insultos", campo: "frase" }, 400);
    const reg = await leerRegistro(env);
    const e = reg.estaciones.find((x) => x.id === est.id);
    // el nombre de la estación (opcional: si no viene, se queda el que tiene)
    let nombre = e.nombre;
    if (d.nombre != null && String(d.nombre).trim() !== e.nombre) {
      const v = revisarNombre(d.nombre, reg.estaciones.filter((x) => x.id !== e.id).map((x) => x.nombre));
      if (v.error) return json({ error: v.error, campo: "nombre" }, v.codigo);
      nombre = v.nombre;
    }
    const hoy = fechaLocal(new Date(), env.ZONA_HORARIA);
    const cambios = e.perfil_dia === hoy ? (e.perfil_cambios || 0) + 1 : 1;
    if (cambios > 20) return json({ error: "ya cambiaste tu perfil muchas veces hoy: prueba mañana" }, 429);
    // el panel muestra el nombre nuevo y, debajo, el que tenía (para que Selvin sepa quién es)
    const quitarFoto = d.foto === false && !!e.foto;  // eligió un emoji: deja de usar su foto
    const cambio = quitarFoto || nombre !== e.nombre || emoji !== (e.emoji || "") || frase !== (e.frase || "");
    if (nombre !== e.nombre) Object.assign(e, { nombre_anterior: e.nombre_anterior || e.nombre, nombre_cambiado: new Date().toISOString() });
    Object.assign(e, { nombre, emoji, frase, perfil_dia: hoy, perfil_cambios: cambios });
    if (quitarFoto) e.foto = "";
    await guardarRegistro(env, reg);
    if (quitarFoto) await env.BUCKET.delete(`estaciones/${est.id}/foto.jpg`);
    // la página de la estación lo muestra al instante (app.js lo lee de /api/estado); además se pide a GitHub que
    // regenere el sitio, para que quede en las páginas, en la red y en su tarjeta para compartir (unos 3 min).
    // Si ya hay una corrida en cola, GitHub deja solo la más nueva.
    const sitio = cambio ? await pedirSitio(env) : false;
    return json({ ok: true, nombre, emoji, frase, foto: e.foto || "", sitio });
  }

  if (ruta.startsWith("/subir/") && req.method === "PUT") {
    const nombre = ruta.slice("/subir/".length);
    const m = BLOQUE.exec(nombre);
    if (!m) return json({ error: "nombre inválido" }, 400);
    const largo = Number(req.headers.get("content-length") || 0);
    if (!largo) return json({ error: "falta Content-Length" }, 411);
    if (largo > 25 * 1024 * 1024) return json({ error: "bloque demasiado grande" }, 413);
    const inicio = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]));
    const ahora = Date.now();
    if (inicio.getTime() > ahora + 36e5 || inicio.getTime() < ahora - 7 * 864e5) {
      return json({ error: "la hora del teléfono parece incorrecta" }, 422);
    }
    const hoy = fechaLocal(new Date(ahora), env.ZONA_HORARIA);
    const claveLatido = `estaciones/${est.id}/latido.json`;
    const lat = (await leerJson(env, claveLatido)) || {};
    const subidos_hoy = lat.fecha === hoy ? (lat.subidos_hoy || 0) + 1 : 1;
    if (subidos_hoy > MAX_BLOQUES_INVITADA_DIA) return json({ error: "demasiados bloques hoy" }, 429);
    const ubicacion = req.headers.get("x-ubicacion") || "";
    const ubicacionValida = /^-?\d{1,2}(\.\d+)?,-?\d{1,3}(\.\d+)?,\d+(\.\d+)?,\d{9,11}$/.test(ubicacion);
    const fecha = fechaLocal(inicio, env.ZONA_HORARIA);
    const clave = `crudo/${fecha}/inv-${est.id}/${nombre}`;
    await env.BUCKET.put(clave, req.body, {
      httpMetadata: { contentType: req.headers.get("content-type") || "audio/webm" },
      customMetadata: ubicacionValida ? { ubicacion } : {},
    });
    await env.BUCKET.put(claveLatido, JSON.stringify({
      ts: new Date(ahora).toISOString(), bloque: nombre, fecha: hoy, subidos_hoy,
      bytes_hoy: (lat.fecha === hoy ? lat.bytes_hoy || 0 : 0) + largo,
      // la última ubicación conocida (privada): para los bloques que lleguen sin ella
      ubicacion: ubicacionValida ? ubicacion : lat.ubicacion || null,
    }), { httpMetadata: { contentType: "application/json" } });
    return json({ ok: true }, 201);
  }

  if (ruta === "/estado" && req.method === "PUT") {
    const texto = await req.text();
    if (texto.length > 2000) return json({ error: "demasiado grande" }, 413);
    let d;
    try {
      d = JSON.parse(texto);
    } catch {
      return json({ error: "JSON inválido" }, 400);
    }
    const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
    const limpio = {
      ts: new Date().toISOString(), grabando: d.grabando === true, visible: d.visible !== false,
      cargando: typeof d.cargando === "boolean" ? d.cargando : null, bateria: num(d.bateria),
      cola: num(d.cola), nivel_db: num(d.nivel_db), pantalla: d.pantalla === true,
      temp_bateria: num(d.temp_bateria),  // solo la app
      navegador: typeof d.navegador === "string" ? d.navegador.slice(0, 40) : null,
    };
    await env.BUCKET.put(`estaciones/${est.id}/estado.json`, JSON.stringify(limpio),
      { httpMetadata: { contentType: "application/json" } });
    return json({ ok: true });
  }

  return json({ error: "no existe" }, 404);
}

// Invitaciones desde el panel (/panel/ o el de selvinmejia.com), con la misma clave del panel:
//   {accion: "estaciones"}                    lista con cómo va cada una
//   {accion: "invitar", nombre}               crea una y devuelve su enlace (solo esta vez)
//   {accion: "aprobar", id} / {accion: "rechazar", id}   una solicitud de la app
//   {accion: "enlace", id} / {accion: "baja", id}   enlace nuevo / dar de baja
async function accionPanel(env, pedido) {
  const id = String(pedido.id || "");
  const llamar = (metodo, resto, cuerpo) => adminEstaciones(new Request("https://aves.invalid/", {
    method: metodo, ...(cuerpo ? { body: JSON.stringify(cuerpo), headers: { "content-type": "application/json" } } : {}),
  }), env, resto);
  if (pedido.accion === "estaciones") {
    const [lista, estado, pedidas] = await Promise.all([leerRegistro(env), resumenInvitadas(env), leerSolicitudes(env)]);
    const de = Object.fromEntries(estado.map((x) => [x.id, x]));
    return json({ estaciones: lista.estaciones.map((e) => ({
      id: e.id, nombre: e.nombre, nombre_anterior: e.nombre_anterior || null, emoji: e.emoji || "", frase: e.frase || "", foto: e.foto || "", creada: e.creada, activa: e.activa, baja: e.baja || null, ...(de[e.id] || {}),
    })).reverse(), solicitudes: pedidas.filter((x) => x.estado === "pendiente").map(({ id, nombre, creada, lat, lon, precision, simulada, modelo }) => (
      { id, nombre, creada, lat, lon, precision, simulada, modelo })) });
  }
  if (pedido.accion === "aprobar" || pedido.accion === "rechazar") return resolverSolicitud(env, id, pedido.accion === "aprobar");
  if (pedido.accion === "invitar") return llamar("POST", "", { nombre: pedido.nombre });
  if (!ID_ESTACION.test(id)) return json({ error: "falta la estación" }, 400);
  if (pedido.accion === "enlace") return llamar("POST", `/${id}/clave`);
  if (pedido.accion === "baja") return llamar("DELETE", `/${id}`);
  if (pedido.accion === "quitar_foto") {  // una foto que no corresponde: se quita y vuelve su emoji
    const reg = await leerRegistro(env);
    const e = reg.estaciones.find((x) => x.id === id);
    if (!e) return json({ error: "no existe esa estación" }, 404);
    e.foto = "";
    await guardarRegistro(env, reg);
    await env.BUCKET.delete(`estaciones/${id}/foto.jpg`);
    return json({ ok: true, sitio: await pedirSitio(env) });
  }
  return json({ error: "acción desconocida" }, 400);
}

// Para /api/estado (público): cómo va cada estación invitada, sin su ubicación.
async function resumenInvitadas(env) {
  const activas = (await leerRegistro(env)).estaciones.filter((e) => e.activa);
  const hoy = fechaLocal(new Date(), env.ZONA_HORARIA);
  const hace = (ts) => (ts ? Math.round((Date.now() - Date.parse(ts)) / 6e4) : null);
  return Promise.all(activas.map(async (e) => {
    const [lat, est] = await Promise.all([
      leerJson(env, `estaciones/${e.id}/latido.json`), leerJson(env, `estaciones/${e.id}/estado.json`),
    ]);
    return {
      id: e.id, nombre: e.nombre, emoji: e.emoji || "", frase: e.frase || "", foto: e.foto || "",
      minutos: hace(lat?.ts), subidos_hoy: lat?.fecha === hoy ? lat.subidos_hoy || 0 : 0,
      reporte_min: hace(est?.ts), grabando: est?.grabando ?? null, bateria: est?.bateria ?? null,
      cargando: est?.cargando ?? null, visible: est?.visible ?? null,
    };
  }));
}

async function adminEstaciones(req, env, resto) {
  const reg = await leerRegistro(env);
  const publica = (e) => ({ id: e.id, nombre: e.nombre, creada: e.creada, activa: e.activa, baja: e.baja || null,
    emoji: e.emoji || "", frase: e.frase || "", foto: e.foto || "" });
  if (resto === "" && req.method === "GET") {
    // con la última ubicación (privada): el análisis la usa si un bloque llega sin ella
    const lista = await Promise.all(reg.estaciones.map(async (e) => ({
      ...publica(e), ubicacion: (await leerJson(env, `estaciones/${e.id}/latido.json`))?.ubicacion || null,
    })));
    return json({ estaciones: lista });
  }
  if (resto === "" && req.method === "POST") {
    const nombre = String((await req.json().catch(() => ({}))).nombre || "").trim().slice(0, 40);
    if (nombre.length < 2) return json({ error: "falta el nombre de la estación" }, 400);
    const id = idNuevo(reg);
    const clave = nuevaClave();
    const e = { id, nombre, clave_sha: await sha256(clave), creada: new Date().toISOString(), activa: true };
    reg.estaciones.push(e);
    await guardarRegistro(env, reg);
    return json({ ...publica(e), clave, enlace: `https://aves.selvinmejia.com/sumate/#${clave}` }, 201);
  }
  const m = /^\/([a-z0-9]{6})(\/clave)?$/.exec(resto);
  const e = m && reg.estaciones.find((x) => x.id === m[1]);
  if (!e) return json({ error: "no existe esa estación" }, 404);
  if (m[2] && req.method === "POST") {
    const clave = nuevaClave();
    Object.assign(e, { clave_sha: await sha256(clave), activa: true, baja: null });
    await guardarRegistro(env, reg);
    return json({ ...publica(e), clave, enlace: `https://aves.selvinmejia.com/sumate/#${clave}` });
  }
  if (!m[2] && req.method === "DELETE") {
    Object.assign(e, { activa: false, baja: new Date().toISOString() });
    await guardarRegistro(env, reg);
    return json(publica(e));
  }
  return json({ error: "método no permitido" }, 405);
}

// ------------------------------------------------------------------ sitio y clips

async function sitio(req, env, ruta) {
  if (req.method !== "GET" && req.method !== "HEAD") return new Response(null, { status: 405 });
  let clave = ruta.replace(/^\/+/, "");
  if (clave === "" || clave.endsWith("/")) clave += "index.html";
  const ingles = clave === "en" || clave.startsWith("en/");
  // nada de archivos ocultos (.env, .git…), aunque alguno llegara al bucket por error
  if (!RUTA_SITIO.test(clave) || clave.split("/").some((x) => x.startsWith("."))) return noEncontrado(env, ingles);

  if (!clave.split("/").pop().includes(".")) {
    // /dia/2026-11-15 → /dia/2026-11-15/
    const head = await env.BUCKET.head(`sitio/${clave}/index.html`);
    if (head) return Response.redirect(new URL(`/${clave}/`, req.url).toString(), 301);
    return noEncontrado(env, ingles);
  }
  const corto = /\.(html|xml|json)$/.test(clave) || clave.startsWith("telefono/");
  const res = await servir(req, env, "sitio/" + clave, corto ? "public, max-age=60" : "public, max-age=3600");
  return res.status === 404 ? noEncontrado(env, ingles) : res;
}

async function noEncontrado(env, ingles = false) {
  const obj = (ingles && (await env.BUCKET.get("sitio/en/404.html"))) || (await env.BUCKET.get("sitio/404.html"));
  return new Response(obj ? obj.body : ingles ? "Not found" : "No encontrado", {
    status: 404,
    headers: { "content-type": "text/html; charset=utf-8" },
  });
}

async function servir(req, env, clave, cache) {
  const obj = await env.BUCKET.get(clave, { range: req.headers, onlyIf: req.headers });
  if (!obj) return new Response("No encontrado", { status: 404 });

  const h = new Headers();
  obj.writeHttpMetadata(h);
  if (!h.has("content-type")) h.set("content-type", tipo(clave));
  h.set("etag", obj.httpEtag);
  h.set("accept-ranges", "bytes");
  h.set("cache-control", cache);
  if (!("body" in obj)) return new Response(null, { status: 304, headers: h });

  let status = 200;
  if (req.headers.has("range") && obj.range) {
    let { offset, length, suffix } = obj.range;
    if (suffix !== undefined) {
      offset = obj.size - suffix;
      length = suffix;
    }
    offset ??= 0;
    length ??= obj.size - offset;
    h.set("content-range", `bytes ${offset}-${offset + length - 1}/${obj.size}`);
    h.set("content-length", String(length));
    status = 206;
  } else {
    h.set("content-length", String(obj.size));
  }
  return new Response(req.method === "HEAD" ? null : obj.body, { status, headers: h });
}

// ------------------------------------------------------------------ utilidades

function tipo(ruta) {
  return TIPOS[ruta.split(".").pop().toLowerCase()] || "application/octet-stream";
}

function json(datos, status = 200, extra = {}) {
  return new Response(JSON.stringify(datos), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", ...extra },
  });
}

function horaLocal(d, zona) {
  return Number(new Intl.DateTimeFormat("en-GB", { timeZone: zona || "America/Guatemala", hour: "2-digit", hourCycle: "h23" }).format(d)) % 24;
}

function fechaLocal(d, zona) {
  // en-CA da AAAA-MM-DD
  return new Intl.DateTimeFormat("en-CA", { timeZone: zona || "America/Guatemala" }).format(d);
}

async function autorizado(req, secreto) {
  if (!secreto) return false;
  return iguales((req.headers.get("authorization") || "").replace(/^Bearer\s+/i, ""), secreto);
}

async function iguales(dado, secreto) {
  const enc = new TextEncoder();
  const [a, b] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(dado)),
    crypto.subtle.digest("SHA-256", enc.encode(secreto)),
  ]);
  return crypto.subtle.timingSafeEqual(a, b);
}
