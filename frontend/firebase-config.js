// ================================================================
// firebase-config.js
// ----------------------------------------------------------------
// Reemplazá los valores de firebaseConfig con los de TU proyecto.
// Los obtenés en: Firebase Console > Project Settings >
// "Your apps" > selecciona tu app web > SDK setup and configuration.
// ================================================================

export const firebaseConfig = {
  apiKey: "AIzaSyDaW6AFxxxkPnUe1rwLgzS4VKh6dESaO4Q",
  authDomain: "ckslicensing.firebaseapp.com",
  projectId: "ckslicensing",
  storageBucket: "ckslicensing.firebasestorage.app",
  messagingSenderId: "833886139487",
  appId: "1:833886139487:web:bf228db509a22f049857ea",
  measurementId: "G-FSKB6SGD48"
};

// URL base del backend.
// En local apunta al uvicorn (puerto 8000).
// En producción cambiará al dominio donde despliegues FastAPI.
const isProduction = false; // poner true cuando despliegues
const PRODUCTION_API_URL = "https://tu-backend.run.app"; // editar al desplegar

export const API_BASE_URL = isProduction
  ? PRODUCTION_API_URL
  : `${window.location.protocol}//${window.location.hostname}:8000`;
