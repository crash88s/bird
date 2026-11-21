// Panel privado del diario (/panel/): visitas, de dónde llegan, qué aves interesan, cantos escuchados y apoyo.
// Lee /api/panel con la misma clave del botón "Escuchar lo de hoy ahora" y /datos/panel.json (lo de la estación).
(() => {
  const raiz = document.querySelector(".pn-panel");
  if (!raiz) return;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const leer = (k) => { try { return localStorage.getItem(k) || ""; } catch { return ""; } };
  const guardar = (k, v) => { try { v ? localStorage.setItem(k, v) : localStorage.removeItem(k); } catch {} };
  const CLAVE = "aves-clave";  // la misma del botón del sitio
  const entrar = $(".pn-entrar", raiz), tablero = $(".pn-tablero", raiz);
  let dias = [7, 30, 90, 365].includes(Number(leer("aves-panel-dias"))) ? Number(leer("aves-panel-dias")) : 30;
  let estacion = null;  // datos/panel.json
  let ultimo = null;    // la última respuesta de /api/panel (para redibujar al cambiar el ancho)

  // ---------- formatos
  const NUM = new Intl.NumberFormat("es-GT");
  const n = (x) => NUM.format(x || 0);
  const pct = (a, b) => (b ? Math.round((a / b) * 100) : 0);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const fecha = (iso, opc = { day: "numeric", month: "short" }) =>
    new Date(`${iso}T12:00:00Z`).toLocaleDateString("es-GT", { timeZone: "UTC", ...opc }).replace(".", "");
  const sumarDia = (iso, k) => { const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + k); return d.toISOString().slice(0, 10); };
  const hora12 = (h) => `${h % 12 || 12} ${h < 12 ? "a. m." : "p. m."}`;
  const plural = (x, uno, varios) => `${n(x)} ${x === 1 ? uno : varios}`;
  const regiones = (() => { try { return new Intl.DisplayNames(["es"], { type: "region" }); } catch { return null; } })();
  const pais = (c) => { try { return (c && /^[A-Z]{2}$/.test(c) && regiones?.of(c)) || "Desconocido"; } catch { return "Desconocido"; } };

  const ORIGENES = {
    directo: "Directo", whatsapp: "WhatsApp", facebook: "Facebook", instagram: "Instagram", x: "X (Twitter)",
    linkedin: "LinkedIn", google: "Google", bing: "Bing", duckduckgo: "DuckDuckGo", tiktok: "TikTok", youtube: "YouTube",
    reddit: "Reddit", inaturalist: "iNaturalist", ebird: "eBird", interno: "El mismo sitio", selvinmejia: "selvinmejia.com",
    otro: "Otros sitios",
  };
  const SECCIONES = [
    [/^\/$/, "Hoy"], [/^\/dia\//, "Días del archivo"], [/^\/especies\/?$/, "Lista de especies"], [/^\/especie\//, "Fichas de especie"],
    [/^\/archivo\//, "Archivo"], [/^\/mapa\//, "Mapa"], [/^\/sonda\//, "Sonda"], [/^\/acerca\//, "Cómo funciona"],
    [/^\/resumen\//, "Resumen anual"],
  ];
  const BOTONES = { cabecera: "Corazón de arriba", pie: "Botón del pie", acerca: "Cómo funciona", resumen: "Resumen anual", otro: "Otro" };
  const NIVELES = { "muy-rara": "Muy rara", rara: "Rara", "poco-comun": "Poco común", comun: "Común", "muy-comun": "Muy común" };

  // ---------- piezas de dibujo
  // lista de barras horizontales con su número (cada barra lleva su etiqueta y su valor: no depende del color)
  const barras = (items, { total, vacio = "Sin datos todavía." } = {}) => {
    if (!items.length) return `<p class="pn-vacio">${vacio}</p>`;
    const max = Math.max(...items.map((x) => x.n), 1);
    const suma = total ?? items.reduce((a, x) => a + x.n, 0);
    return `<ol class="pn-barras">${items.map((x) => `<li title="${esc(x.k)}: ${n(x.n)}${suma ? ` (${pct(x.n, suma)} %)` : ""}">
      <span class="pn-et">${x.html || esc(x.k)}</span>
      <span class="pn-pista"><i style="width:${Math.max(2, (x.n / max) * 100).toFixed(1)}%"></i></span>
      <b>${n(x.n)}</b><small>${suma ? `${pct(x.n, suma)} %` : ""}</small></li>`).join("")}</ol>`;
  };

  const escalaBonita = (max) => {
    const bruto = Math.max(max, 1) / 4;
    const mag = 10 ** Math.floor(Math.log10(bruto));
    const paso = [1, 2, 5, 10].map((k) => k * mag).find((p) => p >= bruto) || mag * 10;
    const pasoEntero = Math.max(1, Math.round(paso));
    return { paso: pasoEntero, tope: Math.max(pasoEntero, Math.ceil(Math.max(max, 1) / pasoEntero) * pasoEntero) };
  };

  // columnas con su tooltip: datos [{v, etiqueta (eje x, puede ir vacía), tip (html)}]; se dibuja al ancho real de la caja
  const columnas = (caja, datos, { alto = 190 } = {}) => {
    const W = Math.max(280, Math.round(caja.clientWidth || 600));
    const izq = 34, abajo = 24, arriba = 10, der = 4;
    const H = alto, base = H - abajo;
    const { paso, tope } = escalaBonita(Math.max(...datos.map((d) => d.v), 0));
    const ancho = (W - izq - der) / datos.length;
    const hueco = ancho > 8 ? 2 : ancho > 3 ? 1 : 0;
    const y = (v) => arriba + (base - arriba) * (1 - v / tope);
    const partes = [];
    for (let v = 0; v <= tope; v += paso) {
      partes.push(`<line class="pn-grid" x1="${izq}" x2="${W - der}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}"/>`,
        `<text class="pn-eje" x="${izq - 6}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end">${n(v)}</text>`);
    }
    datos.forEach((d, i) => {
      const x = izq + i * ancho + hueco / 2, w = Math.max(1, ancho - hueco);
      if (d.v > 0) {
        const top = y(d.v), r = Math.min(4, w / 2, base - top);
        partes.push(`<path class="pn-col" data-i="${i}" d="M${x.toFixed(1)},${base}V${(top + r).toFixed(1)}Q${x.toFixed(1)},${top.toFixed(1)} ${(x + r).toFixed(1)},${top.toFixed(1)}H${(x + w - r).toFixed(1)}Q${(x + w).toFixed(1)},${top.toFixed(1)} ${(x + w).toFixed(1)},${(top + r).toFixed(1)}V${base}Z"/>`);
      }
      if (d.etiqueta) partes.push(`<text class="pn-eje" x="${(x + w / 2).toFixed(1)}" y="${H - 6}" text-anchor="middle">${esc(d.etiqueta)}</text>`);
    });
    partes.push(`<line class="pn-base" x1="${izq}" x2="${W - der}" y1="${base}" y2="${base}"/>`);
    datos.forEach((d, i) => partes.push(`<rect class="pn-toque" data-i="${i}" x="${(izq + i * ancho).toFixed(1)}" y="${arriba}" width="${ancho.toFixed(2)}" height="${base - arriba}"/>`));
    caja.innerHTML = `<div class="pn-grafica"><svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img">${partes.join("")}</svg><div class="pn-tip" hidden></div></div>`;
    const svg = $("svg", caja), tip = $(".pn-tip", caja), marco = $(".pn-grafica", caja);
    const mostrar = (i) => {
      const d = datos[i];
      tip.innerHTML = d.tip;
      tip.hidden = false;
      const x = izq + (i + 0.5) * ancho;
      const top = d.v > 0 ? y(d.v) : base;
      const escala = svg.getBoundingClientRect().width / W || 1;
      const ancho_tip = tip.offsetWidth;
      const izqTip = Math.min(Math.max(x * escala, ancho_tip / 2 + 2), marco.clientWidth - ancho_tip / 2 - 2);
      tip.style.left = `${izqTip}px`;
      tip.style.top = `${top * escala - 8}px`;
      $$(".pn-col", svg).forEach((c) => c.classList.toggle("pn-tenue", c.dataset.i !== String(i)));
    };
    const ocultar = () => { tip.hidden = true; $$(".pn-col", svg).forEach((c) => c.classList.remove("pn-tenue")); };
    svg.addEventListener("pointerover", (ev) => { const r = ev.target.closest(".pn-toque"); if (r) mostrar(Number(r.dataset.i)); });
    svg.addEventListener("pointerleave", ocultar);
  };

  const tile = (etiqueta, valor, sub = "", delta = "") =>
    `<div class="pn-kpi"><p class="pn-kpi-et">${etiqueta}</p><p class="pn-kpi-n">${valor}</p>${delta}${sub ? `<p class="pn-kpi-sub">${sub}</p>` : ""}</div>`;
  const cambio = (ahora, antes) => {
    if (!antes && !ahora) return "";
    if (!antes) return `<p class="pn-delta">nuevo en este periodo</p>`;
    const d = Math.round(((ahora - antes) / antes) * 100);
    const flecha = d > 0 ? "▲" : d < 0 ? "▼" : "＝";
    return `<p class="pn-delta ${d > 0 ? "pn-sube" : d < 0 ? "pn-baja" : ""}"><span aria-hidden="true">${flecha}</span> ${d > 0 ? "+" : ""}${d} % <span>vs. anterior</span></p>`;
  };
  const caja = (clave) => $(`[data-caja="${clave}"] .pn-cuerpo`, raiz);
  const ave = (slug) => estacion?.porSlug?.[slug] || { s: slug, n: slug.replace(/-/g, " ").replace(/^./, (c) => c.toUpperCase()), f: null };
  const foto = (a, clase = "pn-foto") =>
    a.f ? `<img class="${clase}${a.v ? " vertical" : ""}" src="/${esc(a.f)}" alt="" loading="lazy">` : `<span class="${clase} pn-sin-foto" aria-hidden="true"></span>`;

  // ---------- cada parte del panel
  const pintar = (r) => {
    ultimo = r;
    const T = r.totales || {}, A = r.anteriores || {};
    const visitas = T.visita || 0, paginas = T.pagina || 0, cantos = T.escuchar || 0, abrieron = T.apoyo_ver || 0, paypal = T.apoyo_clic || 0;
    $(".pn-periodo", raiz).textContent = `Del ${fecha(r.desde, { day: "numeric", month: "long" })} al ${fecha(r.hasta, { day: "numeric", month: "long", year: "numeric" })} · hora de Guatemala`;
    const aviso = $(".pn-aviso", raiz);
    aviso.hidden = paginas > 0;
    aviso.textContent = "Todavía no hay visitas en este periodo. El conteo empezó con esta versión del sitio: vuelve en unas horas.";

    $(".pn-kpis", raiz).innerHTML = [
      tile("Visitas", n(visitas), "", cambio(visitas, A.visita || 0)),
      tile("Páginas vistas", n(paginas), visitas ? `${(paginas / visitas).toFixed(1)} por visita` : "", cambio(paginas, A.pagina || 0)),
      tile("Cantos escuchados", n(cantos), visitas ? `${(cantos / visitas).toFixed(1)} por visita` : "", cambio(cantos, A.escuchar || 0)),
      tile("Abrieron «Apoyar»", n(abrieron), visitas ? `${pct(abrieron, visitas)} % de las visitas` : "", cambio(abrieron, A.apoyo_ver || 0)),
      tile("Fueron a PayPal", n(paypal), abrieron ? `${pct(paypal, abrieron)} % de los que abrieron` : "", cambio(paypal, A.apoyo_clic || 0)),
    ].join("");

    // visitas por día (por semana si es un año)
    const porDia = Object.fromEntries((r.por_dia || []).map((d) => [d.dia, d]));
    const serie = [];
    for (let f = r.desde; f <= r.hasta; f = sumarDia(f, 1)) serie.push({ f, ...(porDia[f] || {}) });
    const semanal = r.dias > 90;
    const grupos = [];
    serie.forEach((d, i) => {
      if (!semanal || i % 7 === 0) grupos.push({ f: d.f, hasta: d.f, visitas: 0, paginas: 0, cantos: 0 });
      const g = grupos[grupos.length - 1];
      g.hasta = d.f; g.visitas += d.visitas || 0; g.paginas += d.paginas || 0; g.cantos += d.cantos || 0;
    });
    const cadaCuanto = Math.ceil(grupos.length / 7);
    const cajaDias = caja("dias");
    const datosDias = grupos.map((g, i) => ({
      v: g.visitas,
      etiqueta: i % cadaCuanto === 0 ? fecha(g.f) : "",
      tip: `<strong>${semanal ? `Semana del ${fecha(g.f)}` : fecha(g.f, { weekday: "short", day: "numeric", month: "short" })}</strong>
        ${plural(g.visitas, "visita", "visitas")}<br>${plural(g.paginas, "página", "páginas")} · ${plural(g.cantos, "canto", "cantos")}`,
    }));
    cajaDias.innerHTML = `<div class="pn-dias-g"></div><details class="pn-tabla-ver"><summary>Ver como tabla</summary>
      <table class="pn-tabla"><thead><tr><th>${semanal ? "Semana del" : "Día"}</th><th>Visitas</th><th>Páginas</th><th>Cantos</th></tr></thead>
      <tbody>${grupos.slice().reverse().map((g) => `<tr><td>${fecha(g.f, { weekday: "short", day: "numeric", month: "short" })}</td><td>${n(g.visitas)}</td><td>${n(g.paginas)}</td><td>${n(g.cantos)}</td></tr>`).join("")}</tbody></table></details>`;
    columnas($(".pn-dias-g", cajaDias), datosDias);

    // de dónde llegan
    caja("origenes").innerHTML = barras((r.origenes || []).map((x) => ({ k: ORIGENES[x.k] || x.k || "Directo", n: x.n })), { total: visitas });

    // qué ven, por sección
    const secciones = {};
    const fichas = {};
    for (const p of r.paginas || []) {
      const ruta = p.k || "/";
      const sec = (SECCIONES.find(([re]) => re.test(ruta)) || [null, "Otras"])[1];
      secciones[sec] = (secciones[sec] || 0) + p.n;
      const m = /^\/especie\/([^/]+)\/?$/.exec(ruta);
      if (m) fichas[m[1]] = (fichas[m[1]] || 0) + p.n;
    }
    caja("secciones").innerHTML = barras(Object.entries(secciones).map(([k, v]) => ({ k, n: v })).sort((a, b) => b.n - a.n), { total: paginas });

    // las aves que más interesan: fichas + cantos (de la sonda y de referencia)
    const aves = {};
    const de = (s) => (aves[s] ||= { s, fichas: 0, propia: 0, ref: 0 });
    Object.entries(fichas).forEach(([s, v]) => { de(s).fichas += v; });
    for (const c of r.cantos || []) {
      const [s, cual] = String(c.k || "").split("|");
      if (s) de(s)[cual === "ref" ? "ref" : "propia"] += c.n;
    }
    const filas = Object.values(aves).map((x) => ({ ...x, total: x.fichas + x.propia + x.ref })).sort((a, b) => b.total - a.total).slice(0, 12);
    caja("aves").innerHTML = filas.length ? `<table class="pn-tabla pn-aves"><thead><tr><th>Ave</th><th>Fichas</th><th>Cantos de la sonda</th><th>Cantos de referencia</th><th>Días escuchada</th></tr></thead><tbody>${
      filas.map((x) => { const a = ave(x.s); return `<tr><td><a href="/especie/${esc(x.s)}/">${foto(a)}<span><b>${esc(a.n)}</b>${a.k ? `<small>${NIVELES[a.k] || ""}</small>` : ""}</span></a></td>
        <td>${n(x.fichas)}</td><td>${n(x.propia)}</td><td>${n(x.ref)}</td><td>${a.d != null ? n(a.d) : "—"}</td></tr>`; }).join("")
    }</tbody></table>` : `<p class="pn-vacio">Cuando alguien abra una ficha o escuche un canto, aparecerá aquí.</p>`;

    // apoyo: embudo, qué botón y qué monto
    const embudo = [{ k: "Visitas", n: visitas }, { k: "Abrieron «Apoyar»", n: abrieron }, { k: "Fueron a PayPal", n: paypal }];
    const montos = (r.apoyo_montos || []).map((x) => ({ k: x.k === "otro" ? "Otro monto" : `$${x.k}`, n: x.n }));
    caja("apoyo").innerHTML = `${barras(embudo, { total: visitas })}
      <h3>Qué botón la abrió</h3>${barras((r.apoyo_botones || []).map((x) => ({ k: BOTONES[x.k] || x.k, n: x.n })), { vacio: "Nadie la ha abierto todavía." })}
      <h3>Monto elegido</h3>${barras(montos, { vacio: "Nadie ha ido a PayPal todavía." })}`;

    // a qué hora entran
    const porHora = Array(24).fill(0);
    (r.horas || []).forEach((x) => { if (x.k >= 0 && x.k < 24) porHora[x.k] = x.n; });
    columnas(caja("horas"), porHora.map((v, h) => ({ v, etiqueta: h % 6 === 0 ? hora12(h) : "", tip: `<strong>${hora12(h)}–${hora12((h + 1) % 24)}</strong>${plural(v, "visita", "visitas")}` })), { alto: 160 });

    // quiénes: país, dispositivo e idioma
    caja("publico").innerHTML = `<h3>País</h3>${barras((r.paises || []).map((x) => ({ k: pais(x.k), n: x.n })), { total: visitas })}
      <h3>Dispositivo</h3>${barras((r.dispositivos || []).map((x) => ({ k: x.k === "movil" ? "Celular" : "Computadora", n: x.n })), { total: visitas })}
      <h3>Idioma del sitio</h3>${barras((r.idiomas || []).map((x) => ({ k: x.k === "en" ? "Inglés" : "Español", n: x.n })), { total: visitas })}`;

    // mapa y filtros
    caja("uso").innerHTML = `<h3>Zonas del mapa</h3>${barras((r.zonas || []).map((x) => ({ k: x.k || "Zona sin nombre", n: x.n })), { vacio: "Nadie ha abierto una zona todavía." })}
      <h3>Filtros de rareza</h3>${barras((r.filtros || []).map((x) => ({ k: NIVELES[x.k] || x.k, n: x.n })), { vacio: "Nadie ha filtrado todavía." })}`;

    pintarEstacion(r);
    pintarClaves(r, { visitas, abrieron, paypal, filas, porHora, grupos, semanal });
    const ds = r.desde_siempre;
    $(".pn-desde", raiz).textContent = ds?.primero ? `Contando desde el ${fecha(ds.primero, { day: "numeric", month: "long", year: "numeric" })} (${plural(ds.n, "evento", "eventos")} en total).` : "";
  };

  // lo que escuchó la sonda en esos mismos días (datos/panel.json)
  const pintarEstacion = (r) => {
    const c = caja("estacion");
    if (!estacion) { c.innerHTML = `<p class="pn-vacio">No pude leer los datos de la estación.</p>`; return; }
    const ds = estacion.dias.filter((d) => d.f >= r.desde && d.f <= r.hasta);
    if (!ds.length) { c.innerHTML = `<p class="pn-vacio">La sonda no tiene días registrados en este periodo.</p>`; return; }
    const distintas = new Set(ds.flatMap((d) => d.s));
    const nuevas = ds.flatMap((d) => d.n.map((i) => ({ a: estacion.especies[i], f: d.f })));
    const horas = ds.reduce((a, d) => a + d.h, 0), det = ds.reduce((a, d) => a + d.d, 0);
    c.innerHTML = `<div class="pn-kpis pn-kpis-mini">${[
      tile("Días grabados", n(ds.length)), tile("Horas de audio", n(Math.round(horas))), tile("Especies distintas", n(distintas.size)),
      tile("Detecciones", n(det)), tile("Especies nuevas", n(nuevas.length)),
    ].join("")}</div><h3>Especies por día</h3><div class="pn-esp-g"></div>${nuevas.length ? `<h3>Nuevas en el periodo</h3><ul class="pn-nuevas">${
      nuevas.map((x) => `<li><a href="/especie/${esc(x.a.s)}/">${foto(x.a)}<span><b>${esc(x.a.n)}</b><small>${fecha(x.f)}</small></span></a></li>`).join("")}</ul>` : ""}`;
    const porFecha = Object.fromEntries(ds.map((d) => [d.f, d]));
    const serie = [];
    for (let f = r.desde; f <= r.hasta; f = sumarDia(f, 1)) serie.push({ f, d: porFecha[f] });
    const cada = Math.ceil(serie.length / 7);
    columnas($(".pn-esp-g", c), serie.map((x, i) => ({
      v: x.d ? x.d.s.length : 0, etiqueta: i % cada === 0 ? fecha(x.f) : "",
      tip: x.d ? `<strong>${fecha(x.f, { weekday: "short", day: "numeric", month: "short" })}</strong>${plural(x.d.s.length, "especie", "especies")}<br>${plural(x.d.d, "detección", "detecciones")} · ${n(x.d.h)} h grabadas`
        : `<strong>${fecha(x.f, { weekday: "short", day: "numeric", month: "short" })}</strong>Sin grabación`,
    })), { alto: 150 });
  };

  // lo más importante, en frases
  const pintarClaves = (r, { visitas, abrieron, paypal, filas, porHora, grupos, semanal }) => {
    const frases = [];
    const o = (r.origenes || [])[0];
    if (o && visitas) {
      frases.push(o.k === "directo"
        ? `La mayoría entra directo (${pct(o.n, visitas)} %): enlaces guardados, escritos a mano o compartidos sin referencia.`
        : `La mayoría llega por <b>${esc(ORIGENES[o.k] || o.k)}</b> (${pct(o.n, visitas)} % de las visitas).`);
    }
    const mejor = grupos.reduce((m, g) => (g.visitas > (m?.visitas || 0) ? g : m), null);
    if (mejor) frases.push(`${semanal ? "La mejor semana" : "El mejor día"}: <b>${semanal ? `la del ${fecha(mejor.f)}` : fecha(mejor.f, { weekday: "long", day: "numeric", month: "long" })}</b>, con ${plural(mejor.visitas, "visita", "visitas")}.`);
    const h = porHora.indexOf(Math.max(...porHora));
    if (visitas && porHora[h]) frases.push(`La hora con más visitas: <b>de ${hora12(h)} a ${hora12((h + 1) % 24)}</b> (hora de Guatemala).`);
    if (filas[0]) frases.push(`El ave que más interesa: <b>${esc(ave(filas[0].s).n)}</b> (${plural(filas[0].fichas, "ficha abierta", "fichas abiertas")}, ${plural(filas[0].propia + filas[0].ref, "canto escuchado", "cantos escuchados")}).`);
    if (visitas) frases.push(abrieron ? `${pct(abrieron, visitas)} de cada 100 visitas abrieron «Apoya la estación»${paypal ? ` y ${plural(paypal, "fue", "fueron")} a PayPal` : ", pero nadie fue a PayPal todavía"}.`
      : "Nadie ha abierto «Apoya la estación» en este periodo.");
    let ul = $(".pn-claves", raiz);
    if (!ul) { ul = document.createElement("ul"); ul.className = "pn-claves"; $(".pn-kpis", raiz).after(ul); }
    ul.innerHTML = frases.map((f) => `<li>${f}</li>`).join("");
    ul.hidden = !frases.length;
  };

  // ---------- sesión
  const error = (txt) => { const p = $(".pn-error", raiz); p.textContent = txt; p.hidden = !txt; };
  const mostrarEntrada = (txt = "") => { tablero.hidden = true; entrar.hidden = false; error(txt); $("input", entrar).focus(); };
  const cargar = async () => {
    const clave = leer(CLAVE);
    if (!clave) return mostrarEntrada();
    raiz.classList.add("pn-cargando");
    $$(".pn-rangos button", raiz).forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.dias) === dias)));
    try {
      const [res] = await Promise.all([
        fetch("/api/panel", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ clave, dias }), cache: "no-store" }),
        estacion ? null : fetch("/datos/panel.json", { cache: "no-store" }).then((x) => (x.ok ? x.json() : null)).then((j) => {
          if (j) { estacion = j; estacion.porSlug = Object.fromEntries(j.especies.map((a) => [a.s, a])); }
        }).catch(() => {}),
      ]);
      const r = await res.json().catch(() => ({}));
      if (res.status === 401) { guardar(CLAVE, ""); return mostrarEntrada("Esa clave no es. Es la misma del botón «Escuchar lo de hoy ahora»."); }
      if (!res.ok) return mostrarEntrada(r.error ? `No se pudo abrir el panel: ${r.error}.` : `No se pudo abrir el panel (error ${res.status}).`);
      entrar.hidden = true;
      tablero.hidden = false;
      // quien entra al panel es el autor: sus visitas no se cuentan (se puede cambiar abajo)
      if (!leer("aves-no-contar")) guardar("aves-no-contar", "1");
      $(".pn-nocontar input", raiz).checked = leer("aves-no-contar") === "1";
      pintar(r);
    } catch {
      mostrarEntrada("No hay conexión con el sitio. Prueba otra vez en un momento.");
    } finally {
      raiz.classList.remove("pn-cargando");
    }
  };

  $(".pn-form", raiz).addEventListener("submit", (ev) => {
    ev.preventDefault();
    const v = $("input", entrar).value.trim();
    if (!v) return;
    guardar(CLAVE, v);
    error("");
    cargar();
  });
  $(".pn-salir", raiz).addEventListener("click", () => { guardar(CLAVE, ""); $("input", entrar).value = ""; mostrarEntrada(); });
  $(".pn-rangos", raiz).addEventListener("click", (ev) => {
    const b = ev.target.closest("button[data-dias]");
    if (!b || Number(b.dataset.dias) === dias) return;
    dias = Number(b.dataset.dias);
    guardar("aves-panel-dias", String(dias));
    cargar();
  });
  $(".pn-nocontar input", raiz).addEventListener("change", (ev) => guardar("aves-no-contar", ev.target.checked ? "1" : "0"));
  let espera;
  let anchoPrevio = innerWidth;
  addEventListener("resize", () => {
    if (innerWidth === anchoPrevio) return;  // en el celular, el scroll cambia el alto: no redibujar por eso
    anchoPrevio = innerWidth;
    clearTimeout(espera);
    espera = setTimeout(() => { if (ultimo && !tablero.hidden) pintar(ultimo); }, 150);
  });
  cargar();
})();
