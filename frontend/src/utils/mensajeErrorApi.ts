/**
 * Traduce un error de axios a un mensaje que el usuario pueda entender y
 * accionar.
 *
 * El caso importante que resuelve: cuando axios no logra completar la
 * petición (sin internet, DNS caído, el servidor no respondió a tiempo), el
 * error llega SIN `e.response` (a diferencia de un 400/401/500, que sí trae
 * `e.response.data.detail`). Antes, en ese caso, las pantallas de login y
 * registro mostraban el mismo mensaje genérico ("Error al iniciar sesión")
 * que un error de credenciales - el usuario no tenía forma de saber si se
 * equivocó de contraseña o si simplemente no había señal/datos en ese
 * momento, y terminaba reintentando con la misma contraseña sin sentido.
 *
 * Reportado como "Network Error" (AxiosError, sin response) desde
 * Auth/login - ver errorLogger.
 */
export function mensajeErrorApi(e: any, mensajePorDefecto: string): string {
  // Hay respuesta del backend (400/401/403/500...) - usar su detalle si
  // vino, si no el mensaje por defecto de esta pantalla.
  if (e?.response) {
    const detalle = e.response.data?.detail;
    if (typeof detalle === 'string' && detalle) return detalle;
    // [v2.1] Errores de validación (422): FastAPI manda una lista
    // [{msg: "Value error, El número es muy largo..."}]. Antes se mostraba
    // "Error al guardar" sin decir qué corregir.
    if (Array.isArray(detalle) && detalle[0]?.msg) {
      return String(detalle[0].msg).replace(/^Value error, /, '');
    }
    if (e.response.status >= 500) {
      return 'El servidor tuvo un problema. Intenta de nuevo en unos segundos.';
    }
    return mensajePorDefecto;
  }

  // Sin respuesta: la petición nunca llegó a completarse. Cubre "Network
  // Error" (sin internet, DNS, TLS) y timeouts (backend tardó demasiado -
  // ej. Lambda/Neon "despertando" tras un rato sin uso).
  if (e?.code === 'ECONNABORTED' || /timeout/i.test(e?.message || '')) {
    return 'El servidor está tardando en responder. Intenta de nuevo en unos segundos.';
  }
  if (e?.message === 'Network Error' || !e?.response) {
    return 'No se pudo conectar. Revisa tu conexión a internet e intenta de nuevo.';
  }

  return mensajePorDefecto;
}
