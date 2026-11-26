import json
import re
from pathlib import Path

from dominio.mensaje import Conversacion


class RepositorioConversaciones:
    """Guarda conversaciones como archivos JSON independientes."""

    _ID_VALIDO = re.compile(r"[0-9a-fA-F]{8}\Z")

    def __init__(self, carpeta: str | Path = "datos/conversaciones") -> None:
        self.carpeta = Path(carpeta)

    def guardar(self, conversacion: Conversacion) -> str:
        self.carpeta.mkdir(parents=True, exist_ok=True)
        destino = self._ruta(conversacion.id)
        with destino.open("w", encoding="utf-8") as archivo:
            json.dump(conversacion.to_dict(), archivo, ensure_ascii=False, indent=2)
            archivo.write("\n")
        return conversacion.id

    def cargar(self, id_conv: str) -> Conversacion:
        ruta = self._ruta(id_conv)
        with ruta.open("r", encoding="utf-8") as archivo:
            datos = json.load(archivo)
        if not isinstance(datos, dict):
            raise ValueError(f"El archivo de conversación {id_conv} no contiene un objeto JSON.")
        conversacion = Conversacion.from_dict(datos)
        if conversacion.id != id_conv:
            raise ValueError("El ID de la conversación no coincide con el nombre del archivo.")
        return conversacion

    def listar(self) -> list[str]:
        if not self.carpeta.exists():
            return []
        return sorted(
            archivo.stem
            for archivo in self.carpeta.glob("*.json")
            if self._ID_VALIDO.fullmatch(archivo.stem)
        )

    def _ruta(self, id_conv: str) -> Path:
        if not isinstance(id_conv, str) or not self._ID_VALIDO.fullmatch(id_conv):
            raise ValueError("El ID de conversación debe tener 8 caracteres hexadecimales.")
        return self.carpeta / f"{id_conv}.json"
