class ErrorAgente(Exception):
    """Excepción base de los errores controlados de NEXO."""


class HerramientaNoEncontrada(ErrorAgente):
    """Se solicita una herramienta que no está registrada."""


class ArgumentosInvalidos(ErrorAgente):
    """Los argumentos de una herramienta no son válidos."""


class LimiteContextoSuperado(ErrorAgente):
    """La conversación superaría el límite estimado de tokens."""