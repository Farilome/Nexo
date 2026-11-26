import logging
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from dotenv import load_dotenv

from dominio.excepciones import ErrorAgente
from dominio.herramientas import BuscadorFAQ, Calculadora, ConversorMoneda, Herramienta
from dominio.modelos import ModeloGroq, ModeloReglas
from persistencia.registro_uso import RegistroUso
from persistencia.repositorio_conversaciones import RepositorioConversaciones
from presentacion.chat_consola import ChatConsola
from presentacion.chat_ventana import ChatVentana
from servicios.agente import Agente

RAIZ = Path(__file__).resolve().parent
CARPETA_DATOS = RAIZ / "datos"


def configurar_logging() -> None:
    CARPETA_DATOS.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=CARPETA_DATOS / "nexo.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def main() -> None:
    load_dotenv(RAIZ / ".env")
    configurar_logging()
    herramientas: list[Herramienta] = [Calculadora(), ConversorMoneda(), BuscadorFAQ()]
    registro = RegistroUso(CARPETA_DATOS / "uso.csv")
    repositorio = RepositorioConversaciones(CARPETA_DATOS / "conversaciones")

    # `python main.py --consola` mantiene el chat de consola con el modelo de reglas.
    if "--consola" in sys.argv:
        agente = Agente(ModeloReglas(), herramientas, registro)
        ChatConsola(agente, repositorio, registro).iniciar()
        return

    try:
        modelo = ModeloGroq(
            os.getenv("API_KEY", ""),
            modelo=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        )
        agente = Agente(modelo, herramientas, registro)
        ChatVentana(agente, repositorio, os.getenv("NEXO_TEMA", "claro")).iniciar()
    except ErrorAgente as error:
        logging.getLogger("nexo").error("Arranque fallido: %s", error)
        oculta = tk.Tk()
        oculta.withdraw()
        messagebox.showerror("NEXO", str(error))
        oculta.destroy()
        sys.exit(1)


if __name__ == "__main__":
    main()
