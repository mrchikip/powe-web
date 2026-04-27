// ================================================================
// firebase-config.js
// ----------------------------------------------------------------
// Reemplazá los valores de firebaseConfig con los de TU proyecto.
// Los obtenés en: Firebase Console > Project Settings >
// "Your apps" > selecciona tu app web > SDK setup and configuration.
// ================================================================

export const firebaseConfig = {
  apiKey:            "REEMPLAZAR_API_KEY",
  authDomain:        "REEMPLAZAR.firebaseapp.com",
  projectId:         "REEMPLAZAR",
  storageBucket:     "REEMPLAZAR.appspot.com",
  messagingSenderId: "REEMPLAZAR",
  appId:             "REEMPLAZAR",
};

// URL base del backend.
// En local apunta al uvicorn (puerto 8000).
// En producción cambiará al dominio donde despliegues FastAPI.
export const API_BASE_URL = "http://127.0.0.1:8000";
