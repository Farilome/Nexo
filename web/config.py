import os
from dataclasses import dataclass


def _entero(nombre: str, defecto: int) -> int:
    try:
        return int(os.getenv(nombre, defecto))
    except ValueError:
        return defecto


def _lista(nombre: str) -> list[str]:
    return [x.strip() for x in os.getenv(nombre, "").split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    entorno: str = "development"
    api_key: str = ""
    modelo: str = "openai/gpt-oss-20b"
    host: str = "127.0.0.1"
    puerto: int = 8000
    origenes_cors: tuple[str, ...] = ()
    hosts_permitidos: tuple[str, ...] = ()
    limite_peticiones_minuto: int = 20
    ttl_sesion: int = 3600
    max_sesiones: int = 1000

    @property
    def produccion(self) -> bool:
        return self.entorno == "production"

    @classmethod
    def desde_entorno(cls) -> "Settings":
        return cls(
            entorno=os.getenv("NEXO_ENV", "development").lower(),
            api_key=os.getenv("API_KEY", ""),
            modelo=os.getenv("GROQ_MODEL", cls.modelo),
            host=os.getenv("NEXO_HOST", cls.host),
            puerto=_entero("NEXO_PORT", cls.puerto),
            origenes_cors=tuple(_lista("NEXO_CORS_ORIGINS")),
            hosts_permitidos=tuple(_lista("NEXO_ALLOWED_HOSTS")),
            limite_peticiones_minuto=_entero("NEXO_RATE_LIMIT", cls.limite_peticiones_minuto),
            ttl_sesion=_entero("NEXO_SESSION_TTL", cls.ttl_sesion),
            max_sesiones=_entero("NEXO_MAX_SESSIONS", cls.max_sesiones),
        )
