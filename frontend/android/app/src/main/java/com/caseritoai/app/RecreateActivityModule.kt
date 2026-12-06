package com.caseritoai.app

import android.util.Log
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod

/**
 * Modulo nativo puntual: expone activity.recreate() a JS.
 *
 * Motivo (investigacion con volcados de hilos reales via "adb bugreport"
 * durante el cuelgue - ver historial del proyecto): a veces, al volver de
 * segundo plano, Android marca la Activity como "resumed" (wm_set_resumed_
 * activity, via las rutas rapidas moveTaskToFront/minimalResumeActivity
 * Locked) pero el ciclo de dibujo del primer frame nunca se completa -
 * nunca aparece la confirmacion "Displayed". Se confirmo con el volcado de
 * hilos que en ese estado TODOS los hilos (main, RenderThread, mqt_js,
 * mqt_native_modules) estan sanos e inactivos, sin ningun bloqueo ni
 * excepcion - por eso tampoco se dispara ANR ni crash, la app simplemente
 * queda invisible para siempre. Un arranque de proceso 100% nuevo
 * (Start proc -> onCreate completo) SIEMPRE funciono en las pruebas
 * (+400ms); la reanudacion rapida de una Activity ya existente a veces no.
 *
 * recreate() fuerza a Android a destruir y reconstruir la Activity/ventana
 * por completo, empujandola por el mismo camino que un arranque nuevo. No
 * hay garantia de que resuelva el problema de raiz al 100% (podria estar
 * mas abajo, en el compositor/SurfaceFlinger, fuera del alcance de la
 * Activity) - es la mitigacion mas cercana disponible desde la app misma.
 */
class RecreateActivityModule(reactContext: ReactApplicationContext) :
  ReactContextBaseJavaModule(reactContext) {

  override fun getName(): String = "RecreateActivity"

  @ReactMethod
  fun recreate() {
    // [v2.1] RN 0.80+: getCurrentActivity() del modulo quedo deprecated y Kotlin ya no lo expone
    // como propiedad `currentActivity`; se lee desde el contexto de la app (API recomendada).
    val activity = reactApplicationContext.currentActivity
    if (activity == null) {
      Log.w("RecreateActivity", "recreate() llamado sin Activity actual - se ignora")
      return
    }
    activity.runOnUiThread {
      try {
        activity.recreate()
      } catch (e: Exception) {
        Log.e("RecreateActivity", "fallo al recrear la Activity", e)
      }
    }
  }
}
