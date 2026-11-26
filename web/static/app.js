"use strict";

(function () {
  const MAX_CARACTERES = 4000;
  const MAX_MENSAJES = 200;       // por conversación guardada
  const MAX_CONTEXTO = 40;        // mensajes que se reenvían si el servidor perdió la sesión
  const CLAVE = "nexo.conversaciones";
  const CLAVE_ANTIGUA = "nexo.chat";
  let preguntasFrecuentes = [];   // las sugiere NEXO desde /api/faq

  const $ = (id) => document.getElementById(id);
  const chat = $("chat"), formulario = $("formulario"), entrada = $("entrada");
  const btnEnviar = $("btn-enviar"), btnParar = $("btn-parar"), btnBajar = $("btn-bajar");
  const contador = $("contador"), estado = $("estado"), estadoTexto = $("estado-texto");
  const lateral = $("lateral"), velo = $("velo"), lista = $("lista"), buscar = $("buscar");
  const titulo = $("titulo"), btnMenu = $("btn-menu");

  class ErrorServidor extends Error {}

  let guardadas = [];             // conversaciones con al menos un mensaje
  let conv = nueva();             // conversación abierta (puede no estar aún en `guardadas`)
  let controlador = null;
  let ocupado = false;
  let ultimoTexto = "";

  // ------------------------------------------------------------ conversaciones
  function uid() {
    return (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2);
  }
  function nueva() {
    const ahora = new Date().toISOString();
    return { id: uid(), titulo: "", creada: ahora, actualizada: ahora, sesion: null, mensajes: [] };
  }
  // El título es la primera pregunta del usuario, recortada.
  function tituloDe(texto) {
    const t = texto.replace(/\s+/g, " ").trim();
    return t.length > 60 ? t.slice(0, 57).trimEnd() + "…" : t;
  }
  function tituloVisible(c) { return c.titulo || "Nueva conversación"; }

  function cargar() {
    try {
      const datos = JSON.parse(localStorage.getItem(CLAVE) || "null");
      if (datos && Array.isArray(datos.conversaciones)) guardadas = datos.conversaciones;
      else {
        // Migración del formato anterior (una sola conversación).
        const vieja = JSON.parse(localStorage.getItem(CLAVE_ANTIGUA) || "null");
        if (vieja && Array.isArray(vieja.mensajes) && vieja.mensajes.length) {
          const c = nueva();
          c.mensajes = vieja.mensajes;
          const primera = c.mensajes.find((m) => m.rol === "usuario");
          c.titulo = primera ? tituloDe(primera.texto) : "Conversación anterior";
          guardadas = [c];
        }
        localStorage.removeItem(CLAVE_ANTIGUA);
      }
    } catch (e) { guardadas = []; }
  }
  function persistir() {
    if (conv.mensajes.length && !guardadas.includes(conv)) guardadas.unshift(conv);
    conv.mensajes = conv.mensajes.slice(-MAX_MENSAJES);
    try { localStorage.setItem(CLAVE, JSON.stringify({ conversaciones: guardadas })); }
    catch (e) { /* cuota llena o modo privado: la sesión sigue funcionando en memoria */ }
  }

  function abrir(id) {
    const destino = guardadas.find((c) => c.id === id);
    if (!destino || destino === conv) { cerrarMenu(); return; }
    if (controlador) controlador.abort();
    conv = destino;
    pintarConversacion();
    cerrarMenu();
  }
  function empezarNueva() {
    if (controlador) controlador.abort();
    if (!conv.mensajes.length) { cerrarMenu(); entrada.focus(); return; }
    conv = nueva();
    pintarConversacion();
    cerrarMenu();
    entrada.focus();
  }
  function renombrar(c) {
    const nuevoTitulo = window.prompt("Nuevo título de la conversación:", c.titulo);
    if (nuevoTitulo === null || !nuevoTitulo.trim()) return;
    c.titulo = tituloDe(nuevoTitulo);
    persistir();
    pintarLista();
    if (c === conv) titulo.textContent = tituloVisible(conv);
  }
  function borrar(c) {
    if (!window.confirm("¿Eliminar «" + tituloVisible(c) + "»? No se puede deshacer.")) return;
    if (c.sesion) fetch("/api/conversaciones/" + encodeURIComponent(c.sesion), { method: "DELETE", keepalive: true }).catch(() => {});
    guardadas = guardadas.filter((x) => x !== c);
    if (c === conv) {
      if (controlador) controlador.abort();
      conv = nueva();
      pintarConversacion();
    }
    persistir();
    pintarLista();
  }

  // ---------------------------------------------------------- lista lateral
  function grupoDe(iso) {
    const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
    const dias = Math.floor((hoy - new Date(new Date(iso).setHours(0, 0, 0, 0))) / 86400000);
    if (dias <= 0) return "Hoy";
    if (dias === 1) return "Ayer";
    if (dias < 8) return "Últimos 7 días";
    if (dias < 31) return "Últimos 30 días";
    return "Anteriores";
  }

  function pintarLista() {
    const filtro = buscar.value.trim().toLowerCase();
    const visibles = guardadas
      .filter((c) => !filtro || c.titulo.toLowerCase().includes(filtro) || c.mensajes.some((m) => m.texto.toLowerCase().includes(filtro)))
      .sort((a, b) => b.actualizada.localeCompare(a.actualizada));
    lista.replaceChildren();
    if (!visibles.length) {
      lista.append(el("p", "vacio", filtro ? "Sin resultados." : "Aún no hay conversaciones guardadas."));
      return;
    }
    let grupoActual = "";
    visibles.forEach((c) => {
      const g = grupoDe(c.actualizada);
      if (g !== grupoActual) { lista.append(el("div", "grupo", g)); grupoActual = g; }
      const item = el("div", "item" + (c === conv ? " activa" : ""));
      const abrirBtn = el("button", "item-abrir", tituloVisible(c));
      abrirBtn.type = "button"; abrirBtn.title = tituloVisible(c);
      if (c === conv) abrirBtn.setAttribute("aria-current", "true");
      abrirBtn.addEventListener("click", () => abrir(c.id));
      const ren = el("button", "item-accion", "✎"); ren.type = "button";
      ren.setAttribute("aria-label", "Renombrar " + tituloVisible(c)); ren.title = "Renombrar";
      ren.addEventListener("click", () => renombrar(c));
      const del = el("button", "item-accion", "✕"); del.type = "button";
      del.setAttribute("aria-label", "Eliminar " + tituloVisible(c)); del.title = "Eliminar";
      del.addEventListener("click", () => borrar(c));
      item.append(abrirBtn, ren, del);
      lista.append(item);
    });
  }

  // ------------------------------------------------------------ menú móvil
  function abrirMenu() {
    lateral.classList.add("abierto"); velo.hidden = false; btnMenu.setAttribute("aria-expanded", "true");
  }
  function cerrarMenu() {
    lateral.classList.remove("abierto"); velo.hidden = true; btnMenu.setAttribute("aria-expanded", "false");
  }

  // ---------------------------------------------------------------- render
  const URL_RE = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(\*[^*\n]+\*)|(https?:\/\/[^\s<>"]+)/g;

  function el(etiqueta, clase, texto) {
    const nodo = document.createElement(etiqueta);
    if (clase) nodo.className = clase;
    if (texto !== undefined) nodo.textContent = texto;
    return nodo;
  }

  function enLinea(padre, texto) {
    let ultimo = 0, m;
    URL_RE.lastIndex = 0;
    while ((m = URL_RE.exec(texto)) !== null) {
      if (m.index > ultimo) padre.append(texto.slice(ultimo, m.index));
      const t = m[0];
      if (m[1]) padre.append(el("code", null, t.slice(1, -1)));
      else if (m[2]) padre.append(el("strong", null, t.slice(2, -2)));
      else if (m[3]) padre.append(el("em", null, t.slice(1, -1)));
      else {
        const limpio = t.replace(/[.,;:!?)]+$/, "");
        const a = el("a", null, limpio);
        a.href = limpio; a.target = "_blank"; a.rel = "noopener noreferrer nofollow";
        padre.append(a);
        URL_RE.lastIndex = m.index + limpio.length;
        ultimo = m.index + limpio.length;
        continue;
      }
      ultimo = m.index + t.length;
    }
    if (ultimo < texto.length) padre.append(texto.slice(ultimo));
  }

  function bloqueTexto(padre, texto) {
    texto.split(/\n{2,}/).forEach((bloque) => {
      const lineas = bloque.split("\n").filter((l) => l.trim() !== "");
      if (!lineas.length) return;
      const vineta = /^\s*[-*•]\s+/, numero = /^\s*\d+[.)]\s+/;
      const tipo = lineas.every((l) => vineta.test(l)) ? "ul" : lineas.every((l) => numero.test(l)) ? "ol" : null;
      if (tipo) {
        const ul = el(tipo);
        lineas.forEach((l) => { const li = el("li"); enLinea(li, l.replace(vineta, "").replace(numero, "")); ul.append(li); });
        padre.append(ul);
        return;
      }
      const p = el("p");
      lineas.forEach((l, i) => {
        if (i) p.append(document.createElement("br"));
        const t = l.match(/^#{1,6}\s+(.*)/);
        if (t) { const s = el("strong"); enLinea(s, t[1]); p.append(s); } else enLinea(p, l);
      });
      padre.append(p);
    });
  }

  // Markdown mínimo y seguro: todo se construye con nodos DOM, nunca con innerHTML.
  function renderizar(destino, texto) {
    const fragmento = document.createDocumentFragment();
    const re = /```[^\n`]*\n?([\s\S]*?)(```|$)/g;
    let ultimo = 0, m;
    while ((m = re.exec(texto)) !== null) {
      if (m.index > ultimo) bloqueTexto(fragmento, texto.slice(ultimo, m.index));
      const pre = el("pre"); pre.append(el("code", null, m[1].replace(/\n$/, "")));
      fragmento.append(pre);
      ultimo = m.index + m[0].length;
      if (m[0] === "") break;
    }
    if (ultimo < texto.length) bloqueTexto(fragmento, texto.slice(ultimo));
    destino.replaceChildren(fragmento);
  }

  function hora(iso) {
    return new Date(iso || Date.now()).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  function cercaDelFinal() { return chat.scrollHeight - chat.scrollTop - chat.clientHeight < 90; }
  function irAlFinal(forzar) { if (forzar || cercaDelFinal()) chat.scrollTop = chat.scrollHeight; }

  function crearFila(rol, texto, iso) {
    chat.querySelector(".bienvenida")?.remove();
    const fila = el("div", "fila " + rol);
    if (rol !== "usuario") fila.append(el("span", "avatar", rol === "error" ? "!" : "N"));
    const burbuja = el("div", "burbuja");
    const cuerpo = el("div", "cuerpo");
    const meta = el("div", "meta");
    meta.append(el("time", null, hora(iso)));
    if (rol === "asistente") {
      const copiar = el("button", "copiar", "Copiar");
      copiar.type = "button";
      copiar.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(cuerpo.dataset.texto || ""); copiar.textContent = "¡Copiado!"; }
        catch (e) { copiar.textContent = "No se pudo"; }
        setTimeout(() => (copiar.textContent = "Copiar"), 1500);
      });
      meta.append(copiar);
    }
    burbuja.append(cuerpo, meta);
    fila.append(burbuja);
    chat.append(fila);
    if (rol === "usuario") cuerpo.textContent = texto;
    else { cuerpo.dataset.texto = texto; renderizar(cuerpo, texto); }
    return { fila, cuerpo, meta };
  }

  function aviso(texto) { chat.append(el("div", "aviso", texto)); irAlFinal(true); }

  function bienvenida() {
    const caja = el("div", "bienvenida");
    caja.append(el("span", "logo", "N"), el("h2", null, "Hola, soy NEXO. ¿En qué puedo ayudarte?"),
      el("p", null, "Pregúntame lo que quieras. Tus conversaciones se guardan en este navegador."));
    if (preguntasFrecuentes.length) {
      caja.append(el("h3", "faq-titulo", "Preguntas frecuentes"));
      const grupo = el("div", "sugerencias");
      preguntasFrecuentes.forEach((s) => {
        const b = el("button", "sugerencia", s); b.type = "button";
        b.addEventListener("click", () => enviar(s, false));
        grupo.append(b);
      });
      caja.append(grupo);
    }
    chat.append(caja);
  }

  function pintarConversacion() {
    chat.replaceChildren();
    titulo.textContent = tituloVisible(conv);
    document.title = conv.titulo ? conv.titulo + " · NEXO" : "NEXO · Asistente";
    if (!conv.mensajes.length) bienvenida();
    conv.mensajes.forEach((m) => crearFila(m.rol, m.texto, m.fecha));
    pintarLista();
    irAlFinal(true);
    btnBajar.hidden = true;
  }

  // ------------------------------------------------------------------ envío
  function fijarOcupado(valor) {
    ocupado = valor;
    btnEnviar.hidden = valor;
    btnParar.hidden = !valor;
    formulario.setAttribute("aria-busy", String(valor));
    if (!valor) entrada.focus();
  }

  async function mensajeDeError(resp) {
    let detalle = "";
    try {
      const j = await resp.json();
      detalle = Array.isArray(j.detail) ? "Mensaje no válido." : j.detalle || j.detail || "";
    } catch (e) { /* sin cuerpo JSON */ }
    if (resp.status === 429) return (detalle || "Demasiadas peticiones.") + " Prueba en " + (resp.headers.get("Retry-After") || "unos") + " s.";
    return detalle || "Error del servidor (" + resp.status + ").";
  }

  function peticion(destino, texto, historial, senal) {
    return fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ mensaje: texto, conversacion_id: destino.sesion, historial }),
      signal: senal,
    });
  }

  async function enviar(texto, esReintento) {
    texto = texto.trim();
    if (!texto || ocupado) return;
    const destino = conv;                       // la UI puede cambiar de conversación mientras responde
    const activa = () => conv === destino;
    ultimoTexto = texto;
    if (!esReintento) {
      crearFila("usuario", texto);
      const ahora = new Date().toISOString();
      destino.mensajes.push({ rol: "usuario", texto, fecha: ahora });
      if (!destino.titulo) destino.titulo = tituloDe(texto);   // título = primera pregunta
      destino.actualizada = ahora;
      persistir();
      titulo.textContent = tituloVisible(destino);
      document.title = destino.titulo + " · NEXO";
      pintarLista();
    }
    // Mensajes anteriores a esta pregunta: sirven para reconstruir el contexto si el servidor lo perdió.
    const previos = destino.mensajes.slice(0, -1).slice(-MAX_CONTEXTO).map((m) => ({ rol: m.rol, texto: m.texto }));

    fijarOcupado(true);
    const { fila, cuerpo } = crearFila("asistente", "");
    const puntos = el("span", "escribiendo");
    for (let i = 0; i < 3; i++) puntos.append(document.createElement("i"));
    puntos.setAttribute("aria-label", "NEXO está escribiendo");
    cuerpo.replaceChildren(puntos);
    irAlFinal(true);

    controlador = new AbortController();
    const senal = controlador.signal;
    let acumulado = "", pendiente = false, terminado = false;
    const pintar = () => {
      pendiente = false;
      cuerpo.dataset.texto = acumulado;
      renderizar(cuerpo, acumulado);
      if (!terminado) cuerpo.classList.add("cursor");
      if (activa()) irAlFinal(false);
    };
    const guardarParcial = () => {
      if (!acumulado) return;
      const ahora = new Date().toISOString();
      destino.mensajes.push({ rol: "asistente", texto: acumulado, fecha: ahora });
      destino.actualizada = ahora;
    };
    const errorFila = (texto, reintentable) => {
      if (!activa()) return;
      const { meta } = crearFila("error", texto);
      if (reintentable) {
        const b = el("button", "reintentar", "Reintentar");
        b.type = "button";
        b.addEventListener("click", () => { b.closest(".fila").remove(); if (!ocupado) enviar(ultimoTexto, true); });
        meta.append(b);
      }
      irAlFinal(true);
    };

    try {
      let resp = await peticion(destino, texto, destino.sesion ? undefined : previos, senal);
      if (resp.status === 410) {                // el servidor olvidó la sesión: reenviamos el historial
        destino.sesion = null;
        resp = await peticion(destino, texto, previos, senal);
      }
      if (!resp.ok) throw new ErrorServidor(await mensajeDeError(resp));

      const lector = resp.body.getReader(), decoder = new TextDecoder();
      let buffer = "", falloModelo = null;
      for (;;) {
        const { value, done } = await lector.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let corte;
        while ((corte = buffer.indexOf("\n\n")) !== -1) {
          const bloque = buffer.slice(0, corte); buffer = buffer.slice(corte + 2);
          let tipo = "message", datos = "";
          bloque.split("\n").forEach((l) => {
            if (l.startsWith("event:")) tipo = l.slice(6).trim();
            else if (l.startsWith("data:")) datos += l.slice(5).trim();
          });
          if (!datos) continue;
          const d = JSON.parse(datos);
          if (tipo === "sesion") destino.sesion = d.conversacion_id;
          else if (tipo === "trozo") {
            acumulado += d.t;
            if (!pendiente) { pendiente = true; requestAnimationFrame(pintar); }
          } else if (tipo === "error") falloModelo = d.detalle;
        }
      }
      terminado = true;
      pintar();
      cuerpo.classList.remove("cursor");
      guardarParcial();
      if (falloModelo || !acumulado) {
        if (!acumulado) fila.remove();
        errorFila(falloModelo || "NEXO no devolvió ninguna respuesta.", !acumulado);
      }
    } catch (error) {
      terminado = true;
      cuerpo.classList.remove("cursor");
      if (error.name === "AbortError") {
        pintar();
        guardarParcial();
        if (!acumulado) fila.remove();
        else if (activa()) aviso("Respuesta detenida.");
      } else {
        const conParcial = Boolean(acumulado);
        if (!conParcial) fila.remove(); else guardarParcial();
        errorFila(error instanceof ErrorServidor ? error.message : "No hay conexión con el servidor.", !conParcial);
      }
    } finally {
      if (controlador && controlador.signal === senal) controlador = null;
      persistir();
      pintarLista();
      fijarOcupado(false);
    }
  }

  // ---------------------------------------------------------------- entrada
  function ajustarAltura() {
    entrada.style.height = "auto";
    entrada.style.height = Math.min(entrada.scrollHeight, 160) + "px";
    const n = entrada.value.length;
    contador.textContent = n > MAX_CARACTERES * 0.75 ? n + "/" + MAX_CARACTERES : "";
    contador.classList.toggle("limite", n >= MAX_CARACTERES);
  }

  async function comprobarEstado() {
    try {
      const r = await fetch("/ready", { cache: "no-store" });
      if (!r.ok) throw new Error();
      const j = await r.json();
      estado.dataset.estado = "ok"; estadoTexto.textContent = "En línea · " + j.modelo;
    } catch (e) {
      estado.dataset.estado = "error"; estadoTexto.textContent = "Sin conexión";
    }
  }

  formulario.addEventListener("submit", (e) => {
    e.preventDefault();
    const texto = entrada.value;
    if (!texto.trim() || ocupado) return;
    entrada.value = ""; ajustarAltura();
    enviar(texto, false);
  });
  entrada.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); formulario.requestSubmit(); }
  });
  entrada.addEventListener("input", ajustarAltura);
  btnParar.addEventListener("click", () => controlador && controlador.abort());
  $("btn-nueva").addEventListener("click", empezarNueva);
  $("btn-tema").addEventListener("click", () => {
    const siguiente = document.documentElement.dataset.tema === "oscuro" ? "claro" : "oscuro";
    document.documentElement.dataset.tema = siguiente;
    try { localStorage.setItem("nexo.tema", siguiente); } catch (e) { /* sin almacenamiento */ }
  });
  btnMenu.addEventListener("click", abrirMenu);
  $("btn-cerrar").addEventListener("click", cerrarMenu);
  velo.addEventListener("click", cerrarMenu);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") cerrarMenu(); });
  buscar.addEventListener("input", pintarLista);
  btnBajar.addEventListener("click", () => irAlFinal(true));
  chat.addEventListener("scroll", () => { btnBajar.hidden = cercaDelFinal(); }, { passive: true });
  window.addEventListener("storage", (e) => {   // otra pestaña modificó las conversaciones
    if (e.key === CLAVE && !ocupado) { cargar(); conv = guardadas.find((c) => c.id === conv.id) || conv; pintarLista(); }
  });

  async function cargarPreguntasFrecuentes() {
    try {
      const r = await fetch("/api/faq");
      if (!r.ok) return;
      const j = await r.json();
      preguntasFrecuentes = Array.isArray(j.preguntas) ? j.preguntas : [];
      if (!conv.mensajes.length && !ocupado) { chat.querySelector(".bienvenida")?.remove(); bienvenida(); }
    } catch (e) { /* sin sugerencias: la pantalla de bienvenida sigue funcionando */ }
  }

  cargar();
  pintarConversacion();
  cargarPreguntasFrecuentes();
  comprobarEstado();
  setInterval(comprobarEstado, 30000);
  entrada.focus();
})();
