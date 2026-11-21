// Estación de aves — Worker de Cloudflare para aves.selvinmejia.com
//
//   PUT    /api/subir/<AAAAMMDDTHHMMSSZ>.opus   el teléfono sube un bloque de audio   (SUBIDA_TOKEN)
//   GET    /api/verificar                       el teléfono comprueba su token        (SUBIDA_TOKEN)
//   PUT    /api/telefono                        la sonda reporta su salud (memoria, CPU…) (SUBIDA_TOKEN)
//   GET    /api/estado                          última subida, teléfono y actualización (público)
//   POST   /api/actualizar                      botón del sitio: procesar el audio ya   (clave del botón)
//   GET    /api/actualizar                      cómo va el último pedido del botón      (público)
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

const BLOQUE = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z\.(opus|ogg|wav|flac|mp3|m4a)$/;
const CLAVE_CRUDO = /^crudo\/\d{4}-\d{2}-\d{2}\/\d{8}T\d{6}Z\.(opus|ogg|wav|flac|mp3|m4a)$/;
const CLIP = /^\d{4}-\d{2}-\d{2}\/[a-z0-9-]+\.(mp3|webp)$/;
const RUTA_SITIO = /^(?!.*\.\.)[A-Za-z0-9._\-\/]+$/;
const MAX_BLOQUE = 60 * 1024 * 1024;
const TIPOS = {
  html: "text/html; charset=utf-8",
  css: "text/css; charset=utf-8",
  js: "text/javascript; charset=utf-8",
  json: "application/json; charset=utf-8",
  xml: "application/rss+xml; charset=utf-8",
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

export default {
  async fetch(req, env) {
    const p = new URL(req.url).pathname;
    try {
      if (p.startsWith("/api/subir/")) return await subir(req, env, p.slice("/api/subir/".length));
      if (p === "/api/estado") return await estado(env);
      if (p === "/api/telefono") return await telefono(req, env);
      if (p === "/api/actualizar") return await actualizar(req, env);
      if (p === "/api/evento") return await evento(req, env);
      if (p === "/api/panel") return await panel(req, env);
      if (p === "/api/verificar") {
        return (await autorizado(req, env.SUBIDA_TOKEN)) ? json({ ok: true }) : json({ error: "token inválido" }, 401);
      }
      if (p.startsWith("/api/admin/")) return await admin(req, env, decodeURIComponent(p.slice("/api/admin/".length)));
      if (p.startsWith("/api/")) return json({ error: "no existe" }, 404);
      if (p.startsWith("/clips/")) {
        const ruta = p.slice("/clips/".length);
        if (!CLIP.test(ruta)) return new Response("No encontrado", { status: 404 });
        return await servir(req, env, "clips/" + ruta, "public, max-age=86400");
      }
      return await sitio(req, env, decodeURIComponent(p));
    } catch (e) {
      console.error(e);
      return json({ error: "error interno" }, 500);
    }
  },

  // Las actualizaciones de las 9:07 a. m. y p. m. (ver "triggers" en wrangler.jsonc). Las dispara Cloudflare
  // porque es puntual: el horario de GitHub Actions se atrasa, a veces horas, y hasta se salta corridas.
  async scheduled(evento, env, ctx) {
    ctx.waitUntil(actualizacionProgramada(env, evento.cron));
  },
};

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
      mb_hoy: lat.fecha === hoy ? Math.round((lat.bytes_hoy || 0) / 1048576) : 0,
      horas_hoy: lat.fecha === hoy && Array.isArray(lat.horas) ? lat.horas : null,
    });
  }
  if (tel) {
    const t = await tel.json();
    salida.telefono = { ...t, minutos: hace(t.ts) };
  }
  salida.actualizacion = {
    pedida: act ? (await act.json()).pedida : null,
    publicada: gen ? gen.uploaded.toISOString() : null,
    atendida: gen ? ((await gen.json().catch(() => ({}))).pedido ?? null) : null,
  };
  // audio que ya llegó a la nube y espera a BirdNET (se revisa a las 9 a. m. y 9 p. m., o con el botón)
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

async function telefono(req, env) {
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
    "sin_fuente_s", "reaperturas_1h"];
  const TEXTOS = ["version", "estado_bateria", "horario", "bitrate", "fuente", "conexion", "operador", "red_movil",
    "api_error"];
  const limpio = { ts: new Date().toISOString(), grabando: d.grabando === true, termux_api: d.termux_api === true };
  for (const k of NUMEROS) limpio[k] = num(d[k]);
  for (const k of TEXTOS) limpio[k] = txt(d[k]);
  // la ubicación pública va redondeada (~1 km): el sitio es público y la sonda puede estar en tu casa
  for (const k of ["lat", "lon"]) limpio[k] = num(d[k]) == null ? null : Math.round(d[k] * 100) / 100;
  await env.BUCKET.put("estado/telefono.json", JSON.stringify(limpio), {
    httpMetadata: { contentType: "application/json" },
  });
  return json({ ok: true });
}

// ------------------------------------------------------------------ botón "escuchar ahora"
// Pide a GitHub Actions que procese ya el audio recibido (el mismo workflow de las 9 a. m. y p. m.).
// Protegido con una clave y con espera entre pedidos, para que nadie gaste los minutos de Actions.

const ESPERA_MIN = 10;

async function actualizar(req, env) {
  if (req.method === "GET") return await estadoActualizacion(env);
  if (req.method !== "POST") return json({ error: "usa POST" }, 405);
  if (!env.GITHUB_TOKEN || !env.ACTUALIZAR_CLAVE) return json({ error: "el botón no está configurado" }, 503);

  const intentosObj = await env.BUCKET.get("estado/intentos.json");
  const intentos = intentosObj ? await intentosObj.json() : { n: 0, desde: Date.now() };
  if (Date.now() - intentos.desde > 36e5) Object.assign(intentos, { n: 0, desde: Date.now() });
  if (intentos.n >= 10) return json({ error: "demasiados intentos; prueba en una hora" }, 429);

  let clave = "";
  try {
    clave = String((await req.json()).clave || "");
  } catch {}
  if (!(await iguales(clave, env.ACTUALIZAR_CLAVE))) {
    intentos.n += 1;
    await env.BUCKET.put("estado/intentos.json", JSON.stringify(intentos));
    return json({ error: "clave incorrecta" }, 401);
  }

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
// con la misma clave del botón "Escuchar lo de hoy ahora".

const EVENTOS = new Set(["visita", "pagina", "escuchar", "apoyo_ver", "apoyo_clic", "mapa_zona", "filtro"]);
const ESQUEMA = [
  `CREATE TABLE IF NOT EXISTS eventos (ts INTEGER NOT NULL, dia TEXT NOT NULL, hora INTEGER NOT NULL, tipo TEXT NOT NULL,
     detalle TEXT, origen TEXT, pais TEXT, disp TEXT, idioma TEXT)`,
  `CREATE INDEX IF NOT EXISTS eventos_dia ON eventos (dia, tipo)`,
];
let esquemaListo = false;
async function prepararDB(env) {
  if (esquemaListo) return;
  await env.DB.batch(ESQUEMA.map((q) => env.DB.prepare(q)));
  esquemaListo = true;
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

async function panel(req, env) {
  if (req.method !== "POST") return json({ error: "usa POST" }, 405);
  if (!env.ACTUALIZAR_CLAVE) return json({ error: "falta la clave del panel" }, 503);
  // mismos intentos que el botón: 10 claves malas bloquean una hora
  const intentosObj = await env.BUCKET.get("estado/intentos.json");
  const intentos = intentosObj ? await intentosObj.json() : { n: 0, desde: Date.now() };
  if (Date.now() - intentos.desde > 36e5) Object.assign(intentos, { n: 0, desde: Date.now() });
  if (intentos.n >= 10) return json({ error: "demasiados intentos; prueba en una hora" }, 429);
  let pedido = {};
  try {
    pedido = await req.json();
  } catch {}
  if (!(await iguales(String(pedido.clave || ""), env.ACTUALIZAR_CLAVE))) {
    intentos.n += 1;
    await env.BUCKET.put("estado/intentos.json", JSON.stringify(intentos));
    return json({ error: "clave incorrecta" }, 401);
  }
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
    q(`SELECT dia, SUM(tipo = 'visita') AS visitas, SUM(tipo = 'pagina') AS paginas, SUM(tipo = 'escuchar') AS cantos
       FROM eventos WHERE dia >= ? GROUP BY dia ORDER BY dia`, desde),
    grupo("visita", "origen"),
    grupo("pagina", "detalle", 400),
    grupo("escuchar", "detalle", 400),
    grupo("visita", "pais"),
    grupo("visita", "disp"),
    grupo("visita", "idioma"),
    grupo("apoyo_clic", "detalle"),
    q("SELECT hora AS k, COUNT(*) AS n FROM eventos WHERE dia >= ? AND tipo = 'visita' GROUP BY hora", desde),
    grupo("mapa_zona", "detalle"),
    grupo("filtro", "detalle"),
    q("SELECT MIN(dia) AS primero, COUNT(*) AS n FROM eventos"),
    grupo("apoyo_ver", "detalle"),
  ]);
  const filas = (i) => r[i].results || [];
  const conteo = (i) => Object.fromEntries(filas(i).map((x) => [x.k, x.n]));
  return json({
    dias, desde, hasta: fechaLocal(hoy, env.ZONA_HORARIA),
    totales: conteo(0), anteriores: conteo(1), por_dia: filas(2),
    origenes: filas(3), paginas: filas(4), cantos: filas(5), paises: filas(6), dispositivos: filas(7), idiomas: filas(8),
    apoyo_montos: filas(9), horas: filas(10), zonas: filas(11), filtros: filas(12),
    desde_siempre: filas(13)[0] || null, apoyo_botones: filas(14),
  }, 200, { "cache-control": "no-store" });
}

// ------------------------------------------------------------------ análisis nocturno

async function admin(req, env, ruta) {
  if (!(await autorizado(req, env.ADMIN_TOKEN))) return json({ error: "token inválido" }, 401);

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

// ------------------------------------------------------------------ sitio y clips

async function sitio(req, env, ruta) {
  if (req.method !== "GET" && req.method !== "HEAD") return new Response(null, { status: 405 });
  let clave = ruta.replace(/^\/+/, "");
  if (clave === "" || clave.endsWith("/")) clave += "index.html";
  const ingles = clave === "en" || clave.startsWith("en/");
  if (!RUTA_SITIO.test(clave)) return noEncontrado(env, ingles);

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
