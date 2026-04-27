# -*- coding: utf-8 -*-
"""
POWE Web - Backend FastAPI
--------------------------
Endpoints:
  GET  /api/health      -> chequeo simple, sin auth
  POST /api/extract     -> recibe PDF + Authorization Bearer <ID Token>,
                           devuelve un .xlsx en streaming.

Auth: Firebase Authentication (Email/Password).
El backend NO crea usuarios — eso se hace desde la consola de Firebase.
El backend solo VERIFICA tokens emitidos por Firebase.
"""

import io
import os
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, File, UploadFile, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse

import firebase_admin
from firebase_admin import credentials, auth as fb_auth

import powe_core


# ============================================================
# Configuración (lee de variables de entorno)
# ============================================================
FIREBASE_CREDENTIALS_PATH = os.getenv(
    "FIREBASE_CREDENTIALS_PATH", "firebase-credentials.json"
)

# Lista explícita de orígenes permitidos por CORS (separados por coma).
ALLOWED_ORIGINS = [
    o.strip() for o in os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:5500,http://127.0.0.1:5500,http://localhost,http://127.0.0.1"
    ).split(",") if o.strip()
]

# Regex que ADEMÁS acepta orígenes en redes privadas (RFC 1918).
# Esto cubre 192.168.x.x, 10.x.x.x y 172.16-31.x.x con cualquier puerto.
# Útil en desarrollo cuando otra máquina de la red local accede al backend.
ALLOWED_ORIGIN_REGEX = os.getenv(
    "ALLOWED_ORIGIN_REGEX",
    r"^http://(localhost|127\.0\.0\.1|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(:\d+)?$"
)

MAX_PDF_SIZE_MB = int(os.getenv("MAX_PDF_SIZE_MB", "20"))

# Host y puerto donde escucha uvicorn cuando se ejecuta este archivo directamente.
# 0.0.0.0 = todas las interfaces (incluida la red local). Cambiar a 127.0.0.1
# si querés que solo sea accesible desde la propia máquina.
LISTEN_HOST = os.getenv("LISTEN_HOST", "0.0.0.0")
LISTEN_PORT = int(os.getenv("LISTEN_PORT", "8000"))


# ============================================================
# Inicialización de Firebase Admin
# ============================================================
if not firebase_admin._apps:
    if not os.path.exists(FIREBASE_CREDENTIALS_PATH):
        raise RuntimeError(
            f"No se encontró el archivo de credenciales: {FIREBASE_CREDENTIALS_PATH}\n"
            "Descargalo desde Firebase Console > Project Settings > Service Accounts > "
            "Generate new private key, y colocalo en la carpeta backend/."
        )
    cred = credentials.Certificate(FIREBASE_CREDENTIALS_PATH)
    firebase_admin.initialize_app(cred)


# ============================================================
# App
# ============================================================
app = FastAPI(
    title="POWE Web API",
    version=powe_core.APP_VERSION,
    description="Extractor de Purchase Orders de Whole Foods (versión web).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=ALLOWED_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


# ============================================================
# Dependencia de autenticación
# ============================================================
async def verificar_token(authorization: Optional[str] = Header(None)) -> dict:
    """
    Lee 'Authorization: Bearer <ID Token>', lo verifica con Firebase Admin
    y devuelve el dict del usuario decodificado.
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail="Falta el header Authorization Bearer."
        )
    id_token = authorization.split(" ", 1)[1].strip()
    try:
        decoded = fb_auth.verify_id_token(id_token, check_revoked=False)
        return decoded
    except fb_auth.ExpiredIdTokenError:
        raise HTTPException(status_code=401, detail="Token expirado, inicie sesión nuevamente.")
    except fb_auth.RevokedIdTokenError:
        raise HTTPException(status_code=401, detail="Token revocado.")
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Token inválido: {e}")


# ============================================================
# Endpoints
# ============================================================
@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "app": powe_core.APP_NAME,
        "version": powe_core.APP_VERSION,
        "time": datetime.utcnow().isoformat() + "Z",
    }


@app.post("/api/extract")
async def extract(
    file: UploadFile = File(...),
    user: dict = Depends(verificar_token),
):
    """
    Recibe un PDF, devuelve un .xlsx con los productos extraídos.
    Requiere Authorization: Bearer <Firebase ID Token>.
    """
    filename = (file.filename or "").lower()
    if not filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="El archivo debe ser un PDF.")

    pdf_bytes = await file.read()
    size_mb = len(pdf_bytes) / (1024 * 1024)
    if size_mb > MAX_PDF_SIZE_MB:
        raise HTTPException(
            status_code=413,
            detail=f"El PDF supera el tamaño máximo permitido ({MAX_PDF_SIZE_MB} MB).",
        )
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")

    try:
        xlsx_bytes = powe_core.procesar_pdf_a_xlsx(pdf_bytes)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"No se pudo procesar el PDF: {e}")

    if xlsx_bytes is None:
        raise HTTPException(
            status_code=422,
            detail="El PDF no contiene datos extraíbles (¿formato distinto?)."
        )

    base = filename.rsplit(".", 1)[0]
    safe_base = "".join(c for c in base if c.isalnum() or c in ("-", "_")) or "POWE_export"
    out_name = f"{safe_base}.xlsx"

    print(f"[POWE] {datetime.utcnow().isoformat()}Z user={user.get('email')} "
          f"file={filename} size_mb={size_mb:.2f} -> {out_name}")

    headers = {"Content-Disposition": f'attachment; filename="{out_name}"'}
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
    )


if __name__ == "__main__":
    import uvicorn
    print(f"[POWE] Backend escuchando en http://{LISTEN_HOST}:{LISTEN_PORT}")
    print(f"[POWE] Si {LISTEN_HOST} = 0.0.0.0, también acepta conexiones desde la red local.")
    uvicorn.run("main:app", host=LISTEN_HOST, port=LISTEN_PORT, reload=True)