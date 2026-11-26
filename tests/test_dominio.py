import json

import httpx
import pytest

from dominio import modelos
from dominio.excepciones import ErrorAgente
from dominio.herramientas import BuscadorFAQ
from dominio.mensaje import Conversacion, Mensaje
from dominio.modelos import Modelo, ModeloGroq
from servicios.agente import Agente


def groq_con(manejador) -> ModeloGroq:
    """ModeloGroq cuyo cliente HTTP responde con `manejador` (sin red)."""
    modelo = ModeloGroq("clave-falsa")
    modelo._cliente = httpx.Client(transport=httpx.MockTransport(manejador))
    return modelo


def conversacion(texto: str = "hola") -> Conversacion:
    c = Conversacion()
    c.agregar(Mensaje("usuario", texto))
    return c


def sse(*trozos: str) -> str:
    lineas = [f"data: {json.dumps({'choices': [{'delta': {'content': t}}]})}\n" for t in trozos]
    return "\n".join(lineas) + "\ndata: [DONE]\n\n"


@pytest.fixture(autouse=True)
def sin_esperas(monkeypatch):
    monkeypatch.setattr(modelos.time, "sleep", lambda _: None)


# ----------------------------------------------------------------- FAQ
def test_faq_cada_pregunta_tiene_su_respuesta():
    pares = BuscadorFAQ.preguntas_frecuentes()
    assert len(pares) == len(BuscadorFAQ.PREGUNTAS) == 6
    assert all(p.startswith("¿") and p.endswith("?") and r for p, r in pares)


def test_faq_las_preguntas_sugeridas_se_resuelven_con_la_herramienta():
    herramienta = BuscadorFAQ()
    for pregunta, respuesta in BuscadorFAQ.preguntas_frecuentes():
        assert herramienta.ejecutar(pregunta=pregunta) == respuesta


# ------------------------------------------------------------ ModeloGroq
def test_groq_requiere_api_key():
    with pytest.raises(ErrorAgente):
        ModeloGroq("")


def test_groq_responder_envia_historial_y_devuelve_texto():
    visto = {}

    def manejador(peticion: httpx.Request) -> httpx.Response:
        visto.update(json.loads(peticion.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": " hola \n"}}]})

    r = groq_con(manejador).responder(conversacion("buenas"), [])
    assert r.texto == "hola"
    assert visto["stream"] is False
    assert [m["role"] for m in visto["messages"]] == ["system", "user"]


def test_groq_reintenta_en_503_y_se_recupera():
    llamadas = []

    def manejador(_):
        llamadas.append(1)
        if len(llamadas) < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    assert groq_con(manejador).responder(conversacion(), []).texto == "ok"
    assert len(llamadas) == 3


def test_groq_agota_reintentos():
    with pytest.raises(ErrorAgente, match="503"):
        groq_con(lambda _: httpx.Response(503)).responder(conversacion(), [])


def test_groq_401_no_reintenta():
    llamadas = []

    def manejador(_):
        llamadas.append(1)
        return httpx.Response(401)

    with pytest.raises(ErrorAgente, match="API key"):
        groq_con(manejador).responder(conversacion(), [])
    assert len(llamadas) == 1


def test_groq_sin_red():
    def manejador(_):
        raise httpx.ConnectError("sin red")

    with pytest.raises(ErrorAgente, match="conexión"):
        groq_con(manejador).responder(conversacion(), [])


def test_groq_respuesta_malformada():
    with pytest.raises(ErrorAgente, match="inesperada"):
        groq_con(lambda _: httpx.Response(200, json={"otra": "cosa"})).responder(conversacion(), [])


def test_groq_stream_emite_trozos_y_pide_stream():
    visto = {}

    def manejador(peticion):
        visto.update(json.loads(peticion.content))
        return httpx.Response(200, text=sse("Ho", "la", " mundo"))

    assert list(groq_con(manejador).responder_stream(conversacion())) == ["Ho", "la", " mundo"]
    assert visto["stream"] is True


def test_groq_stream_ignora_lineas_sin_contenido():
    cuerpo = (
        'data: {"choices": []}\n\n'
        'data: {"choices": [{"delta": {"role": "assistant"}}]}\n\n'
        'data: {"choices": [{"delta": {"content": "x"}}]}\n\n'
        "data: [DONE]\n\n"
    )
    assert list(groq_con(lambda _: httpx.Response(200, text=cuerpo)).responder_stream(conversacion())) == ["x"]


def test_groq_stream_reintenta_antes_del_primer_trozo():
    llamadas = []

    def manejador(_):
        llamadas.append(1)
        return httpx.Response(429) if len(llamadas) == 1 else httpx.Response(200, text=sse("ok"))

    assert list(groq_con(manejador).responder_stream(conversacion())) == ["ok"]
    assert len(llamadas) == 2


def test_groq_stream_error_http():
    with pytest.raises(ErrorAgente, match="400"):
        list(groq_con(lambda _: httpx.Response(400)).responder_stream(conversacion()))


# ----------------------------------------------------- Agente.procesar_stream
class ModeloStream(Modelo):
    def __init__(self, trozos=("a", "b"), fallo_al_final=False):
        super().__init__("stream")
        self.trozos, self.fallo_al_final = trozos, fallo_al_final

    def responder(self, conversacion, herramientas):  # pragma: no cover
        raise AssertionError("no debe usarse")

    def responder_stream(self, conversacion):
        yield from self.trozos
        if self.fallo_al_final:
            raise ErrorAgente("corte")


def test_procesar_stream_guarda_la_respuesta_completa():
    agente = Agente(ModeloStream(("Hola", " ", "mundo")), [])
    assert list(agente.procesar_stream("hey")) == ["Hola", " ", "mundo"]
    assert [m.contenido for m in agente.conversacion.get_mensajes()] == ["hey", "Hola mundo"]


def test_procesar_stream_no_guarda_respuesta_si_falla_a_mitad():
    agente = Agente(ModeloStream(fallo_al_final=True), [])
    with pytest.raises(ErrorAgente):
        list(agente.procesar_stream("hey"))
    assert [m.contenido for m in agente.conversacion.get_mensajes()] == ["hey"]


def test_procesar_stream_rechaza_respuesta_vacia():
    with pytest.raises(ErrorAgente):
        list(Agente(ModeloStream(("  ",)), []).procesar_stream("hey"))


def test_procesar_stream_sin_soporte_cae_en_procesar():
    class SoloTexto(Modelo):
        def __init__(self):
            super().__init__("texto")

        def responder(self, conversacion, herramientas):
            return modelos.Respuesta(texto="completa")

    agente = Agente(SoloTexto(), [])
    assert list(agente.procesar_stream("hey")) == ["completa"]
    assert len(agente.conversacion) == 2
