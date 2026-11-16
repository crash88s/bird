// Diario de aves: reproductor de cantos, tooltip de la gráfica y estado de la estación.

(() => {
  // ---------- reproductor: un solo <audio> para toda la página
  const audio = new Audio();
  audio.preload = "none";
  let actual = null;
  let cuadro = 0;

  const pintar = () => {
    if (actual && audio.duration) actual.style.setProperty("--p", audio.currentTime / audio.duration);
    if (actual && !audio.paused) cuadro = requestAnimationFrame(pintar);
  };
  const detener = () => {
    cancelAnimationFrame(cuadro);
    if (actual) {
      actual.classList.remove("sonando");
      actual.style.setProperty("--p", 0);
    }
    actual = null;
  };
  const tocar = (fig, desde = 0) => {
    if (actual !== fig) {
      detener();
      actual = fig;
      audio.src = fig.dataset.src;
    }
    audio.addEventListener("loadedmetadata", () => { if (desde) audio.currentTime = desde * audio.duration; }, { once: true });
    if (desde && audio.duration) audio.currentTime = desde * audio.duration;
    audio.play().then(() => {
      fig.classList.add("sonando");
      pintar();
    }).catch(() => detener());
  };

  document.addEventListener("click", (ev) => {
    const fig = ev.target.closest(".espectro");
    if (!fig || ev.target.closest("a")) return;
    const img = ev.target.closest("img");
    if (img && actual === fig && !audio.paused) {
      const r = img.getBoundingClientRect();
      audio.currentTime = ((ev.clientX - r.left) / r.width) * audio.duration;
      return;
    }
    if (actual === fig && !audio.paused) {
      audio.pause();
      fig.classList.remove("sonando");
      return;
    }
    if (img && actual !== fig) {
      const r = img.getBoundingClientRect();
      return tocar(fig, Math.max(0, (ev.clientX - r.left) / r.width - 0.02));
    }
    tocar(fig);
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
        texto.textContent = `Sin señal del teléfono desde hace ${hace(min)}`;
      } else {
        texto.textContent = `En pausa · graba de ${corta(inicio)} a ${corta(fin)}`;
      }
    })
    .catch(() => (texto.textContent = "No se pudo consultar la estación."));
})();
