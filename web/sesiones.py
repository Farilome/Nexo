import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Callable

from dominio.excepciones import LimiteContextoSuperado
from dominio.mensaje import Conversacion, Mensaje
from servicios.agente import Agente


class SesionCaducada(Exception):
    """El ID de sesión no existe (caducó o el servidor se reinició)."""


def restaurar_historial(conversacion: Conversacion, historial: list[tuple[str, str]]) -> None:
    """Recarga mensajes previos; si no caben en el límite de contexto, descarta los más antiguos."""
    for inicio in range(len(historial)):
        candidata = Conversacion(limite_tokens=conversacion._limite_tokens)
        try:
            for rol, texto in historial[inicio:]:
                candidata.agregar(Mensaje(rol, texto))
        except LimiteContextoSuperado:
            continue
        for mensaje in candidata.get_mensajes():
            conversacion.agregar(mensaje)
        return


@dataclass
class Sesion:
    agente: Agente
    ultimo_uso: float = field(default_factory=time.monotonic)
    ocupada: threading.Lock = field(default_factory=threading.Lock)


class AlmacenSesiones:
    """Sesiones de chat en memoria con caducidad (TTL) y tope de tamaño (LRU).

    Los IDs son tokens aleatorios de 128 bits: no se pueden adivinar. Al estar en
    memoria, la app debe ejecutarse con un único proceso (ver README).
    """

    def __init__(self, fabrica: Callable[[], Agente], ttl: int, maximo: int) -> None:
        self._fabrica = fabrica
        self._ttl = ttl
        self._maximo = maximo
        self._sesiones: OrderedDict[str, Sesion] = OrderedDict()
        self._cerrojo = threading.Lock()

    def obtener(
        self, id_sesion: str | None, historial: list[tuple[str, str]] | None = None
    ) -> tuple[str, Sesion]:
        """Devuelve la sesión existente o crea una nueva (restaurando `historial` si se da).

        Si se pide un ID inexistente sin historial para reconstruirla, lanza SesionCaducada.
        """
        with self._cerrojo:
            self._purgar()
            if id_sesion and id_sesion in self._sesiones:
                sesion = self._sesiones[id_sesion]
                sesion.ultimo_uso = time.monotonic()
                self._sesiones.move_to_end(id_sesion)
                return id_sesion, sesion
            if id_sesion and not historial:
                raise SesionCaducada(id_sesion)
            while len(self._sesiones) >= self._maximo:
                self._sesiones.popitem(last=False)
            agente = self._fabrica()
            if historial:
                restaurar_historial(agente.conversacion, historial)
            nuevo = secrets.token_urlsafe(16)
            sesion = Sesion(agente)
            self._sesiones[nuevo] = sesion
            return nuevo, sesion

    def eliminar(self, id_sesion: str) -> bool:
        with self._cerrojo:
            return self._sesiones.pop(id_sesion, None) is not None

    def __len__(self) -> int:
        return len(self._sesiones)

    def _purgar(self) -> None:
        limite = time.monotonic() - self._ttl
        caducadas = [
            clave for clave, s in self._sesiones.items()
            if s.ultimo_uso < limite and not s.ocupada.locked()
        ]
        for clave in caducadas:
            del self._sesiones[clave]
