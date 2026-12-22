// Estación invitada (/sumate/): graba con el micrófono del navegador en bloques de 10 min y los sube al Worker.
//
// - La clave llega en el enlace de invitación (/sumate/#inv_…), se guarda en el teléfono y se quita de la dirección.
// - Cada bloque es un archivo completo: al cumplirse los 10 min se arranca una grabadora nueva y luego se detiene
//   la anterior, así no queda hueco entre bloques. Los bloques empiezan en múltiplos de 10 min (:00, :10…).
// - Lo que no se pudo subir (sin internet) espera en IndexedDB y se reintenta; si se recarga la página, también.
// - La pantalla se queda encendida (Wake Lock). "Pantalla en reposo" la deja negra con la hora moviéndose despacio.
(() => {
  "use strict";
  const raiz = document.querySelector(".sm-captura");
  if (!raiz) return;
  const EN = document.documentElement.lang === "en";
  const L = (es, en) => (EN ? en : es);
  const $ = (s) => raiz.querySelector(s);
  const CLAVE_LS = "aves-invitada", ACTIVA_LS = "aves-invitada-activa";
  const BLOQUE_MS = (+raiz.dataset.bloque || 600) * 1000;
  const MAX_COLA = 200;  // ~33 h de audio sin internet

  // ------------------------------------------------------------------ clave
  let clave = "";
  try {
    const h = decodeURIComponent(location.hash.slice(1));
    if (/^inv_[A-Za-z0-9]{32}$/.test(h)) localStorage.setItem(CLAVE_LS, h);
    if (location.hash) history.replaceState(null, "", location.pathname);
    clave = localStorage.getItem(CLAVE_LS) || "";
  } catch (e) {}

  const panel = $(".sm-panel"), sinClave = $(".sm-sin-clave");
  const estadoEl = $(".sm-estado"), estadoTxt = $(".sm-estado-txt"), estadoDet = $(".sm-estado-det");
  const bEmpezar = $(".sm-empezar"), bParar = $(".sm-parar"), bReposo = $(".sm-reposo");
  const aviso = $(".sm-aviso"), cortina = $(".sm-cortina"), cortinaTxt = $(".sm-cortina-txt");
  const dato = (k, v) => { const d = raiz.querySelector(`[data-d="${k}"]`); if (d) d.textContent = v; };
  const avisar = (txt) => { aviso.textContent = txt || ""; aviso.hidden = !txt; };
  const estado = (tipo, txt, det) => {
    estadoEl.dataset.estado = tipo;
    estadoTxt.textContent = txt;
    estadoDet.textContent = det || "";
  };
  const api = (ruta, op = {}) => fetch("/api/invitada" + ruta, {
    ...op, headers: { authorization: "Bearer " + clave, ...(op.headers || {}) },
  });

  // ------------------------------------------------------------------ cola (IndexedDB)
  let db = null;
  const abrirDb = () => new Promise((ok, mal) => {
    const r = indexedDB.open("aves-invitada", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("cola", { keyPath: "nombre" });
    r.onsuccess = () => ok(r.result);
    r.onerror = () => mal(r.error);
  });
  const tx = (modo, fn) => new Promise((ok, mal) => {
    const t = db.transaction("cola", modo);
    const res = fn(t.objectStore("cola"));
    t.oncomplete = () => ok(res && "result" in res ? res.result : undefined);
    t.onerror = () => mal(t.error);
  });
  const colaTodos = () => tx("readonly", (s) => s.getAll());
  const colaPoner = (x) => tx("readwrite", (s) => s.put(x));
  const colaQuitar = (n) => tx("readwrite", (s) => s.delete(n));
  let enCola = 0;
  async function contarCola() {
    try { enCola = (await tx("readonly", (s) => s.count())) || 0; } catch (e) {}
    dato("cola", enCola);
  }

  // ------------------------------------------------------------------ ubicación
  let ubicacion = "", ubicDenegada = false;
  function pedirUbicacion() {
    if (!navigator.geolocation) { dato("ubicacion", L("no disponible", "unavailable")); return; }
    navigator.geolocation.getCurrentPosition((p) => {
      const c = p.coords;
      ubicacion = `${c.latitude.toFixed(5)},${c.longitude.toFixed(5)},${Math.round(c.accuracy)},${Math.round(p.timestamp / 1000)}`;
      dato("ubicacion", L("activada", "on"));
    }, () => {
      ubicDenegada = true;
      dato("ubicacion", L("sin permiso", "not allowed"));
    }, { enableHighAccuracy: false, timeout: 30000, maximumAge: 30 * 60e3 });
  }

  // ------------------------------------------------------------------ batería
  let bateria = null;
  async function leerBateria() {
    try {
      if (!bateria && navigator.getBattery) bateria = await navigator.getBattery();
    } catch (e) {}
    if (!bateria) return;
    dato("bateria", `${Math.round(bateria.level * 100)}%${bateria.charging ? " · " + L("cargando", "charging") : ""}`);
  }

  // ------------------------------------------------------------------ grabación
  let flujo = null, tipo = "", ext = "", grabadora = null, corte = null, grabando = false;
  let ctx = null, analizador = null, nivelDb = null, subidos = 0;
  const TIPOS = [["audio/webm;codecs=opus", "webm"], ["audio/ogg;codecs=opus", "ogg"], ["audio/mp4", "m4a"], ["audio/webm", "webm"]];
  const nombreBloque = (d) => d.toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z") + "." + ext;

  function nuevaGrabadora() {
    const inicio = new Date();
    const g = new MediaRecorder(flujo, { mimeType: tipo, audioBitsPerSecond: 64000 });
    const partes = [];
    g.ondataavailable = (ev) => { if (ev.data && ev.data.size) partes.push(ev.data); };
    g.onstop = () => {
      const blob = new Blob(partes, { type: tipo.split(";")[0] });
      if (blob.size > 2000 && Date.now() - inicio.getTime() > 5000) guardarBloque(nombreBloque(inicio), blob);
    };
    g.start();
    return g;
  }

  function programarCorte() {
    const ahora = Date.now();
    const falta = BLOQUE_MS - (ahora % BLOQUE_MS);
    corte = setTimeout(() => {
      if (!grabando) return;
      const vieja = grabadora;
      grabadora = nuevaGrabadora();  // primero la nueva: sin hueco entre bloques
      try { vieja.stop(); } catch (e) {}
      programarCorte();
    }, falta < 20000 ? falta + BLOQUE_MS : falta);  // el primer bloque dura al menos 20 s
  }

  async function guardarBloque(nombre, blob) {
    try {
      const todos = await colaTodos();
      if (todos.length >= MAX_COLA) await colaQuitar(todos.sort((a, b) => a.nombre < b.nombre ? -1 : 1)[0].nombre);
      await colaPoner({ nombre, tipo: blob.type, blob, ubicacion });
    } catch (e) {
      avisar(L("No pude guardar un bloque en el teléfono (¿sin espacio?).", "Couldn’t store a block on the phone (out of space?)."));
    }
    contarCola();
    subir();
  }

  async function empezar() {
    avisar("");
    if (!window.MediaRecorder || !navigator.mediaDevices) {
      avisar(L("Este navegador no puede grabar. Usa Chrome en Android o Safari en iPhone.",
               "This browser can’t record. Use Chrome on Android or Safari on iPhone."));
      return;
    }
    const t = TIPOS.find(([m]) => MediaRecorder.isTypeSupported(m));
    if (!t) { avisar(L("Este navegador no graba en un formato compatible.", "This browser has no compatible audio format.")); return; }
    [tipo, ext] = t;
    try {
      // sin cancelación de eco ni supresión de ruido: "limpian" justo los cantos agudos que busca BirdNET
      flujo = await navigator.mediaDevices.getUserMedia({ audio: {
        echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 } });
    } catch (e) {
      estado("parada", L("Sin permiso para el micrófono", "No microphone permission"),
             L("Permite el micrófono para este sitio en los ajustes del navegador y vuelve a intentarlo.",
               "Allow the microphone for this site in your browser settings and try again."));
      return;
    }
    grabando = true;
    try { localStorage.setItem(ACTIVA_LS, "1"); } catch (e) {}
    grabadora = nuevaGrabadora();
    programarCorte();
    medidor();
    pedirUbicacion();
    pedirPantalla();
    bEmpezar.hidden = true; bParar.hidden = false; bReposo.hidden = false;
    estado("grabando", L("Escuchando", "Listening"), L("Sube el audio cada 10 minutos.", "Uploads audio every 10 minutes."));
    reportar();
  }

  function parar(guardar = true) {
    grabando = false;
    clearTimeout(corte);
    if (grabadora) { try { guardar ? grabadora.stop() : (grabadora.onstop = null, grabadora.stop()); } catch (e) {} }
    grabadora = null;
    if (flujo) flujo.getTracks().forEach((tr) => tr.stop());
    flujo = null;
    if (ctx) { ctx.close().catch(() => {}); ctx = null; analizador = null; }
    try { localStorage.removeItem(ACTIVA_LS); } catch (e) {}
    soltarPantalla();
    avisar("");
    bEmpezar.hidden = false; bParar.hidden = true; bReposo.hidden = true;
    estado("parada", L("Detenida", "Stopped"), L("Toca «Empezar a escuchar» para seguir.", "Tap “Start listening” to continue."));
    reportar();
  }

  // si el micrófono se corta (otra app lo tomó, el sistema lo pausó), se vuelve a abrir
  setInterval(() => {
    if (grabando && flujo && flujo.getAudioTracks().every((tr) => tr.readyState === "ended")) {
      parar(true);
      empezar();
    }
  }, 15000);

  // ------------------------------------------------------------------ nivel del micrófono
  function medidor() {
    try {
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      analizador = ctx.createAnalyser();
      analizador.fftSize = 2048;
      ctx.createMediaStreamSource(flujo).connect(analizador);
    } catch (e) { return; }
    const buf = new Float32Array(analizador.fftSize);
    const barra = $(".sm-nivel span");
    const paso = () => {
      if (!analizador) { barra.style.width = "0"; return; }
      analizador.getFloatTimeDomainData(buf);
      let s = 0;
      for (const x of buf) s += x * x;
      nivelDb = Math.round(10 * Math.log10(s / buf.length + 1e-12) * 10) / 10;
      barra.style.width = Math.max(2, Math.min(100, (nivelDb + 80) * 1.6)) + "%";
      if (!document.hidden) requestAnimationFrame(paso); else setTimeout(paso, 1000);
    };
    paso();
  }

  // ------------------------------------------------------------------ subir
  let subiendo = false, espera = 0;
  async function subir() {
    if (subiendo || !db) return;
    subiendo = true;
    try {
      const todos = (await colaTodos()).sort((a, b) => (a.nombre < b.nombre ? -1 : 1));
      for (const b of todos) {
        let r;
        try {
          r = await api("/subir/" + b.nombre, {
            method: "PUT", body: b.blob,
            headers: { "content-type": b.tipo || "audio/webm", ...(b.ubicacion ? { "x-ubicacion": b.ubicacion } : {}) },
          });
        } catch (e) {
          espera = Math.min(300, (espera || 15) * 2);
          avisar(L("Sin internet: los bloques esperan en el teléfono y se suben solos al volver la conexión.",
                   "No internet: blocks wait on the phone and upload by themselves when the connection is back."));
          setTimeout(subir, espera * 1000);
          break;
        }
        if (r.status === 401) { sinPermiso(); break; }
        if (r.ok || (r.status >= 400 && r.status < 500 && r.status !== 429 && r.status !== 408)) {
          await colaQuitar(b.nombre);  // subido, o un error que no se arregla reintentando
          if (r.ok) { subidos++; dato("subidos", subidos); }
          espera = 0;
          if (aviso.textContent.indexOf(L("Sin internet", "No internet")) === 0) avisar("");
        } else {
          espera = Math.min(300, (espera || 15) * 2);
          setTimeout(subir, espera * 1000);
          break;
        }
        await contarCola();
      }
    } catch (e) {}
    subiendo = false;
    contarCola();
  }

  function sinPermiso() {
    parar(false);
    panel.hidden = true;
    sinClave.hidden = false;
    $(".sm-nombre").hidden = true;
    try { localStorage.removeItem(CLAVE_LS); } catch (e) {}
    avisar("");
  }

  // ------------------------------------------------------------------ reportes (cada 5 min)
  async function reportar() {
    await leerBateria();
    try {
      await api("/estado", {
        method: "PUT", headers: { "content-type": "application/json" },
        body: JSON.stringify({
          grabando, visible: !document.hidden, cola: enCola, nivel_db: nivelDb, pantalla: !!bloqueo,
          bateria: bateria ? Math.round(bateria.level * 100) : null, cargando: bateria ? bateria.charging : null,
          navegador: (navigator.userAgent.match(/(Chrome|CriOS|Firefox|FxiOS|Version)\/[\d]+/) || [""])[0],
        }),
      });
    } catch (e) {}
  }
  setInterval(reportar, 5 * 60e3);
  setInterval(() => { if (grabando && !ubicDenegada) pedirUbicacion(); }, 30 * 60e3);

  // ------------------------------------------------------------------ pantalla
  let bloqueo = null;
  async function pedirPantalla() {
    try { if ("wakeLock" in navigator) bloqueo = await navigator.wakeLock.request("screen"); } catch (e) { bloqueo = null; }
    if (!bloqueo) avisar(L("Este navegador no puede mantener la pantalla encendida: en Ajustes → Pantalla, pon el apagado automático en «Nunca» mientras escucha.",
                           "This browser can’t keep the screen on: set the screen timeout to “Never” while it listens."));
  }
  function soltarPantalla() { if (bloqueo) bloqueo.release().catch(() => {}); bloqueo = null; }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      if (grabando) reportar();
      return;
    }
    if (grabando) {
      pedirPantalla();
      if (!grabadora || grabadora.state !== "recording") { parar(true); empezar(); }
    }
    subir();
  });

  let movida = 0;
  function reposo(on) {
    cortina.hidden = !on;
    if (on) {
      const reloj = () => {
        if (cortina.hidden) return;
        const d = new Date();
        cortinaTxt.textContent = `${d.toLocaleTimeString(EN ? "en-US" : "es-GT", { hour: "numeric", minute: "2-digit" })} · `
          + (grabando ? L("escuchando", "listening") : L("detenida", "stopped")) + (enCola ? ` · ${enCola} ${L("por subir", "to upload")}` : "")
          + ` · ${L("toca para volver", "tap to return")}`;
        // se mueve despacio para no marcar la pantalla
        movida = (movida + 1) % 12;
        cortinaTxt.style.transform = `translate(${(movida % 4) * 8 - 12}vw, ${Math.floor(movida / 4) * 25 - 25}vh)`;
        setTimeout(reloj, 60e3);
      };
      reloj();
      if (document.documentElement.requestFullscreen) document.documentElement.requestFullscreen().catch(() => {});
    } else if (document.fullscreenElement) {
      document.exitFullscreen().catch(() => {});
    }
  }

  bEmpezar.addEventListener("click", empezar);
  bParar.addEventListener("click", () => parar(true));
  bReposo.addEventListener("click", () => reposo(true));
  cortina.addEventListener("click", () => reposo(false));
  window.addEventListener("online", subir);
  window.addEventListener("beforeunload", (ev) => { if (grabando) { ev.preventDefault(); ev.returnValue = ""; } });

  // ------------------------------------------------------------------ tus aves (datos/invitadas/<id>.json)
  const esc = (x) => String(x ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const horaDe = (seg) => {
    const h = Math.floor(seg / 3600), m = Math.floor((seg % 3600) / 60);
    return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? L("a. m.", "a.m.") : L("p. m.", "p.m.")}`;
  };
  const fechaDe = (iso) => new Date(`${iso}T12:00:00Z`).toLocaleDateString(EN ? "en" : "es-GT", { day: "numeric", month: "long", timeZone: "UTC" });
  const ruta = (p) => (EN ? "/en" : "") + p;
  async function misAves(id) {
    let d;
    try {
      const r = await fetch(`/datos/invitadas/${id}.json`, { cache: "no-store" });
      if (!r.ok) return;
      d = await r.json();
    } catch (e) { return; }
    const sec = $(".sm-aves");
    sec.hidden = false;
    const logro = (n, uno, varios) => `<div><dd>${n}</dd><dt>${n === 1 ? uno : varios}</dt></div>`;
    $(".sm-logros").innerHTML = [
      logro(d.especies, L("especie", "species"), L("especies", "species")),
      logro(d.dias, L("día con aves", "day with birds"), L("días con aves", "days with birds")),
      logro(d.descubiertas.length, L("descubierta para el diario", "new to the diary"), L("descubiertas para el diario", "new to the diary")),
      logro(d.grabaciones, L("mejor grabación de su especie", "best recording of its species"), L("mejores grabaciones de su especie", "best recordings of their species")),
    ].join("");
    const ins = $(".sm-insignias");
    const ganados = (d.logros || []).filter((l) => l.ganado);
    ins.innerHTML = ganados.length ? `${L("Tus logros", "Your achievements")}: ` + ganados.map((l) =>
      `<span title="${esc(EN ? l.nombre_en : l.nombre)}">${l.icono} ${esc(EN ? l.nombre_en : l.nombre)}</span>`).join("") : "";
    if (d.pagina) {
      const a = $(".sm-mi-pagina");
      a.href = ruta(`/estacion/${id}/`);
      a.hidden = false;
    }
    const titulo = $(".sm-aves-titulo"), lista = $(".sm-aves-lista");
    if (!d.ultimo) {
      titulo.textContent = L("Todavía no hay aves de tu teléfono. Déjalo escuchando: BirdNET revisa el audio cada 2 horas y tus aves aparecen aquí.",
        "No birds from your phone yet. Keep it listening: BirdNET checks the audio every 2 hours and your birds show up here.");
      lista.innerHTML = "";
    } else {
      const aves = d.ultimo.aves;
      const cuando = d.ultimo.fecha === d.hoy ? L("Hoy", "Today") : L(`El ${fechaDe(d.ultimo.fecha)}`, `On ${fechaDe(d.ultimo.fecha)}`);
      titulo.textContent = L(`${cuando} tu teléfono escuchó ${aves.length} ${aves.length === 1 ? "ave" : "aves"}:`,
        `${cuando} your phone heard ${aves.length} ${aves.length === 1 ? "bird" : "birds"}:`);
      lista.innerHTML = aves.map((a) => `<li${a.descubierta ? ' class="sm-ave-nueva"' : ""}>
        <a href="${ruta(`/especie/${esc(a.slug)}/`)}">${a.foto ? `<img src="${esc(a.foto)}" alt="" loading="lazy">` : '<span class="sm-sin-foto"></span>'}</a>
        <div><a class="sm-ave-nombre" href="${ruta(`/especie/${esc(a.slug)}/`)}">${esc(a.nombre)}</a>
        <small>${L("desde las", "from")} ${horaDe(a.seg)} · ${a.veces} ${a.veces === 1 ? L("vez", "time") : L("veces", "times")}</small>
        ${a.descubierta ? `<b class="sm-chip sm-chip-oro">${L("¡La descubriste para el diario!", "You discovered it for the diary!")}</b>` : ""}
        ${a.grabacion ? `<b class="sm-chip">${L("La grabación del día es tuya", "The recording of the day is yours")}</b>` : ""}</div></li>`).join("");
    }
    const desc = $(".sm-descubiertas");
    desc.hidden = !d.descubiertas.length;
    desc.innerHTML = d.descubiertas.length ? `<p>${L("Especies que tu teléfono descubrió para el diario:", "Species your phone discovered for the diary:")}
      ${d.descubiertas.map((x) => `<a href="${ruta(`/especie/${esc(x.slug)}/`)}">${esc(x.nombre)}</a> (${fechaDe(x.fecha)})`).join(", ")}</p>` : "";
    // su colección, como una pokédex: todas sus especies (no solo las del último día) y las que le faltan
    const col = $(".sm-coleccion");
    const mias = d.coleccion || [];
    if (col && mias.length) {
      const total = d.total_diario || mias.length;
      const tengo = new Set(mias.map((x) => x.num));
      const faltan = [];
      for (let k = 1; k <= total; k++) if (!tengo.has(k)) faltan.push(k);
      const num = (k) => `#${String(k).padStart(3, "0")}`;
      const pct = Math.max(2, Math.round((mias.length / total) * 100));
      col.innerHTML = `<div class="pk-cabeza"><h3>${L("Tu colección", "Your collection")}</h3>
        <p class="pk-avance"><b>${mias.length}</b> / ${total} ${L("especies del diario", "diary species")}<span class="pk-barra"><i style="width:${pct}%"></i></span></p></div>
        <ul class="pk-lista">${mias.map((x) => `<li class="pk-carta${x.rareza ? ` pk-${esc(x.rareza[0])}` : ""}"><a href="${ruta(`/especie/${esc(x.slug)}/`)}">
          <span class="pk-num">${num(x.num)}</span><span class="pk-marcas">${x.descubierta ? `<span class="pk-marca pk-oro" title="${L("La descubriste para el diario", "You discovered it for the diary")}">★</span>` : ""}${x.grabacion ? `<span class="pk-marca" title="${L("Tuya es la mejor grabación", "You have the best recording")}">🎙️</span>` : ""}</span>
          <span class="pk-foto">${x.foto ? `<img src="${esc(x.foto)}" alt="" loading="lazy">` : '<span class="sm-sin-foto"></span>'}</span>
          <span class="pk-nombre">${esc(x.nombre)}</span><span class="pk-gemas">${x.rareza ? "◆".repeat(x.rareza[1]) : ""}</span>
          <small>${x.dias} ${x.dias === 1 ? L("día", "day") : L("días", "days")} · ${x.veces} ${x.veces === 1 ? L("vez", "time") : L("veces", "times")}</small></a></li>`).join("")}</ul>
        ${faltan.length ? `<details class="pk-faltan"><summary>${L(`Te faltan ${faltan.length} por escuchar`, `${faltan.length} still to hear`)}</summary>
          <ul class="pk-lista pk-lista-faltan">${faltan.map((k) => `<li class="pk-falta"><span class="pk-num">${num(k)}</span><span class="pk-q">?</span><span>???</span></li>`).join("")}</ul></details>` : ""}`;
      col.hidden = false;
    }
  }

  // ------------------------------------------------------------------ su perfil: un emoji y una frase
  function miPerfil(d) {
    const sec = $(".sm-perfil"), form = $(".sm-perfil-form"), frase = $(".sm-frase"), ok = $(".sm-perfil-ok");
    const nombre = $(".sm-nombre-input");
    if (!sec) return;
    sec.hidden = false;
    nombre.value = d.nombre || "";
    let emoji = d.emoji || "";
    // su foto (en vez del emoji): se recorta cuadrada y se achica a 256×256 aquí, antes de subirla
    let foto = d.foto || "", usarFoto = !!d.foto;
    const fotoBtn = $(".sm-foto-btn"), fotoCara = $(".sm-foto-cara"), fotoInput = $(".sm-foto-input");
    const pintarFoto = () => {
      fotoCara.innerHTML = foto ? `<img src="/foto-estacion/${d.id}.jpg?v=${foto}" alt="">` : "📷";
    };
    const marcar = () => {
      form.querySelectorAll("[data-emoji]").forEach((b) => b.setAttribute("aria-pressed", String(!usarFoto && b.dataset.emoji === emoji)));
      fotoBtn.setAttribute("aria-pressed", String(usarFoto));
    };
    pintarFoto();
    const achicar = (archivo) => new Promise((ok, mal) => {
      const img = new Image();
      img.onload = () => {
        const lado = Math.min(img.naturalWidth, img.naturalHeight);
        const c = document.createElement("canvas");
        c.width = c.height = 256;
        c.getContext("2d").drawImage(img, (img.naturalWidth - lado) / 2, (img.naturalHeight - lado) / 2, lado, lado, 0, 0, 256, 256);
        URL.revokeObjectURL(img.src);
        c.toBlob((b) => (b ? ok(b) : mal(new Error("sin imagen"))), "image/jpeg", 0.85);
      };
      img.onerror = () => mal(new Error("no se pudo abrir"));
      img.src = URL.createObjectURL(archivo);
    });
    fotoInput.addEventListener("change", async () => {
      const archivo = fotoInput.files && fotoInput.files[0];
      fotoInput.value = "";
      if (!archivo) return;
      ok.textContent = L("Subiendo tu foto…", "Uploading your photo…");
      try {
        const blob = await achicar(archivo);
        const r = await api("/foto", { method: "PUT", headers: { "content-type": "image/jpeg" }, body: blob });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) { ok.textContent = j.error || L("No se pudo subir.", "Couldn't upload it."); return; }
        foto = j.foto;
        usarFoto = true;
        pintarFoto();
        marcar();
        ok.textContent = L("¡Foto lista!", "Photo ready!");
      } catch (e) {
        ok.textContent = L("No se pudo abrir esa foto: prueba con otra.", "Couldn't open that photo: try another one.");
      }
    });
    frase.value = d.frase || "";
    marcar();
    form.querySelectorAll("[data-emoji]").forEach((b) => b.addEventListener("click", () => {
      emoji = !usarFoto && emoji === b.dataset.emoji ? "" : b.dataset.emoji;
      usarFoto = false;
      marcar();
    }));
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      ok.textContent = L("Guardando…", "Saving…");
      nombre.removeAttribute("aria-invalid");
      frase.removeAttribute("aria-invalid");
      try {
        const r = await api("/perfil", { method: "PUT", headers: { "content-type": "application/json" },
          body: JSON.stringify({ nombre: nombre.value, emoji, frase: frase.value, ...(usarFoto ? {} : { foto: false }) }) });
        const j = await r.json().catch(() => ({}));
        if (r.ok) {
          foto = j.foto || "";
          pintarFoto();
          nombre.value = j.nombre;
          $(".sm-nombre").textContent = L(`Estación «${j.nombre}»`, `Station “${j.nombre}”`);
        } else if (j.campo) {
          const campo = j.campo === "nombre" ? nombre : frase;
          campo.setAttribute("aria-invalid", "true");
          campo.focus();
        }
        ok.textContent = r.ok ? (j.sitio
            ? L("¡Listo! Ya sale en tu página.", "Done! It's on your page.")
            : L("¡Listo! Ya sale en tu página.", "Done! It's on your page now."))
          : (j.error || L("No se pudo guardar.", "Couldn't save it."));
      } catch (e) {
        ok.textContent = L("Sin conexión: prueba de nuevo.", "No connection: try again.");
      }
    });
  }

  // ------------------------------------------------------------------ inicio
  (async () => {
    try { db = await abrirDb(); } catch (e) {}
    contarCola();
    leerBateria();
    if (!clave) { sinClave.hidden = false; return; }
    let r;
    try { r = await api(""); } catch (e) { r = null; }
    if (r && r.status === 401) { sinPermiso(); return; }
    panel.hidden = false;
    if (r && r.ok) {
      const d = await r.json();
      const n = $(".sm-nombre");
      n.textContent = L(`Estación «${d.nombre}»`, `Station “${d.nombre}”`);
      n.hidden = false;
      // las aves de esta estación (las publica el sitio en cada revisión de BirdNET, cada 2 h)
      miPerfil(d);
      misAves(d.id);
      setInterval(() => misAves(d.id), 10 * 60e3);
    }
    subir();  // lo que quedó pendiente de la vez anterior
    let activa = false;
    try { activa = localStorage.getItem(ACTIVA_LS) === "1"; } catch (e) {}
    // si estaba escuchando cuando se recargó la página, sigue sola (si el navegador ya dio permiso al micrófono)
    if (activa) empezar();
  })();
})();
