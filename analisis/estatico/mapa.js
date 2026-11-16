// Mapa de la sonda: dónde se escuchó cada especie (zonas aproximadas, ver datos/mapa.json).
(() => {
  const nodos = document.querySelectorAll(".mapa");
  if (!nodos.length || !window.L) return;

  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const oscuro = matchMedia("(prefers-color-scheme: dark)").matches;
  const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  const fecha = (f) => {
    const [, m, d] = f.split("-").map(Number);
    return `${d} ${MESES[m - 1]}`;
  };
  const el = (tag, props = {}, ...hijos) => {
    const n = Object.assign(document.createElement(tag), props);
    n.append(...hijos.filter((h) => h != null));
    return n;
  };

  const popup = (lugar, especies, km) =>
    el("div", { className: "mapa-popup" },
      el("p", { className: "mp-titulo" }, `${especies.length} ${especies.length === 1 ? "especie" : "especies"}`),
      el("p", { className: "mp-nota" }, `Zona aproximada (~${km} km) · ${lugar.dias.length} ${lugar.dias.length === 1 ? "día" : "días"}`),
      el("ul", {}, ...especies.slice(0, 12).map((x) =>
        el("li", {},
          x.foto ? el("img", { src: x.foto, alt: "", loading: "lazy" }) : el("span", { className: "mp-sin-foto" }),
          el("span", {},
            el("a", { href: `/especies/#${x.slug}` }, x.nombre),
            el("small", {}, ` · ${x.n} ${x.n === 1 ? "detección" : "detecciones"} · última: ${fecha(x.ultima)}`))))),
      especies.length > 12 ? el("p", { className: "mp-nota" }, `y ${especies.length - 12} más`) : null);

  fetch("/datos/mapa.json", { cache: "no-store" })
    .then((r) => r.json())
    .then((datos) => nodos.forEach((nodo) => pintar(nodo, datos)))
    .catch(() => {});

  function pintar(nodo, datos) {
    const dia = nodo.dataset.fecha || "";
    const km = Math.round((datos.precision_m / 1000) * 10) / 10;
    const mapa = L.map(nodo.querySelector(".mapa-lienzo"), { scrollWheelZoom: false, zoomControl: true });
    L.tileLayer(`https://{s}.basemaps.cartocdn.com/${oscuro ? "dark_all" : "light_all"}/{z}/{x}/{y}{r}.png`, {
      subdomains: "abcd",
      maxZoom: 16,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>',
    }).addTo(mapa);
    mapa.attributionControl.setPrefix(false);
    const capa = L.layerGroup().addTo(mapa);
    const select = nodo.querySelector("select");
    const resumen = nodo.querySelector(".mapa-resumen");

    const dibujar = (slug) => {
      capa.clearLayers();
      const puntos = [];
      let total = new Set();
      for (const lugar of datos.lugares) {
        let especies = lugar.especies;
        if (dia) especies = especies.filter((x) => (lugar.por_dia[dia] || []).includes(x.slug));
        if (slug) especies = especies.filter((x) => x.slug === slug);
        if (!especies.length) continue;
        especies.forEach((x) => total.add(x.slug));
        const m = L.circleMarker([lugar.lat, lugar.lon], {
          radius: 8 + Math.min(14, Math.sqrt(especies.length) * 4),
          color: css("--superficie"),
          weight: 2,
          fillColor: css("--verde"),
          fillOpacity: 0.85,
        });
        m.bindPopup(popup(lugar, especies, km), { maxWidth: 300 });
        m.bindTooltip(`${especies.length} ${especies.length === 1 ? "especie" : "especies"}`);
        m.addTo(capa);
        puntos.push([lugar.lat, lugar.lon]);
      }
      if (puntos.length) mapa.fitBounds(puntos, { padding: [50, 50], maxZoom: 13 });
      else mapa.setView(datos.centro, 11);
      resumen.textContent = puntos.length
        ? `${total.size} ${total.size === 1 ? "especie" : "especies"} en ${puntos.length} ${puntos.length === 1 ? "zona" : "zonas"}. Toca un punto para ver cuáles.`
        : "Todavía no hay ubicaciones para mostrar.";
    };

    if (select) {
      const inicial = new URLSearchParams(location.search).get("especie") || "";
      if ([...select.options].some((o) => o.value === inicial)) select.value = inicial;
      select.addEventListener("change", () => {
        const url = new URL(location.href);
        select.value ? url.searchParams.set("especie", select.value) : url.searchParams.delete("especie");
        history.replaceState(null, "", url);
        dibujar(select.value);
      });
      dibujar(select.value);
    } else {
      dibujar("");
    }
  }
})();
