import threading
import time
from collections import deque


class LimitadorTasa:
    """Ventana deslizante por clave (IP). En memoria: válido para un único proceso."""

    def __init__(self, maximo: int, ventana: float = 60.0) -> None:
        self._maximo = maximo
        self._ventana = ventana
        self._registros: dict[str, deque[float]] = {}
        self._cerrojo = threading.Lock()
        self._ultima_limpieza = time.monotonic()

    def permitir(self, clave: str) -> tuple[bool, int]:
        """Devuelve (permitido, segundos_hasta_reintento)."""
        if self._maximo <= 0:
            return True, 0
        ahora = time.monotonic()
        with self._cerrojo:
            if ahora - self._ultima_limpieza > self._ventana:
                self._limpiar(ahora)
            marcas = self._registros.setdefault(clave, deque())
            while marcas and marcas[0] <= ahora - self._ventana:
                marcas.popleft()
            if len(marcas) >= self._maximo:
                return False, max(1, int(marcas[0] + self._ventana - ahora) + 1)
            marcas.append(ahora)
            return True, 0

    def _limpiar(self, ahora: float) -> None:
        self._ultima_limpieza = ahora
        for clave in [c for c, m in self._registros.items() if not m or m[-1] <= ahora - self._ventana]:
            del self._registros[clave]
