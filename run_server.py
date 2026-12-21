"""Inicia Uvicorn y abre LectorOMR en el navegador."""
from __future__ import annotations

import sys
import os
import time
import threading
import webbrowser

# ── Ajuste de rutas cuando corre como PyInstaller onefile ──────────────────
if getattr(sys, "frozen", False):
    os.chdir(sys._MEIPASS)  # type: ignore[attr-defined]

HOST = os.getenv("OMR_HOST", "0.0.0.0")
PORT = int(os.getenv("OMR_PORT", "8000"))
URL = f"http://127.0.0.1:{PORT}"


def _open_browser() -> None:
    """Espera un momento y abre el navegador predeterminado."""
    time.sleep(2.5)
    webbrowser.open(URL)


def main() -> None:
    import uvicorn

    print("=" * 55)
    print("  Lector OMR CEPRE UNU")
    print(f"  Servidor iniciado en {URL}")
    print("  Abriendo navegador…")
    print("  Cierra esta ventana para detener el servidor.")
    print("=" * 55)

    if os.getenv("OMR_NO_BROWSER") != "1":
        threading.Thread(target=_open_browser, daemon=True).start()

    uvicorn.run(
        "app.main:app",
        host=HOST,
        port=PORT,
        reload=False,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
