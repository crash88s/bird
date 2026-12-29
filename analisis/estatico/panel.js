// Panel privado del diario (/panel/): visitas, de dónde nos visitan, qué aves interesan, cantos escuchados, apoyo
// y minutos de GitHub Actions. Entra con Google (/api/sesion) y lee /api/panel,
// /datos/panel.json (lo de la estación) y /mundo.svg (el mapa).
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
  let mundo = null;     // el SVG del mapa
  let ultimo = null;    // la última respuesta de /api/panel (para redibujar al cambiar el ancho)
  let listaSolicitudes = [];   // teléfonos que piden sumarse desde la app
  let listaEstaciones = null;  // las invitadas (para las alertas)
  let estadoVivo = null;       // /api/estado: la sonda ahora mismo (batería, último audio)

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
  // la bandera es un emoji: dos "letras regionales" con el código del país
  const bandera = (c) => (c && /^[A-Z]{2}$/.test(c) ? String.fromCodePoint(...[...c].map((l) => 0x1f1e6 + l.charCodeAt(0) - 65)) : "🏳️");

  const icono = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const ICONO = {
    dia: icono('<rect x="4" y="5.5" width="16" height="14.5" rx="2"/><path d="M8 3.5v4M16 3.5v4M4 10h16"/>'),
    hora: icono('<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>'),
    corazon: icono('<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/>'),
  };
  const SECCIONES = [
    [/^\/$/, "Hoy"], [/^\/dia\//, "Días del archivo"], [/^\/especies\/?$/, "Lista de especies"], [/^\/especie\//, "Fichas de especie"],
    [/^\/archivo\//, "Archivo"], [/^\/mapa\//, "Mapa"], [/^\/sonda\//, "Sonda"], [/^\/acerca\//, "Cómo funciona"],
    [/^\/resumen\//, "Resumen anual"],
  ];
  const BOTONES = { cabecera: "Corazón de arriba", pie: "Botón del pie", acerca: "Cómo funciona", resumen: "Resumen anual", otro: "Otro" };
  const NIVELES = { "muy-rara": "Muy rara", rara: "Rara", "poco-comun": "Poco común", comun: "Común", "muy-comun": "Muy común" };
  // de dónde llegó cada visita (app.js: el ?ref= del enlace o el sitio anterior)
  const ORIGENES = { directo: "Directo", interno: "Mismo sitio", otro: "Otros sitios", facebook: "Facebook",
    instagram: "Instagram", whatsapp: "WhatsApp", x: "X (Twitter)", linkedin: "LinkedIn", google: "Google", bing: "Bing",
    duckduckgo: "DuckDuckGo", tiktok: "TikTok", youtube: "YouTube", reddit: "Reddit sin código", inaturalist: "iNaturalist",
    ebird: "eBird", selvinmejia: "selvinmejia.com" };
  const SUBS = { guatemala: "Guatemala", dataisbeautiful: "dataisbeautiful", sideproject: "SideProject", iib: "InternetIsBeautiful",
    birdnet: "BirdNET_Analyzer" };
  const origen = (k) => {
    if (!k) return ORIGENES.directo;
    const rd = /^rd-(.+)$/.exec(k);
    return rd ? `r/${SUBS[rd[1]] || rd[1]}` : ORIGENES[k] || k;
  };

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
      const anchoTip = tip.offsetWidth;
      tip.style.left = `${Math.min(Math.max(x * escala, anchoTip / 2 + 2), marco.clientWidth - anchoTip / 2 - 2)}px`;
      tip.style.top = `${top * escala - 8}px`;
      $$(".pn-col", svg).forEach((c) => c.classList.toggle("pn-tenue", c.dataset.i !== String(i)));
    };
    const ocultar = () => { tip.hidden = true; $$(".pn-col", svg).forEach((c) => c.classList.remove("pn-tenue")); };
    svg.addEventListener("pointerover", (ev) => { const r = ev.target.closest(".pn-toque"); if (r) mostrar(Number(r.dataset.i)); });
    svg.addEventListener("pointerleave", ocultar);
  };

  // línea mínima para las tarjetas de arriba (sin ejes: solo la forma de los días)
  const chispa = (valores) => {
    if (valores.length < 2 || !valores.some((v) => v > 0)) return "";
    const W = 120, H = 30, max = Math.max(...valores, 1);
    const pts = valores.map((v, i) => [(i / (valores.length - 1)) * W, H - 2 - (v / max) * (H - 4)]);
    const linea = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join("");
    return `<svg class="pn-chispa" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">
      <path class="pn-chispa-area" d="${linea}L${W},${H}L0,${H}Z"/><path class="pn-chispa-linea" d="${linea}"/></svg>`;
  };

  // el plumaje: una pluma por especie de la estación, ordenadas por rareza; el largo son los días que se escuchó
  const RAREZAS = ["muy-comun", "comun", "poco-comun", "rara", "muy-rara"];
  const plumaje = (ds) => {
    const veces = {};
    ds.forEach((d) => d.s.forEach((i) => { veces[i] = (veces[i] || 0) + 1; }));
    const lista = estacion.especies.map((a, i) => ({ a, v: veces[i] || 0, k: Math.max(0, RAREZAS.indexOf(a.k)) })).sort((x, y) => x.k - y.k || y.v - x.v);
    const max = Math.max(1, ...lista.map((x) => x.v)), paso = 360 / lista.length;
    const [lado, borde] = [39, 104].map((r) => ((Math.PI * r) / lista.length).toFixed(2));  // cada pluma se toca en toda su cuña
    const plumas = lista.map(({ a, v, k }, i) => {
      const r0 = 39, r1 = v ? 52 + 50 * Math.sqrt(v / max) : 45, w = Math.min(7, ((Math.PI * r1) / lista.length) * 0.86), m = r0 + (r1 - r0) * 0.68;
      return `<a href="/especie/${esc(a.s)}/" target="_blank" rel="noopener" data-i="${estacion.especies.indexOf(a)}" data-v="${v}" class="pn-pluma pn-r${k}${v ? "" : " pn-muda"}" aria-label="${esc(a.n)}: ${plural(v, "día", "días")}">
        <g transform="rotate(${(i * paso).toFixed(2)})"><path d="M0,${-r0}C${w.toFixed(2)},${-(r0 + 4)} ${w.toFixed(2)},${(-m).toFixed(2)} 0,${(-r1).toFixed(2)}C${(-w).toFixed(2)},${(-m).toFixed(2)} ${(-w).toFixed(2)},${-(r0 + 4)} 0,${-r0}Z"/><path class="pn-raquis" d="M0,${-r0}V${(-(r1 - 3)).toFixed(2)}"/><path class="pn-toca" d="M${-lado},${-r0}L${-borde},-104H${borde}L${lado},${-r0}Z"/></g></a>`;
    }).join("");
    const oidas = lista.filter((x) => x.v).length;
    return `<div class="pn-plumaje"><div class="pn-abanico"><svg viewBox="-106 -106 212 212" role="group" aria-label="Plumaje: ${oidas} de ${lista.length} especies escuchadas en el periodo">${plumas}</svg>
        <div class="pn-centro"><b>${n(oidas)}</b><span>de ${n(lista.length)} especies</span></div></div>
      <ul class="pn-rarezas">${RAREZAS.map((k, i) => { const g = lista.filter((x) => x.k === i);
        return g.length ? `<li class="pn-r${i}"><i></i>${NIVELES[k]}<small>${n(g.filter((x) => x.v).length)} de ${n(g.length)}</small></li>` : ""; }).join("")}</ul></div>`;
  };
  // al pasar por una pluma, el ave aparece al centro
  const avivarPlumaje = (c) => {
    const svg = $(".pn-abanico svg", c), centro = $(".pn-centro", c), base = centro.innerHTML;
    const ver = (ev) => {
      const p = ev.target.closest?.("[data-i]");
      if (!p) { centro.innerHTML = base; return; }
      const a = estacion.especies[p.dataset.i], v = Number(p.dataset.v);
      centro.innerHTML = `${foto(a, "pn-centro-foto")}<strong>${esc(a.n)}</strong><span>${v ? plural(v, "día", "días") : "sin escuchar"}</span>`;
    };
    svg.addEventListener("pointerover", ver);
    // con el dedo, el primer toque muestra el ave al centro y el segundo abre su ficha
    let vista = null;
    svg.addEventListener("click", (ev) => {
      const p = ev.target.closest?.("[data-i]");
      if (p && ev.pointerType === "touch" && vista !== p) { ev.preventDefault(); ver(ev); vista = p; }
    });
    svg.addEventListener("focusin", ver);
    svg.addEventListener("pointerleave", (ev) => { if (ev.pointerType !== "touch") centro.innerHTML = base; });
    svg.addEventListener("focusout", () => { centro.innerHTML = base; });
  };

  const tile = (etiqueta, valor, sub = "", delta = "", serie = []) =>
    `<div class="pn-kpi"><p class="pn-kpi-et">${etiqueta}</p><p class="pn-kpi-n">${valor}</p>${delta}${sub ? `<p class="pn-kpi-sub">${sub}</p>` : ""}${chispa(serie)}</div>`;
  const cambio = (ahora, antes) => {
    if (!antes) return "";  // sin nada con qué comparar, no se dice nada
    const d = Math.round(((ahora - antes) / antes) * 100);
    const flecha = d > 0 ? "▲" : d < 0 ? "▼" : "＝";
    return `<p class="pn-delta ${d > 0 ? "pn-sube" : d < 0 ? "pn-baja" : ""}"><span aria-hidden="true">${flecha}</span> ${d > 0 ? "+" : ""}${d} % <span>vs. periodo anterior</span></p>`;
  };
  // el pulgar de «Me gusta», igual que en el sitio
  const PULGAR = '<svg class="pn-pulgar" viewBox="0 0 24 24" aria-hidden="true" fill="currentColor" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round">'
    + '<path d="M7 10.5V20H4.5a1 1 0 0 1-1-1v-7.5a1 1 0 0 1 1-1z"/><path d="M7 10.5 10.6 3.6a2.2 2.2 0 0 1 3.4 2.2l-.7 3.9h5.3a2 2 0 0 1 2 2.4l-1.3 6.2A2.2 2.2 0 0 1 17.1 20H7z"/></svg>';
  const caja = (clave) => $(`[data-caja="${clave}"] .pn-cuerpo`, raiz);
  // ¿sigue en el diario? (si no se pudo leer datos/panel.json, no se sabe: se muestra)
  const enDiario = (slug) => !estacion || Boolean(estacion.porSlug?.[slug]);
  const ave = (slug) => estacion?.porSlug?.[slug] || { s: slug, n: slug.replace(/-/g, " ").replace(/^./, (c) => c.toUpperCase()), f: null };
  const foto = (a, clase = "pn-foto") =>
    a.f ? `<img class="${clase}${a.v ? " vertical" : ""}" src="/${esc(a.f)}" alt="" loading="lazy">` : `<span class="${clase} pn-sin-foto" aria-hidden="true"></span>`;

  // ---------- cada parte del panel
  const pintar = (r) => {
    ultimo = r;
    const T = r.totales || {}, A = r.anteriores || {};
    const visitas = T.visita || 0, paginas = T.pagina || 0, cantos = T.escuchar || 0, abrieron = T.apoyo_ver || 0, paypal = T.apoyo_clic || 0;
    const hayAntes = Object.values(A).some((v) => v > 0);
    // «Me gusta» de las fichas: del periodo y de siempre, por especie (solo las que siguen en el diario)
    const gustos = Object.fromEntries((r.megusta || []).map((x) => [x.k, x.n]));
    const gustosSiempre = Object.fromEntries((r.megusta_siempre || []).map((x) => [x.k, x.n]));
    const megustaPeriodo = Object.values(gustos).reduce((a, b) => a + b, 0);
    const megustaSiempre = Object.values(gustosSiempre).reduce((a, b) => a + b, 0);
    $(".pn-periodo", raiz).textContent = `Del ${fecha(r.desde, { day: "numeric", month: "long" })} al ${fecha(r.hasta, { day: "numeric", month: "long", year: "numeric" })} · hora de Guatemala`
      + (hayAntes ? "" : " · aún no hay un periodo anterior para comparar");
    const aviso = $(".pn-aviso", raiz);
    aviso.hidden = paginas > 0;
    aviso.textContent = "Todavía no hay visitas en este periodo. El conteo empezó con esta versión del sitio: vuelve en unas horas.";

    // los días del periodo, con ceros donde no hubo nada
    const porDia = Object.fromEntries((r.por_dia || []).map((d) => [d.dia, d]));
    const serie = [];
    for (let f = r.desde; f <= r.hasta; f = sumarDia(f, 1)) serie.push({ f, ...(porDia[f] || {}) });
    const col = (k) => serie.map((d) => d[k] || 0);

    $(".pn-cifras", raiz).innerHTML = [
      tile("Visitas", n(visitas), "", cambio(visitas, A.visita), col("visitas")),
      tile("Páginas vistas", n(paginas), visitas ? `${(paginas / visitas).toFixed(1)} por visita` : "", cambio(paginas, A.pagina), col("paginas")),
      tile("Cantos escuchados", n(cantos), visitas ? `${(cantos / visitas).toFixed(1)} por visita` : "", cambio(cantos, A.escuchar), col("cantos")),
      tile("Abrieron «Apoyar»", n(abrieron), visitas ? `${pct(abrieron, visitas)} % de las visitas` : "", cambio(abrieron, A.apoyo_ver), col("apoyos")),
      tile("Fueron a PayPal", n(paypal), abrieron ? `${pct(paypal, abrieron)} % de los que abrieron` : "", cambio(paypal, A.apoyo_clic), col("paypal")),
      tile(`${PULGAR}«Me gusta»`, n(megustaPeriodo), `${n(megustaSiempre)} desde siempre`, cambio(megustaPeriodo, r.megusta_antes), []),
    ].join("");

    // visitas por día (por semana si es un año)
    const semanal = r.dias > 90;
    const grupos = [];
    serie.forEach((d, i) => {
      if (!semanal || i % 7 === 0) grupos.push({ f: d.f, visitas: 0, paginas: 0, cantos: 0 });
      const g = grupos[grupos.length - 1];
      g.visitas += d.visitas || 0; g.paginas += d.paginas || 0; g.cantos += d.cantos || 0;
    });
    const cadaCuanto = Math.ceil(grupos.length / 7);
    const cajaDias = caja("dias");
    $(".pn-dias-tabla", raiz).innerHTML = `<details class="pn-tabla-ver"><summary>Ver estas cifras en una tabla</summary>
      <table class="pn-tabla"><thead><tr><th>${semanal ? "Semana del" : "Día"}</th><th>Visitas</th><th>Páginas</th><th>Cantos</th></tr></thead>
      <tbody>${grupos.slice().reverse().map((g) => `<tr><td>${fecha(g.f, { weekday: "short", day: "numeric", month: "short" })}</td><td>${n(g.visitas)}</td><td>${n(g.paginas)}</td><td>${n(g.cantos)}</td></tr>`).join("")}</tbody></table></details>`;
    const porFechas = (donde, campo) => columnas(donde, grupos.map((g, i) => ({
      v: g[campo],
      etiqueta: i % cadaCuanto === 0 ? fecha(g.f) : "",
      tip: `<strong>${semanal ? `Semana del ${fecha(g.f)}` : fecha(g.f, { weekday: "short", day: "numeric", month: "short" })}</strong>
        ${plural(g.visitas, "visita", "visitas")}<br>${plural(g.paginas, "página", "páginas")} · ${plural(g.cantos, "canto", "cantos")}`,
    })));
    porFechas(cajaDias, "visitas");
    porFechas(caja("cantosdia"), "cantos");

    // qué ven, por sección (y las fichas de especie, para la tabla de aves)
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

    // las aves que más interesan: fichas + cantos (de la estación y de referencia). Solo las que siguen en el diario: las
    // que se retiraron (p. ej. una "muy rara" sin pruebas suficientes) ya no tienen ficha y no se muestran.
    const aves = {};
    const de = (s) => (aves[s] ||= { s, fichas: 0, propia: 0, ref: 0 });
    Object.entries(fichas).forEach(([s, v]) => { de(s).fichas += v; });
    Object.keys(gustos).forEach((s) => de(s));
    for (const c of r.cantos || []) {
      const [s, cual] = String(c.k || "").split("|");
      if (s) de(s)[cual === "ref" ? "ref" : "propia"] += c.n;
    }
    const filas = Object.values(aves).filter((x) => enDiario(x.s)).map((x) => ({ ...x, gusta: gustos[x.s] || 0, total: x.fichas + x.propia + x.ref + (gustos[x.s] || 0) }))
      .sort((a, b) => b.total - a.total).slice(0, 12);
    caja("aves").innerHTML = filas.length ? `<table class="pn-tabla pn-aves"><thead><tr><th>Ave</th><th>Fichas</th><th>Cantos de la estación</th><th>Cantos de referencia</th><th>«Me gusta»</th><th>Días escuchada</th></tr></thead><tbody>${
      filas.map((x) => { const a = ave(x.s);
        return `<tr><td><a href="/especie/${esc(x.s)}/">${foto(a)}<span><b>${esc(a.n)}</b><small>${NIVELES[a.k] || ""}</small></span></a></td>
        <td>${n(x.fichas)}</td><td>${n(x.propia)}</td><td>${n(x.ref)}</td><td>${x.gusta ? `<span class="pn-gusta">${PULGAR}${n(x.gusta)}</span>` : "—"}</td><td>${a.d != null ? n(a.d) : "—"}</td></tr>`; }).join("")
    }</tbody></table>` : `<p class="pn-vacio">Cuando alguien abra una ficha o escuche un canto, aparecerá aquí.</p>`;

    // las aves con más «Me gusta»: del periodo y de siempre
    const rankingGustos = (m) => Object.entries(m).filter(([s]) => enDiario(s)).sort((a, b) => b[1] - a[1]).slice(0, 10)
      .map(([s, v]) => ({ k: ave(s).n, n: v }));
    caja("megusta").innerHTML = `<div class="pn-dos"><div><h3>En el periodo</h3>${barras(rankingGustos(gustos), { vacio: "Nadie ha dado «Me gusta» en este periodo." })}</div>
      <div><h3>Desde siempre</h3>${barras(rankingGustos(gustosSiempre), { vacio: "Todavía nadie ha dado «Me gusta»." })}</div></div>`;

    // apoyo: embudo, qué botón y qué monto
    const embudo = [{ k: "Visitas", n: visitas }, { k: "Abrieron «Apoyar»", n: abrieron }, { k: "Fueron a PayPal", n: paypal }];
    const montos = (r.apoyo_montos || []).map((x) => ({ k: x.k === "otro" ? "Otro monto" : `$${x.k}`, n: x.n }));
    caja("apoyo").innerHTML = barras(embudo, { total: visitas });
    caja("botones").innerHTML = barras((r.apoyo_botones || []).map((x) => ({ k: BOTONES[x.k] || x.k, n: x.n })), { vacio: "Nadie la ha abierto todavía." });
    caja("montos").innerHTML = barras(montos, { vacio: "Nadie ha ido a PayPal todavía." });
    caja("compartir").innerHTML = barras(Object.entries((r.compartidos || []).reduce((a, x) => {
        const m = /^\/especie\/([^/]+)/.exec(x.k || "");
        if (m && !enDiario(m[1])) return a;  // fichas que ya no existen
        const k = m ? ave(m[1]).n : (SECCIONES.find(([re]) => re.test(x.k || "/")) || [null, "Otras"])[1];
        a[k] = (a[k] || 0) + x.n;
        return a;
      }, {})).map(([k, v]) => ({ k, n: v })).sort((a, b) => b.n - a.n).slice(0, 8), { vacio: "Nadie ha compartido todavía." });

    // a qué hora entran
    const porHora = Array(24).fill(0);
    (r.horas || []).forEach((x) => { if (x.k >= 0 && x.k < 24) porHora[x.k] = x.n; });
    columnas(caja("horas"), porHora.map((v, h) => ({ v, etiqueta: h % 6 === 0 ? hora12(h) : "", tip: `<strong>${hora12(h)}–${hora12((h + 1) % 24)}</strong>${plural(v, "visita", "visitas")}` })), { alto: 190 });

    // mapa y filtros
    caja("zonas").innerHTML = barras((r.zonas || []).map((x) => ({ k: x.k || "Zona sin nombre", n: x.n })), { vacio: "Nadie ha abierto una zona todavía." });
    caja("filtros").innerHTML = barras((r.filtros || []).map((x) => ({ k: NIVELES[x.k] || x.k, n: x.n })), { vacio: "Nadie ha filtrado todavía." });
    caja("paginas").innerHTML = barras(Object.entries((r.paginas || []).reduce((a, p) => {
        const ruta = (p.k || "/").replace(/^\/en(?=\/|$)/, "") || "/";
        const m = /^\/especie\/([^/]+)/.exec(ruta);
        if (m && !enDiario(m[1])) return a;  // fichas que ya no existen
        const k = m ? ave(m[1]).n : ruta === "/" ? "Portada" : (SECCIONES.find(([re]) => re.test(ruta)) || [null, ruta])[1];
        a[k] = (a[k] || 0) + p.n;
        return a;
      }, {})).map(([k, v]) => ({ k, n: v })).sort((a, b) => b.n - a.n).slice(0, 8), { total: paginas, vacio: "Todavía no hay páginas vistas." });

    pintarPublico(r, visitas);
    pintarAlertas();
    fetch("/api/estado", { cache: "no-store" }).then((x) => (x.ok ? x.json() : null)).then((j) => { estadoVivo = j; pintarAlertas(); }).catch(() => {});
    pintarActions(r.actions);
    pintarEstacion(r);
    pintarResumen(r, { visitas, paginas, cantos, abrieron, paypal, filas, porHora, grupos, semanal });
  };

  // de dónde nos visitan: mapa con un punto por país, top 10 con banderas, dispositivo e idioma
  const pintarPublico = async (r, visitas) => {
    const c = caja("publico");
    const lista = (r.paises || []).filter((x) => x.k);
    const top = lista.slice(0, 10);
    const ori = r.origenes || [];
    const deReddit = ori.filter((x) => /^(reddit|rd-)/.test(x.k || "")).reduce((a, x) => a + x.n, 0);
    caja("llegan").innerHTML = `${barras(ori.map((x) => ({ k: origen(x.k), n: x.n })), { total: visitas, vacio: "Todavía no hay visitas en este periodo." })}
      ${deReddit ? `<p class="pn-nota">Reddit en total: ${plural(deReddit, "visita", "visitas")} (${pct(deReddit, visitas)} %).</p>` : ""}`;
    caja("equipo").innerHTML = `<h4>Dispositivo</h4>${barras((r.dispositivos || []).map((x) => ({ k: x.k === "movil" ? "Celular" : "Computadora", n: x.n })), { total: visitas })}
      <h4>Idioma del sitio</h4>${barras((r.idiomas || []).map((x) => ({ k: x.k === "en" ? "Inglés" : "Español", n: x.n })), { total: visitas })}`;
    c.innerHTML = `<div class="pn-mundo-fila"><div><div class="pn-mundo"><div class="pn-mundo-cargando">Cargando el mapa…</div></div><div class="pn-leyenda" aria-hidden="true"></div></div>
      <div class="pn-top"><h3>Top 10 países</h3>${top.length ? `<ol class="pn-barras pn-paises">${top.map((x, i) => `<li title="${esc(pais(x.k))}: ${n(x.n)}">
        <span class="pn-et"><span class="pn-rank">${i + 1}</span><span class="pn-flag">${bandera(x.k)}</span>${esc(pais(x.k))}</span>
        <span class="pn-pista"><i style="width:${Math.max(2, (x.n / top[0].n) * 100).toFixed(1)}%"></i></span><b>${n(x.n)}</b><small>${pct(x.n, visitas)} %</small></li>`).join("")}</ol>`
        : `<p class="pn-vacio">Todavía no hay visitas con país.</p>`}
        ${lista.length > 10 ? `<p class="pn-nota">y ${plural(lista.length - 10, "país más", "países más")}</p>` : ""}</div></div>`;
    try {
      if (!mundo) mundo = await (await fetch("/mundo.svg", { cache: "force-cache" })).text();
    } catch { $(".pn-mundo-cargando", c).textContent = "No pude cargar el mapa."; return; }
    const marco = $(".pn-mundo", c);
    if (!marco) return;  // ya se redibujó con otro periodo
    marco.innerHTML = `${mundo}<div class="pn-tip" hidden></div>`;
    const svg = $("svg", marco);
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", `Mapa de visitas por país: ${top.map((x) => `${pais(x.k)} ${x.n}`).join(", ") || "sin datos"}`);
    const por = Object.fromEntries(lista.map((x) => [x.k, x.n]));
    const max = Math.max(1, ...lista.map((x) => x.n));
    const nivel = (v) => (v ? Math.max(1, Math.ceil((Math.log(1 + v) / Math.log(1 + max)) * 5)) : 0);  // 5 tonos de ámbar
    for (const p of $$("path", svg)) p.setAttribute("class", `pn-m${nivel(por[p.dataset.p] || 0)}`);
    // leyenda: qué visitas junta cada tono (solo los tonos que se usan)
    $(".pn-leyenda", c).innerHTML = lista.length ? [1, 2, 3, 4, 5].map((i) => {
      const g = lista.map((x) => x.n).filter((v) => nivel(v) === i);
      const a = Math.min(...g), b = Math.max(...g);
      return g.length ? `<span><i class="pn-m${i}"></i>${a === b ? n(a) : `${n(a)} a ${n(b)}`}</span>` : "";
    }).join("") + '<span><i class="pn-m0"></i>sin visitas</span>' : "";
    const tip = $(".pn-tip", marco);
    const mostrar = (ev) => {
      const el = ev.target.closest("[data-p]");
      if (!el) { tip.hidden = true; return; }
      const k = el.dataset.p, v = por[k] || 0;
      tip.innerHTML = `<strong>${bandera(k)} ${esc(pais(k))}</strong>${v ? `${plural(v, "visita", "visitas")} · ${pct(v, visitas)} %` : "sin visitas"}`;
      tip.hidden = false;
      const caja_ = marco.getBoundingClientRect();
      tip.style.left = `${Math.min(Math.max(ev.clientX - caja_.left, 70), caja_.width - 70)}px`;
      tip.style.top = `${ev.clientY - caja_.top - 12}px`;
    };
    marco.addEventListener("pointermove", mostrar);
    marco.addEventListener("pointerleave", () => { tip.hidden = true; });
  };

  // minutos de GitHub Actions del mes (los calcula el Worker con la duración de cada corrida)
  const pintarActions = (a) => {
    const c = caja("actions");
    if (!a || a.error) {
      c.innerHTML = `<p class="pn-vacio">No pude consultar GitHub${a?.error ? ` (${esc(a.error)})` : ""}. Se vuelve a intentar al recargar.</p>`;
      return;
    }
    const usados = a.usados || 0, incluidos = a.incluidos || 0, proy = a.proyeccion;
    const completo = a.mes_completo ?? 0;
    const sinTope = !incluidos;  // repo público: GitHub no cobra los minutos
    const estado = sinTope ? ["ok", "✓", "Sin límite: repo público"] : proy == null ? null
      : proy > incluidos ? ["critico", "!", "Este mes no alcanza"]
      : completo > incluidos ? ["critico", "!", "Un mes completo no alcanza"]
      : Math.max(proy, completo) > incluidos * 0.85 ? ["alerta", "!", "Muy justo"] : ["ok", "✓", "Alcanza"];
    const T = a.tipos || {};
    const fila = (k, nombre, detalle) => {
      const x = T[k] || { n: 0, min: 0 };
      return `<tr><td><b>${nombre}</b><small>${detalle}</small></td><td>${x.n ? n(x.n) : "—"}</td><td>${n(x.min)}</td><td>${x.n ? `${Math.round(x.min / x.n)} min` : "—"}</td></tr>`;
    };
    const mes = new Date(`${a.mes}-15T12:00:00Z`).toLocaleDateString("es-GT", { month: "long", timeZone: "UTC" });
    c.innerHTML = `<div class="pn-act-cabeza">
        <div><p class="pn-act-n">${n(usados)} <span>${sinTope ? "min" : `de ${n(incluidos)} min`} usados en ${mes}</span></p>
          <div class="pn-medidor ${estado ? `pn-${estado[0]}` : ""}"${sinTope ? " hidden" : ""}>
            ${proy ? `<u style="width:${Math.min(100, (proy / incluidos) * 100).toFixed(1)}%" title="Proyección al cierre del mes: ~${n(proy)} min"></u>` : ""}
            <i style="width:${Math.min(100, (usados / incluidos) * 100).toFixed(1)}%" title="Usados: ${n(usados)} min"></i></div>
          <p class="pn-medidor-eje"${sinTope ? " hidden" : ""}><span>0</span><span>${proy ? `<i class="pn-clave-usado"></i>usados <i class="pn-clave-proy"></i>proyección del mes` : ""}</span><span>${n(incluidos)}</span></p>
          <p class="pn-act-sub">${proy != null ? `Al ritmo de los últimos días (<b>~${n(a.ritmo_diario)} min al día</b>), este mes cerraría con <b>~${n(proy)} min</b>
            y un mes completo serían <b>~${n(a.mes_completo)} min</b>.` : "Todavía es muy pronto para calcular el ritmo."}
            ${a.en_curso ? ` Hay ${plural(a.en_curso, "corrida", "corridas")} en curso (aún no cuenta).` : ""}</p></div>
        ${estado ? `<p class="pn-estado pn-${estado[0]}"><span aria-hidden="true">${estado[1]}</span>${estado[2]}</p>` : ""}
      </div>
      <table class="pn-tabla pn-act-tabla"><thead><tr><th>Corridas</th><th>Veces</th><th>Minutos</th><th>Promedio</th></tr></thead><tbody>
        ${fila("automatica", "Automáticas", "cada 2 horas")}
        ${fila("boton", "Botón «Escuchar lo de hoy ahora»", "lo que tú pides")}
        ${fila("cambios", "Cambios del sitio", "cuando corres publicar.sh")}
        ${fila("vigilancia", "Vigilancia", "solo cuando hay un problema y una vez al día")}
        ${T.anteriores ? fila("anteriores", "Antes de hacer público el repo", "corridas borradas; minutos del reporte de facturación de GitHub") : ""}
      </tbody></table>
      <h3>Minutos por día</h3><div class="pn-act-g"></div>
      <p class="pn-nota">Cada corrida revisa todo el audio que llegó desde la anterior: tocar el botón no repite trabajo, BirdNET
        tarda lo mismo en total. Lo que suma cada corrida extra es la preparación (instalar BirdNET y publicar el sitio,
        unos 3 a 5 minutos).${sinTope ? " Como el repositorio es público, GitHub no los cobra: esto es solo para ver en qué se van." : " Solo cuenta este repositorio: si otros repos privados tuyos usan Actions, gastan del mismo tope."}</p>`;
    const porDia = Object.fromEntries((a.por_dia || []).map((x) => [x.dia, x.min]));
    const desde = `${a.mes}-01`;
    const hoy = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Guatemala" }).format(new Date());
    const dias_ = [];
    for (let f = desde; f <= hoy && f.startsWith(a.mes); f = sumarDia(f, 1)) dias_.push(f);
    const cada = Math.ceil(dias_.length / 7) || 1;
    columnas($(".pn-act-g", c), dias_.map((f, i) => ({
      v: porDia[f] || 0, etiqueta: i % cada === 0 ? fecha(f) : "",
      tip: `<strong>${fecha(f, { weekday: "short", day: "numeric", month: "short" })}</strong>${n(porDia[f] || 0)} min`,
    })), { alto: 140 });
  };

  // lo que escuchó la estación en esos mismos días (datos/panel.json)
  const pintarEstacion = (r) => {
    const c = caja("estacion");
    if (!estacion) { c.innerHTML = `<p class="pn-vacio">No pude leer los datos de la estación.</p>`; return; }
    const ds = estacion.dias.filter((d) => d.f >= r.desde && d.f <= r.hasta);
    if (!ds.length) { c.innerHTML = `<p class="pn-vacio">La estación no tiene días registrados en este periodo.</p>`; return; }
    const distintas = new Set(ds.flatMap((d) => d.s));
    const nuevas = ds.flatMap((d) => d.n.map((i) => ({ a: estacion.especies[i], f: d.f })));
    const horas = ds.reduce((a, d) => a + d.h, 0), det = ds.reduce((a, d) => a + d.d, 0);
    // una especie sin foto no debería pasar (fotos.py la busca cada noche y GitHub lo avisa), pero si pasa, se ve aquí
    const sinFoto = estacion.especies.filter((a) => !a.f);
    const avisoFoto = sinFoto.length ? `<p class="pn-aviso-foto"><span aria-hidden="true">!</span><span>${sinFoto.length === 1 ? "Una especie sigue" : `${sinFoto.length} especies siguen`}
      sin foto: ${sinFoto.map((a) => `<a href="/especie/${esc(a.s)}/">${esc(a.n)}</a>`).join(", ")}. Se vuelve a buscar cada noche en iNaturalist.</span></p>` : "";
    c.innerHTML = `${avisoFoto}<div class="pn-estacion-fila">${plumaje(ds)}<div class="pn-estacion-datos"><div class="pn-kpis pn-kpis-mini">${[
      tile("Días grabados", n(ds.length)), tile("Horas de audio", n(Math.round(horas))), tile("Especies distintas", n(distintas.size)),
      tile("Detecciones", n(det)), tile("Especies nuevas", n(nuevas.length)),
    ].join("")}</div><h3>Especies por día</h3><div class="pn-esp-g"></div></div></div>${nuevas.length ? `<h3>Nuevas en el periodo</h3><ul class="pn-nuevas">${
      nuevas.map((x) => `<li><a href="/especie/${esc(x.a.s)}/">${foto(x.a)}<span><b>${esc(x.a.n)}</b><small>${fecha(x.f)}</small>${x.a.e ? `<small class="pn-oro">★ La descubrió «${esc(x.a.e)}»</small>` : ""}</span></a></li>`).join("")}</ul>` : ""}`;
    avivarPlumaje(c);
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

  // el resumen: una frase y lo más destacado del periodo, en tarjetas
  const pintarResumen = (r, { visitas, paginas, cantos, abrieron, paypal, filas, porHora, grupos, semanal }) => {
    const caja_ = $(".pn-resumen", raiz);
    if (!visitas) { caja_.hidden = true; return; }
    const periodo = r.dias === 365 ? "el último año" : `los últimos ${r.dias} días`;
    const frase = `En ${periodo}, <b>${plural(visitas, "persona visitó", "personas visitaron")}</b> el diario: vieron ${plural(paginas, "página", "páginas")}`
      + (cantos ? ` y escucharon ${plural(cantos, "canto", "cantos")}.` : ".");
    const tarjetas = [];
    const estrella = filas.find((x) => estacion?.porSlug?.[x.s]);
    if (estrella) {
      const a = ave(estrella.s);
      tarjetas.push(`<a class="pn-dest pn-dest-ave" href="/especie/${esc(a.s)}/">${foto(a, "pn-dest-foto")}<span><small>Ave estrella</small><b>${esc(a.n)}</b>
        <em>${plural(estrella.fichas, "ficha", "fichas")} · ${plural(estrella.propia + estrella.ref, "canto", "cantos")}</em></span></a>`);
    }
    const mejor = grupos.reduce((m, g) => (g.visitas > (m?.visitas || 0) ? g : m), null);
    if (mejor) {
      tarjetas.push(`<div class="pn-dest"><span class="pn-dest-icono">${ICONO.dia}</span><span><small>${semanal ? "Mejor semana" : "Mejor día"}</small>
        <b>${semanal ? `Del ${fecha(mejor.f)}` : fecha(mejor.f, { weekday: "short", day: "numeric", month: "short" })}</b><em>${plural(mejor.visitas, "visita", "visitas")}</em></span></div>`);
    }
    const h = porHora.indexOf(Math.max(...porHora));
    if (porHora[h]) {
      tarjetas.push(`<div class="pn-dest"><span class="pn-dest-icono">${ICONO.hora}</span><span><small>Hora pico</small>
        <b>${hora12(h)}</b><em>hasta las ${hora12((h + 1) % 24)}</em></span></div>`);
    }
    const p = (r.paises || []).find((x) => x.k);
    if (p) {
      tarjetas.push(`<div class="pn-dest"><span class="pn-dest-icono pn-dest-flag" aria-hidden="true">${bandera(p.k)}</span><span><small>Desde dónde</small>
        <b>${esc(pais(p.k))}</b><em>${n(p.n)} de ${plural(visitas, "visita", "visitas")}</em></span></div>`);
    }
    tarjetas.push(`<div class="pn-dest"><span class="pn-dest-icono pn-dest-corazon">${ICONO.corazon}</span><span><small>Apoyo</small>
      <b>${n(abrieron)} de ${n(visitas)}</b>
      <em>${abrieron ? `${abrieron === 1 ? "abrió" : "abrieron"} «Apoyar» · ${n(paypal)} a PayPal` : "nadie abrió «Apoyar» todavía"}</em></span></div>`);
    caja_.innerHTML = `<p class="pn-frase">${frase}</p><div class="pn-destacados">${tarjetas.join("")}</div>`;
    caja_.hidden = false;
  };

  // ---------- estaciones invitadas: crear la invitación, copiar o compartir el enlace, ver cómo va cada una
  const accion = async (cuerpo) => {
    const res = await fetch("/api/panel", { method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ clave: leer(CLAVE), ...cuerpo }), cache: "no-store" });
    const j = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(j.error || `error ${res.status}`);
    return j;
  };
  const MENSAJE = (nombre, enlace) => `¡Hola! Te invito a sumar tu teléfono a la estación de aves (aves.selvinmejia.com) como «${nombre}». `
    + `Abre este enlace en el teléfono que va a escuchar, déjalo conectado al cargador cerca de una ventana y toca «Empezar a escuchar»: ${enlace}`;
  const hace = (min) => (min == null ? null : min < 60 ? `hace ${min} min` : min < 2880 ? `hace ${Math.round(min / 60)} h` : `hace ${Math.round(min / 1440)} días`);

  const mostrarEnlace = (d) => {
    const c = $(".pn-inv-enlace", raiz);
    c.hidden = false;
    $(".pn-inv-titulo", c).textContent = `Enlace de «${d.nombre}»`;
    $("input", c).value = d.enlace;
    c.dataset.nombre = d.nombre;
    $(".pn-inv-wa", c).href = "https://wa.me/?text=" + encodeURIComponent(MENSAJE(d.nombre, d.enlace));
    $(".pn-inv-ok", c).textContent = "";
    c.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };

  // cifras de una invitada (datos/panel.json): especies, días, horas y sus últimos 30 días en una línea
  const resumenInv = (id) => {
    const q = estacion?.invitadas?.[id];
    if (!q) return "";
    const serie = q.dias.map((d) => d[1]);
    const semana = q.dias.slice(-7);
    const dias7 = semana.filter((d) => d[1] > 0).length, h7 = semana.reduce((a, d) => a + d[2], 0);
    return `<div class="pn-inv-cifras"><span><b>${n(q.esp)}</b> especies</span><span><b>${n(q.da)}</b> días con aves</span>
      <span><b>${q.h}</b> h escuchando</span><span><b>${q.desc}</b> descubiertas</span><span><b>${q.logros}</b>/12 logros</span>
      <span class="pn-inv-semana">Últimos 7 días: ${plural(dias7, "día con aves", "días con aves")} · ${h7.toFixed(1)} h</span></div>
      <div class="pn-inv-chispa" title="Especies por día, últimos 30 días">${chispa(serie) || '<span class="pn-nota">Sin aves en los últimos 30 días.</span>'}</div>
      <a class="pn-inv-ver" href="/estacion/${esc(id)}/" target="_blank" rel="noopener">Ver su página ↗</a>`;
  };

  // ---------- alertas: lo que pide atención, arriba de todo
  const pintarAlertas = () => {
    const caja_ = $(".pn-alertas", raiz);
    if (!caja_ || !ultimo) return;
    const al = [];  // [nivel, icono, texto, enlace]
    const r = ultimo;
    const vig = r.vigilancia;
    if (vig && (vig.avisado || vig.pendiente) && !vig.resuelto && vig.motivo) al.push(["rojo", "🚨", `Vigilancia: ${vig.motivo}`, "/sonda/"]);
    const tel = estadoVivo?.telefono;
    if (estadoVivo && estadoVivo.minutos != null && estadoVivo.minutos > 35) al.push(["rojo", "🎙️", `La estación principal no sube audio desde hace ${hace(Math.round(estadoVivo.minutos)).replace("hace ", "")}.`, "/sonda/"]);
    if (tel?.bateria != null && tel.bateria < 25 && tel.estado_bateria !== "CHARGING" && tel.estado_bateria !== "FULL") {
      al.push([tel.bateria < 12 ? "rojo" : "ambar", "🔋", `Batería de la sonda en ${tel.bateria}% y sin cargar${tel.bateria_horas ? ` (le quedan unas ${Math.round(tel.bateria_horas)} h)` : ""}.`, "/sonda/"]);
    }
    if (tel?.temp_cpu != null && tel.temp_cpu >= 70) al.push(["ambar", "🌡️", `El teléfono está caliente: CPU a ${tel.temp_cpu} °C.`, "/sonda/"]);
    if (estacion?.generado) {
      const h = (Date.now() - Date.parse(estacion.generado)) / 36e5;
      if (h > 6) al.push(["rojo", "📰", `El diario no se publica desde hace ${Math.round(h)} h.`, null]);
    }
    for (const f of r.actions?.fallidas || []) {
      if (f.vigilancia) continue;  // «vigilar» falla a propósito para mandar el correo: ya sale arriba
      al.push(["rojo", "⚙️", `Falló la corrida «${f.nombre}» ${hace(Math.round((Date.now() - Date.parse(f.creada)) / 6e4))}.`, f.url]);
    }
    for (const x of (listaEstaciones || []).filter((x) => x.activa && x.minutos != null && x.minutos > 180 && x.minutos < 7 * 1440)) {
      al.push(["ambar", "📵", `«${x.nombre}» no sube audio desde hace ${hace(Math.round(x.minutos)).replace("hace ", "")}.`, `/estacion/${x.id}/`]);
    }
    if (listaSolicitudes.length) al.push(["ambar", "📱", `${plural(listaSolicitudes.length, "teléfono quiere", "teléfonos quieren")} sumarse: ${listaSolicitudes.map((x) => `«${x.nombre}»`).join(", ")}.`, "#solicitudes"]);
    // visitas: un pico de hoy frente a lo normal de los 14 días anteriores
    const pd = (r.por_dia || []).slice().sort((a, b) => (a.dia < b.dia ? -1 : 1));
    const hoyF = r.hasta, hoyV = (pd.find((d) => d.dia === hoyF) || {}).visitas || 0;
    const previos = pd.filter((d) => d.dia < hoyF).slice(-14).map((d) => d.visitas || 0).sort((a, b) => a - b);
    const mediana = previos.length ? previos[Math.floor(previos.length / 2)] : 0;
    if (previos.length >= 5 && hoyV >= Math.max(15, mediana * 3)) al.push(["verde", "📈", `Pico de visitas: ${n(hoyV)} hoy (lo normal es ~${n(mediana)} al día). Mira «De dónde llegan».`, null]);
    const ultimoDia = estacion?.dias?.[estacion.dias.length - 1];
    if (ultimoDia?.n?.length) al.push(["verde", "🐦", `${plural(ultimoDia.n.length, "especie nueva", "especies nuevas")} el ${fecha(ultimoDia.f)}: ${ultimoDia.n.map((i) => estacion.especies[i]).filter(Boolean).map((a) => a.n + (a.e ? ` (★ la descubrió «${a.e}»)` : "")).join(", ")}.`, `/dia/${ultimoDia.f}/`]);
    const orden = { rojo: 0, ambar: 1, verde: 2 };
    al.sort((a, b) => orden[a[0]] - orden[b[0]]);
    const malas = al.filter((a) => a[0] !== "verde").length;
    caja_.hidden = false;
    caja_.className = `pn-alertas ${malas ? "pn-alertas-hay" : "pn-alertas-ok"}`;
    caja_.innerHTML = `<p class="pn-alertas-titulo">${malas ? `${plural(malas, "cosa pide", "cosas piden")} atención` : "✓ Todo en orden: la sonda, el diario y GitHub van bien."}</p>
      ${al.length ? `<ul>${al.map(([nv, ic, txt, url]) => `<li class="pn-al-${nv}"><span aria-hidden="true">${ic}</span><span>${esc(txt)}</span>${url ? `<a href="${esc(url)}"${/^https?:/.test(url) ? ' target="_blank" rel="noopener"' : ""}>Ver →</a>` : ""}</li>`).join("")}</ul>` : ""}`;
  };

  const pintarSolicitudes = () => {
    const caja_ = $(".pn-solicitudes", raiz);
    caja_.hidden = !listaSolicitudes.length;
    $("ul", caja_).innerHTML = listaSolicitudes.map((x) => `<li class="pn-est-alerta"><span class="pn-inv-punto"></span><div class="pn-inv-txt"><b>${esc(x.nombre)}</b>
        <small>${esc(hace(Math.max(0, Math.round((Date.now() - Date.parse(x.creada)) / 6e4))))}</small>
        <p>${x.modelo ? esc(x.modelo) + " · " : ""}<a href="https://www.openstreetmap.org/?mlat=${+x.lat}&amp;mlon=${+x.lon}#map=13/${+x.lat}/${+x.lon}" target="_blank" rel="noopener noreferrer">Ver su zona (~1 km)</a>${x.simulada ? " · ⚠️ ubicación simulada" : ""}</p></div>
        <div class="pn-inv-botones"><button type="button" class="pn-sol-si" data-inv="aprobar" data-id="${esc(x.id)}" data-nombre="${esc(x.nombre)}">Aprobar</button>
        <button type="button" class="pn-inv-peligro" data-inv="rechazar" data-id="${esc(x.id)}" data-nombre="${esc(x.nombre)}">Rechazar</button></div></li>`).join("");
  };

  const pintarEstaciones = (lista, solicitudes) => {
    listaEstaciones = lista;
    listaSolicitudes = solicitudes || [];
    pintarSolicitudes();
    pintarAlertas();
    const ul = $(".pn-inv-lista", raiz);
    const activas = lista.filter((x) => x.activa), bajas = lista.filter((x) => !x.activa);
    const fila = (x) => {
      const min = x.minutos;
      const est = !x.activa ? "baja" : min != null && min <= 25 ? "ok" : min != null && min <= 180 ? "alerta" : "apagada";
      const txtEst = { baja: `dada de baja ${x.baja ? fecha(x.baja.slice(0, 10)) : ""}`, ok: "escuchando", alerta: "sin audio reciente", apagada: min == null ? "todavía no empieza" : "sin audio" }[est];
      const det = x.activa ? [hace(min) ? `último audio ${hace(min)}` : "", x.subidos_hoy ? plural(x.subidos_hoy, "bloque hoy", "bloques hoy") : "",
        x.bateria != null ? `batería ${x.bateria}%${x.cargando ? " cargando" : ""}` : "", `desde ${fecha(x.creada.slice(0, 10))}`].filter(Boolean).join(" · ") : "";
      return `<li class="pn-est-${est}"><span class="pn-inv-punto"></span>${x.foto ? `<img class="pn-inv-foto" src="/foto-estacion/${esc(x.id)}.jpg?v=${esc(x.foto)}" alt="">` : ""}<div class="pn-inv-txt"><b>${x.emoji && !x.foto ? esc(x.emoji) + " " : ""}${esc(x.nombre)}</b> <small>${esc(txtEst)}</small>
        ${x.nombre_anterior ? `<p class="pn-inv-antes">antes «${esc(x.nombre_anterior)}» · cambió su nombre ${x.nombre_cambiado ? fecha(x.nombre_cambiado.slice(0, 10)) : ""}</p>` : ""}
        ${det ? `<p>${esc(det)}</p>` : ""}${x.activa ? resumenInv(x.id) : ""}</div><div class="pn-inv-botones">
        <button type="button" data-inv="enlace" data-id="${esc(x.id)}" data-nombre="${esc(x.nombre)}">${x.activa ? "Enlace nuevo" : "Reactivar"}</button>
        ${x.foto ? `<button type="button" data-inv="quitar_foto" data-id="${esc(x.id)}" data-nombre="${esc(x.nombre)}">Quitar foto</button>` : ""}
        ${x.activa ? `<button type="button" data-inv="baja" data-id="${esc(x.id)}" data-nombre="${esc(x.nombre)}" class="pn-inv-peligro">Dar de baja</button>` : ""}</div></li>`;
    };
    ul.innerHTML = activas.length ? activas.map(fila).join("") : `<li class="pn-vacio">Todavía no hay estaciones invitadas.</li>`;
    const det = $(".pn-inv-bajas", raiz);
    det.hidden = !bajas.length;
    $("summary", det).textContent = `Dadas de baja (${bajas.length})`;
    $("ul", det).innerHTML = bajas.map(fila).join("");
  };
  const cargarEstaciones = async () => {
    try { const r = await accion({ accion: "estaciones" }); pintarEstaciones(r.estaciones || [], r.solicitudes); }
    catch (e) { $(".pn-inv-lista", raiz).innerHTML = `<li class="pn-vacio">No pude leer las estaciones (${esc(e.message)}).</li>`; }
  };

  $(".pn-inv-form", raiz).addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const inp = $("input", ev.currentTarget), b = $("button", ev.currentTarget), msg = $(".pn-inv-error", raiz);
    const nombre = inp.value.trim();
    if (nombre.length < 2) return;
    b.disabled = true; msg.hidden = true;
    try {
      mostrarEnlace(await accion({ accion: "invitar", nombre }));
      inp.value = "";
      cargarEstaciones();
    } catch (e) { msg.textContent = `No se pudo crear: ${e.message}.`; msg.hidden = false; }
    b.disabled = false;
  });
  raiz.addEventListener("click", async (ev) => {
    const b = ev.target.closest("button[data-inv]");
    if (b) {
      const { inv, id, nombre } = b.dataset;
      const pregunta = inv === "baja"
        ? `¿Dar de baja «${nombre}»? Su enlace deja de servir; lo que ya escuchó se queda en el diario.`
        : inv === "aprobar" ? `¿Aprobar «${nombre}»? Su teléfono podrá subir audio al diario.`
        : inv === "rechazar" ? `¿Rechazar «${nombre}»? No podrá sumarse con esa solicitud.`
        : inv === "quitar_foto" ? `¿Quitar la foto de «${nombre}»? Vuelve a salir su emoji.`
        : `¿Crear un enlace nuevo para «${nombre}»? El enlace anterior deja de servir (tendrás que mandarle el nuevo).`;
      if (!confirm(pregunta)) return;
      b.disabled = true;
      try {
        const r = await accion({ accion: inv, id });
        if (inv === "enlace") mostrarEnlace(r);
        cargarEstaciones();
      } catch (e) { alert(`No se pudo: ${e.message}`); b.disabled = false; }
      return;
    }
    const c = $(".pn-inv-enlace", raiz), ok = $(".pn-inv-ok", c);
    if (ev.target.closest(".pn-inv-copiar")) {
      try { await navigator.clipboard.writeText($("input", c).value); ok.textContent = "Enlace copiado."; }
      catch { $("input", c).select(); ok.textContent = "Cópialo con Ctrl/Cmd + C."; }
    } else if (ev.target.closest(".pn-inv-mensaje")) {
      try { await navigator.clipboard.writeText(MENSAJE(c.dataset.nombre, $("input", c).value)); ok.textContent = "Mensaje copiado: pégalo donde quieras."; }
      catch { ok.textContent = "No pude copiar el mensaje."; }
    } else if (ev.target.closest(".pn-inv-compartir")) {
      const texto = MENSAJE(c.dataset.nombre, $("input", c).value);
      if (navigator.share) navigator.share({ text: texto }).catch(() => {});
      else { try { await navigator.clipboard.writeText(texto); ok.textContent = "Este navegador no comparte directo: copié el mensaje."; } catch {} }
    }
  });

  // ---------- sesión: con Google (como PacketLens y selvinmejia.com). Si el Worker aún no tiene Google configurado,
  // la clave de antes.
  let modo = null;  // {google, client_id, email} de /api/sesion
  const leerModo = async () => {
    if (!modo) modo = await fetch("/api/sesion", { cache: "no-store" }).then((r) => (r.ok ? r.json() : { google: false })).catch(() => ({ google: false }));
    return modo;
  };
  const error = (txt) => { const p = $(".pn-error", raiz); p.textContent = txt; p.hidden = !txt; };
  let gsi = null;
  const cargarGoogle = () => gsi || (gsi = new Promise((ok, mal) => {
    const sc = Object.assign(document.createElement("script"), { src: "https://accounts.google.com/gsi/client", async: true });
    sc.onload = ok; sc.onerror = mal;
    document.head.append(sc);
  }));
  const alEntrarConGoogle = async (r) => {
    error("Verificando…");
    try {
      const res = await fetch("/api/sesion", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ credential: r.credential }) });
      const j = await res.json().catch(() => ({}));
      if (res.ok) { modo.email = j.email; error(""); return cargar(); }
      error(res.status === 403 ? `La cuenta ${j.email || ""} no tiene acceso a este panel. Entra con la tuya.` : "No se pudo verificar el inicio de sesión. Intenta otra vez.");
    } catch { error("Sin conexión. Intenta otra vez."); }
  };
  const botonGoogle = async () => {
    const caja = $(".pn-google-boton", raiz);
    const aviso = setTimeout(() => { if (!window.google?.accounts) error("No cargó el botón de Google. Revisa tu conexión o desactiva el bloqueador de anuncios en esta página."); }, 8000);
    try { await cargarGoogle(); } catch { return; }
    clearTimeout(aviso);
    const raizDoc = document.documentElement;
    const oscuro = raizDoc.dataset.tema ? raizDoc.dataset.tema === "oscuro" : matchMedia("(prefers-color-scheme: dark)").matches;
    google.accounts.id.initialize({ client_id: modo.client_id, callback: alEntrarConGoogle, auto_select: false, ux_mode: "popup" });
    caja.innerHTML = "";
    google.accounts.id.renderButton(caja, { type: "standard", theme: oscuro ? "filled_black" : "outline", size: "large",
      text: "signin_with", shape: "pill", locale: "es", width: 280 });
  };
  const mostrarEntrada = (txt = "") => {
    tablero.hidden = true; entrar.hidden = false; error(txt);
    const g = !!modo?.google;
    $(".pn-google", raiz).hidden = !g; $(".pn-con-google", raiz).hidden = !g;
    $(".pn-form", raiz).hidden = g; $(".pn-con-clave", raiz).hidden = g;
    if (g) botonGoogle(); else $("input", entrar).focus();
  };
  const cargar = async () => {
    await leerModo();
    if (modo.google) guardar(CLAVE, "");  // la clave vieja ya no sirve
    if (modo.google ? !modo.email : !leer(CLAVE)) return mostrarEntrada();
    raiz.classList.add("pn-cargando");
    $$(".pn-rangos button", raiz).forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.dias) === dias)));
    try {
      const [res] = await Promise.all([
        fetch("/api/panel", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ clave: leer(CLAVE), dias }), cache: "no-store" }),
        estacion ? null : fetch("/datos/panel.json", { cache: "no-store" }).then((x) => (x.ok ? x.json() : null)).then((j) => {
          if (j) { estacion = j; estacion.porSlug = Object.fromEntries(j.especies.map((a) => [a.s, a])); }
        }).catch(() => {}),
      ]);
      const r = await res.json().catch(() => ({}));
      if (res.status === 401 && r.google) { modo.email = null; return mostrarEntrada("Tu sesión venció. Entra otra vez."); }
      if (res.status === 401) { guardar(CLAVE, ""); return mostrarEntrada("Esa clave no es."); }
      if (!res.ok) return mostrarEntrada(r.error ? `No se pudo abrir el panel: ${r.error}.` : `No se pudo abrir el panel (error ${res.status}).`);
      entrar.hidden = true;
      tablero.hidden = false;
      // Un solo encabezado: «Ver el sitio» y el modo claro u oscuro pasan al banner del panel
      const ajustes = document.querySelector(".cabecera-panel .ajustes");
      if (ajustes) { $(".pn-sesion", raiz).append(...ajustes.children); document.querySelector(".cabecera-panel").remove(); }
      const quien = $(".pn-quien", raiz);
      quien.textContent = modo.email || ""; quien.hidden = !modo.email;
      $(".pn-salir-todo", raiz).hidden = !modo.email;
      // quien entra al panel es el autor: sus visitas no se cuentan (se puede cambiar abajo)
      if (!leer("aves-no-contar")) guardar("aves-no-contar", "1");
      $(".pn-nocontar input", raiz).checked = leer("aves-no-contar") === "1";
      pintar(r);
      cargarEstaciones();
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
  $(".pn-salir-todo", raiz).addEventListener("click", async () => {
    if (!confirm("¿Cerrar la sesión del panel en todos tus dispositivos? Tendrás que entrar otra vez con Google en cada uno.")) return;
    await fetch("/api/sesion?todas=1", { method: "DELETE" }).catch(() => {});
    modo.email = null;
    try { google.accounts.id.disableAutoSelect(); } catch {}
    mostrarEntrada("Cerraste la sesión en todos tus dispositivos.");
  });
  $(".pn-salir:not(.pn-salir-todo)", raiz).addEventListener("click", async () => {
    guardar(CLAVE, ""); $("input", entrar).value = "";
    if (modo?.google) {
      await fetch("/api/sesion", { method: "DELETE" }).catch(() => {});
      modo.email = null;
      try { google.accounts.id.disableAutoSelect(); } catch {}
    }
    mostrarEntrada();
  });
  $(".pn-rangos", raiz).addEventListener("click", (ev) => {
    const b = ev.target.closest("button[data-dias]");
    if (!b || Number(b.dataset.dias) === dias) return;
    dias = Number(b.dataset.dias);
    guardar("aves-panel-dias", String(dias));
    cargar();
  });
  // los enlaces al sitio (las fichas de las aves) abren en otra pestaña: el panel no se deja
  raiz.addEventListener("click", (ev) => {
    const a = ev.target.closest('a[href^="/"]');
    if (a && !a.target) { a.target = "_blank"; a.rel = "noopener"; }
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
