// Diario de aves: reproductor de cantos, tooltip de la gráfica y estado de la estación.

(() => {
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
    tocar(s, img ? Math.max(0, fraccion() - 0.02) : 0);
  });
  audio.addEventListener("ended", detener);

  // ---------- tooltip de la gráfica por hora
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.hidden = true;
  document.body.append(tip);
  for (const z of document.querySelectorAll(".grafica .zona")) {
    z.querySelector("title")?.remove();
    const mover = (ev) => {
      tip.style.left = ev.clientX + "px";
      tip.style.top = ev.clientY + "px";
    };
    z.addEventListener("pointerenter", (ev) => {
      tip.textContent = z.dataset.info;
      tip.hidden = false;
      mover(ev);
    });
    z.addEventListener("pointermove", mover);
    z.addEventListener("pointerleave", () => (tip.hidden = true));
  }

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
    const listo = () => { boton.disabled = false; boton.textContent = "Escuchar lo de hoy ahora"; };
    boton.disabled = true;
    boton.textContent = "Escuchando…";
    msg.textContent = "BirdNET está revisando el audio de hoy. Tarda unos 5 minutos; la página se actualiza sola.";
    clearInterval(sondeo);
    const inicio = Date.now();
    sondeo = setInterval(async () => {
      try {
        const d = await (await fetch("/api/actualizar", { cache: "no-store" })).json();
        const c = d.corrida;
        const deEstePedido = c && Date.parse(c.creada) >= Date.parse(pedida) - 60e3;
        const terminado = deEstePedido && c.estado === "completed";
        if (d.atendida === pedida || (terminado && c.resultado === "success")) {
          clearInterval(sondeo);
          msg.textContent = "¡Listo! Cargando el diario actualizado…";
          setTimeout(() => location.reload(), 1500);
        } else if (terminado) {
          clearInterval(sondeo);
          msg.innerHTML = "";
          msg.append("No se pudo procesar el audio esta vez. ");
          const a = Object.assign(document.createElement("a"), { href: c.url, textContent: "Ver el detalle en GitHub" });
          msg.append(a, ". Esta noche se vuelve a intentar solo.");
          listo();
        } else if (Date.now() - inicio > 20 * 60e3) {
          clearInterval(sondeo);
          msg.textContent = "Está tardando más de lo normal. Vuelve a abrir la página en un rato.";
          listo();
        }
      } catch {}
    }, 15000);
  };

  const pedir = async () => {
    const msg = barra.querySelector(".act-mensaje");
    const form = barra.querySelector(".act-clave");
    const clave = guardada();
    if (!clave) {
      form.hidden = false;
      form.querySelector("input").focus();
      msg.textContent = "Escribe la clave del botón (solo la primera vez en este navegador).";
      return;
    }
    msg.textContent = "Pidiendo…";
    try {
      const r = await fetch("/api/actualizar", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ clave }),
      });
      const d = await r.json().catch(() => ({}));
      if (r.status === 202) return procesando(d.pedida);
      if (r.status === 401) {
        guardar("");
        form.hidden = false;
        msg.textContent = "Clave incorrecta. Escríbela de nuevo.";
        return;
      }
      if (r.status === 429 && d.pedida) {
        msg.textContent = `Ya se pidió hace un momento; se puede volver a pedir en ${d.esperar_min} min.`;
        return;
      }
      msg.textContent = d.error ? `No se pudo: ${d.error}.` : "No se pudo pedir la actualización.";
    } catch {
      msg.textContent = "Sin conexión con la estación.";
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
      const txt = min < 1 ? "hace un momento" : min < 60 ? `hace ${min} min` : min < 1440 ? `hace ${Math.round(min / 60)} h` : `hace ${Math.round(min / 1440)} días`;
      barra.querySelector(".act-hora").textContent = `Actualizado ${txt}`;
    }
  }

  // ---------- fechas relativas ("hoy", "ayer") según el día de quien mira, en hora de Guatemala
  const diaGT = (d) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/Guatemala" }).format(d);
  const hoyGT = diaGT(new Date()), ayerGT = diaGT(new Date(Date.now() - 864e5));
  document.querySelectorAll("time[data-relativa]").forEach((t) => {
    if (t.dateTime === hoyGT) t.textContent = "hoy";
    else if (t.dateTime === ayerGT) t.textContent = "ayer";
  });

  // ---------- especies: ordenar la lista (recientes, primeras, más escuchadas, A–Z)
  const orden = document.querySelector(".orden");
  const lista = document.querySelector("ol.aves");
  if (orden && lista) {
    const NOTAS = {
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
      nombre: (a, b) => a.dataset.nombre.localeCompare(b.dataset.nombre, "es"),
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
  }

  // ---------- página de la sonda: salud del Android que escucha afuera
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
    const hace = (min) => (min < 1 ? "un momento" : min < 60 ? `${min} min` : min < 2880 ? `${Math.round(min / 60)} h` : `${Math.round(min / 1440)} días`);
    const nivel = (v, alerta, critico, alReves = false) =>
      v == null ? "" : alReves ? (v <= critico ? "critico" : v <= alerta ? "alerta" : "ok") : v >= critico ? "critico" : v >= alerta ? "alerta" : "ok";
    const AVISO = { alerta: "Atención", critico: "Revisar" };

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

    const actualizar = async () => {
      let d;
      try {
        d = await (await fetch("/api/estado", { cache: "no-store" })).json();
      } catch {
        return;
      }
      const t = d.telefono || {};
      const ahora = new Intl.DateTimeFormat("en-GB", { timeZone: "America/Guatemala", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date());
      const enHorario = ahora >= ini && ahora < fin;
      const rep = t.ts ? t.minutos : null;
      const aud = d.ultima_subida ? d.minutos : null;

      // estado general
      let clase, titulo, detalle;
      if (rep == null) [clase, titulo, detalle] = ["pausa", "Sin datos todavía", "La sonda aún no ha enviado su primer reporte."];
      else if (rep > 25) [clase, titulo, detalle] = ["critico", "Sin señal", `Último reporte hace ${hace(rep)}. Revisa que tenga corriente y Wi-Fi.`];
      else if (enHorario && (aud == null || aud > 25))
        [clase, titulo, detalle] = ["alerta", "En línea, pero sin audio", `No llega audio desde hace ${aud == null ? "rato" : hace(aud)}. Revisa que IP Webcam esté transmitiendo.`];
      else if (enHorario) [clase, titulo, detalle] = ["ok", "En línea · escuchando", `Último audio hace ${hace(aud)} · último reporte hace ${hace(rep)}`];
      else [clase, titulo, detalle] = ["pausa", "En línea · en pausa", `Graba de ${sinCero(ini)} a ${sinCero(fin)} · último reporte hace ${hace(rep)}`];
      const cab = sonda.querySelector(".sonda-estado");
      cab.className = `sonda-estado ${clase}`;
      cab.querySelector(".s-titulo").textContent = titulo;
      cab.querySelector(".s-detalle").textContent = detalle;
      if (rep == null) return;

      // almacenamiento y memoria
      if (t.libre_mb != null && t.total_mb) {
        const usado = Math.round((1 - t.libre_mb / t.total_mb) * 100);
        pintar("almacenamiento", `${gb(t.libre_mb)} libres`, `de ${gb(t.total_mb)} · ${usado}% usado`, nivel(usado, 85, 95), usado);
      } else pintar("almacenamiento", t.libre_mb != null ? `${gb(t.libre_mb)} libres` : "—", "");
      if (t.mem_total_mb && t.mem_disp_mb != null) {
        const uso = Math.round((1 - t.mem_disp_mb / t.mem_total_mb) * 100);
        pintar("memoria", `${gb(t.mem_disp_mb)} disponibles`, `de ${gb(t.mem_total_mb)} · ${uso}% en uso`, nivel(uso, 88, 96), uso);
      } else pintar("memoria", "—", "Android no deja leerla");

      // CPU y temperatura
      const extra = [t.nucleos ? `${t.nucleos} núcleos` : "", t.carga != null ? `carga ${t.carga}` : ""].filter(Boolean).join(" · ");
      pintar("cpu", t.cpu_audio != null ? `${t.cpu_audio}%` : "—", `de un núcleo para grabar${extra ? " · " + extra : ""}`, nivel(t.cpu_audio, 80, 150));
      // temperatura de la batería (la del procesador que deja ver Android no es confiable)
      const temp = t.temperatura;
      const tt = sonda.querySelector('.tarjeta[data-k="temperatura"]');
      const estadoTemp = temp == null ? "" : temp < 35 ? "normal" : temp < 42 ? "tibia: está bien, pero vigílala" : temp < 45 ? "caliente: dale sombra" : "muy caliente: sácala del sol";
      pintar("temperatura", temp != null ? `${Math.round(temp)} °C` : "—",
        temp == null ? "Instala Termux:API para verla" : `de la batería · ${estadoTemp}`,
        temp == null ? "apagado" : temp < 35 ? "ok" : temp < 45 ? "alerta" : "critico");
      tt.querySelector(".t-escala").hidden = tt.querySelector(".t-escala-eje").hidden = temp == null;
      if (temp != null) tt.querySelector(".t-escala i").style.left = `${Math.max(0, Math.min(100, ((temp - 15) / 40) * 100))}%`;

      // batería y Wi-Fi (necesitan Termux:API)
      if (t.bateria != null) {
        const est = { CHARGING: "cargando", FULL: "llena", DISCHARGING: "descargando: ¿está conectada?", NOT_CHARGING: "no está cargando" }[t.estado_bateria] || "";
        const mal = /DISCHARGING|NOT_CHARGING/.test(t.estado_bateria || "");
        pintar("bateria", `${t.bateria}%`, est, mal ? "alerta" : nivel(t.bateria, 40, 20, true), t.bateria);
      } else pintar("bateria", "—", "Instala Termux:API para verla", "apagado");
      // conexión: Wi-Fi o datos móviles, con barras de señal (0 a 4, como en el teléfono)
      const red = { lte: "4G", nr: "5G", nr_nsa: "5G", hspap: "3G", hspa: "3G", umts: "3G", edge: "2G", gprs: "2G" }[(t.red_movil || "").toLowerCase()] || (t.red_movil || "").toUpperCase();
      const CALIDAD = ["muy débil", "débil", "aceptable", "buena", "excelente"];
      const escalon = (v, cortes) => (v == null ? null : cortes.filter((c) => v >= c).length);
      const enWifi = t.conexion === "wifi" || (!t.conexion && t.wifi_dbm != null && t.wifi_dbm > -100);
      let barras = null;
      if (enWifi && t.wifi_dbm != null) {
        barras = escalon(t.wifi_dbm, [-85, -75, -67, -60]);
        pintar("conexion", `Wi-Fi · señal ${CALIDAD[barras]}`,
          `${t.wifi_dbm} dBm${t.operador ? ` · si se cae, sube por datos de ${t.operador}` : ""}`,
          barras >= 2 ? "ok" : barras === 1 ? "alerta" : "critico");
      } else if (t.conexion === "datos") {
        barras = t.senal_nivel != null ? Math.max(0, Math.min(4, t.senal_nivel)) : escalon(t.senal_dbm, [-120, -110, -100, -90]);
        pintar("conexion", `${red || "Datos"}${barras != null ? ` · señal ${CALIDAD[barras]}` : ""}`,
          [`datos móviles${t.operador ? " de " + t.operador : ""}`, t.senal_dbm != null ? `${t.senal_dbm} dBm` : "",
            `graba a ${t.bitrate} para gastar menos`].filter(Boolean).join(" · "),
          barras == null ? "" : barras >= 2 ? "ok" : barras === 1 ? "alerta" : "critico");
      } else pintar("conexion", "—", t.termux_api ? "todavía no se sabe si va por Wi-Fi o datos" : "Instala Termux:API para verla", "apagado");
      const tc = sonda.querySelector('.tarjeta[data-k="conexion"]');
      tc.querySelector(".t-senal").hidden = tc.querySelector(".t-senal-eje").hidden = barras == null;
      if (barras != null) {
        tc.querySelectorAll(".t-senal span").forEach((b, n) => b.classList.toggle("on", n < barras));
        tc.querySelectorAll(".t-senal-eje span").forEach((b, n) => b.classList.toggle("actual", n === barras - 1));
      }

      // ubicación (pública, redondeada a ~1 km)
      if (t.lat != null && t.lon != null) {
        const edad = t.ubicacion_s != null ? Math.round(t.ubicacion_s / 60) : null;
        pintar("ubicacion", `${t.lat.toFixed(2)}, ${t.lon.toFixed(2)}`,
          `aproximada (~1 km) · precisión del teléfono ±${t.precision_m ?? "?"} m${edad != null ? ` · hace ${hace(edad)}` : ""}`,
          edad != null && edad > 180 ? "alerta" : "");
      } else pintar("ubicacion", "—", t.termux_api ? "Dale a Termux:API permiso de ubicación «todo el tiempo»" : "Instala Termux:API para verla", "apagado");

      // datos usados hoy (importa con datos móviles)
      const mb = d.mb_hoy ?? 0;
      const tamano = (m) => m >= 1024 ? `${(m / 1024).toFixed(1)} GB` : `${Math.round(m)} MB`;
      const horasHoy = (d.subidos_hoy || 0) * (t.bloque_s || 600) / 3600;
      const [hi, hf] = ((t.horario || "0400-2000").match(/\d{4}/g) || ["0400", "2000"]).map((x) => +x.slice(0, 2) + +x.slice(2) / 60);
      const horasDia = hf > hi ? hf - hi : 16;
      pintar("datos", tamano(mb),
        horasHoy >= 0.5 ? `subidos hoy · a este ritmo ≈ ${tamano(mb / horasHoy * horasDia * 30)} al mes` : "subidos hoy · la estimación mensual sale tras media hora");

      // micrófono y formato del audio
      const [, hz, canales] = (t.fuente || "").split(",");
      const formato = hz ? `${(hz / 1000).toFixed(1)} kHz ${canales === "1" ? "mono" : "estéreo"} → Opus ${t.bitrate || ""}` : "";
      if (t.nivel_db != null) {
        const n = t.nivel_db;
        const estadoMic = n < -70 ? "casi no entra sonido" : n > -15 ? "muy fuerte: ¿viento o ruido?" : "nivel del último bloque";
        pintar("microfono", `${Math.round(n)} dB`, [estadoMic, formato].filter(Boolean).join(" · "),
          n < -70 || n > -15 || (hz && hz < 32000) ? "alerta" : "ok");
      } else pintar("microfono", "—", formato || "se mide al subir cada bloque");
      const cola = t.cola ?? 0;
      pintar("cola", `${cola} ${cola === 1 ? "bloque" : "bloques"}`, `${t.cola_mb ?? 0} MB por subir (incluye el que se está grabando)`, nivel(cola, 4, 12));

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
            className: estadoH, title: desconocida ? `${h}:00 · sin dato` : `${h}:00 · ${c} ${c === 1 ? "bloque" : "bloques"}`,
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
        ? `${subidos} ${subidos === 1 ? "bloque" : "bloques"} · por hora: verde completa, ámbar a medias, rojo sin audio`
        : `en ${subidos} ${subidos === 1 ? "bloque" : "bloques"} de ${Math.round(bloque / 60)} min`, claseHoy);

      // estabilidad: fallos y reinicios de la última hora, y desde cuándo corre sin parar
      const f = t.fallos_1h ?? 0, r = t.reinicios_1h ?? 0;
      const desde = t.estacion_s != null
        ? new Date(Date.parse(t.ts) - t.estacion_s * 1000).toLocaleTimeString("es-GT", { hour: "numeric", minute: "2-digit", timeZone: "America/Guatemala" })
        : null;
      const sinParar = desde ? `corriendo sin parar desde las ${desde} (${dur(t.estacion_s)})` : "";
      const encendido = t.uptime_s != null ? `teléfono encendido hace ${dur(t.uptime_s)}` : "";
      const problemas = [f ? `${f} ${f === 1 ? "fallo" : "fallos"} de subida` : "", r ? `${r} ${r === 1 ? "reinicio" : "reinicios"}` : ""].filter(Boolean).join(" · ");
      pintar("estabilidad", problemas || "Sin problemas",
        [problemas ? "en la última hora" : "ni fallos ni reinicios en la última hora", sinParar, encendido].filter(Boolean).join(" · "),
        f > 2 || r > 3 ? "alerta" : "ok", null, "Estable");
      const hora = new Date(t.ts).toLocaleTimeString("es-GT", { hour: "numeric", minute: "2-digit", timeZone: "America/Guatemala" });
      sonda.querySelector(".s-pie").textContent =
        `Reporte de las ${hora} · versión ${t.version || "?"} · horario ${(t.horario || "").replace(/(\d\d)(\d\d)/g, "$1:$2").replace(/^0/, "").replace("-0", "–").replace("-", "–")} · bloques de ${Math.round(bloque / 60)} min`;
    };
    actualizar();
    setInterval(actualizar, 30000);
  }

  // ---------- estado de la estación
  const estado = document.querySelector(".estado");
  if (!estado) return;
  const texto = estado.querySelector(".estado-texto");
  const inicio = estado.dataset.inicio || "04:00";
  const fin = estado.dataset.fin || "20:00";
  const corta = (hhmm) => hhmm.replace(/^0(\d)/, "$1");
  const hace = (min) =>
    min < 60 ? `${min} min` : min < 48 * 60 ? `${Math.round(min / 60)} h` : `${Math.round(min / 1440)} días`;
  const ahoraGT = new Intl.DateTimeFormat("en-GB", {
    timeZone: "America/Guatemala", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).format(new Date());
  const enHorario = ahoraGT >= inicio && ahoraGT < fin;

  fetch("/api/estado", { cache: "no-store" })
    .then((r) => r.json())
    .then((d) => {
      const a = d.actualizacion || {};
      if (barra && a.pedida && a.atendida !== a.pedida && Date.now() - Date.parse(a.pedida) < 20 * 60e3) {
        // alguien lo pidió hace poco: mostrar el progreso, salvo que GitHub ya haya terminado
        fetch("/api/actualizar", { cache: "no-store" }).then((r) => r.json()).then((x) => {
          const c = x.corrida;
          const terminado = c && c.estado === "completed" && Date.parse(c.creada) >= Date.parse(a.pedida) - 60e3;
          if (!terminado) procesando(a.pedida);
        }).catch(() => {});
      }
      if (!d.ultima_subida) {
        texto.textContent = "La estación todavía no ha subido audio.";
        return;
      }
      const min = d.minutos;
      const tel = d.telefono || {};
      const bateria = tel.bateria != null && tel.minutos <= 30 ? ` · batería ${tel.bateria}%` : "";
      if (enHorario && min <= 25) {
        estado.classList.add("en-linea");
        texto.textContent = `Escuchando ahora · último audio hace ${hace(min)}${bateria}`;
      } else if (enHorario) {
        estado.classList.add("sin-senal");
        texto.textContent = `Sin señal de la sonda desde hace ${hace(min)}`;
      } else {
        texto.textContent = `En pausa · graba de ${corta(inicio)} a ${corta(fin)}`;
      }
    })
    .catch(() => (texto.textContent = "No se pudo consultar la estación."));
})();
