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

# Lista de orígenes permitidos para CORS, separados por coma.
# En local: http://localhost:5500,http://127.0.0.1:5500
ALLOWED_ORIGINS = [
    o.strip() for o in os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:5500,http://127.0.0.1:5500,http://localhost:8000"
    ).split(",") if o.strip()
]

MAX_PDF_SIZE_MB = int(os.getenv("MAX_PDF_SIZE_MB", "20"))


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
        # check_revoked=True invalida tokens si revocás la sesión desde Firebase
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
    # Validación de extensión / content-type
    filename = (file.filename or "").lower()
    if not filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="El archivo debe ser un PDF.")

    # Leer bytes con tope de tamaño
    pdf_bytes = await file.read()
    size_mb = len(pdf_bytes) / (1024 * 1024)
    if size_mb > MAX_PDF_SIZE_MB:
        raise HTTPException(
            status_code=413,
            detail=f"El PDF supera el tamaño máximo permitido ({MAX_PDF_SIZE_MB} MB).",
        )
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")

    # Procesar
    try:
        xlsx_bytes = powe_core.procesar_pdf_a_xlsx(pdf_bytes)
    except Exception as e:
        # Cualquier error de parseo termina como 422 con mensaje legible
        raise HTTPException(status_code=422, detail=f"No se pudo procesar el PDF: {e}")

    if xlsx_bytes is None:
        raise HTTPException(
            status_code=422,
            detail="El PDF no contiene datos extraíbles (¿formato distinto?)."
        )

    # Nombre de salida sugerido
    base = filename.rsplit(".", 1)[0]
    safe_base = "".join(c for c in base if c.isalnum() or c in ("-", "_")) or "POWE_export"
    out_name = f"{safe_base}.xlsx"

    # Audit log mínimo (sirve para los 3-15 usuarios sin necesitar BD)
    print(f"[POWE] {datetime.utcnow().isoformat()}Z user={user.get('email')} "
          f"file={filename} size_mb={size_mb:.2f} -> {out_name}")

    headers = {"Content-Disposition": f'attachment; filename="{out_name}"'}
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )


# Handler genérico para que los errores también respeten CORS
@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
