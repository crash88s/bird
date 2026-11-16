// Mapa de la sonda: dónde se escuchó cada especie (zonas aproximadas, ver datos/mapa.json).
(() => {
  const nodos = document.querySelectorAll(".mapa");
  if (!nodos.length || !window.L) return;

  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const EN = document.documentElement.lang === "en";
  const T = (es, en) => (EN ? en : es);
  const pre = EN ? "/en" : "";
  const MESES = EN ? ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    : ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  const fecha = (f) => {
    const [, m, d] = f.split("-").map(Number);
    return EN ? `${MESES[m - 1]} ${d}` : `${d} ${MESES[m - 1]}`;
  };
  const cuantas = (n) => `${n} ${n === 1 ? T("especie", "species") : T("especies", "species")}`;
  const el = (tag, props = {}, ...hijos) => {
    const n = Object.assign(document.createElement(tag), props);
    n.append(...hijos.filter((h) => h != null));
    return n;
  };

  const popup = (lugar, especies, km) =>
    el("div", { className: "mapa-popup" },
      el("p", { className: "mp-titulo" }, cuantas(especies.length)),
      el("p", { className: "mp-nota" }, `${T("Zona aproximada", "Approximate area")} (~${km} km) · ${lugar.dias.length} ${lugar.dias.length === 1 ? T("día", "day") : T("días", "days")}`),
      el("ul", {}, ...especies.slice(0, 12).map((x) =>
        el("li", {},
          x.foto ? el("img", { src: x.foto, alt: "", loading: "lazy" }) : el("span", { className: "mp-sin-foto" }),
          el("span", {},
            el("a", { href: `${pre}/especies/#${x.slug}` }, x.nombre),
            el("small", {}, ` · ${x.n} ${x.n === 1 ? T("detección", "detection") : T("detecciones", "detections")} · ${T("última", "last")}: ${fecha(x.ultima)}`))))),
      especies.length > 12 ? el("p", { className: "mp-nota" }, T(`y ${especies.length - 12} más`, `and ${especies.length - 12} more`)) : null);

  fetch(nodos[0].dataset.datos || "/datos/mapa.json", { cache: "no-store" })
    .then((r) => r.json())
    .then((datos) => nodos.forEach((nodo) => pintar(nodo, datos)))
    .catch(() => {});

  function pintar(nodo, datos) {
    const dia = nodo.dataset.fecha || "";
    const km = Math.round((datos.precision_m / 1000) * 10) / 10;
    const mapa = L.map(nodo.querySelector(".mapa-lienzo"), { scrollWheelZoom: false, zoomControl: true });
    // teselas de OpenStreetMap (sin llave); el tono de papel y el modo oscuro se los da el CSS
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 16,
      attribution: `&copy; <a href="https://www.openstreetmap.org/copyright">${T("colaboradores de OpenStreetMap", "OpenStreetMap contributors")}</a>`,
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
        m.bindTooltip(cuantas(especies.length));
        m.addTo(capa);
        puntos.push([lugar.lat, lugar.lon]);
      }
      if (puntos.length) mapa.fitBounds(puntos, { padding: [50, 50], maxZoom: 13 });
      else mapa.setView(datos.centro, 11);
      const zonas = `${puntos.length} ${puntos.length === 1 ? T("zona", "area") : T("zonas", "areas")}`;
      resumen.textContent = puntos.length
        ? T(`${cuantas(total.size)} en ${zonas}. Toca un punto para ver cuáles.`, `${cuantas(total.size)} in ${zonas}. Tap a point to see which.`)
        : T("Todavía no hay ubicaciones para mostrar.", "No locations to show yet.");
    };
    // al cambiar de claro a oscuro, los puntos toman los colores nuevos
    document.addEventListener("aves:tema", () =>
      capa.eachLayer((m) => m.setStyle({ color: css("--superficie"), fillColor: css("--verde") })));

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
