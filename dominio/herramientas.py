import re
import unicodedata

from .excepciones import ArgumentosInvalidos


class Herramienta:
    """Clase base de todas las herramientas que puede usar el agente."""

    def __init__(self, nombre: str, descripcion: str) -> None:
        self.nombre = nombre
        self.descripcion = descripcion

    def ejecutar(self, **kwargs: object) -> str:
        raise NotImplementedError("Cada herramienta debe implementar ejecutar()")

    def __str__(self) -> str:
        return f"🔧 {self.nombre}: {self.descripcion}"


class Calculadora(Herramienta):
    """Realiza operaciones aritméticas básicas."""

    def __init__(self) -> None:
        super().__init__("calculadora", "Realiza operaciones aritméticas básicas.")

    def ejecutar(self, **kwargs: object) -> str:
        a = kwargs.get("a")
        b = kwargs.get("b")
        operacion = kwargs.get("operacion")

        if (
            isinstance(a, bool)
            or not isinstance(a, (int, float))
            or isinstance(b, bool)
            or not isinstance(b, (int, float))
            or not isinstance(operacion, str)
        ):
            raise ArgumentosInvalidos("Indica dos números y una operación válida.")

        operaciones = {
            "+": lambda: a + b,
            "-": lambda: a - b,
            "*": lambda: a * b,
            "/": lambda: a / b,
        }
        if operacion not in operaciones:
            raise ArgumentosInvalidos(f"Operación no válida: {operacion}")
        if operacion == "/" and b == 0:
            raise ArgumentosInvalidos("No se puede dividir entre cero.")

        resultado = operaciones[operacion]()
        resultado_texto = format(resultado, ".15g")
        return f"{a} {operacion} {b} = {resultado_texto}"


class ConversorMoneda(Herramienta):
    """Convierte entre las monedas definidas en tasas respecto al euro."""

    TASAS_A_EUR = {"EUR": 1.0, "USD": 0.92, "GBP": 1.17, "JPY": 0.0062}

    def __init__(self) -> None:
        super().__init__("conversor_moneda", "Convierte EUR, USD, GBP y JPY.")

    def ejecutar(self, **kwargs: object) -> str:
        cantidad = kwargs.get("cantidad")
        origen = kwargs.get("origen")
        destino = kwargs.get("destino")

        if (
            isinstance(cantidad, bool)
            or not isinstance(cantidad, (int, float))
            or not isinstance(origen, str)
            or not isinstance(destino, str)
        ):
            raise ArgumentosInvalidos(
                "Indica una cantidad numérica, una moneda de origen y otra de destino."
            )

        origen = origen.upper()
        destino = destino.upper()
        if origen not in self.TASAS_A_EUR or destino not in self.TASAS_A_EUR:
            raise ArgumentosInvalidos(f"Moneda no disponible: {origen} o {destino}")

        euros = cantidad * self.TASAS_A_EUR[origen]
        convertido = euros / self.TASAS_A_EUR[destino]
        return f"{cantidad} {origen} = {convertido:.2f} {destino}"


class BuscadorFAQ(Herramienta):
    """Busca la pregunta frecuente con más palabras compartidas."""

    FAQ = {
        "envio plazo dias tarda": (
            "Los envíos tardan 24-48 h en península y 3-5 días en islas."
        ),
        "devolucion devolver garantia": (
            "Tienes 30 días para devolver el producto sin dar explicaciones."
        ),
        "horario atencion abierto": (
            "Atendemos de lunes a viernes de 9:00 a 18:00."
        ),
        "pago tarjeta bizum paypal": (
            "Aceptamos tarjeta, Bizum y PayPal."
        ),
        "cuenta comprar registrarme loguear crear": (
            "Puedes consultar los productos de nuestra web sin registrarte, pero para comprar necesitas crear una cuenta."
        ),
        "cancelar eliminar borrar pedido": (
            "Puedes cancelar contactando con atencion al cliente."
        ),
    }

    # Preguntas que NEXO sugiere al usuario; cada una apunta a su entrada en FAQ.
    PREGUNTAS = {
        "¿Cuánto tarda en llegar mi pedido?": "envio plazo dias tarda",
        "¿Cómo puedo devolver un producto?": "devolucion devolver garantia",
        "¿Cuál es el horario de atención al cliente?": "horario atencion abierto",
        "¿Qué métodos de pago aceptáis?": "pago tarjeta bizum paypal",
        "¿Necesito una cuenta para comprar?": "cuenta comprar registrarme loguear crear",
        "¿Cómo cancelo un pedido?": "cancelar eliminar borrar pedido",
    }

    def __init__(self) -> None:
        super().__init__("buscador_faq", "Busca respuestas en las preguntas frecuentes.")

    @classmethod
    def preguntas_frecuentes(cls) -> list[tuple[str, str]]:
        """Pares (pregunta, respuesta) de las preguntas frecuentes."""
        return [(pregunta, cls.FAQ[clave]) for pregunta, clave in cls.PREGUNTAS.items()]

    @staticmethod
    def _normalizar(texto: str) -> set[str]:
        texto_sin_acentos = unicodedata.normalize("NFD", texto.casefold())
        texto_sin_acentos = "".join(
            caracter
            for caracter in texto_sin_acentos
            if unicodedata.category(caracter) != "Mn"
        )
        return set(re.findall(r"\w+", texto_sin_acentos))

    def ejecutar(self, **kwargs: object) -> str:
        pregunta = kwargs.get("pregunta")
        if not isinstance(pregunta, str):
            raise ArgumentosInvalidos("La pregunta debe ser texto.")

        palabras = self._normalizar(pregunta)
        mejor_respuesta = "No encontrado"
        max_coincidencias = 0
        for claves, respuesta in self.FAQ.items():
            coincidencias = len(palabras.intersection(self._normalizar(claves)))
            if coincidencias > max_coincidencias:
                max_coincidencias = coincidencias
                mejor_respuesta = respuesta
        return mejor_respuesta