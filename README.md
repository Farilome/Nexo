# NEXO

Proyecto de un agente de IA organizado por capas.

## Estado

Nivel 2 en progreso: agente, herramientas, modelos de reglas, chat de consola y
persistencia local de conversaciones JSON y uso de herramientas en CSV.

## Ejecutar

Desde esta carpeta:

```bash
python main.py
```

Comandos disponibles: `/help`, `/herramientas`, `/modelo eco`, `/modelo reglas`,
`/historial`, `/guardar`, `/cargar <id>`, `/lista`, `/nueva`, `/stats` y `/salir`.
Los datos se guardan en `datos/conversaciones/` y `datos/uso.csv`.

## Versión web

```bash
pip install -r requirements.txt     # o requirements-dev.txt para los tests
cp .env.example .env                # y rellena API_KEY
python -m web                       # http://127.0.0.1:8000
python -m pytest -q                 # tests
```

- **Backend:** FastAPI. `POST /api/chat/stream` (SSE, respuesta token a token), `POST /api/chat`,
  `DELETE /api/conversaciones/{id}`, `GET /health` y `GET /ready`.
- **Frontend:** HTML/CSS/JS sin dependencias ni build, en `web/static/`. Pantalla completa y
  responsive (barra lateral en escritorio, menú desplegable en móvil), historial de conversaciones
  como ChatGPT (título = primera pregunta, búsqueda, renombrar, eliminar), tema claro/oscuro,
  render seguro de Markdown, botón de detener, reintento y estado de conexión.
- **Historial:** se guarda en el `localStorage` de cada navegador (el servidor no guarda
  conversaciones, así que nadie ve las de otro). Si el servidor pierde una sesión, el cliente
  reenvía los últimos mensajes y la conversación continúa con contexto.
- **Seguridad:** CSP estricta, cabeceras de seguridad, HSTS en producción, `/docs` oculto en
  producción, validación de entrada, límite de peticiones por IP, sesiones con token aleatorio
  de 128 bits y caducidad, usuario sin privilegios y sistema de ficheros de solo lectura en Docker.
- **Docker:** `docker compose up --build` (publica en 127.0.0.1:8000; ponle delante un proxy HTTPS
  como Caddy o nginx y configura `FORWARDED_ALLOW_IPS` y `NEXO_ALLOWED_HOSTS`).
- **Limitación:** sesiones y límite de tasa viven en memoria, así que ejecuta **un solo proceso**.
  Para escalar a varios, muévelos a Redis.

## Estructura prevista

- `dominio/`: modelos de dominio, excepciones y herramientas.
- `servicios/`: lógica del agente.
- `persistencia/`: conversaciones JSON y registro CSV.
- `presentacion/`: interfaz de chat en consola y ventana tkinter.
- `web/`: API FastAPI y frontend web.
- `tests/`: tests de la versión web.
- `datos/`: datos generados al ejecutar el programa.

## Uso de asistentes de IA



## Reflexión


