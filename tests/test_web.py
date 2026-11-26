import json
import time

import pytest
from fastapi.testclient import TestClient

from dominio.excepciones import ErrorAgente
from dominio.modelos import Modelo, Respuesta
from web.app import create_app, prompt_sistema
from web.config import Settings
from web.limitador import LimitadorTasa


class ModeloFalso(Modelo):
    def __init__(self, fallo: str | None = None) -> None:
        super().__init__("falso")
        self.descripcion = "falso-1"
        self.fallo = fallo

    def responder(self, conversacion, herramientas):
        if self.fallo:
            raise ErrorAgente(self.fallo)
        return Respuesta(texto=f"eco: {conversacion.get_mensajes()[-1].contenido}")

    def responder_stream(self, conversacion):
        if self.fallo:
            raise ErrorAgente(self.fallo)
        for trozo in ("Hola", " ", "mundo"):
            yield trozo


def cliente(modelo=None, **ajustes) -> TestClient:
    settings = Settings(modelo="falso-1", limite_peticiones_minuto=ajustes.pop("limite", 100), **ajustes)
    modelo = modelo or ModeloFalso()
    return TestClient(create_app(settings, lambda: modelo))


def eventos(texto: str) -> list[tuple[str, dict]]:
    salida = []
    for bloque in texto.strip().split("\n\n"):
        lineas = dict(l.split(": ", 1) for l in bloque.split("\n"))
        salida.append((lineas["event"], json.loads(lineas["data"])))
    return salida


def test_health_y_ready():
    c = cliente()
    assert c.get("/health").json() == {"status": "ok"}
    assert c.get("/ready").json()["modelo"] == "falso-1"


def test_index_y_estaticos_con_cabeceras_de_seguridad():
    c = cliente()
    r = c.get("/")
    assert r.status_code == 200 and "NEXO" in r.text
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-request-id"]
    assert c.get("/static/app.js").status_code == 200


def test_chat_normal_mantiene_sesion():
    c = cliente()
    r1 = c.post("/api/chat", json={"mensaje": "hola"}).json()
    assert r1["respuesta"] == "eco: hola"
    r2 = c.post("/api/chat", json={"mensaje": "otra", "conversacion_id": r1["conversacion_id"]}).json()
    assert r2["conversacion_id"] == r1["conversacion_id"]


def test_id_desconocido_sin_historial_devuelve_410():
    r = cliente().post("/api/chat", json={"mensaje": "hola", "conversacion_id": "inventado"})
    assert r.status_code == 410


def test_historial_reconstruye_contexto_de_sesion_caducada():
    c = cliente()
    previos = [{"rol": "usuario", "texto": "primera"}, {"rol": "asistente", "texto": "respuesta"}]
    r = c.post("/api/chat", json={"mensaje": "segunda", "conversacion_id": "caducada", "historial": previos})
    assert r.status_code == 200
    sesion = c.app.state.almacen.obtener(r.json()["conversacion_id"])[1]
    assert [m.contenido for m in sesion.agente.conversacion.get_mensajes()] == [
        "primera", "respuesta", "segunda", "eco: segunda"]


def test_historial_demasiado_largo_descarta_lo_mas_antiguo():
    c = cliente()
    largo = "palabra " * 1400  # ~1800 tokens estimados cada uno; 6 superan el límite de 8000
    previos = [{"rol": "usuario" if i % 2 == 0 else "asistente", "texto": largo} for i in range(6)]
    previos.append({"rol": "usuario", "texto": "ultimo"})
    r = c.post("/api/chat", json={"mensaje": "hola", "historial": previos})
    assert r.status_code == 200
    sesion = c.app.state.almacen.obtener(r.json()["conversacion_id"])[1]
    contenidos = [m.contenido for m in sesion.agente.conversacion.get_mensajes()]
    assert 3 < len(contenidos) < 9 and contenidos[-3] == "ultimo"


def test_historial_con_rol_invalido():
    r = cliente().post("/api/chat", json={"mensaje": "x", "historial": [{"rol": "sistema", "texto": "y"}]})
    assert r.status_code == 422


@pytest.mark.parametrize("cuerpo", [{"mensaje": ""}, {"mensaje": "   "}, {"mensaje": "x" * 4001}, {}])
def test_validacion(cuerpo):
    assert cliente().post("/api/chat", json=cuerpo).status_code == 422


def test_stream_emite_sesion_trozos_y_fin():
    r = cliente().post("/api/chat/stream", json={"mensaje": "hola"})
    assert r.headers["content-type"].startswith("text/event-stream")
    ev = eventos(r.text)
    assert [e for e, _ in ev] == ["sesion", "trozo", "trozo", "trozo", "fin"]
    assert "".join(d["t"] for e, d in ev if e == "trozo") == "Hola mundo"


def test_stream_guarda_respuesta_en_la_conversacion():
    c = cliente()
    ev = eventos(c.post("/api/chat/stream", json={"mensaje": "hola"}).text)
    id_sesion = ev[0][1]["conversacion_id"]
    sesion = c.app.state.almacen.obtener(id_sesion)[1]
    assert [m.contenido for m in sesion.agente.conversacion.get_mensajes()] == ["hola", "Hola mundo"]


def test_error_del_modelo():
    c = cliente(ModeloFalso(fallo="Groq caído"))
    r = c.post("/api/chat", json={"mensaje": "hola"})
    assert r.status_code == 502 and r.json()["detail"] == "Groq caído"
    ev = eventos(c.post("/api/chat/stream", json={"mensaje": "hola"}).text)
    assert ev[-1][0] == "error" and ev[-1][1]["detalle"] == "Groq caído"


def test_sesion_ocupada_devuelve_409():
    c = cliente()
    id_sesion = c.post("/api/chat", json={"mensaje": "hola"}).json()["conversacion_id"]
    sesion = c.app.state.almacen.obtener(id_sesion)[1]
    sesion.ocupada.acquire()
    assert c.post("/api/chat", json={"mensaje": "x", "conversacion_id": id_sesion}).status_code == 409
    sesion.ocupada.release()
    assert c.post("/api/chat", json={"mensaje": "x", "conversacion_id": id_sesion}).status_code == 200


def test_limite_de_tasa():
    c = cliente(limite=2)
    assert c.post("/api/chat", json={"mensaje": "a"}).status_code == 200
    assert c.post("/api/chat", json={"mensaje": "b"}).status_code == 200
    r = c.post("/api/chat", json={"mensaje": "c"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


def test_faq_expone_las_preguntas_frecuentes():
    preguntas = cliente().get("/api/faq").json()["preguntas"]
    assert len(preguntas) == 6 and "¿Cómo puedo devolver un producto?" in preguntas


def test_prompt_del_sistema_incluye_las_respuestas_de_la_faq():
    prompt = prompt_sistema()
    assert "Tienes 30 días para devolver el producto" in prompt
    assert "Aceptamos tarjeta, Bizum y PayPal." in prompt


def test_borrar_conversacion():
    c = cliente()
    id_sesion = c.post("/api/chat", json={"mensaje": "hola"}).json()["conversacion_id"]
    assert c.delete(f"/api/conversaciones/{id_sesion}").status_code == 204
    assert len(c.app.state.almacen) == 0


def test_produccion_oculta_docs_y_activa_hsts():
    c = cliente(entorno="production")
    assert c.get("/docs").status_code == 404
    assert "strict-transport-security" in c.get("/health").headers


def test_sesiones_caducan_y_hay_tope():
    c = cliente(ttl_sesion=0, max_sesiones=2)
    c.post("/api/chat", json={"mensaje": "a"})
    time.sleep(0.01)
    c.post("/api/chat", json={"mensaje": "b"})
    assert len(c.app.state.almacen) == 1  # la primera caducó
    c2 = cliente(max_sesiones=2)
    for _ in range(5):
        c2.post("/api/chat", json={"mensaje": "x"})
    assert len(c2.app.state.almacen) <= 2


def test_limitador_ventana(monkeypatch):
    lim = LimitadorTasa(2, ventana=60)
    assert lim.permitir("ip")[0] and lim.permitir("ip")[0]
    assert not lim.permitir("ip")[0]
    assert lim.permitir("otra")[0]
