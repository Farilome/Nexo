// Se carga en <head> y sin defer para aplicar el tema antes de pintar (evita parpadeo).
(function () {
  var guardado = null;
  try { guardado = localStorage.getItem("nexo.tema"); } catch (e) {}
  var oscuro = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.tema = guardado || (oscuro ? "oscuro" : "claro");
})();
