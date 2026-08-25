"""Application Entry Point for Meta Business Suite Automation."""
import os
import sys
from pathlib import Path
import uvicorn
from dotenv import load_dotenv

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

load_dotenv()

from app.server import app


def main():
    """Start local FastAPI web application and automation server."""
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8787"))
    debug = os.getenv("DEBUG", "true").lower() == "true"

    print(f"Starting Meta Business Suite Automation Local Server on http://{host}:{port}")
    uvicorn.run(
        app,
        host=host,
        port=port,
        reload=False,
        log_level="info" if not debug else "debug",
    )


if __name__ == "__main__":
    main()
