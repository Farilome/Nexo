import logging
import sys
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from .config import Settings


def main() -> None:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    logging.basicConfig(
        stream=sys.stdout, level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    settings = Settings.desde_entorno()
    uvicorn.run(
        "web.app:create_app", factory=True, host=settings.host, port=settings.puerto,
        proxy_headers=True,  # IPs de confianza: variable FORWARDED_ALLOW_IPS (por defecto 127.0.0.1)
        log_config=None, access_log=False,
    )


if __name__ == "__main__":
    main()
