from dominio.excepciones import ErrorAgente
from dominio.modelos import ModeloEco, ModeloReglas
from persistencia.registro_uso import RegistroUso
from persistencia.repositorio_conversaciones import RepositorioConversaciones
from servicios.agente import Agente


class ChatConsola:
    def __init__(
        self,
        agente: Agente,
        repositorio: RepositorioConversaciones | None = None,
        registro_uso: RegistroUso | None = None,
    ) -> None:
        self.agente = agente
        self.repositorio = repositorio or RepositorioConversaciones()
        self.registro_uso = registro_uso or getattr(agente, "_registro", None)

    def iniciar(self) -> None:
        
        while True:
            try:
                entrada = input("usuario > ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return

            if not entrada:
                continue
            if entrada == "/salir":
                return
            if entrada in {"/help", "/ayuda"}:
                self._mostrar_ayuda()
                continue
            if entrada == "/herramientas":
                for herramienta in self.agente.listar_herramientas():
                    print(f"• {herramienta}")
                continue
            if entrada.startswith("/modelo"):
                self._cambiar_modelo(entrada)
                continue
            if entrada == "/historial":
                self._mostrar_historial()
                continue
            if entrada == "/guardar":
                self._guardar()
                continue
            if entrada.startswith("/cargar"):
                self._cargar(entrada)
                continue
            if entrada == "/lista":
                self._listar()
                continue
            if entrada == "/nueva":
                self.agente.nueva_conversacion()
                print("✔ Conversación nueva.")
                continue
            if entrada == "/stats":
                self._mostrar_estadisticas()
                continue
            try:
                print(f"NEXO > {self.agente.procesar(entrada)}")
            except (ErrorAgente, OSError, ValueError) as error:
                print(f"NEXO > No he podido completar la petición: {error}")

    @staticmethod
    def _mostrar_ayuda() -> None:
        print(
            "Comandos disponibles:\n"
            "  /help, /ayuda       Muestra esta ayuda\n"
            "  /herramientas       Lista las herramientas\n"
            "  /modelo eco|reglas  Cambia el modelo\n"
            "  /historial          Muestra mensajes y tokens estimados\n"
            "  /guardar            Guarda la conversación actual\n"
            "  /cargar <id>        Carga una conversación guardada\n"
            "  /lista              Lista las conversaciones guardadas\n"
            "  /nueva              Empieza una conversación nueva\n"
            "  /stats              Muestra el resumen de uso de herramientas\n"
            "  /salir              Termina el programa"
        )

    def _mostrar_historial(self) -> None:
        for mensaje in self.agente.conversacion.get_mensajes():
            print(mensaje)
        print(f"Tokens estimados: {self.agente.conversacion.tokens_estimados()}")

    def _guardar(self) -> None:
        id_conv = self.repositorio.guardar(self.agente.conversacion)
        print(f"💾 Conversación {id_conv} guardada.")

    def _cargar(self, entrada: str) -> None:
        partes = entrada.split()
        if len(partes) != 2 or partes[0] != "/cargar":
            print("Uso: /cargar <id>")
            return
        self.agente.conversacion = self.repositorio.cargar(partes[1])
        print(f"✔ Conversación {partes[1]} cargada.")

    def _listar(self) -> None:
        ids = self.repositorio.listar()
        if not ids:
            print("No hay conversaciones guardadas.")
            return
        for id_conv in ids:
            print(id_conv)

    def _mostrar_estadisticas(self) -> None:
        if self.registro_uso is None:
            print("El registro de uso no está configurado.")
            return
        resumen = self.registro_uso.resumen()
        if not resumen:
            print("Todavía no hay usos registrados.")
            return
        for herramienta, usos in resumen.items():
            if herramienta == "fallos":
                continue
            print(f"{herramienta}: {usos} uso(s)")
        print(f"Fallos: {resumen.get('fallos', 0)}")

    def _cambiar_modelo(self, entrada: str) -> None:
        partes = entrada.split()
        if len(partes) != 2 or partes[1].casefold() not in {"eco", "reglas"}:
            print("NEXO > Uso: /modelo eco o /modelo reglas")
            return
        modelo = ModeloEco() if partes[1].casefold() == "eco" else ModeloReglas()
        self.agente.cambiar_modelo(modelo)
        print(f"✔ Modelo cambiado a {type(modelo).__name__}")