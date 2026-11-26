import logging
import os
import queue
import tkinter as tk
from datetime import datetime
from threading import Thread
from tkinter import font as tkfont

from dominio.excepciones import ErrorAgente, LimiteContextoSuperado
from persistencia.repositorio_conversaciones import RepositorioConversaciones
from servicios.agente import Agente

log = logging.getLogger("nexo.ventana")

TEMAS = {
    "oscuro": {
        "borde": "#000000", "fondo": "#0f1117", "cabecera": "#161a23", "superficie": "#1d2230",
        "usuario": "#4f46e5", "texto": "#e6e8ee", "texto_usuario": "#ffffff",
        "suave": "#8b92a5", "entrada": "#1d2230", "error": "#4a1d24",
        "texto_error": "#ffb4bd", "ok": "#34d399", "aviso": "#f59e0b",
    },
    "claro": {
        "borde": "#000000", "fondo": "#f4f5f9", "cabecera": "#ffffff", "superficie": "#ffffff",
        "usuario": "#4f46e5", "texto": "#1c2030", "texto_usuario": "#ffffff",
        "suave": "#6b7285", "entrada": "#ffffff", "error": "#fde4e7",
        "texto_error": "#9b1c2c", "ok": "#10b981", "aviso": "#d97706",
    },
}
MAX_CARACTERES = 4000
FUENTES = ("Nunito", "Quicksand", "Poppins", "Ubuntu", "Segoe UI", "DejaVu Sans")


class Redondo(tk.Canvas):
    """Contenedor con esquinas redondeadas y borde; los hijos van en `interior`."""

    def __init__(self, padre: tk.Widget, radio: int = 18, margen: int = 10,
                 expandir: bool = False) -> None:
        super().__init__(padre, highlightthickness=0, bd=0)
        self.radio, self.margen, self.expandir = radio, margen, expandir
        self._fondo = self._borde = "#000000"
        self.interior = tk.Frame(self)
        self._ventana = self.create_window(margen, margen, window=self.interior, anchor="nw")
        self.interior.bind("<Configure>", lambda _: self._redibujar())
        if expandir:
            self.bind("<Configure>", lambda _: self._redibujar())

    def pintar(self, fondo: str, borde: str, externo: str) -> None:
        self._fondo, self._borde = fondo, borde
        self.configure(bg=externo)
        self.interior.configure(bg=fondo)
        self._redibujar()

    def _redibujar(self) -> None:
        m = self.margen
        if self.expandir:
            ancho = self.winfo_width()
            if ancho <= 1:
                return
            self.itemconfig(self._ventana, width=max(1, ancho - 2 * m))
        else:
            ancho = self.interior.winfo_reqwidth() + 2 * m
            self.configure(width=ancho)
        alto = self.interior.winfo_reqheight() + 2 * m
        self.configure(height=alto)
        x1, y1, x2, y2 = 2, 2, ancho - 2, alto - 2
        r = max(1, min(self.radio, (y2 - y1) // 2))
        puntos = [
            x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y1 + r, x2, y2 - r, x2, y2 - r, x2, y2, x2 - r, y2, x2 - r, y2,
            x1 + r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y2 - r, x1, y1 + r,
            x1, y1 + r, x1, y1,
        ]
        self.delete("forma")
        self.create_polygon(puntos, smooth=True, fill=self._fondo, outline=self._borde,
                            width=2, tags="forma")
        self.tag_lower("forma")


class ChatVentana:
    def __init__(
        self,
        agente: Agente,
        repositorio: RepositorioConversaciones | None = None,
        tema: str = "claro",
    ) -> None:
        self.agente = agente
        self.repositorio = repositorio
        self.tema = tema if tema in TEMAS else "oscuro"
        self._burbujas: list[dict] = []
        self._cola: queue.Queue = queue.Queue()
        self._ocupado = False
        self._escribiendo: dict | None = None
        self._animacion = 0

        self.raiz = tk.Tk()
        self.raiz.title("NEXO · Asistente")
        self.raiz.geometry("520x680")
        self.raiz.minsize(380, 460)
        familias = set(tkfont.families())
        preferidas = (os.getenv("NEXO_FUENTE", ""), *FUENTES)
        base = next((f for f in preferidas if f and f in familias), "TkDefaultFont")
        self.f_texto = (base, 11)
        self.f_negrita = (base, 11, "bold")
        self.f_titulo = (base, 16, "bold")
        self.f_pequena = (base, 9)

        self._construir()
        self._aplicar_tema()
        self._saludar()
        self.raiz.protocol("WM_DELETE_WINDOW", self.raiz.destroy)
        self.raiz.after(100, self._revisar_cola)

    # ------------------------------------------------------------ construcción
    def _construir(self) -> None:
        self.cabecera = tk.Frame(self.raiz, padx=16, pady=12)
        self.cabecera.pack(fill=tk.X)
        self.logo = tk.Canvas(self.cabecera, width=40, height=40, highlightthickness=0)
        self.logo.pack(side=tk.LEFT)
        self.logo_c = self.logo.create_oval(3, 3, 37, 37, width=2)
        self.logo_t = self.logo.create_text(20, 20, text="N", font=self.f_negrita)
        bloque = tk.Frame(self.cabecera)
        bloque.pack(side=tk.LEFT, padx=10)
        self.bloque = bloque
        self.titulo = tk.Label(bloque, text="NEXO", font=self.f_titulo, anchor="w")
        self.titulo.pack(anchor="w")
        self.estado = tk.Label(bloque, font=self.f_pequena, anchor="w")
        self.estado.pack(anchor="w")
        self.botones: list[tk.Label] = []
        for texto, comando in (("☾/☀", self._cambiar_tema), ("Guardar", self._guardar),
                               ("Nueva", self._nueva)):
            self.botones.append(self._boton_texto(self.cabecera, texto, comando, tk.RIGHT))

        self.separador = tk.Frame(self.raiz, height=2)
        self.separador.pack(fill=tk.X)

        self.zona = tk.Frame(self.raiz)
        self.zona.pack(fill=tk.BOTH, expand=True)
        self.lienzo = tk.Canvas(self.zona, highlightthickness=0, bd=0)
        self.barra = tk.Scrollbar(self.zona, orient=tk.VERTICAL, command=self.lienzo.yview)
        self.lienzo.configure(yscrollcommand=self.barra.set)
        self.barra.pack(side=tk.RIGHT, fill=tk.Y)
        self.lienzo.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.mensajes = tk.Frame(self.lienzo)
        self.ventana_id = self.lienzo.create_window((0, 0), window=self.mensajes, anchor="nw")
        self.mensajes.bind("<Configure>", self._ajustar_scroll)
        self.lienzo.bind("<Configure>", self._ajustar_ancho)
        self.lienzo.bind("<Enter>", lambda _: self._enlazar_rueda(True))
        self.lienzo.bind("<Leave>", lambda _: self._enlazar_rueda(False))

        self.pie = tk.Frame(self.raiz, padx=12, pady=12)
        self.pie.pack(fill=tk.X)
        self.caja = Redondo(self.pie, radio=24, margen=10, expandir=True)
        self.caja.pack(fill=tk.X)
        interior = self.caja.interior
        self.entrada = tk.Text(
            interior, height=1, wrap=tk.WORD, relief=tk.FLAT, bd=0,
            font=self.f_texto, highlightthickness=0, undo=True,
        )
        self.entrada.pack(side=tk.LEFT, fill=tk.X, expand=True, pady=4, padx=(6, 0))
        self.entrada.bind("<Return>", self._al_pulsar_enter)
        self.entrada.bind("<KeyRelease>", self._al_teclear)
        self.entrada.bind("<<Paste>>", lambda _: self.raiz.after(10, self._al_teclear))
        self.marcador = tk.Label(interior, text="Escribe un mensaje…", font=self.f_texto)
        self.marcador.place(in_=self.entrada, x=2, y=0)
        self.marcador.bind("<Button-1>", lambda _: self.entrada.focus_set())
        self.enviar = tk.Canvas(interior, width=38, height=38, highlightthickness=0)
        self.enviar_c = self.enviar.create_oval(2, 2, 36, 36, width=2)
        self.enviar.create_text(19, 19, text="➤", fill="#ffffff", font=self.f_negrita)
        self.enviar.pack(side=tk.RIGHT, padx=(8, 0))
        self.enviar.bind("<Button-1>", lambda _: self._enviar())
        self.ayuda = tk.Label(self.pie, text="Enter envía · Shift+Enter nueva línea",
                              font=self.f_pequena)
        self.ayuda.pack(anchor="w", pady=(4, 0))
        self.entrada.focus_set()

    def _boton_texto(self, padre: tk.Widget, texto: str, comando, lado: str) -> tk.Label:
        boton = tk.Label(padre, text=texto, font=self.f_pequena, cursor="hand2", padx=8, pady=4)
        boton.pack(side=lado, padx=2)
        boton.bind("<Button-1>", lambda _: comando())
        boton.bind("<Enter>", lambda _: boton.config(bg=TEMAS[self.tema]["superficie"]))
        boton.bind("<Leave>", lambda _: boton.config(bg=TEMAS[self.tema]["cabecera"]))
        return boton

    # --------------------------------------------------------------------- tema
    def _aplicar_tema(self) -> None:
        t = TEMAS[self.tema]
        self.raiz.configure(bg=t["fondo"])
        for w in (self.cabecera, self.bloque):
            w.configure(bg=t["cabecera"])
        self.logo.configure(bg=t["cabecera"])
        self.logo.itemconfig(self.logo_c, fill=t["usuario"], outline=t["borde"])
        self.logo.itemconfig(self.logo_t, fill="#ffffff")
        self.titulo.configure(bg=t["cabecera"], fg=t["texto"])
        self._actualizar_estado()
        for b in self.botones:
            b.configure(bg=t["cabecera"], fg=t["suave"])
        self.separador.configure(bg=t["borde"])
        for w in (self.zona, self.lienzo, self.mensajes):
            w.configure(bg=t["fondo"])
        self.pie.configure(bg=t["fondo"])
        self.caja.pintar(t["entrada"], t["borde"], t["fondo"])
        self.entrada.configure(bg=t["entrada"], fg=t["texto"], insertbackground=t["texto"],
                               selectbackground=t["usuario"])
        self.marcador.configure(bg=t["entrada"], fg=t["suave"])
        self.enviar.configure(bg=t["entrada"])
        self._pintar_enviar()
        self.ayuda.configure(bg=t["fondo"], fg=t["suave"])
        self.barra.configure(bg=t["fondo"], troughcolor=t["fondo"], bd=0, relief=tk.FLAT,
                             highlightthickness=0)
        for b in self._burbujas:
            self._colorear(b)

    def _pintar_enviar(self) -> None:
        t = TEMAS[self.tema]
        self.enviar.itemconfig(self.enviar_c, fill=t["suave"] if self._ocupado else t["usuario"],
                               outline=t["borde"])
        self.enviar.configure(cursor="watch" if self._ocupado else "hand2")

    def _colorear(self, b: dict) -> None:
        t = TEMAS[self.tema]
        rol = b["rol"]
        fondo = {"usuario": t["usuario"], "error": t["error"]}.get(rol, t["superficie"])
        color = {"usuario": t["texto_usuario"], "error": t["texto_error"]}.get(rol, t["texto"])
        b["fila"].configure(bg=t["fondo"])
        b["burbuja"].pintar(fondo, t["borde"], t["fondo"])
        b["texto"].configure(bg=fondo, fg=color)
        b["hora"].configure(bg=fondo, fg=t["texto_usuario"] if rol == "usuario" else t["suave"])
        if b.get("avatar"):
            b["avatar"].configure(bg=t["fondo"])
            b["avatar"].itemconfig(1, fill=t["error"] if rol == "error" else t["usuario"],
                                   outline=t["borde"])

    def _cambiar_tema(self) -> None:
        self.tema = "claro" if self.tema == "oscuro" else "oscuro"
        self._aplicar_tema()

    def _actualizar_estado(self, mensaje: str | None = None, color: str | None = None) -> None:
        t = TEMAS[self.tema]
        if mensaje is None:
            modelo = getattr(self.agente.modelo, "descripcion", self.agente.modelo.nombre)
            mensaje, color = f"● En línea · {modelo}", t["ok"]
        self.estado.configure(text=mensaje, bg=t["cabecera"], fg=color or t["suave"])

    def _aviso(self, texto: str, color: str = "ok") -> None:
        self._actualizar_estado(f"● {texto}", TEMAS[self.tema][color])
        self.raiz.after(3000, self._actualizar_estado)

    # ---------------------------------------------------------------- burbujas
    def _agregar(self, rol: str, texto: str, hora: str | None = None) -> dict:
        hora = hora or datetime.now().strftime("%H:%M")
        fila = tk.Frame(self.mensajes)
        fila.pack(fill=tk.X, padx=14, pady=5)
        b = {"rol": rol, "fila": fila}
        if rol != "usuario":
            avatar = tk.Canvas(fila, width=30, height=30, highlightthickness=0)
            avatar.create_oval(2, 2, 28, 28, width=2)
            avatar.create_text(15, 15, text="!" if rol == "error" else "N",
                               fill="#ffffff", font=self.f_negrita)
            avatar.pack(side=tk.LEFT, anchor="n", padx=(0, 8))
            b["avatar"] = avatar
        burbuja = Redondo(fila, radio=20, margen=12)
        burbuja.pack(side=tk.RIGHT if rol == "usuario" else tk.LEFT)
        etiqueta = tk.Label(burbuja.interior, text=texto, font=self.f_texto, justify=tk.LEFT,
                            anchor="w", wraplength=self._ancho_maximo())
        etiqueta.pack(anchor="w")
        reloj = tk.Label(burbuja.interior, text=hora, font=self.f_pequena)
        reloj.pack(anchor="e", pady=(4, 0))
        b.update(burbuja=burbuja, texto=etiqueta, hora=reloj)
        for w in (burbuja, etiqueta, reloj):
            w.bind("<Button-3>", lambda e, t=texto: self._menu_copiar(e, t))
        self._burbujas.append(b)
        self._colorear(b)
        self._ir_al_final()
        return b

    def _menu_copiar(self, evento: tk.Event, texto: str) -> None:
        menu = tk.Menu(self.raiz, tearoff=0)
        menu.add_command(label="Copiar mensaje", command=lambda: self._copiar(texto))
        menu.tk_popup(evento.x_root, evento.y_root)

    def _copiar(self, texto: str) -> None:
        self.raiz.clipboard_clear()
        self.raiz.clipboard_append(texto)
        self._aviso("Copiado al portapapeles")

    def _ancho_maximo(self) -> int:
        return max(200, int(self.lienzo.winfo_width() * 0.68)) if self.lienzo.winfo_width() > 1 else 320

    def _ajustar_ancho(self, evento: tk.Event) -> None:
        self.lienzo.itemconfig(self.ventana_id, width=evento.width)
        ancho = self._ancho_maximo()
        for b in self._burbujas:
            b["texto"].configure(wraplength=ancho)

    def _ajustar_scroll(self, _evento: tk.Event) -> None:
        self.lienzo.configure(scrollregion=self.lienzo.bbox("all"))

    def _ir_al_final(self) -> None:
        self.raiz.update_idletasks()
        self.lienzo.yview_moveto(1.0)

    def _enlazar_rueda(self, activar: bool) -> None:
        for evento in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            if activar:
                self.raiz.bind_all(evento, self._rueda)
            else:
                self.raiz.unbind_all(evento)

    def _rueda(self, evento: tk.Event) -> None:
        if self.mensajes.winfo_height() <= self.lienzo.winfo_height():
            return
        paso = -1 if evento.num == 4 or evento.delta > 0 else 1
        self.lienzo.yview_scroll(paso * 2, "units")

    # ------------------------------------------------------------------ eventos
    def _saludar(self) -> None:
        self._agregar("asistente", "¡Hola! Soy NEXO. ¿En qué puedo ayudarte hoy?")

    def _al_pulsar_enter(self, evento: tk.Event) -> str | None:
        if evento.state & 0x0001:  # Shift: salto de línea
            return None
        self._enviar()
        return "break"

    def _al_teclear(self, _evento: tk.Event | None = None) -> None:
        texto = self.entrada.get("1.0", "end-1c")
        if len(texto) > MAX_CARACTERES:
            self.entrada.delete("1.0", tk.END)
            self.entrada.insert("1.0", texto[:MAX_CARACTERES])
        if texto:
            self.marcador.place_forget()
        else:
            self.marcador.place(in_=self.entrada, x=2, y=0)
        lineas = self.entrada.count("1.0", "end", "displaylines")
        self.entrada.configure(height=min(5, max(1, lineas[0] if lineas else 1)))

    def _enviar(self) -> None:
        texto = self.entrada.get("1.0", "end-1c").strip()
        if not texto or self._ocupado:
            return
        self.entrada.delete("1.0", tk.END)
        self._al_teclear()
        self._agregar("usuario", texto)
        self._ocupado = True
        self._pintar_enviar()
        self._mostrar_escribiendo()
        Thread(target=self._consultar, args=(texto,), daemon=True).start()

    def _consultar(self, texto: str) -> None:
        # Hilo secundario: el resultado vuelve al hilo principal mediante la cola.
        try:
            self._cola.put(("asistente", self.agente.procesar(texto)))
        except LimiteContextoSuperado:
            self._cola.put(("error", "La conversación es demasiado larga. Pulsa «Nueva» para empezar otra."))
        except ErrorAgente as error:
            self._cola.put(("error", str(error)))
        except Exception:
            log.exception("Error inesperado al procesar el mensaje")
            self._cola.put(("error", "Ha ocurrido un error inesperado. Inténtalo de nuevo."))

    def _revisar_cola(self) -> None:
        try:
            while True:
                rol, texto = self._cola.get_nowait()
                self._quitar_escribiendo()
                self._agregar(rol, texto)
                self._ocupado = False
                self._pintar_enviar()
                self.entrada.focus_set()
        except queue.Empty:
            pass
        self.raiz.after(100, self._revisar_cola)

    # ----------------------------------------------------------- «escribiendo…»
    def _mostrar_escribiendo(self) -> None:
        self._escribiendo = self._agregar("asistente", "·", hora="")
        self._escribiendo["hora"].pack_forget()
        self._animar()

    def _animar(self) -> None:
        if self._escribiendo is None:
            return
        self._animacion = (self._animacion + 1) % 4
        self._escribiendo["texto"].configure(text="NEXO está escribiendo" + "." * self._animacion)
        self.raiz.after(350, self._animar)

    def _quitar_escribiendo(self) -> None:
        if self._escribiendo is not None:
            self._escribiendo["fila"].destroy()
            self._burbujas.remove(self._escribiendo)
            self._escribiendo = None

    # ----------------------------------------------------------------- acciones
    def _nueva(self) -> None:
        if self._ocupado:
            return
        self.agente.nueva_conversacion()
        for b in self._burbujas:
            b["fila"].destroy()
        self._burbujas.clear()
        self._saludar()
        self._aviso("Conversación nueva")

    def _guardar(self) -> None:
        if self.repositorio is None or len(self.agente.conversacion) == 0:
            self._aviso("No hay nada que guardar", "aviso")
            return
        try:
            id_conv = self.repositorio.guardar(self.agente.conversacion)
            self._aviso(f"Guardada ({id_conv})")
        except OSError:
            log.exception("No se pudo guardar la conversación")
            self._aviso("No se pudo guardar", "aviso")

    def iniciar(self) -> None:
        self.raiz.mainloop()
