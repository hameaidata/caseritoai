package com.caseritoai.app

import com.facebook.react.ReactPackage
import com.facebook.react.bridge.NativeModule
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.uimanager.ViewManager

/**
 * Registra RecreateActivityModule (ver ese archivo para el motivo). Se
 * agrega a mano en MainApplication.kt porque es un modulo propio del
 * proyecto, no viene de un paquete de npm que se autoenlace.
 */
class RecreateActivityPackage : ReactPackage {
  override fun createNativeModules(reactContext: ReactApplicationContext): List<NativeModule> {
    return listOf(RecreateActivityModule(reactContext))
  }

  override fun createViewManagers(reactContext: ReactApplicationContext): List<ViewManager<*, *>> {
    return emptyList()
  }
}
