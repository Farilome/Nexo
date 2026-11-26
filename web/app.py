import json
import logging
import time
import uuid
from pathlib import Path
from typing import Callable, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from dominio.excepciones import ErrorAgente, LimiteContextoSuperado
from dominio.herramientas import BuscadorFAQ
from dominio.modelos import Modelo, ModeloGroq
from servicios.agente import Agente

from .config import Settings
from .limitador import LimitadorTasa
from .sesiones import AlmacenSesiones, SesionCaducada

log = logging.getLogger("nexo.web")
STATIC = Path(__file__).resolve().parent / "static"
MAX_MENSAJE = 4000

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
    "form-action 'self'"
)


class MensajePrevio(BaseModel):
    rol: Literal["usuario", "asistente"]
    texto: str = Field(max_length=MAX_MENSAJE * 3)


class PeticionChat(BaseModel):
    mensaje: str = Field(max_length=MAX_MENSAJE)
    conversacion_id: str | None = Field(default=None, max_length=64)
    # Mensajes anteriores: solo se usan para reconstruir el contexto si el servidor no tiene la sesión.
    historial: list[MensajePrevio] | None = Field(default=None, max_length=60)

    @field_validator("mensaje")
    @classmethod
    def _no_vacio(cls, valor: str) -> str:
        valor = valor.strip()
        if not valor:
            raise ValueError("El mensaje no puede estar vacío.")
        return valor


class RespuestaChat(BaseModel):
    conversacion_id: str
    respuesta: str


def _sse(evento: str, datos: dict) -> str:
    return f"event: {evento}\ndata: {json.dumps(datos, ensure_ascii=False)}\n\n"


def prompt_sistema() -> str:
    """Instrucciones del modelo: asistente de la tienda con sus preguntas frecuentes como fuente."""
    faq = "\n".join(f"- P: {p}\n  R: {r}" for p, r in BuscadorFAQ.preguntas_frecuentes())
    return (
        "Eres NEXO, el asistente virtual de una tienda online. Responde siempre en español, "
        "de forma clara, amable y breve.\n"
        "Cuando te pregunten por envíos, devoluciones, horarios, pagos, cuentas o cancelaciones, "
        "responde usando estas preguntas frecuentes y no inventes datos que no aparezcan en ellas:\n"
        f"{faq}\n"
        "Si no sabes algo de la tienda, dilo y sugiere contactar con atención al cliente. "
        "Para otros temas, ayuda con normalidad."
    )


def _fabrica_modelo(settings: Settings) -> Callable[[], Modelo]:
    if not settings.api_key:
        raise ErrorAgente("Falta la API key de Groq (API_KEY).")
    modelo = ModeloGroq(settings.api_key, modelo=settings.modelo, sistema=prompt_sistema())  # cliente HTTP compartido
    return lambda: modelo


def create_app(
    settings: Settings | None = None,
    fabrica_modelo: Callable[[], Modelo] | None = None,
) -> FastAPI:
    settings = settings or Settings.desde_entorno()
    fabrica_modelo = fabrica_modelo or _fabrica_modelo(settings)
    almacen = AlmacenSesiones(
        lambda: Agente(fabrica_modelo(), []), settings.ttl_sesion, settings.max_sesiones
    )
    limitador = LimitadorTasa(settings.limite_peticiones_minuto)

    app = FastAPI(
        title="NEXO",
        version="1.0.0",
        docs_url=None if settings.produccion else "/docs",
        redoc_url=None,
        openapi_url=None if settings.produccion else "/openapi.json",
    )
    app.state.almacen = almacen

    if settings.hosts_permitidos:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.hosts_permitidos))
    if settings.origenes_cors:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.origenes_cors),
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Content-Type"],
        )

    @app.middleware("http")
    async def cabeceras_y_registro(request: Request, call_next):
        id_peticion = uuid.uuid4().hex[:12]
        inicio = time.perf_counter()
        try:
            respuesta = await call_next(request)
        except Exception:
            log.exception("[%s] Error no controlado en %s %s", id_peticion, request.method, request.url.path)
            respuesta = JSONResponse({"detalle": "Error interno del servidor."}, status_code=500)
        respuesta.headers["X-Request-ID"] = id_peticion
        respuesta.headers["Content-Security-Policy"] = CSP
        respuesta.headers["X-Content-Type-Options"] = "nosniff"
        respuesta.headers["X-Frame-Options"] = "DENY"
        respuesta.headers["Referrer-Policy"] = "no-referrer"
        respuesta.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if settings.produccion:
            respuesta.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        if request.url.path.startswith("/api/"):
            respuesta.headers["Cache-Control"] = "no-store"
        log.info(
            "[%s] %s %s -> %s (%.0f ms)", id_peticion, request.method, request.url.path,
            respuesta.status_code, (time.perf_counter() - inicio) * 1000,
        )
        return respuesta

    def preparar(peticion: PeticionChat, request: Request):
        ip = request.client.host if request.client else "desconocida"
        permitido, espera = limitador.permitir(ip)
        if not permitido:
            raise HTTPException(
                429, "Demasiadas peticiones. Espera un momento.", headers={"Retry-After": str(espera)}
            )
        historial = [(m.rol, m.texto) for m in peticion.historial or []]
        try:
            id_sesion, sesion = almacen.obtener(peticion.conversacion_id, historial)
        except SesionCaducada as error:
            raise HTTPException(410, "La sesión caducó; reenvía el historial.") from error
        if not sesion.ocupada.acquire(blocking=False):
            raise HTTPException(409, "Ya hay una respuesta en curso en esta conversación.")
        return id_sesion, sesion

    @app.get("/health", include_in_schema=False)
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/ready", include_in_schema=False)
    def ready() -> dict:
        return {"status": "ready", "modelo": settings.modelo, "sesiones": len(almacen)}

    @app.post("/api/chat", response_model=RespuestaChat)
    def chat(peticion: PeticionChat, request: Request) -> RespuestaChat:
        id_sesion, sesion = preparar(peticion, request)
        try:
            texto = sesion.agente.procesar(peticion.mensaje)
        except LimiteContextoSuperado as error:
            raise HTTPException(413, "La conversación es demasiado larga. Empieza una nueva.") from error
        except ErrorAgente as error:
            log.warning("Fallo del modelo: %s", error)
            raise HTTPException(502, str(error)) from error
        finally:
            sesion.ocupada.release()
        return RespuestaChat(conversacion_id=id_sesion, respuesta=texto)

    @app.post("/api/chat/stream")
    def chat_stream(peticion: PeticionChat, request: Request) -> StreamingResponse:
        id_sesion, sesion = preparar(peticion, request)

        def eventos():
            try:
                yield _sse("sesion", {"conversacion_id": id_sesion})
                for trozo in sesion.agente.procesar_stream(peticion.mensaje):
                    yield _sse("trozo", {"t": trozo})
                yield _sse("fin", {})
            except LimiteContextoSuperado:
                yield _sse("error", {"codigo": "contexto",
                                     "detalle": "La conversación es demasiado larga. Empieza una nueva."})
            except ErrorAgente as error:
                log.warning("Fallo del modelo: %s", error)
                yield _sse("error", {"codigo": "modelo", "detalle": str(error)})
            except Exception:
                log.exception("Error inesperado en el stream")
                yield _sse("error", {"codigo": "interno", "detalle": "Error interno del servidor."})
            finally:
                sesion.ocupada.release()

        return StreamingResponse(
            eventos(), media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/faq")
    def faq() -> dict:
        return {"preguntas": [pregunta for pregunta, _ in BuscadorFAQ.preguntas_frecuentes()]}

    @app.delete("/api/conversaciones/{id_sesion}", status_code=204)
    def borrar(id_sesion: str) -> None:
        almacen.eliminar(id_sesion)

    @app.get("/", include_in_schema=False)
    def inicio() -> FileResponse:
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
