"""Serve the built panel only on this computer."""
import os
from pathlib import Path

import uvicorn


if __name__ == "__main__":
    if not (Path(__file__).resolve().parents[2] / "frontend/dist/index.html").exists():
        raise SystemExit("Сначала выполните npm run build в frontend.")
    os.environ["LOCAL_PANEL"] = "1"
    uvicorn.run("app.main:app", host="127.0.0.1", port=8080, proxy_headers=False, access_log=False)
