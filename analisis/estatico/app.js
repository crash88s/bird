// Diario de Aves: reproductor de cantos, tooltip de la gráfica y estado de la estación.

(() => {
  // ---------- idioma de la página (el sitio existe en / y en /en/)
  const EN = document.documentElement.lang === "en";
  const L = (es, en) => (EN ? en : es);
  const LOCAL = L("es-GT", "en-US");

  // ---------- conteo anónimo para el panel del autor (visitas, páginas, cantos, clics en Apoyar):
  // sin cookies, sin IP, sin nada que identifique a nadie. Si el navegador pide no rastrear, no se cuenta nada,
  // y tampoco las visitas del autor (el panel lo marca en su navegador).
  const local = /^(localhost|127\.0\.0\.1)$/.test(location.hostname);
  const marca = (k) => { try { return localStorage.getItem(k) === "1"; } catch { return false; } };
  const NO_CONTAR = navigator.globalPrivacyControl === true || navigator.doNotTrack === "1" || window.doNotTrack === "1"
    || location.pathname.startsWith("/panel") || marca("aves-no-contar") || (local && !marca("aves-contar"));
  const evento = (t, d = "", extra = {}) => {
    if (NO_CONTAR) return;
    try {
      const body = JSON.stringify({ t, d, i: EN ? "en" : "es", ...extra });
      if (navigator.sendBeacon) navigator.sendBeacon("/api/evento", new Blob([body], { type: "text/plain" }));
      else fetch("/api/evento", { method: "POST", body, keepalive: true }).catch(() => {});
    } catch {}
  };
  window.avesEvento = evento;
  // de dónde llegó la visita: ?ref=whatsapp en el enlace, o la página anterior (Facebook, Google, WhatsApp…)
  const origenVisita = () => {
    let r = "";
    try {
      const q = new URLSearchParams(location.search);
      r = (q.get("ref") || q.get("utm_source") || "").toLowerCase();
      if (r) {
        ["ref", "utm_source", "utm_medium", "utm_campaign"].forEach((k) => q.delete(k));
        history.replaceState(null, "", `${location.pathname}${q.toString() ? `?${q}` : ""}${location.hash}`);
      }
      if (!r && document.referrer) r = new URL(document.referrer).hostname.toLowerCase();
    } catch {}
    if (!r) return "directo";
    const M = [[/facebook|^fb$|(^|\.)fb\./, "facebook"], [/instagram/, "instagram"], [/whatsapp|wa\.me/, "whatsapp"],
      [/twitter|^x$|(^|\.)x\.com$|(^|\.)t\.co$/, "x"], [/linkedin|lnkd/, "linkedin"], [/google/, "google"], [/bing/, "bing"],
      [/duckduckgo/, "duckduckgo"], [/tiktok/, "tiktok"], [/youtube|youtu\.be/, "youtube"], [/reddit/, "reddit"],
      [/inaturalist/, "inaturalist"], [/ebird/, "ebird"], [/aves\.selvinmejia\.com$/, "interno"], [/selvinmejia\.com$/, "selvinmejia"]];
    for (const [re, k] of M) if (re.test(r)) return k;
    // un ?ref= propio (correo, qr, grupo…) se guarda tal cual; un sitio desconocido cuenta como "otro"
    return /^[a-z0-9-]{2,20}$/.test(r) && !r.includes(".") ? r : "otro";
  };
  // página que no existe: se cuenta como /404 (no como la ruta pedida) y, si era una ficha de especie, se explica
  const es404 = Boolean(document.querySelector("[data-no-encontrado]"));
  if (es404) {  // la ruta que se pidió, en la «terminal» del 404 (como texto, nunca como HTML)
    const ruta = document.querySelector(".nf-ruta");
    if (ruta) { let r = location.pathname; try { r = decodeURIComponent(r); } catch {} ruta.textContent = r.slice(0, 80) || "/"; }
  }
  if (es404 && /^(\/en)?\/especie\//.test(location.pathname)) {
    const retirada = document.querySelector(".ficha-retirada");
    if (retirada) { retirada.hidden = false; retirada.previousElementSibling.hidden = true; }
  }
  // la sección actual a la vista en el menú del celular (que se desliza de lado)
  {
    const enMenu = document.querySelector(".nav-principal [aria-current]");
    const menu = enMenu?.parentElement;
    if (menu && menu.scrollWidth > menu.clientWidth) {
      const x = enMenu.getBoundingClientRect().left - menu.getBoundingClientRect().left + menu.scrollLeft;
      menu.scrollLeft = x - (menu.clientWidth - enMenu.offsetWidth) / 2;
    }
  }
  {
    const ruta = es404 ? "/404" : location.pathname.replace(/^\/en(\/|$)/, "/");
    let nueva = true;
    try { nueva = !sessionStorage.getItem("aves.v"); sessionStorage.setItem("aves.v", "1"); } catch {}
    if (nueva) evento("visita", ruta, { o: origenVisita() });
    evento("pagina", ruta);
  }

  // ---------- apariencia: un interruptor claro/oscuro, como el del idioma (se recuerda en este navegador).
  // Mientras no se toque, sigue lo que diga el teléfono o la compu.
  const TEMA = "aves-tema";
  const raiz = document.documentElement;
  const sistemaOscuro = matchMedia("(prefers-color-scheme: dark)");
  const oscuroAhora = () => (raiz.dataset.tema ? raiz.dataset.tema === "oscuro" : sistemaOscuro.matches);
  const pintarTema = () => {
    const oscuro = oscuroAhora();
    const boton = document.querySelector(".tema-boton");
    if (boton) {
      boton.dataset.actual = oscuro ? "oscuro" : "claro";
      const txt = oscuro ? L("Cambiar a modo claro", "Switch to light mode") : L("Cambiar a modo oscuro", "Switch to dark mode");
      boton.title = txt;
      boton.setAttribute("aria-label", txt);
    }
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", oscuro ? "#141812" : "#f6f1e7");
    document.dispatchEvent(new CustomEvent("aves:tema"));
  };
  document.querySelector(".tema-boton")?.addEventListener("click", () => {
    const v = oscuroAhora() ? "claro" : "oscuro";
    raiz.dataset.tema = v;
    try { localStorage.setItem(TEMA, v); } catch {}
    pintarTema();
  });
  sistemaOscuro.addEventListener("change", () => { if (!raiz.dataset.tema) pintarTema(); });
  pintarTema();
  // el idioma elegido se recuerda para la próxima visita a la portada
  document.querySelector(".idioma")?.addEventListener("click", (ev) => {
    try { localStorage.setItem("aves-idioma", ev.currentTarget.hreflang); } catch {}
  });

  // ---------- reproductor: un solo <audio> para toda la página
  // Lo usan los botones "Escuchar…"/"Así suena" (.sonar) y los espectrogramas (.espectro);
  // todo lo que tenga el mismo data-src se marca como sonando y muestra el avance.
  const audio = new Audio();
  audio.preload = "none";
  let actual = null;
  let cuadro = 0;
  const conSrc = (s) => [...document.querySelectorAll("[data-src]")].filter((el) => el.dataset.src === s);
  const marcar = (s, on) => conSrc(s).forEach((el) => el.classList.toggle("sonando", on));
  const pintar = () => {
    if (actual && audio.duration) conSrc(actual).forEach((el) => el.style.setProperty("--p", audio.currentTime / audio.duration));
    if (actual && !audio.paused) cuadro = requestAnimationFrame(pintar);
  };
  const detener = () => {
    cancelAnimationFrame(cuadro);
    if (actual) {
      marcar(actual, false);
      conSrc(actual).forEach((el) => el.style.setProperty("--p", 0));
    }
    actual = null;
  };
  const tocar = (s, desde = 0) => {
    if (actual !== s) {
      detener();
      actual = s;
      audio.src = s;
    }
    audio.addEventListener("loadedmetadata", () => { if (desde) audio.currentTime = desde * audio.duration; }, { once: true });
    if (desde && audio.duration) audio.currentTime = desde * audio.duration;
    audio.play().then(() => {
      marcar(s, true);
      pintar();
    }).catch(() => detener());
  };

  document.addEventListener("click", (ev) => {
    const el = ev.target.closest(".sonar, .espectro");
    if (!el || ev.target.closest("a")) return;
    const s = el.dataset.src;
    const img = ev.target.closest(".espectro img");
    const fraccion = () => {
      const r = img.getBoundingClientRect();
      return Math.max(0, (ev.clientX - r.left) / r.width);
    };
    if (img && actual === s && !audio.paused) {
      audio.currentTime = fraccion() * audio.duration;
      return;
    }
    if (actual === s && !audio.paused) {
      audio.pause();
      marcar(s, false);
      return;
    }
    if (actual !== s) evento("escuchar", `${s.split("/").pop().replace(/\.mp3$/, "")}|${el.classList.contains("referencia") ? "ref" : "propia"}`);
    tocar(s, img ? Math.max(0, fraccion() - 0.02) : 0);
  });
  audio.addEventListener("ended", detener);

  // ---------- gráficas por hora: al pasar (o tocar) una columna, la barra se ilumina, la foto del ave crece y
  // aparece una tarjeta clara pegada a la columna: la hora, cuántas detecciones, quiénes (con su foto) y el clima
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.setAttribute("role", "tooltip");
  tip.hidden = true;
  document.body.append(tip);
  const escapar = (x) => String(x).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const contenidoTip = (z) => {
    let d = null;
    try { d = z.dataset.tarjeta ? JSON.parse(z.dataset.tarjeta) : null; } catch {}
    if (!d) {  // las otras gráficas: "8:00–9:00 · 7 detecciones (12%)" → título y detalle
      const [titulo, ...resto] = (z.dataset.info || "").split(" · ");
      return `<p class="tip-cab"><strong>${escapar(titulo)}</strong></p>${resto.length ? `<p class="tip-nota">${escapar(resto.join(" · "))}</p>` : ""}`;
    }
    let html = `<p class="tip-cab"><strong>${escapar(d.t)}</strong>${d.n ? `<span>${escapar(d.n)}</span>` : ""}</p>`;
    if (d.aves) {
      html += `<ul class="tip-aves">${d.aves.map(([nombre, n, foto, vertical]) =>
        `<li>${foto ? `<img src="${escapar(foto)}" alt=""${vertical ? ' class="vertical"' : ""}>` : '<span class="tip-sin"></span>'}`
        + `<span>${escapar(nombre)}</span><b>${n}</b></li>`).join("")}</ul>`;
      if (d.mas) html += `<p class="tip-nota">${escapar(d.mas)}</p>`;
    }
    if (d.nota) html += `<p class="tip-nota">${escapar(d.nota)}</p>`;
    if (d.clima) html += `<p class="tip-clima">${escapar(d.clima)}</p>`;
    return html;
  };
  let svgActivo = null;
  const apagar = () => {
    tip.hidden = true;
    if (svgActivo) { svgActivo.classList.remove("con-activa"); svgActivo.querySelectorAll(".activa").forEach((x) => x.classList.remove("activa")); }
    svgActivo = null;
  };
  const prender = (svg, z) => {
    if (svgActivo && svgActivo !== svg) apagar();
    svgActivo = svg;
    svg.classList.add("con-activa");
    svg.querySelectorAll(".activa").forEach((x) => x.classList.remove("activa"));
    const h = z.dataset.h;
    if (h != null) svg.querySelectorAll(`[data-h="${h}"]:not(.zona)`).forEach((x) => x.classList.add("activa"));
    tip.innerHTML = contenidoTip(z);
    tip.hidden = false;
    // anclada arriba de la foto (o de la barra); si no cabe arriba, va abajo
    const ancla = svg.querySelector(`.cara[data-h="${h}"] circle`) || svg.querySelector(`[data-h="${h}"]:not(.zona)`);
    const rz = z.getBoundingClientRect();
    const ra = ancla ? ancla.getBoundingClientRect() : { top: rz.top + rz.height * 0.45, bottom: rz.top + rz.height * 0.45 };
    const cx = rz.left + rz.width / 2;
    const w = tip.offsetWidth, alto = tip.offsetHeight;
    const izq = Math.max(8, Math.min(cx - w / 2, document.documentElement.clientWidth - w - 8));
    const arriba = ra.top - alto - 14 >= 8;
    tip.classList.toggle("abajo", !arriba);
    tip.style.left = `${izq + scrollX}px`;
    tip.style.top = `${(arriba ? ra.top - alto - 14 : rz.bottom + 10) + scrollY}px`;
    tip.style.setProperty("--flecha", `${Math.max(14, Math.min(w - 14, cx - izq))}px`);
  };
  for (const svg of document.querySelectorAll("svg.grafica")) {
    for (const z of svg.querySelectorAll(".zona")) {
      z.querySelector("title")?.remove();
      z.addEventListener("pointerenter", () => prender(svg, z));
    }
    svg.addEventListener("pointerleave", (ev) => { if (ev.pointerType !== "touch") apagar(); });
  }
  // en el celular: tocar fuera de la gráfica la cierra; al girar o cambiar el tamaño, también
  document.addEventListener("pointerdown", (ev) => { if (svgActivo && !ev.target.closest("svg.grafica")) apagar(); });
  addEventListener("resize", apagar);

  // ---------- botón "Escuchar lo de hoy ahora"
  const barra = document.querySelector(".actualizar");
  const CLAVE = "aves-clave";
  const guardada = () => { try { return localStorage.getItem(CLAVE) || ""; } catch { return ""; } };
  const guardar = (v) => { try { v ? localStorage.setItem(CLAVE, v) : localStorage.removeItem(CLAVE); } catch {} };
  let sondeo = 0;

  const procesando = (pedida) => {
    if (!barra) return;
    const boton = barra.querySelector(".act-boton");
    const msg = barra.querySelector(".act-mensaje");
    const icono = boton.querySelector("svg");
    const rotulo = (txt) => { boton.textContent = txt; if (icono) boton.prepend(icono); };
    const listo = () => { boton.disabled = false; rotulo(L("Escuchar lo de hoy ahora", "Listen to today now")); };
    boton.disabled = true;
    rotulo(L("Escuchando…", "Listening…"));
    // el tiempo depende de cuántas horas de audio hay pendientes desde la última vez (ver datos/actualizado.json)
    const inicio = Date.parse(pedida) || Date.now();
    let desde = "";
    const pintar = () => {
      const min = Math.max(0, Math.round((Date.now() - inicio) / 6e4));
      msg.textContent = L(
        `BirdNET está revisando el audio${desde ? ` desde las ${desde}` : ""}. Lleva ${min} min; suele tardar de 10 a 30 minutos, según cuántas horas haya pendientes. Aquí te aviso cuando termine.`,
        `BirdNET is reviewing the audio${desde ? ` since ${desde}` : ""}. ${min} min so far; it usually takes 10 to 30 minutes, depending on how many hours are pending. I'll let you know here when it's done.`);
    };
    pintar();
    fetch("/datos/actualizado.json", { cache: "no-store" }).then((r) => r.json()).then((a) => {
      if (a && a.hasta && a.fecha === new Intl.DateTimeFormat("en-CA", { timeZone: "America/Guatemala" }).format(new Date())) { desde = a.hasta; pintar(); }
    }).catch(() => {});
    clearInterval(sondeo);
    sondeo = setInterval(async () => {
      pintar();
      try {
        const d = await (await fetch("/api/actualizar", { cache: "no-store" })).json();
        const c = d.corrida;
        const deEstePedido = c && Date.parse(c.creada) >= Date.parse(pedida) - 60e3;
        const terminado = deEstePedido && c.estado === "completed";
        if (d.atendida === pedida || (terminado && c.resultado === "success")) {
          clearInterval(sondeo);
          msg.innerHTML = "";
          msg.append(L("¡Listo! El diario ya está al día. ", "Done! The diary is up to date. "),
            Object.assign(document.createElement("a"), { href: EN ? "/en/" : "/", textContent: L("Ver lo de hoy →", "See today →") }));
          listo();
        } else if (terminado) {
          clearInterval(sondeo);
          msg.innerHTML = "";
          msg.append(L("No se pudo procesar el audio esta vez. ", "The audio couldn't be processed this time. "));
          const a = Object.assign(document.createElement("a"), { href: c.url, textContent: L("Ver el detalle en GitHub", "See the details on GitHub") });
          msg.append(a, L(". Se vuelve a intentar solo en la próxima actualización (cada 2 horas).", ". It will try again by itself at the next update (every 2 hours)."));
          listo();
        } else if (Date.now() - inicio > 45 * 60e3) {
          clearInterval(sondeo);
          msg.textContent = L("Está tardando más de lo normal. Vuelve a abrir la página en un rato.", "It's taking longer than usual. Reopen the page in a while.");
          listo();
        }
      } catch {}
    }, 15000);
  };

  const pedir = async () => {
    const msg = barra.querySelector(".act-mensaje");
    const form = barra.querySelector(".act-clave");
    // con la sesión de Google del panel (cookie) no hace falta clave; la clave es solo mientras Google no esté configurado
    const clave = guardada();
    msg.textContent = L("Pidiendo…", "Requesting…");
    try {
      const r = await fetch("/api/actualizar", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ clave }),
      });
      const d = await r.json().catch(() => ({}));
      if (r.status === 202) return procesando(d.pedida);
      if (r.status === 401 && d.google) {
        msg.textContent = L("Tu sesión venció: vuelve a entrar al panel con Google.", "Your session expired: sign in to the panel with Google again.");
        return;
      }
      if (r.status === 401) {
        guardar("");
        form.hidden = false;
        form.querySelector("input").focus();
        msg.textContent = clave ? L("Clave incorrecta. Escríbela de nuevo.", "Wrong password. Please try again.")
          : L("Escribe la clave del panel.", "Enter the panel password.");
        return;
      }
      if (r.status === 429 && d.pedida) {
        msg.textContent = L(`Ya se pidió hace un momento; se puede volver a pedir en ${d.esperar_min} min.`, `It was just requested; you can ask again in ${d.esperar_min} min.`);
        return;
      }
      msg.textContent = d.error ? L(`No se pudo: ${d.error}.`, `It didn't work: ${d.error}.`) : L("No se pudo pedir la actualización.", "The update couldn't be requested.");
    } catch {
      msg.textContent = L("Sin conexión con la estación.", "No connection with the station.");
    }
  };

  if (barra) {
    barra.querySelector(".act-boton").addEventListener("click", pedir);
    barra.querySelector(".act-clave").addEventListener("submit", (ev) => {
      ev.preventDefault();
      const input = ev.target.querySelector("input");
      guardar(input.value.trim());
      input.value = "";
      ev.target.hidden = true;
      pedir();
    });
    const gen = Date.parse(barra.dataset.generado || "");
    if (gen) {
      const min = Math.round((Date.now() - gen) / 6e4);
      const txt = EN
        ? (min < 1 ? "just now" : min < 60 ? `${min} min ago` : min < 1440 ? `${Math.round(min / 60)} h ago` : `${Math.round(min / 1440)} days ago`)
        : (min < 1 ? "hace un momento" : min < 60 ? `hace ${min} min` : min < 1440 ? `hace ${Math.round(min / 60)} h` : `hace ${Math.round(min / 1440)} días`);
      barra.querySelector(".act-hora").textContent = `${L("Diario actualizado", "Diary updated")} ${txt}`;
    }
  }

  // ---------- compartir: en el celular, el menú del teléfono (Web Share); en la compu, un menú con WhatsApp,
  // Facebook, X y "copiar enlace". Cada ave tiene su botón (comparte su ficha); el de arriba comparte la página.
  const ENLACES = [
    ["whatsapp", "WhatsApp", (u, x) => `https://wa.me/?text=${encodeURIComponent(`${x} ${u}`.trim())}`],
    ["facebook", "Facebook", (u) => `https://www.facebook.com/sharer/sharer.php?u=${encodeURIComponent(u)}`],
    ["x", "X", (u, x) => `https://twitter.com/intent/tweet?text=${encodeURIComponent(x)}&url=${encodeURIComponent(u)}`],
  ];
  // íconos genéricos (sin logotipos de marcas): un globo de chat, unas personas y un mensaje
  const ICONOS_C = {
    whatsapp: '<path d="M4 20l1.4-3.8A8 8 0 1 1 8.2 19z"/>',
    facebook: '<circle cx="9" cy="8.5" r="3"/><path d="M3.5 19a5.5 5.5 0 0 1 11 0"/><circle cx="17" cy="9.5" r="2.4"/><path d="M15.5 14.2A4.5 4.5 0 0 1 21 18.5"/>',
    x: '<path d="M4 5.5h16v10H9l-5 4z"/>',
    copiar: '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5V6a1.5 1.5 0 0 0-1.5-1.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
  };

  const svgC = (k) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONOS_C[k]}</svg>`;
  let menuC = null, botonC = null;
  const cerrarMenuC = () => {
    if (menuC) { menuC.remove(); menuC = null; }
    if (botonC) { botonC.setAttribute("aria-expanded", "false"); botonC = null; }
  };
  const copiarC = async (b, url, texto) => {
    const rotulo = b.querySelector("span");
    const antes = rotulo.textContent;
    try {
      await navigator.clipboard.writeText(texto ? `${texto} ${url}` : url);
      rotulo.textContent = L("¡Enlace copiado!", "Link copied!");
    } catch {
      rotulo.textContent = url;
    }
    b.classList.add("copiado");
    setTimeout(() => { rotulo.textContent = antes; b.classList.remove("copiado"); }, 2200);
  };
  document.addEventListener("click", async (ev) => {
    const b = ev.target.closest("[data-compartir]");
    if (menuC && !ev.target.closest(".compartir-menu") && b !== botonC) cerrarMenuC();
    if (!b) return;
    if (b === botonC) { ev.stopPropagation(); cerrarMenuC(); return; }  // tocar el mismo botón otra vez lo cierra
    const url = new URL(b.dataset.url || location.pathname, location.origin).href;
    const texto = b.dataset.texto || "";
    const titulo = b.dataset.titulo || document.title;
    evento("compartir", new URL(url).pathname.replace(/^\/en(\/|$)/, "/"));
    // en el celular (pantalla táctil), el menú de compartir del teléfono
    if (navigator.share && matchMedia("(pointer: coarse)").matches) {
      try { await navigator.share({ title: titulo, text: texto, url }); } catch {}
      return;
    }
    // en la compu: un menú pegado al botón
    ev.stopPropagation();
    botonC = b;
    b.setAttribute("aria-expanded", "true");
    menuC = document.createElement("div");
    menuC.className = "compartir-menu";
    menuC.setAttribute("role", "menu");
    menuC.innerHTML = ENLACES.map(([k, nombre, f]) =>
      `<a role="menuitem" class="cm-${k}" href="${f(url, texto)}" target="_blank" rel="noopener">${svgC(k)}${nombre}</a>`).join("")
      + `<button type="button" role="menuitem" class="cm-copiar">${svgC("copiar")}<span>${L("Copiar enlace", "Copy link")}</span></button>`;
    document.body.append(menuC);
    const r = b.getBoundingClientRect();
    const ancho = menuC.offsetWidth;
    menuC.style.left = `${Math.max(8, Math.min(scrollX + r.left, scrollX + innerWidth - ancho - 8))}px`;
    menuC.style.top = `${scrollY + r.bottom + 8}px`;
    menuC.querySelector(".cm-copiar").addEventListener("click", () => { copiarC(b, url, texto); cerrarMenuC(); });
    menuC.querySelectorAll("a").forEach((a) => a.addEventListener("click", () => setTimeout(cerrarMenuC, 50)));
    menuC.querySelector("a, button").focus({ preventScroll: true });
  });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") cerrarMenuC(); });
  addEventListener("resize", cerrarMenuC);

  // ---------- ficha: nombres de países en el idioma de quien lee, y el mapa del mundo de dónde vive (GBIF)
  const regionesC = (() => { try { return new Intl.DisplayNames([L("es", "en")], { type: "region" }); } catch { return null; } })();
  const nombrePais = (c) => { try { return regionesC?.of(c) || c; } catch { return c; } };
  document.querySelectorAll("[data-pais]").forEach((x) => { x.textContent = nombrePais(x.dataset.pais); });
  const mundoAve = document.querySelector(".mundo-ave");
  if (mundoAve) {
    fetch("/mundo.svg", { cache: "force-cache" }).then((r) => r.text()).then((svgTxt) => {
      const paises = JSON.parse(mundoAve.dataset.paises || "{}");
      const formato = new Intl.NumberFormat(LOCAL);
      mundoAve.innerHTML = `${svgTxt}<div class="mundo-tip" hidden></div>`;
      const svg = mundoAve.querySelector("svg");
      svg.removeAttribute("class");
      svg.setAttribute("aria-hidden", "true");
      const max = Math.max(1, ...Object.values(paises));
      const nivel = (v) => (v ? Math.max(1, Math.ceil((Math.log(1 + v) / Math.log(1 + max)) * 5)) : 0);
      for (const p of svg.querySelectorAll("path[data-p]")) {
        p.setAttribute("class", `mw${nivel(paises[p.dataset.p] || 0)}`);
      }
      mundoAve.insertAdjacentHTML("afterend", `<p class="mundo-leyenda" aria-hidden="true"><span>${L("pocos", "few")}</span>`
        + [1, 2, 3, 4, 5].map((i) => `<i class="mw${i}"></i>`).join("")
        + `<span>${L("muchos registros", "many records")}</span></p>`);
      const tip = mundoAve.querySelector(".mundo-tip");
      mundoAve.addEventListener("pointermove", (ev) => {
        const p = ev.target.closest("path[data-p]");
        if (!p) { tip.hidden = true; return; }
        const v = paises[p.dataset.p] || 0;
        tip.innerHTML = `<strong>${nombrePais(p.dataset.p)}</strong>${v ? `${formato.format(v)} ${v === 1 ? L("registro", "record") : L("registros", "records")}` : L("sin registros", "no records")}`;
        tip.hidden = false;
        const caja = mundoAve.getBoundingClientRect();
        tip.style.left = `${Math.min(Math.max(ev.clientX - caja.left, 70), caja.width - 70)}px`;
        tip.style.top = `${ev.clientY - caja.top - 12}px`;
      });
      mundoAve.addEventListener("pointerleave", () => { tip.hidden = true; });
    }).catch(() => {
      const c = mundoAve.querySelector(".mundo-cargando");
      if (c) c.textContent = L("No se pudo cargar el mapa.", "Couldn't load the map.");
    });
  }

  // ---------- ficha: la galería de fotos (tocar una miniatura la pone en grande, con su crédito)
  const galeria = document.querySelector(".esp-galeria");
  const grande = document.querySelector(".eg-grande");
  if (galeria && grande) {
    const img = grande.querySelector("img");
    const cred = document.querySelector(".esp-texto .cred-foto");
    galeria.addEventListener("click", (ev) => {
      const b = ev.target.closest(".eg-mini");
      if (!b || b.getAttribute("aria-pressed") === "true") return;
      galeria.querySelectorAll(".eg-mini").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      evento("galeria", location.pathname.replace(/^\/en(\/|$)/, "/"));
      const poner = () => {
        img.src = b.dataset.src;
        img.width = Number(b.dataset.ancho) || img.width;
        img.height = Number(b.dataset.alto) || img.height;
        grande.style.backgroundImage = `url(${b.dataset.src})`;
        if (b.dataset.color) grande.style.backgroundColor = b.dataset.color;
        if (cred && b.dataset.credito) cred.innerHTML = b.dataset.credito;  // lo arma sitio.py (ya escapado)
      };
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) { poner(); return; }
      img.classList.add("cambiando");
      const nueva = new Image();
      nueva.onload = nueva.onerror = () => { poner(); requestAnimationFrame(() => img.classList.remove("cambiando")); };
      nueva.src = b.dataset.src;
    });
  }

  // ---------- al pie de un día o de una especie: con ← y → del teclado se va al anterior o al siguiente
  const navPie = document.querySelector(".dias-nav");
  if (navPie) {
    addEventListener("keydown", (ev) => {
      if (ev.altKey || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.defaultPrevented) return;
      if (ev.target.closest("input, textarea, select, [contenteditable], dialog, .leaflet-container, audio")) return;
      // en la galería de la ficha, las flechas pasan de foto en foto
      const mini = ev.target.closest(".eg-mini");
      if (mini && (ev.key === "ArrowLeft" || ev.key === "ArrowRight")) {
        const otra = ev.key === "ArrowLeft" ? mini.previousElementSibling : mini.nextElementSibling;
        if (otra) { otra.focus(); otra.click(); }
        ev.preventDefault();
        return;
      }
      const a = ev.key === "ArrowLeft" ? navPie.querySelector('a[rel="prev"]') : ev.key === "ArrowRight" ? navPie.querySelector('a[rel="next"]') : null;
      if (a) location.href = a.href;
    });
  }

  // ---------- apoyar la estación (PayPal): una ventana con montos sugeridos
  const apoyo = document.getElementById("apoyo");
  if (apoyo && apoyo.showModal) {
    document.addEventListener("click", (ev) => {
      const boton = ev.target.closest("[data-apoyar]");
      if (boton) {
        apoyo.querySelector(".apoyo-gracias").hidden = true;
        apoyo.showModal();
        // qué botón lo abrió: el corazón de arriba, el del pie, el de Cómo funciona o el del resumen anual
        evento("apoyo_ver", boton.classList.contains("apoyar-boton") ? "cabecera" : boton.classList.contains("pie-apoyar") || boton.classList.contains("pie-apoyo-link") ? "pie"
          : boton.closest(".w-apoyar") ? "resumen" : boton.closest(".apoyo-seccion") ? "acerca" : "otro");
      } else if (ev.target === apoyo) apoyo.close(); // clic fuera de la ventana
    });
    apoyo.querySelectorAll(".apoyo-monto").forEach((a) =>
      a.addEventListener("click", () => { apoyo.querySelector(".apoyo-gracias").hidden = false; evento("apoyo_clic", a.dataset.monto); }));
  } else if (apoyo) {
    // navegadores sin <dialog>: los botones llevan directo a PayPal
    document.querySelectorAll("[data-apoyar]").forEach((b) =>
      b.addEventListener("click", () => window.open(apoyo.querySelector(".apoyo-monto:last-child").href, "_blank", "noopener")));
  }

  // ---------- «Me gusta» de cada ave (ficha) y las favoritas del público (resumen del año). Sin cookies ni IP:
  // el navegador recuerda a qué aves ya les diste «Me gusta»; el sitio solo guarda el conteo.
  const MG = "aves-megusta";
  const misGustos = () => { try { return new Set(JSON.parse(localStorage.getItem(MG) || "[]")); } catch { return new Set(); } };
  const guardarGustos = (s) => { try { localStorage.setItem(MG, JSON.stringify([...s])); } catch {} };
  const numero = (n) => n.toLocaleString(LOCAL);
  const botonesMG = [...document.querySelectorAll(".megusta[data-especie]")];
  const totalesMG = {};
  const pintarMG = (sl) => {
    const dado = misGustos().has(sl);
    for (const b of botonesMG) {
      if (b.dataset.especie !== sl) continue;
      b.setAttribute("aria-pressed", dado ? "true" : "false");
      const txt = b.querySelector(".megusta-txt");
      if (txt) txt.textContent = dado ? L("Te gusta", "Liked") : L("Me gusta", "Like");
      const cuenta = b.querySelector(".megusta-n");
      const n = totalesMG[sl] || 0;
      cuenta.hidden = n <= 0;
      cuenta.textContent = numero(n);
    }
  };
  if (botonesMG.length) {
    const especies = [...new Set(botonesMG.map((b) => b.dataset.especie))];
    especies.forEach(pintarMG);
    fetch("/api/megusta").then((r) => r.ok ? r.json() : null).then((d) => {
      if (!d) return;
      Object.assign(totalesMG, d.totales || {});
      especies.forEach(pintarMG);
    }).catch(() => {});
    const ocupadas = new Set();
    for (const b of botonesMG) {
      b.addEventListener("click", async (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        const sl = b.dataset.especie;
        if (ocupadas.has(sl)) return;
        const gustos = misGustos();
        const dado = !gustos.has(sl);
        dado ? gustos.add(sl) : gustos.delete(sl);
        guardarGustos(gustos);
        totalesMG[sl] = Math.max(0, (totalesMG[sl] || 0) + (dado ? 1 : -1));  // se ve al instante
        pintarMG(sl);
        ocupadas.add(sl);
        try {
          const r = await fetch("/api/megusta", { method: "POST", body: JSON.stringify({ e: sl, v: dado ? 1 : -1 }) });
          if (r.ok) { totalesMG[sl] = (await r.json()).n; pintarMG(sl); }
        } catch {} finally { ocupadas.delete(sl); }
      });
    }
  }
  const favoritas = document.querySelector(".w-favoritas");
  if (favoritas) {
    fetch(`/api/megusta?anio=${favoritas.dataset.anio}`).then((r) => r.ok ? r.json() : null).then((d) => {
      const tot = d?.totales || {};
      const filas = [...favoritas.querySelectorAll("li[data-s]")].filter((li) => tot[li.dataset.s] > 0)
        .sort((a, b) => tot[b.dataset.s] - tot[a.dataset.s]).slice(0, 5);
      if (!filas.length) return;
      const tope = tot[filas[0].dataset.s];
      const lista = favoritas.querySelector(".w-ranking");
      filas.forEach((li, i) => {
        const n = tot[li.dataset.s];
        li.querySelector(".w-pos").textContent = i + 1;
        li.querySelector(".w-num b").textContent = numero(n);
        li.querySelector(".w-barra-fila span").style.width = `${Math.max(2, n / tope * 100).toFixed(1)}%`;
        li.hidden = false;
        lista.append(li);  // al final, en orden: las demás siguen ocultas
      });
      favoritas.hidden = false;
    }).catch(() => {});
  }

  // ---------- «Cómo funciona»: los enlaces a una parte plegada (p. ej. Créditos, desde el pie) la abren
  const abrirPlegado = () => {
    const destino = location.hash.length > 1 ? document.getElementById(decodeURIComponent(location.hash.slice(1))) : null;
    const plegado = destino?.closest("details");
    if (plegado && !plegado.open) { plegado.open = true; destino.scrollIntoView(); }
  };
  abrirPlegado();
  addEventListener("hashchange", abrirPlegado);

  // ---------- resumen del año: las tarjetas aparecen al hacer scroll
  const tarjetasW = document.querySelectorAll(".w-card");
  if (tarjetasW.length && "IntersectionObserver" in window && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const obs = new IntersectionObserver((entradas) => {
      for (const en of entradas) if (en.isIntersecting) { en.target.classList.remove("w-oculta"); obs.unobserve(en.target); }
    }, { rootMargin: "0px 0px -8% 0px" });
    tarjetasW.forEach((c, i) => { if (i) { c.classList.add("w-oculta"); obs.observe(c); } });
  }

  // ---------- fechas relativas ("hoy", "ayer") según el día de quien mira, en hora de Guatemala
  const diaGT = (d) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/Guatemala" }).format(d);
  const hoyGT = diaGT(new Date()), ayerGT = diaGT(new Date(Date.now() - 864e5));
  document.querySelectorAll("time[data-relativa]").forEach((t) => {
    if (t.dateTime === hoyGT) t.textContent = L("hoy", "today");
    else if (t.dateTime === ayerGT) t.textContent = L("ayer", "yesterday");
  });

  // ---------- especies: ordenar la lista (recientes, primeras, más escuchadas, A–Z)
  const orden = document.querySelector(".orden");
  const lista = document.querySelector("ol.aves");
  if (orden && lista) {
    const NOTAS = EN ? {
      recientes: "Most recently heard first.",
      primeras: "In the order the station first heard them.",
      mas: "From most to fewest detections.",
      nombre: "By name, A to Z.",
    } : {
      recientes: "La que se escuchó más recientemente va primero.",
      primeras: "En el orden en que la estación las escuchó por primera vez.",
      mas: "De la que tiene más detecciones a la que tiene menos.",
      nombre: "Por nombre, de la A a la Z.",
    };
    const nota = document.querySelector(".orden-nota");
    const comparar = {
      recientes: (a, b) => b.dataset.ultima.localeCompare(a.dataset.ultima),
      primeras: (a, b) => a.dataset.primera.localeCompare(b.dataset.primera),
      mas: (a, b) => b.dataset.n - a.dataset.n || b.dataset.ultima.localeCompare(a.dataset.ultima),
      nombre: (a, b) => a.dataset.nombre.localeCompare(b.dataset.nombre, L("es", "en")),
    };
    const aplicar = (clave, guardar = true) => {
      if (!comparar[clave]) clave = "recientes";
      lista.append(...[...lista.children].sort(comparar[clave]));
      orden.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.orden === clave)));
      if (nota) nota.textContent = NOTAS[clave];
      if (guardar) {
        const url = new URL(location.href);
        clave === "recientes" ? url.searchParams.delete("orden") : url.searchParams.set("orden", clave);
        history.replaceState(null, "", url);
      }
    };
    orden.addEventListener("click", (ev) => {
      const b = ev.target.closest("button[data-orden]");
      if (b) aplicar(b.dataset.orden);
    });
    const pedido = new URLSearchParams(location.search).get("orden");
    if (pedido) aplicar(pedido, false);

    // filtros: buscador (sin importar tildes) y rareza (las insignias son botones)
    const filtros = document.querySelector(".filtros");
    if (filtros) {
      const buscador = filtros.querySelector("input");
      const nota = filtros.querySelector(".filtro-nota");
      const normal = (x) => x.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
      let nivelActual = new URLSearchParams(location.search).get("nivel") || "";
      const filtrar = () => {
        const q = normal(buscador.value);
        let visibles = 0;
        for (const li of lista.children) {
          const ok = (!nivelActual || li.dataset.nivel === nivelActual) && (!q || li.dataset.buscar.includes(q));
          li.hidden = !ok;
          if (ok) visibles += 1;
        }
        filtros.querySelectorAll(".chips button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.nivel === nivelActual)));
        const total = lista.children.length;
        nota.textContent = visibles === total ? "" : visibles
          ? L(`Mostrando ${visibles} de ${total} especies.`, `Showing ${visibles} of ${total} species.`)
          : L("Ninguna especie coincide.", "No species match.");
        const url = new URL(location.href);
        nivelActual ? url.searchParams.set("nivel", nivelActual) : url.searchParams.delete("nivel");
        history.replaceState(null, "", url);
      };
      filtros.querySelector(".chips").addEventListener("click", (ev) => {
        const b = ev.target.closest("button[data-nivel]");
        if (!b) return;
        nivelActual = nivelActual === b.dataset.nivel ? "" : b.dataset.nivel;  // tocar la misma otra vez la quita
        filtrar();
        if (nivelActual) evento("filtro", nivelActual);
      });
      buscador.addEventListener("input", filtrar);
      if (nivelActual) filtrar();
    }
  }

  // ---------- página de la estación: salud del Android que escucha afuera
  const sonda = document.querySelector(".sonda");
  if (sonda) {
    const ini = sonda.dataset.inicio || "04:00";
    const fin = sonda.dataset.fin || "20:00";
    const sinCero = (hhmm) => hhmm.replace(/^0(\d)/, "$1");
    const gb = (mb) => (mb >= 1024 ? `${(mb / 1024).toFixed(mb >= 10240 ? 0 : 1)} GB` : `${Math.round(mb)} MB`);
    const dur = (s) => {
      const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
      return d ? `${d} d ${h} h` : h ? (m ? `${h} h ${m} min` : `${h} h`) : `${m} min`;
    };
    // "hace X" / "X ago"
    const lapso = (min) => (min < 1 ? L("un momento", "a moment") : min < 60 ? `${min} min` : min < 2880 ? `${Math.round(min / 60)} h` : `${Math.round(min / 1440)} ${L("días", "days")}`);
    const hace = (min) => (EN ? `${lapso(min)} ago` : `hace ${lapso(min)}`);
    const nivel = (v, alerta, critico, alReves = false) =>
      v == null ? "" : alReves ? (v <= critico ? "critico" : v <= alerta ? "alerta" : "ok") : v >= critico ? "critico" : v >= alerta ? "alerta" : "ok";
    const AVISO = { alerta: L("Atención", "Warning"), critico: L("Revisar", "Check") };
    let SIN_API = L("Instala Termux:API para verla", "Install Termux:API to see it");

    const pintar = (k, valor, detalle, clase = "", pct = null, chipOk = "") => {
      const t = sonda.querySelector(`.tarjeta[data-k="${k}"]`);
      if (!t) return;
      t.className = `tarjeta ${clase}`;
      t.querySelector(".t-valor").textContent = valor;
      t.querySelector(".t-detalle").textContent = detalle;
      const m = t.querySelector(".t-medidor");
      m.hidden = pct == null;
      if (pct != null) m.firstElementChild.style.width = `${Math.max(2, Math.min(100, pct))}%`;
      let aviso = t.querySelector(".t-aviso");
      const chip = AVISO[clase] || (clase === "ok" && chipOk);
      if (chip) {
        if (!aviso) t.querySelector(".t-nombre").append((aviso = Object.assign(document.createElement("span"), { className: "t-aviso" })));
        aviso.textContent = chip;
      } else if (aviso) aviso.remove();
    };

    // estaciones invitadas (/sumate/): una fila por cada una, con su último audio y su batería
    const secInv = document.querySelector(".sonda-invitadas");
    const pintarInvitadas = (lista) => {
      if (!secInv) return;
      secInv.hidden = !lista.length;
      secInv.querySelector("ul").replaceChildren(...lista.map((x) => {
        const li = document.createElement("li");
        // /api/estado solo dice si escucha (su batería y sus horas son privadas)
        const activa = x.estado === "escuchando";
        // misma tarjeta que la salud del teléfono (.tarjeta), en la misma rejilla: se alinean
        li.className = "tarjeta " + (activa ? "ok" : x.estado === "pausa" ? "alerta" : "apagado");
        const det = {
          escuchando: L("escuchando para el diario", "listening for the diary"),
          pausa: L("en pausa por ahora", "paused for now"),
          sin_audio: L("hace rato que no escucha", "not listening for a while"),
          nueva: L("todavía no ha subido audio", "no audio uploaded yet"),
        }[x.estado] || "";
        li.innerHTML = '<p class="t-nombre"><span></span><span class="t-aviso"></span></p><p class="t-valor"></p><p class="t-detalle"></p>';
        li.querySelector(".t-nombre span").textContent = L("Estación invitada", "Guest station");
        li.querySelector(".t-aviso").textContent = activa ? L("Escuchando", "Listening") : L("Sin audio", "No audio");
        const enlace = document.createElement("a");  // su página: /estacion/<id>/
        enlace.href = (EN ? "/en" : "") + `/estacion/${x.id}/`;
        enlace.textContent = `«${x.nombre}»`;
        li.querySelector(".t-valor").append(enlace);
        li.querySelector(".t-detalle").textContent = det;
        return li;
      }));
    };

    const actualizar = async () => {
      let d;
      try {
        d = await (await fetch("/api/estado", { cache: "no-store" })).json();
      } catch {
        return;
      }
      pintarInvitadas(d.invitadas || []);
      const t = d.telefono || {};
      // Termux:API instalado pero sin responder en este reporte (distinto de no tenerlo)
      SIN_API = t.api_error
        ? L("Termux:API no respondió en el último reporte", "Termux:API didn't answer in the last report")
        : L("Instala Termux:API para verla", "Install Termux:API to see it");
      const ahora = new Intl.DateTimeFormat("en-GB", { timeZone: "America/Guatemala", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date());
      const enHorario = ahora >= ini && ahora < fin;
      const rep = t.ts ? t.minutos : null;
      const aud = d.ultima_subida ? d.minutos : null;

      // estado general
      let clase, titulo, detalle;
      if (rep == null) [clase, titulo, detalle] = ["pausa", L("Sin datos todavía", "No data yet"), L("La estación aún no ha enviado su primer reporte.", "The station hasn't sent its first report yet.")];
      else if (rep > 25) [clase, titulo, detalle] = ["critico", L("Sin señal", "No signal"), L(`Último reporte ${hace(rep)}. Revisa que tenga corriente y Wi-Fi.`, `Last report ${hace(rep)}. Check its power and Wi-Fi.`)];
      // IP Webcam cerrada: la estación lo detecta (sin_fuente_s) e intenta abrirla sola; versiones viejas solo reintentaban
      // cada 5 s (cientos de reinicios por hora sin audio)
      else if (enHorario && (t.sin_fuente_s != null || ((t.reinicios_1h ?? 0) > 60 && (aud == null || aud > 25)))) {
        const cerrada = t.sin_fuente_s != null ? lapso(Math.round(t.sin_fuente_s / 60)) : aud != null ? lapso(aud) : null;
        [clase, titulo, detalle] = ["critico", L("IP Webcam está cerrada", "IP Webcam is closed"),
          L(`Android cerró la app${cerrada ? ` hace ${cerrada}` : ""} y no llega audio. Abre IP Webcam en el teléfono y toca «Iniciar servidor»: la estación vuelve a grabar sola.`,
            `Android closed the app${cerrada ? ` ${cerrada} ago` : ""} and no audio is arriving. Open IP Webcam on the phone and tap “Start server”: the station resumes recording by itself.`)];
      }
      else if (enHorario && (aud == null || aud > 25))
        [clase, titulo, detalle] = ["alerta", L("En línea, pero sin audio", "Online, but no audio"), aud == null
          ? L("No llega audio desde hace rato. Revisa que IP Webcam esté transmitiendo.", "No audio for a while. Check that IP Webcam is streaming.")
          : L(`No llega audio desde hace ${lapso(aud)}. Revisa que IP Webcam esté transmitiendo.`, `No audio for ${lapso(aud)}. Check that IP Webcam is streaming.`)];
      else if (enHorario) [clase, titulo, detalle] = ["ok", L("En línea · escuchando", "Online · listening"), L(`Último audio ${hace(aud)} · último reporte ${hace(rep)}`, `Last audio ${hace(aud)} · last report ${hace(rep)}`)];
      else [clase, titulo, detalle] = ["pausa", L("En línea · en pausa", "Online · paused"), L(`Graba de ${sinCero(ini)} a ${sinCero(fin)} · último reporte ${hace(rep)}`, `Records from ${sinCero(ini)} to ${sinCero(fin)} · last report ${hace(rep)}`)];
      const cab = sonda.querySelector(".sonda-estado");
      cab.className = `sonda-estado ${clase}`;
      // sin reportes recientes, las tarjetas muestran el último que llegó: se atenúan para no parecer "en vivo"
      sonda.querySelector(".sonda-grid").classList.toggle("vieja", rep != null && rep > 25);
      cab.querySelector(".s-titulo").textContent = titulo;
      cab.querySelector(".s-detalle").textContent = detalle;
      if (rep == null) return;

      // almacenamiento y memoria
      if (t.libre_mb != null && t.total_mb) {
        const usado = Math.round((1 - t.libre_mb / t.total_mb) * 100);
        pintar("almacenamiento", `${gb(t.libre_mb)} ${L("libres", "free")}`, L(`de ${gb(t.total_mb)} · ${usado}% usado`, `of ${gb(t.total_mb)} · ${usado}% used`), nivel(usado, 85, 95), usado);
      } else pintar("almacenamiento", t.libre_mb != null ? `${gb(t.libre_mb)} ${L("libres", "free")}` : "—", "");
      if (t.mem_total_mb && t.mem_disp_mb != null) {
        const uso = Math.round((1 - t.mem_disp_mb / t.mem_total_mb) * 100);
        pintar("memoria", `${gb(t.mem_disp_mb)} ${L("disponibles", "available")}`, L(`de ${gb(t.mem_total_mb)} · ${uso}% en uso`, `of ${gb(t.mem_total_mb)} · ${uso}% in use`), nivel(uso, 88, 96), uso);
      } else pintar("memoria", "—", L("Android no deja leerla", "Android doesn't allow reading it"));

      // CPU y temperatura
      // Android no deja leer el uso total del procesador; sí cuánto usa la grabación (en % de un núcleo). Se muestra
      // contra el procesador completo (todos los núcleos), con su barra, como memoria y almacenamiento.
      if (t.cpu_audio != null && t.nucleos) {
        const pctCpu = t.cpu_audio / t.nucleos;
        const txtCpu = pctCpu < 1 ? L("menos de 1%", "under 1%") : `${Math.round(pctCpu)}%`;
        pintar("cpu", L(`${txtCpu} en uso`, `${txtCpu} in use`),
          L(`para grabar · ${t.nucleos} núcleos, ${Math.round(100 - pctCpu)}% libre`, `for recording · ${t.nucleos} cores, ${Math.round(100 - pctCpu)}% free`),
          nivel(pctCpu, 50, 80), Math.max(pctCpu, 1));
      } else pintar("cpu", t.cpu_audio != null ? `${t.cpu_audio}%` : "—", L("de un núcleo para grabar", "of one core for recording"), nivel(t.cpu_audio, 80, 150));
      // temperatura de la batería (la del procesador que deja ver Android no es confiable)
      const temp = t.temperatura;
      const tt = sonda.querySelector('.tarjeta[data-k="temperatura"]');
      const estadoTemp = temp == null ? "" : temp < 35 ? "normal" : temp < 42 ? L("tibia: está bien, pero vigílala", "warm: fine, but keep an eye on it")
        : temp < 45 ? L("caliente: dale sombra", "hot: give it shade") : L("muy caliente: sácala del sol", "very hot: get it out of the sun");
      pintar("temperatura", temp != null ? `${Math.round(temp)} °C` : "—",
        temp == null ? SIN_API : `${L("de la batería", "battery")} · ${estadoTemp}`,
        temp == null ? "apagado" : temp < 35 ? "ok" : temp < 45 ? "alerta" : "critico");
      tt.querySelector(".t-escala").hidden = tt.querySelector(".t-escala-eje").hidden = temp == null;
      if (temp != null) tt.querySelector(".t-escala i").style.left = `${Math.max(0, Math.min(100, ((temp - 15) / 40) * 100))}%`;

      // batería y Wi-Fi (necesitan Termux:API)
      if (t.bateria != null) {
        const est = (EN
          ? { CHARGING: "charging", FULL: "full", DISCHARGING: "on battery (unplugged)", NOT_CHARGING: "not charging" }
          : { CHARGING: "cargando", FULL: "llena", DISCHARGING: "con batería (sin cargador)", NOT_CHARGING: "no está cargando" })[t.estado_bateria] || "";
        // sin cargador es normal (no se deja conectado siempre para cuidar la batería): solo avisa cuando baja
        const enBateria = /DISCHARGING|NOT_CHARGING/.test(t.estado_bateria || "");
        const aviso = enBateria && t.bateria <= 20 ? L(" · conéctala pronto", " · plug it in soon") : enBateria && t.bateria <= 40 ? L(" · conviene cargarla", " · worth charging") : "";
        // cuánto le queda sin cargador (lo calcula el Worker con el historial: ritmoBateria)
        const dura = (h) => (h < 1 ? L("menos de 1 h", "under 1 h") : h < 48 ? `${Math.round(h)} h`
          : L(`${Math.round(h / 24)} días`, `${Math.round(h / 24)} days`));
        const queda = enBateria && t.bateria_horas != null
          ? L(` · le quedan unas ${dura(t.bateria_horas)} (baja ${t.bateria_ritmo} % por hora)`,
              ` · about ${dura(t.bateria_horas)} left (drops ${t.bateria_ritmo}% an hour)`)
          : !enBateria && t.bateria_ritmo != null
            ? L(` · sin cargador dura unas ${dura(100 / t.bateria_ritmo)}`, ` · lasts about ${dura(100 / t.bateria_ritmo)} unplugged`) : "";
        pintar("bateria", `${t.bateria}%`, est + queda + aviso, enBateria ? nivel(t.bateria, 40, 20, true) : "ok", t.bateria);
      } else pintar("bateria", "—", SIN_API, "apagado");
      // salud de la batería (Android: GOOD, OVERHEAT…), ciclos de carga y el cargador: si está conectado y desde cuándo
      // (sirve para ver si conectarlo o desconectarlo coincide con las caídas de IP Webcam)
      if (t.salud_bateria || t.ciclos != null || t.cargador) {
        const SALUD = EN
          ? { GOOD: "Good", OVERHEAT: "Overheating", DEAD: "Worn out", OVER_VOLTAGE: "Over voltage", COLD: "Too cold", UNSPECIFIED_FAILURE: "Failure" }
          : { GOOD: "Buena", OVERHEAT: "Sobrecalentada", DEAD: "Agotada", OVER_VOLTAGE: "Sobrevoltaje", COLD: "Muy fría", UNSPECIFIED_FAILURE: "Con falla" };
        const salud = SALUD[t.salud_bateria] || (t.salud_bateria ? t.salud_bateria.toLowerCase() : "—");
        const claseSalud = !t.salud_bateria ? "" : t.salud_bateria === "GOOD" ? "ok" : /OVERHEAT|COLD/.test(t.salud_bateria) ? "alerta" : "critico";
        const minCargador = t.cargador_ts ? Math.max(0, Math.round((Date.now() / 1000 - t.cargador_ts) / 60)) : null;
        const via = { PLUGGED_AC: L("en la pared", "wall charger"), PLUGGED_USB: L("por USB", "via USB"), PLUGGED_WIRELESS: L("inalámbrico", "wireless") }[t.enchufe] || "";
        const cargador = t.cargador === "conectado"
          ? L(`cargador conectado${via ? " " + via : ""}${minCargador != null ? " " + hace(minCargador) : ""}`,
              `charger plugged in${via ? " (" + via + ")" : ""}${minCargador != null ? " " + hace(minCargador) : ""}`)
          : t.cargador === "desconectado"
            ? L(`sin cargador${minCargador != null ? " desde " + hace(minCargador) : ""}`, `unplugged${minCargador != null ? " since " + hace(minCargador) : ""}`)
            : "";
        const ciclos = t.ciclos != null ? L(`${t.ciclos} ciclos de carga`, `${t.ciclos} charge cycles`) : "";
        const capacidad = t.capacidad_pct != null ? L(`${t.capacidad_pct}% de su capacidad original`, `${t.capacidad_pct}% of its original capacity`) : "";
        pintar("salud", salud, [capacidad, ciclos, cargador].filter(Boolean).join(" · "), claseSalud, t.capacidad_pct ?? null);
      } else pintar("salud", "—", SIN_API, "apagado");
      // conexión: Wi-Fi o datos móviles, con barras de señal (0 a 4, como en el teléfono)
      const red = { lte: "4G", nr: "5G", nr_nsa: "5G", hspap: "3G", hspa: "3G", umts: "3G", edge: "2G", gprs: "2G" }[(t.red_movil || "").toLowerCase()] || (t.red_movil || "").toUpperCase();
      const CALIDAD = EN ? ["very weak", "weak", "fair", "good", "excellent"] : ["muy débil", "débil", "aceptable", "buena", "excelente"];
      const SENAL = L("señal", "signal");
      const escalon = (v, cortes) => (v == null ? null : cortes.filter((c) => v >= c).length);
      const enWifi = t.conexion === "wifi" || (!t.conexion && t.wifi_dbm != null && t.wifi_dbm > -100);
      let barras = null;
      if (enWifi && t.wifi_dbm != null) {
        barras = escalon(t.wifi_dbm, [-85, -75, -67, -60]);
        pintar("conexion", EN ? `Wi-Fi · ${CALIDAD[barras]} signal` : `Wi-Fi · señal ${CALIDAD[barras]}`,
          `${t.wifi_dbm} dBm${t.operador ? L(` · si se cae, sube por datos de ${t.operador}`, ` · falls back to ${t.operador} mobile data`) : ""}`,
          barras >= 2 ? "ok" : barras === 1 ? "alerta" : "critico");
      } else if (t.conexion === "datos") {
        barras = t.senal_nivel != null ? Math.max(0, Math.min(4, t.senal_nivel)) : escalon(t.senal_dbm, [-120, -110, -100, -90]);
        pintar("conexion", `${red || L("Datos", "Data")}${barras != null ? (EN ? ` · ${CALIDAD[barras]} signal` : ` · ${SENAL} ${CALIDAD[barras]}`) : ""}`,
          [EN ? `${t.operador ? t.operador + " " : ""}mobile data` : `datos móviles${t.operador ? " de " + t.operador : ""}`,
            t.senal_dbm != null ? `${t.senal_dbm} dBm` : "",
            L(`graba a ${t.bitrate} para gastar menos`, `records at ${t.bitrate} to save data`)].filter(Boolean).join(" · "),
          barras == null ? "" : barras >= 2 ? "ok" : barras === 1 ? "alerta" : "critico");
      } else pintar("conexion", "—", t.termux_api ? L("todavía no se sabe si va por Wi-Fi o datos", "not known yet whether it's on Wi-Fi or data") : SIN_API, "apagado");
      const tc = sonda.querySelector('.tarjeta[data-k="conexion"]');
      tc.querySelector(".t-senal").hidden = tc.querySelector(".t-senal-eje").hidden = barras == null;
      if (barras != null) {
        tc.querySelectorAll(".t-senal span").forEach((b, n) => b.classList.toggle("on", n < barras));
        tc.querySelectorAll(".t-senal-eje span").forEach((b, n) => b.classList.toggle("actual", n === barras - 1));
      }

      const bloques = (n) => `${n} ${n === 1 ? L("bloque", "block") : L("bloques", "blocks")}`;
      // audio de hoy, con una barra por hora del horario (verde completa, ámbar a medias, rojo sin audio)
      const bloque = t.bloque_s || 600;
      const subidos = d.subidos_hoy ?? 0;
      const th = sonda.querySelector('.tarjeta[data-k="hoy"]');
      const tira = th.querySelector(".t-horas"), eje = th.querySelector(".t-horas-eje");
      const hIni = +ini.slice(0, 2), hFin = Math.max(hIni + 1, +fin.slice(0, 2) + (+fin.slice(3) > 0 ? 1 : 0));
      const hAhora = +ahora.slice(0, 2);
      const porHora = 3600 / bloque;
      let claseHoy = "";
      tira.hidden = eje.hidden = !d.horas_hoy;
      if (d.horas_hoy) {
        tira.replaceChildren(...Array.from({ length: hFin - hIni }, (_, n) => {
          const h = hIni + n, desconocida = d.horas_hoy[h] == null, c = d.horas_hoy[h] || 0;
          // la hora en curso todavía no puede estar completa: verde si ya está llegando audio
          const estadoH = desconocida || h > hAhora ? "" : h === hAhora ? (c > 0 ? "llena" : "")
            : c >= porHora - 1 ? "llena" : c > 0 ? "media" : "vacia";
          return Object.assign(document.createElement("span"), {
            className: estadoH, title: desconocida ? `${h}:00 · ${L("sin dato", "no data")}` : `${h}:00 · ${bloques(c)}`,
          });
        }));
        const medio = Math.round((hIni + hFin) / 2);
        eje.innerHTML = `<span>${hIni}:00</span><span>${medio}:00</span><span>${hFin}:00</span>`;
        // estado: la última hora completa del horario
        const ultima = hAhora - 1;
        if (enHorario && ultima >= hIni) {
          const c = d.horas_hoy[ultima];
          if (c != null) claseHoy = c >= porHora - 1 ? "ok" : c > 0 ? "alerta" : "critico";
        }
      }
      pintar("hoy", dur(subidos * bloque), d.horas_hoy
        ? `${bloques(subidos)} · ${L("por hora: verde completa, ámbar a medias, rojo sin audio", "per hour: green full, amber partial, red no audio")}`
        : L(`en ${bloques(subidos)} de ${Math.round(bloque / 60)} min`, `in ${bloques(subidos)} of ${Math.round(bloque / 60)} min`), claseHoy);

      // estabilidad: fallos y reinicios de la última hora, y desde cuándo corre sin parar
      const f = t.fallos_1h ?? 0, r = t.reinicios_1h ?? 0;
      const desde = t.estacion_s != null
        ? new Date(Date.parse(t.ts) - t.estacion_s * 1000).toLocaleTimeString(LOCAL, { hour: "numeric", minute: "2-digit", timeZone: "America/Guatemala" })
        : null;
      const sinParar = desde ? L(`corriendo sin parar desde las ${desde} (${dur(t.estacion_s)})`, `running nonstop since ${desde} (${dur(t.estacion_s)})`) : "";
      const encendido = t.uptime_s != null ? L(`teléfono encendido hace ${dur(t.uptime_s)}`, `phone on for ${dur(t.uptime_s)}`) : "";
      const problemas = [
        f ? (EN ? `${f} upload ${f === 1 ? "failure" : "failures"}` : `${f} ${f === 1 ? "fallo" : "fallos"} de subida`) : "",
        r ? `${r} ${r === 1 ? L("reinicio", "restart") : L("reinicios", "restarts")}` : "",
      ].filter(Boolean).join(" · ");
      const ra = t.reaperturas_1h ?? 0;
      // cuántas veces se cerró IP Webcam en la semana y cuándo fue la última (estacion.sh desde el 27 nov 2026)
      const nc = t.caidas_7d ?? 0;
      const ultimaCaida = t.ultima_caida_ts
        ? new Date(t.ultima_caida_ts * 1000).toLocaleString(LOCAL, { weekday: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZone: "America/Guatemala" })
        : null;
      const caidas = nc
        ? L(`IP Webcam se cerró ${nc} ${nc === 1 ? "vez" : "veces"} en 7 días`, `IP Webcam closed ${nc} ${nc === 1 ? "time" : "times"} in 7 days`)
          + (ultimaCaida && t.ultima_caida_s != null ? L(` (la última: ${ultimaCaida}, ${dur(t.ultima_caida_s)} sin audio)`, ` (last: ${ultimaCaida}, ${dur(t.ultima_caida_s)} without audio)`) : "")
        : "";
      const soloAudio = t.audio_solo === "on" ? L("IP Webcam en solo audio (sin cámara)", "IP Webcam in audio-only mode (no camera)") : "";
      if (t.sin_fuente_s != null) pintar("estabilidad", L("Esperando a IP Webcam", "Waiting for IP Webcam"),
        [L(`sin audio desde hace ${dur(t.sin_fuente_s)}`, `no audio for ${dur(t.sin_fuente_s)}`),
          ra ? L(`intentó abrirla ${ra} ${ra === 1 ? "vez" : "veces"} en la última hora`, `tried to reopen it ${ra} ${ra === 1 ? "time" : "times"} in the last hour`) : "",
          caidas, sinParar].filter(Boolean).join(" · "), "critico", null, L("Estable", "Stable"));
      else pintar("estabilidad", problemas || L("Sin problemas", "No problems"),
        [problemas ? L("en la última hora", "in the last hour") : L("ni fallos ni reinicios en la última hora", "no failures or restarts in the last hour"),
          ra ? L(`IP Webcam se cerró y se volvió a abrir sola (${ra} ${ra === 1 ? "vez" : "veces"})`, `IP Webcam closed and reopened by itself (${ra}×)`) : "",
          caidas, soloAudio, sinParar, encendido].filter(Boolean).join(" · "),
        f > 2 || r > 3 ? "alerta" : "ok", null, L("Estable", "Stable"));
      const hora = new Date(t.ts).toLocaleTimeString(LOCAL, { hour: "numeric", minute: "2-digit", timeZone: "America/Guatemala" });
      const horario = (t.horario || "").replace(/(\d\d)(\d\d)/g, "$1:$2").replace(/^0/, "").replace("-0", "–").replace("-", "–");
      const viejo = rep > 25 ? L(` (${hace(rep)}: son los últimos datos que llegaron)`, ` (${hace(rep)}: the last data that arrived)`) : "";
      sonda.querySelector(".s-pie").textContent = EN
        ? `Report at ${hora}${viejo} · version ${t.version || "?"} · schedule ${horario} · ${Math.round(bloque / 60)}-min blocks`
        : `Reporte de las ${hora}${viejo} · versión ${t.version || "?"} · horario ${horario} · bloques de ${Math.round(bloque / 60)} min`;
    };
    actualizar();
    setInterval(actualizar, 30000);
  }

  // ---------- estaciones invitadas: su emoji y su frase al día (los guardan en /sumate/; las páginas se regeneran
  // unos minutos después, pero aquí se ven al instante: su página, la red y la franja de la portada)
  const conEstacion = document.querySelectorAll("[data-estacion]");
  if (conEstacion.length) {
    fetch("/api/estado", { cache: "no-store" }).then((r) => r.json()).then((d) => {
      const de = Object.fromEntries((d.invitadas || []).map((x) => [x.id, x]));
      conEstacion.forEach((el) => {
        const x = de[el.dataset.estacion];
        if (!x) return;
        const comillas = (n) => (EN ? `“${n}”` : `«${n}»`);
        const nombreEl = el.querySelector(".est-cabeza h1, .fr-nombre");
        if (nombreEl && x.nombre) {
          if (el.matches(".est-cabeza")) document.title = document.title.replace(nombreEl.textContent, comillas(x.nombre));
          nombreEl.textContent = comillas(x.nombre);
        }
        const redNombre = el.querySelector(".red-nombre");
        if (redNombre && x.nombre) redNombre.lastChild.textContent = comillas(x.nombre);
        const emojiEl = el.querySelector(".est-emoji, .red-emoji, .fr-emoji");
        if (emojiEl && x.foto) {
          const img = document.createElement("img");
          img.className = "avatar-foto";
          img.alt = "";
          img.src = `/foto-estacion/${x.id}.jpg?v=${x.foto}`;
          emojiEl.replaceChildren(img);
          emojiEl.classList.remove("est-emoji-micro");
        } else if (emojiEl && x.emoji) {
          emojiEl.textContent = x.emoji;
          emojiEl.classList.remove("est-emoji-micro");
        }  else if (emojiEl && emojiEl.querySelector(".avatar-foto")) {
          emojiEl.textContent = "🐣";  // le quitaron la foto y no tiene emoji: el pollito de siempre
        }
        const estadoEl = el.querySelector(".red-estado");  // /estaciones/: si está escuchando ahora
        if (estadoEl && x.estado) {
          estadoEl.dataset.estado = x.estado;
          estadoEl.textContent = { escuchando: L("Escuchando", "Listening"), pausa: L("En pausa", "Paused"),
            sin_audio: L("Sin audio", "No audio"), nueva: L("Nueva", "New") }[x.estado] || "";
          estadoEl.hidden = false;
        }
        const sitioFrase = el.querySelector(".est-frase, .red-frase");
        if (el.matches(".est-cabeza, .red-tarjeta") && (x.frase || sitioFrase)) {
          let f = sitioFrase;
          if (!f) {
            f = document.createElement("p");
            f.className = el.matches(".est-cabeza") ? "est-frase" : "red-frase";
            const ancla = el.querySelector(".est-cabeza h1, .red-nombre");
            ancla.after(f);
          }
          f.textContent = x.frase;
          f.hidden = !x.frase;
        }
      });
    }).catch(() => {});
  }

  // ---------- estado de la estación
  // (el renglón de estado del pie se quitó: el estado completo está en Estación; esto sigue sirviendo si vuelve)
  const estado = document.querySelector(".estado");
  if (!estado && !barra) return;
  const texto = estado?.querySelector(".estado-texto");
  const inicio = estado?.dataset.inicio || "04:00";
  const fin = estado?.dataset.fin || "20:00";
  const corta = (hhmm) => hhmm.replace(/^0(\d)/, "$1");
  const hace = (min) =>
    min < 60 ? `${min} min` : min < 48 * 60 ? `${Math.round(min / 60)} h` : `${Math.round(min / 1440)} ${L("días", "days")}`;
  const ahoraGT = new Intl.DateTimeFormat("en-GB", {
    timeZone: "America/Guatemala", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).format(new Date());
  const enHorario = ahoraGT >= inicio && ahoraGT < fin;

  fetch("/api/estado", { cache: "no-store" })
    .then((r) => r.json())
    .then((d) => {
      const a = d.actualizacion || {};
      if (barra && a.pedida && a.atendida !== a.pedida && Date.now() - Date.parse(a.pedida) < 45 * 60e3) {
        // alguien lo pidió hace poco: mostrar el progreso, salvo que GitHub ya haya terminado
        fetch("/api/actualizar", { cache: "no-store" }).then((r) => r.json()).then((x) => {
          const c = x.corrida;
          const terminado = c && c.estado === "completed" && Date.parse(c.creada) >= Date.parse(a.pedida) - 60e3;
          if (!terminado) procesando(a.pedida);
        }).catch(() => {});
      }
      if (!estado) return;
      if (!d.ultima_subida) {
        texto.textContent = L("La estación todavía no ha subido audio.", "The station hasn't uploaded audio yet.");
        return;
      }
      const min = d.minutos;
      const tel = d.telefono || {};
      const bateria = tel.bateria != null && tel.minutos <= 30 ? ` · ${L("batería", "battery")} ${tel.bateria}%` : "";
      if (enHorario && min <= 25) {
        estado.classList.add("en-linea");
        texto.textContent = L(`Escuchando ahora · último audio hace ${hace(min)}`, `Listening now · last audio ${hace(min)} ago`) + bateria;
      } else if (enHorario && tel.minutos != null && tel.minutos <= 30) {
        // la estación reporta, pero no llega audio: casi siempre es IP Webcam cerrada
        estado.classList.add("sin-senal");
        texto.textContent = L(`Sin audio desde hace ${hace(min)}: la estación está en línea, pero IP Webcam no transmite`,
          `No audio for ${hace(min)}: the station is online, but IP Webcam isn't streaming`);
      } else if (enHorario) {
        estado.classList.add("sin-senal");
        texto.textContent = L(`Sin señal de la estación desde hace ${hace(min)}`, `No signal from the station for ${hace(min)}`);
      } else {
        texto.textContent = L(`En pausa · graba de ${corta(inicio)} a ${corta(fin)}`, `Paused · records from ${corta(inicio)} to ${corta(fin)}`);
      }
    })
    .catch(() => { if (texto) texto.textContent = L("No se pudo consultar la estación.", "Couldn't reach the station."); });
})();
