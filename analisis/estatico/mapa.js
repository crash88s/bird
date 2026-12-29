// Mapa de la sonda: dónde se escuchó cada especie (zonas aproximadas, ver datos/mapa.json).
// Cada zona es la foto de un ave que se oyó ahí (sin repetir entre zonas), con el número de especies. En la página del mapa,
// tocarla abre abajo la ficha de la zona; en la página de un día, una ventanita.
(() => {
  const nodos = document.querySelectorAll(".mapa");
  if (!nodos.length || !window.L) return;

  const EN = document.documentElement.lang === "en";
  const T = (es, en) => (EN ? en : es);
  const pre = EN ? "/en" : "";
  const MESES = EN ? ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    : ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  const fecha = (f) => {
    const [a, m, d] = f.split("-").map(Number);
    const anio = a !== new Date().getFullYear() ? ` ${a}` : "";
    return EN ? `${MESES[m - 1]} ${d}${anio}` : `${d} ${MESES[m - 1]}${anio}`;
  };
  const num = (n) => n.toLocaleString(EN ? "en-US" : "es-GT");
  const cuantas = (n) => `${n} ${n === 1 ? T("especie", "species") : T("especies", "species")}`;
  const dias = (n) => `${n} ${n === 1 ? T("día", "day") : T("días", "days")}`;
  const detecciones = (n) => `${num(n)} ${n === 1 ? T("detección", "detection") : T("detecciones", "detections")}`;
  const el = (tag, props = {}, ...hijos) => {
    const n = Object.assign(document.createElement(tag), props);
    n.append(...hijos.filter((h) => h != null && h !== false));
    return n;
  };
  const insignia = (x) => x.rareza
    ? el("span", { className: `rareza r-${x.rareza[0]}` }, el("span", { className: "gemas", ariaHidden: "true" }, "◆".repeat(x.rareza[2])), x.rareza[1])
    : null;
  // Variedad: si varias zonas tienen la misma ave como la más escuchada (p. ej. la paloma), cada una muestra un ave
  // distinta. Primero eligen las zonas con menos aves (tienen menos opciones); cada una toma, en su orden (la más
  // escuchada primero), la primera con foto que ninguna otra zona usa. Si ya no quedan, repite la más escuchada.
  const caras = (marcadores) => {
    const usadas = new Set();
    [...marcadores].sort((a, b) => a.especies.length - b.especies.length).forEach((m) => {
      // las más vistosas primero: nada de palomas ni tórtolas si hay otra (x.p), y de las raras a las comunes
      const conFoto = m.especies.filter((x) => x.foto)
        .sort((a, b) => (a.p || 0) - (b.p || 0) || (a.geo ?? 1) - (b.geo ?? 1) || b.n - a.n);
      m.cara = conFoto.find((x) => !usadas.has(x.slug)) || conFoto[0] || null;
      if (m.cara) usadas.add(m.cara.slug);
      m.marcador.setIcon(icono(m.especies, m.lugar, false, m.cara));
    });
  };

  // Zonas muy juntas: las fotos se tapaban. Se apartan en pantalla (solo el dibujo, no la ubicación) lo justo para
  // que se vean las dos; se recalcula al acercar o alejar.
  const separar = (mapa, marcadores) => {
    const ps = marcadores.map((m) => {
      const el = m.marcador.getElement();
      const pin = el && el.querySelector(".pin");
      if (pin) pin.style.translate = "";
      return { pin, p: mapa.latLngToContainerPoint(m.marcador.getLatLng()), d: { x: 0, y: 0 },
        r: (m.marcador.options.icon.options.iconSize[0] || 50) / 2 };
    });
    for (let vuelta = 0; vuelta < 12; vuelta++) {
      let movio = false;
      for (let i = 0; i < ps.length; i++) for (let j = i + 1; j < ps.length; j++) {
        const a = ps[i], b = ps[j];
        let dx = (b.p.x + b.d.x) - (a.p.x + a.d.x), dy = (b.p.y + b.d.y) - (a.p.y + a.d.y);
        let dist = Math.hypot(dx, dy);
        const minimo = a.r + b.r + 6;
        if (dist >= minimo) continue;
        if (dist < 0.5) { dx = 1; dy = 0; dist = 1; }
        const empuje = (minimo - dist) / 2;
        a.d.x -= (dx / dist) * empuje; a.d.y -= (dy / dist) * empuje;
        b.d.x += (dx / dist) * empuje; b.d.y += (dy / dist) * empuje;
        movio = true;
      }
      if (!movio) break;
    }
    ps.forEach((x) => { if (x.pin && (x.d.x || x.d.y)) x.pin.style.translate = `${x.d.x.toFixed(1)}px ${x.d.y.toFixed(1)}px`; });
  };

  // sin foto: el quetzal del sitio (viene en un <template> de la página)
  const QUETZAL = (document.querySelector("template.ave-svg") || {}).innerHTML || "";

  // la "chincheta": foto redonda de un ave de la zona (ver caras()), con la cuenta de especies
  const icono = (especies, lugar, activo, elegida) => {
    const n = especies.length;
    const tam = Math.round(46 + Math.min(22, Math.sqrt(n) * 6));
    const foto = elegida || especies.find((x) => x.foto);
    const cara = foto ? `<img src="${foto.foto}" alt="" loading="lazy"${foto.vertical ? ' class="vertical"' : ""}>` : `<span class="pin-sin">${QUETZAL}</span>`;
    return L.divIcon({
      className: `pin-ave${lugar.actual ? " pin-actual" : ""}${activo ? " pin-activo" : ""}`,
      html: `<span class="pin">${cara}<b>${n}</b></span>`,
      iconSize: [tam, tam],
      iconAnchor: [tam / 2, tam / 2],
    });
  };

  const nombreZona = (lugar) => lugar.nombre || T("Zona sin nombre", "Unnamed area");

  // la descubrió una estación invitada: su nombre, en dorado
  const hallazgo = (x) => x.inv ? el("a", { className: "chip-hallazgo chip-simple", href: `${pre}/estacion/${x.inv[0]}/` },
    el("span", {}, T("★ La descubrió ", "★ Discovered by "), el("b", {}, T(`«${x.inv[1]}»`, `“${x.inv[1]}”`)))) : null;

  // ficha de una zona (debajo del mapa)
  const ficha = (lugar, especies, km, todas) => {
    const n = especies.length;
    const fechas = lugar.dias;
    const chips = [cuantas(n), dias(fechas.length)];
    if (fechas.length) chips.push(fechas.length > 1 ? `${fecha(fechas[0])} – ${fecha(fechas[fechas.length - 1])}` : fecha(fechas[0]));
    const max = Math.max(...especies.map((x) => x.n), 1);
    const LIMITE = 12;
    const lista = el("ul", { className: "zona-aves" }, ...especies.map((x, i) =>
      el("li", { hidden: !todas && i >= LIMITE },
        el("a", { className: x.vertical ? "za-foto vertical" : "za-foto", href: `${pre}/especie/${x.slug}/`, ariaLabel: x.nombre,
          style: x.vertical && x.color ? `background:${x.color}` : "" },
          x.foto ? el("img", { src: x.foto, alt: "", loading: "lazy" }) : el("span", { className: "pin-sin", innerHTML: QUETZAL }),
          i < 3 ? el("span", { className: "za-pos" }, String(i + 1)) : null),
        el("div", { className: "za-txt" },
          el("a", { className: "za-nombre", href: `${pre}/especie/${x.slug}/` }, x.nombre),
          insignia(x),
          hallazgo(x),
          el("span", { className: "za-barra", title: detecciones(x.n) }, el("span", { style: `width:${Math.max(3, (x.n / max) * 100)}%` })),
          el("small", {}, `${detecciones(x.n)} · ${dias(x.dias)} · ${T("última", "last")}: ${fecha(x.ultima)}`)))));
    const mas = especies.length > LIMITE && !todas
      ? el("button", { type: "button", className: "zona-mas" }, T(`Ver las ${especies.length}`, `Show all ${especies.length}`))
      : null;
    if (mas) mas.addEventListener("click", () => { lista.querySelectorAll("li[hidden]").forEach((li) => (li.hidden = false)); mas.remove(); });
    return el("div", { className: "zona-ficha" },
      el("div", { className: "zona-cabeza" },
        el("div", {},
          el("p", { className: "zona-etq" }, lugar.actual ? T("La sonda está aquí", "The probe is here") : T(`Zona aproximada (~${km} km)`, `Approximate area (~${km} km)`)),
          el("h3", {}, nombreZona(lugar))),
        el("div", { className: "zona-chips" }, ...chips.map((c) => el("span", {}, c)))),
      lista, mas);
  };

  // ventanita (página de un día): lo esencial
  const ventana = (lugar, especies) =>
    el("div", { className: "mapa-popup" },
      el("p", { className: "mp-titulo" }, nombreZona(lugar)),
      el("p", { className: "mp-nota" }, cuantas(especies.length)),
      el("ul", {}, ...especies.slice(0, 8).map((x) =>
        el("li", {},
          x.foto ? el("img", { src: x.foto, alt: "", loading: "lazy" }) : el("span", { className: "mp-sin-foto" }),
          el("span", {}, el("a", { href: `${pre}/especie/${x.slug}/` }, x.nombre), el("small", {}, detecciones(x.n)), hallazgo(x))))),
      especies.length > 8 ? el("p", { className: "mp-nota" }, T(`y ${especies.length - 8} más`, `and ${especies.length - 8} more`)) : null);

  // vistas del mapa (Esri, sin llave): satélite, satélite con nombres, calles y relieve. La elegida se recuerda.
  const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/";
  const esri = (servicio, atribucion) => L.tileLayer(`${ESRI}${servicio}/MapServer/tile/{z}/{y}/{x}`, { maxZoom: 18, attribution: atribucion });
  const DE_ESRI = '&copy; <a href="https://www.esri.com/">Esri</a>';
  const VISTAS = [
    ["satelite", T("Satélite", "Satellite"), () => [esri("World_Imagery", `${T("Imágenes", "Imagery")} ${DE_ESRI}, Maxar, Earthstar Geographics`)]],
    ["hibrido", T("Híbrido", "Hybrid"), () => [esri("World_Imagery", `${T("Imágenes", "Imagery")} ${DE_ESRI}, Maxar, Earthstar Geographics`),
      esri("Reference/World_Boundaries_and_Places", `${T("Nombres", "Labels")} ${DE_ESRI}`)]],
    ["calles", T("Calles", "Streets"), () => [esri("World_Street_Map", `${DE_ESRI}, HERE, Garmin, USGS, &copy; OpenStreetMap`)]],
    ["relieve", T("Relieve", "Terrain"), () => [esri("World_Topo_Map", `${DE_ESRI}, HERE, Garmin, USGS, NGA, &copy; OpenStreetMap`)]],
  ];
  const CLAVE_VISTA = "aves-mapa-vista";
  const vistaGuardada = () => { try { return localStorage.getItem(CLAVE_VISTA) || "satelite"; } catch { return "satelite"; } };
  const mapas = [];
  function ponerVistas(mapa) {
    let capas = [];
    const usar = (clave) => {
      const v = VISTAS.find((x) => x[0] === clave) || VISTAS[0];
      capas.forEach((c) => mapa.removeLayer(c));
      capas = v[2]();
      capas.forEach((c) => c.addTo(mapa));
      boton.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.vista === v[0])));
      mapa.getContainer().dataset.vista = v[0];
    };
    const Control = L.Control.extend({
      onAdd() {
        const caja = L.DomUtil.create("div", "mapa-vistas");
        caja.setAttribute("role", "group");
        caja.setAttribute("aria-label", T("Vista del mapa", "Map view"));
        caja.innerHTML = VISTAS.map(([k, nombre]) => `<button type="button" data-vista="${k}" aria-pressed="false">${nombre}</button>`).join("");
        L.DomEvent.disableClickPropagation(caja);
        L.DomEvent.disableScrollPropagation(caja);
        caja.addEventListener("click", (ev) => {
          const b = ev.target.closest("button[data-vista]");
          if (!b) return;
          try { localStorage.setItem(CLAVE_VISTA, b.dataset.vista); } catch {}
          mapas.forEach((m) => m(b.dataset.vista));  // si hay más de un mapa en la página, cambian juntos
          window.avesEvento?.("mapa_vista", b.dataset.vista);
        });
        return caja;
      },
    });
    const control = new Control({ position: "topright" }).addTo(mapa);
    const boton = [...control.getContainer().querySelectorAll("button")];
    mapas.push(usar);
    usar(vistaGuardada());
  }

  fetch(nodos[0].dataset.datos || "/datos/mapa.json", { cache: "no-store" })
    .then((r) => r.json())
    .then((datos) => nodos.forEach((nodo) => pintar(nodo, datos)))
    .catch(() => {});

  function pintar(nodo, datos) {
    const dia = nodo.dataset.fecha || "";
    const conFicha = nodo.dataset.ficha === "1";
    const km = Math.round((datos.precision_m / 1000) * 10) / 10;
    const mapa = L.map(nodo.querySelector(".mapa-lienzo"), { scrollWheelZoom: false, zoomControl: true });
    mapa.attributionControl.setPrefix(false);
    ponerVistas(mapa);
    const capa = L.layerGroup().addTo(mapa);
    const resumen = nodo.querySelector(".mapa-resumen");
    const panel = nodo.querySelector(".mapa-zona");
    let marcadores = [];
    mapa.on("zoomend", () => separar(mapa, marcadores));

    const elegir = (item, desplazar) => {
      marcadores.forEach((m) => m.marcador.setIcon(icono(m.especies, m.lugar, m === item, m.cara)));
      separar(mapa, marcadores);
      if (!panel) return;
      panel.replaceChildren(ficha(item.lugar, item.especies, km));
      panel.hidden = false;
      if (desplazar) {
        const r = panel.getBoundingClientRect();
        if (r.top > innerHeight - 120 || r.top < 0) panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
    };

    const dibujar = (slug) => {
      capa.clearLayers();
      marcadores = [];
      const total = new Set();
      for (const lugar of datos.lugares) {
        let especies = lugar.especies;
        if (dia) especies = especies.filter((x) => (lugar.por_dia[dia] || []).includes(x.slug));
        if (slug) especies = especies.filter((x) => x.slug === slug);
        if (!especies.length) continue;
        especies.forEach((x) => total.add(x.slug));
        const marcador = L.marker([lugar.lat, lugar.lon], { icon: icono(especies, lugar, false), riseOnHover: true, keyboard: true,
          title: `${nombreZona(lugar)} · ${cuantas(especies.length)}` });
        const item = { marcador, lugar, especies };
        marcador.bindTooltip(`<strong>${nombreZona(lugar)}</strong><br>${cuantas(especies.length)} · ${dias(lugar.dias.length)}`,
          { direction: "top", offset: [0, -28], className: "pin-tip" });
        if (conFicha) marcador.on("click", () => { elegir(item, true); window.avesEvento?.("mapa_zona", nombreZona(lugar)); });
        else marcador.bindPopup(ventana(lugar, especies), { maxWidth: 280 });
        marcador.addTo(capa);
        marcadores.push(item);
      }
      caras(marcadores);
      const puntos = marcadores.map((m) => [m.lugar.lat, m.lugar.lon]);
      if (puntos.length) mapa.fitBounds(puntos, { padding: [60, 60], maxZoom: 13 });
      else mapa.setView(datos.centro, 11);
      separar(mapa, marcadores);
      const zonas = `${puntos.length} ${puntos.length === 1 ? T("zona", "area") : T("zonas", "areas")}`;
      resumen.textContent = puntos.length
        ? (conFicha
          ? T(`${cuantas(total.size)} en ${zonas}. Toca una foto para ver las aves de esa zona.`, `${cuantas(total.size)} in ${zonas}. Tap a photo to see that area's birds.`)
          : T(`${cuantas(total.size)} en ${zonas}. Toca la foto para ver cuáles.`, `${cuantas(total.size)} in ${zonas}. Tap the photo to see which.`))
        : T("Todavía no hay ubicaciones para mostrar.", "No locations to show yet.");
      // de entrada, la ficha de donde está la sonda (o la zona con más especies)
      if (panel) {
        if (!marcadores.length) { panel.hidden = true; return; }
        const inicial = marcadores.find((m) => m.lugar.actual) || [...marcadores].sort((a, b) => b.especies.length - a.especies.length)[0];
        elegir(inicial, false);
      }
    };

    // filtro por especie (solo en la página del mapa): fichas con foto y un buscador
    const filtro = nodo.querySelector(".mapa-filtro");
    if (filtro) {
      const botones = [...filtro.querySelectorAll("button[data-especie]")];
      const buscador = filtro.querySelector("input");
      const estado = filtro.querySelector(".mf-estado");
      const vacio = filtro.querySelector(".mf-vacio");
      const listaF = filtro.querySelector(".mf-lista");
      const normal = (x) => x.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
      let actual = new URLSearchParams(location.search).get("especie") || "";
      if (!botones.some((b) => b.dataset.especie === actual)) actual = "";
      const marcar = (centrar) => {
        let elegido = null;
        for (const b of botones) {
          const si = b.dataset.especie === actual;
          b.setAttribute("aria-pressed", String(si));
          if (si) elegido = b;
        }
        const nombre = elegido && actual ? elegido.querySelector("strong").textContent : "";
        estado.innerHTML = "";
        if (nombre) {
          const quitar = el("button", { type: "button", className: "mf-quitar" }, T("Ver todas", "Show all"));
          quitar.addEventListener("click", () => elegir_especie(""));
          estado.append(T("Solo: ", "Only: "), el("strong", {}, nombre), quitar);
        }
        // que la ficha elegida quede a la vista dentro de la tira
        if (centrar && elegido && listaF.scrollWidth > listaF.clientWidth) {
          const r = elegido.getBoundingClientRect(), c = listaF.getBoundingClientRect();
          listaF.scrollBy({ left: r.left - c.left - (c.width - r.width) / 2, behavior: "smooth" });
        }
      };
      const elegir_especie = (slug) => {
        actual = actual === slug ? "" : slug;   // tocar la misma otra vez la quita
        const url = new URL(location.href);
        actual ? url.searchParams.set("especie", actual) : url.searchParams.delete("especie");
        history.replaceState(null, "", url);
        marcar(false);
        dibujar(actual);
        if (actual) window.avesEvento?.("mapa_especie", actual);
      };
      listaF.addEventListener("click", (ev) => {
        const b = ev.target.closest("button[data-especie]");
        if (b) elegir_especie(b.dataset.especie);
      });
      buscador.addEventListener("input", () => {
        const q = normal(buscador.value);
        let visibles = 0;
        for (const b of botones) {
          const ok = !q || !b.dataset.especie || (b.dataset.buscar || "").includes(q);
          b.hidden = !ok;
          if (ok && b.dataset.especie) visibles += 1;
        }
        vacio.hidden = !q || visibles > 0;
        listaF.scrollLeft = 0;
      });
      marcar(true);
      dibujar(actual);
    } else {
      dibujar("");
    }
  }
})();
