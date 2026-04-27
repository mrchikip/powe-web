# POWE Web — Fase 2 (correr en local)

Versión web del extractor POWE, con login Firebase (email/contraseña).

## Estructura

```
powe-web/
├── backend/          FastAPI + powe_core
│   ├── main.py
│   ├── powe_core.py
│   ├── requirements.txt
│   ├── .env.example
│   └── firebase-credentials.json   <- LO PEGÁS VOS
└── frontend/         HTML estático + Firebase Web SDK
    ├── index.html    (login)
    ├── app.html      (extractor)
    ├── firebase-config.js          <- LO COMPLETÁS VOS
    └── styles.css
```

---

## 1. Configurar Firebase (única vez)

### 1.1 Habilitar Email/Password
- Firebase Console → tu proyecto → **Authentication** → pestaña **Sign-in method**.
- Habilitar **Email/Password**.

### 1.2 Crear los usuarios autorizados (3-15)
- Misma sección, pestaña **Users** → **Add user** → email + contraseña inicial.
- Compartile la contraseña al usuario, que después la cambia desde su lado (o le mandás un reset).

### 1.3 Obtener la configuración para el frontend
- **Project Settings** (engranaje) → pestaña **General** → "Your apps" → si no hay app web, creá una con el ícono `</>`.
- Copiá el objeto `firebaseConfig` y pegalo en `frontend/firebase-config.js`.

### 1.4 Obtener las credenciales para el backend
- **Project Settings** → pestaña **Service accounts** → **Generate new private key** → descarga un JSON.
- Renombralo a `firebase-credentials.json` y dejalo en `backend/`.
- **NO** lo subas a git (ya está en `.gitignore`).

---

## 2. Levantar el backend

```bash
cd backend

# Crear y activar entorno virtual
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

# Instalar dependencias
pip install -r requirements.txt

# (Opcional) copiar la plantilla de variables
cp .env.example .env

# Correr
python main.py
```

El backend queda en `http://127.0.0.1:8000`.
Probalo abriendo `http://127.0.0.1:8000/api/health` → debe responder JSON.

---

## 3. Levantar el frontend

El frontend es HTML estático: necesita servirse por HTTP (no `file://`) para que Firebase Auth funcione.

**Opción simple** — desde otra terminal:
```bash
cd frontend
python -m http.server 5500
```
Después abrí `http://127.0.0.1:5500/index.html`.

**Opción VS Code** — extensión "Live Server", botón "Go Live" (puerto por defecto 5500, ya configurado en CORS).

---

## 4. Probarlo

1. Abrir `http://127.0.0.1:5500/index.html`.
2. Ingresar con uno de los usuarios que creaste en Firebase.
3. Subir un PDF de Whole Foods.
4. Descargar el Excel.

---

## Si algo falla

| Síntoma | Causa probable | Solución |
|---|---|---|
| "No se encontró el archivo de credenciales" | falta `firebase-credentials.json` | bajalo de Firebase y ponelo en `backend/` |
| "auth/api-key-not-valid" en login | `firebase-config.js` con valores placeholder | completar con los datos reales de tu proyecto |
| CORS error en consola del navegador | el frontend corre en otro puerto | agregar el origen a `ALLOWED_ORIGINS` en `.env` |
| 401 "Token inválido" al subir PDF | sesión vencida | cerrar sesión e ingresar de nuevo |
| 422 "no contiene datos extraíbles" | PDF de otro formato | confirmar que es un PO de Whole Foods |

---

## Próxima fase

Cuando esto funcione local, pasamos a Fase 4 (deploy):
- Backend → Cloud Run / Render (Dockerfile va incluido).
- Frontend → Firebase Hosting (gratis, integración natural con Auth).
- Cambiar `API_BASE_URL` en `firebase-config.js` y `ALLOWED_ORIGINS` en el `.env` del backend.
