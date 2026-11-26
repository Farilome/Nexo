import json
import re
import time
import unicodedata

import httpx

from .excepciones import ErrorAgente
from .mensaje import Conversacion


class Respuesta:
    def __init__(
        self,
        texto: str | None = None,
        herramienta: str | None = None,
        argumentos: dict[str, object] | None = None,
    ) -> None:
        self.texto = texto
        self.herramienta = herramienta
        self.argumentos = argumentos or {}

    def es_llamada_herramienta(self) -> bool:
        return self.herramienta is not None


class Modelo:
    def __init__(self, nombre: str) -> None:
        self.nombre = nombre

    def responder(self, conversacion: Conversacion, herramientas: list) -> Respuesta:
        raise NotImplementedError("Cada modelo debe implementar responder().")


class ModeloEco(Modelo):
    def __init__(self) -> None:
        super().__init__("eco")

    def responder(self, conversacion: Conversacion, herramientas: list) -> Respuesta:
        mensajes = conversacion.get_mensajes()
        for mensaje in reversed(mensajes):
            if mensaje.rol == "usuario":
                return Respuesta(texto=f"Has dicho: {mensaje.contenido}")
        return Respuesta(texto="No hay ningún mensaje que responder.")


class ModeloReglas(Modelo):
    _OPERACION = re.compile(
        r"(-?\d+(?:[.,]\d+)?)\s*([+\-*/xX])\s*(-?\d+(?:[.,]\d+)?)"
    )
    _MONEDAS = {
        "eur": "EUR",
        "euro": "EUR",
        "euros": "EUR",
        "usd": "USD",
        "dolar": "USD",
        "dolares": "USD",
        "gbp": "GBP",
        "libra": "GBP",
        "libras": "GBP",
        "jpy": "JPY",
        "yen": "JPY",
        "yenes": "JPY",
    }
    _PATRON_MONEDA = re.compile(
        r"\b(?:"
        + "|".join(
            re.escape(alias)
            for alias in sorted(_MONEDAS, key=len, reverse=True)
        )
        + r")\b"
    )

    def __init__(self) -> None:
        super().__init__("reglas")

    @staticmethod
    def _normalizar(texto: str) -> str:
        texto = unicodedata.normalize("NFD", texto.casefold())
        return "".join(
            caracter
            for caracter in texto
            if unicodedata.category(caracter) != "Mn"
        )

    @staticmethod
    def _convertir_numero(texto: str) -> int | float:
        valor = float(texto.replace(",", "."))
        return int(valor) if valor.is_integer() and "." not in texto else valor

    def responder(self, conversacion: Conversacion, herramientas: list) -> Respuesta:
        mensajes = conversacion.get_mensajes()
        if not mensajes:
            return Respuesta(texto="No estoy seguro, ¿puedes reformularlo?")

        ultimo = mensajes[-1]
        if ultimo.rol == "herramienta":
            cierre = "" if ultimo.contenido.endswith((".", "!", "?")) else "."
            return Respuesta(
                texto=f"{ultimo.contenido}{cierre} ¿Necesitas algo más?"
            )
        if ultimo.rol != "usuario":
            return Respuesta(texto="No estoy seguro, ¿puedes reformularlo?")

        texto = ultimo.contenido
        coincidencia = self._OPERACION.search(texto)
        if coincidencia:
            a, operacion, b = coincidencia.groups()
            return Respuesta(
                herramienta="calculadora",
                argumentos={
                    "a": self._convertir_numero(a),
                    "b": self._convertir_numero(b),
                    "operacion": "*" if operacion.lower() == "x" else operacion,
                },
            )

        normalizado = self._normalizar(texto)
        coincidencias_moneda = list(self._PATRON_MONEDA.finditer(normalizado))
        menciones_moneda = [
            (self._MONEDAS[coincidencia.group()], coincidencia.start(), coincidencia.end())
            for coincidencia in coincidencias_moneda
        ]
        monedas_mencionadas: list[str] = []
        for moneda, _, _ in menciones_moneda:
            if moneda not in monedas_mencionadas:
                monedas_mencionadas.append(moneda)

        if any(moneda != "EUR" for moneda in monedas_mencionadas):
            cantidad = re.search(r"-?\d+(?:[.,]\d+)?", texto)
            if cantidad:
                moneda_origen = monedas_mencionadas[0]
                moneda_destino = (
                    monedas_mencionadas[1]
                    if len(monedas_mencionadas) > 1
                    else ("EUR" if moneda_origen != "EUR" else None)
                )
                if moneda_destino is None:
                    return Respuesta(
                        texto="Indica la moneda de destino para realizar la conversión."
                    )

                if len(menciones_moneda) >= 2:
                    entre_monedas = normalizado[
                        menciones_moneda[0][2] : menciones_moneda[1][1]
                    ]
                    if re.search(r"\b(desde|from)\b", entre_monedas):
                        moneda_origen, moneda_destino = (
                            moneda_destino,
                            moneda_origen,
                        )

                return Respuesta(
                    herramienta="conversor_moneda",
                    argumentos={
                        "cantidad": self._convertir_numero(cantidad.group()),
                        "origen": moneda_origen,
                        "destino": moneda_destino,
                    },
                )

        palabras = set(re.findall(r"\b\w+\b", normalizado))
        palabras_faq = {
            "envio",
            "devolucion",
            "devolver",
            "garantia",
            "horario",
            "atencion",
            "abierto",
            "pago",
            "tarjeta",
            "bizum",
            "paypal",
            "cancelar",
            "borrar",
            "cancelacion",
            "cuenta",
            "comprar",
            "registrarme",
            "registro",
            "logear",
            "loguearme",
            "crear",
        }
        if palabras.intersection(palabras_faq):
            return Respuesta(
                herramienta="buscador_faq",
                argumentos={"pregunta": texto},
            )
        if re.search(r"\b(hola|buenas|buenos dias|buenas tardes)\b", normalizado):
            return Respuesta(texto="¡Hola! Soy NEXO, ¿en qué te ayudo?")
        return Respuesta(texto="No estoy seguro, ¿puedes reformularlo?")

class ModeloGroq(Modelo):
    URL = "https://api.groq.com/openai/v1/chat/completions"
    ROLES = {"usuario": "user", "asistente": "assistant", "herramienta": "user"}
    REINTENTOS = 3
    CODIGOS_REINTENTABLES = {429, 500, 502, 503, 504}

    def __init__(
        self,
        api_key: str,
        modelo: str = "openai/gpt-oss-20b",
        sistema: str = "Eres NEXO, un asistente amable. Responde en español de forma clara y breve.",
        timeout: float = 30,
    ) -> None:
        super().__init__("groq")
        if not api_key:
            raise ErrorAgente("Falta la API key de Groq (API_KEY en .env).")
        self.descripcion = modelo
        self._modelo = modelo
        self._sistema = sistema
        self._cliente = httpx.Client(
            headers={"Authorization": f"Bearer {api_key}"}, timeout=timeout
        )

    def cerrar(self) -> None:
        self._cliente.close()

    def _cuerpo(self, conversacion: Conversacion, stream: bool) -> dict:
        mensajes = [{"role": "system", "content": self._sistema}]
        mensajes += [
            {"role": self.ROLES[m.rol], "content": m.contenido}
            for m in conversacion.get_mensajes()
        ]
        return {"model": self._modelo, "messages": mensajes, "stream": stream}

    @classmethod
    def _error_http(cls, estado: int) -> ErrorAgente:
        if estado == 401:
            return ErrorAgente("La API key de Groq no es válida.")
        if estado in cls.CODIGOS_REINTENTABLES:
            return ErrorAgente(f"Groq no está disponible ahora (error {estado}).")
        return ErrorAgente(f"Groq respondió {estado}.")

    def responder(self, conversacion: Conversacion, herramientas: list) -> Respuesta:
        cuerpo = self._cuerpo(conversacion, stream=False)
        ultimo_error: Exception | None = None
        for intento in range(self.REINTENTOS):
            try:
                respuesta = self._cliente.post(self.URL, json=cuerpo)
                if respuesta.status_code in self.CODIGOS_REINTENTABLES:
                    ultimo_error = self._error_http(respuesta.status_code)
                    time.sleep(2**intento)
                    continue
                if respuesta.status_code != 200:
                    raise self._error_http(respuesta.status_code)
                texto = respuesta.json()["choices"][0]["message"]["content"]
                return Respuesta(texto=texto.strip())
            except ErrorAgente:
                raise
            except httpx.TransportError:
                ultimo_error = ErrorAgente("No hay conexión con Groq. Revisa tu red.")
                time.sleep(2**intento)
            except (KeyError, IndexError, ValueError, TypeError) as error:
                raise ErrorAgente("Respuesta inesperada de Groq.") from error
        raise ultimo_error or ErrorAgente("No se pudo consultar Groq.")

    def responder_stream(self, conversacion: Conversacion):
        """Genera la respuesta por trozos. Solo reintenta antes de emitir el primero."""
        cuerpo = self._cuerpo(conversacion, stream=True)
        ultimo_error: Exception | None = None
        for intento in range(self.REINTENTOS):
            emitido = False
            try:
                with self._cliente.stream("POST", self.URL, json=cuerpo) as respuesta:
                    if respuesta.status_code in self.CODIGOS_REINTENTABLES:
                        ultimo_error = self._error_http(respuesta.status_code)
                        respuesta.read()
                        time.sleep(2**intento)
                        continue
                    if respuesta.status_code != 200:
                        raise self._error_http(respuesta.status_code)
                    for linea in respuesta.iter_lines():
                        if not linea.startswith("data:"):
                            continue
                        dato = linea[5:].strip()
                        if dato == "[DONE]":
                            return
                        opciones = json.loads(dato).get("choices") or []
                        trozo = (opciones[0].get("delta") or {}).get("content") if opciones else None
                        if trozo:
                            emitido = True
                            yield trozo
                    return
            except ErrorAgente:
                raise
            except httpx.TransportError:
                if emitido:
                    raise ErrorAgente("Se perdió la conexión con Groq a mitad de respuesta.")
                ultimo_error = ErrorAgente("No hay conexión con Groq. Revisa tu red.")
                time.sleep(2**intento)
            except (KeyError, IndexError, ValueError, TypeError) as error:
                raise ErrorAgente("Respuesta inesperada de Groq.") from error
        raise ultimo_error or ErrorAgente("No se pudo consultar Groq.")
