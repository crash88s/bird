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
