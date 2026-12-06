/**
 * [v2] Config plugin de CaseritoAI para Android.
 *
 * [APRENDE] La carpeta android/ la GENERA `npx expo prebuild` a partir de
 * app.json. Todo lo que se edite a mano ahí se pierde en la próxima
 * migración de SDK (como casi pasó en la de SDK 51 → 54). Un "config plugin"
 * es código que prebuild ejecuta cada vez para volver a aplicar nuestras
 * personalizaciones de forma automática y repetible:
 *
 *   1. Módulo nativo RecreateActivity (mitigación del congelamiento al volver
 *      de segundo plano — ver plugins/android-src/RecreateActivityModule.kt):
 *      copia los .kt y lo registra en MainApplication.
 *   2. versionCode / versionName desde `-PVERSION_CODE` / `-PVERSION_NAME`
 *      (los pasa el workflow de GitHub Actions; sin EAS Build).
 *   3. Firma de release desde variables de entorno (keystore que el workflow
 *      reconstruye desde el secret ANDROID_KEYSTORE_BASE64).
 *
 * Si mañana se regenera android/ (`npx expo prebuild -p android --clean`),
 * estas tres cosas vuelven solas.
 */
const fs = require('fs');
const path = require('path');
const { withDangerousMod, withMainApplication, withAppBuildGradle } = require('expo/config-plugins');

const PAQUETE = 'com.caseritoai.app';
const ARCHIVOS_KT = ['RecreateActivityModule.kt', 'RecreateActivityPackage.kt'];

function conModuloRecreate(config) {
  config = withDangerousMod(config, ['android', async (cfg) => {
    const destino = path.join(cfg.modRequest.platformProjectRoot, 'app/src/main/java', ...PAQUETE.split('.'));
    fs.mkdirSync(destino, { recursive: true });
    for (const f of ARCHIVOS_KT) {
      fs.copyFileSync(path.join(cfg.modRequest.projectRoot, 'plugins/android-src', f), path.join(destino, f));
    }
    return cfg;
  }]);
  return withMainApplication(config, (cfg) => {
    let src = cfg.modResults.contents;
    if (!src.includes('RecreateActivityPackage()')) {
      const ancla = 'PackageList(this).packages.apply {';
      if (!src.includes(ancla)) throw new Error('[withCaseritoaiAndroid] No se encontró el punto de registro en MainApplication.kt');
      src = src.replace(ancla, `${ancla}\n              // [v2] Módulo propio (ver RecreateActivityModule.kt) — lo agrega plugins/withCaseritoaiAndroid.js\n              add(RecreateActivityPackage())`);
    }
    cfg.modResults.contents = src;
    return cfg;
  });
}

function conVersionYFirma(config) {
  return withAppBuildGradle(config, (cfg) => {
    let g = cfg.modResults.contents;
    if (g.includes('resolvedVersionCode')) return cfg; // ya aplicado
    // 2. versión desde propiedades de Gradle
    g = g.replace(/android\s*\{/, `// [v2] versionCode/versionName los pasa el workflow: ./gradlew bundleRelease -PVERSION_CODE=123 -PVERSION_NAME=2.0.0
// (se calculan fuera de defaultConfig: dentro, Groovy aplicaría .toInteger() al setter y daría null)
def resolvedVersionCode = (findProperty('VERSION_CODE') ?: '1').toInteger()
def resolvedVersionName = findProperty('VERSION_NAME') ?: '1.0.0'

android {`);
    g = g.replace(/versionCode\s+\d+/, 'versionCode resolvedVersionCode');
    g = g.replace(/versionName\s+"[^"]*"/, 'versionName resolvedVersionName');
    // 3. firma de release desde variables de entorno
    g = g.replace(/signingConfigs\s*\{\s*debug\s*\{([\s\S]*?)\}\s*\}/, (m, debugBody) => `signingConfigs {
        debug {${debugBody}}
        release {
            // [v2] Keystore reconstruido en el runner desde el secret ANDROID_KEYSTORE_BASE64
            def releaseStoreFile = System.getenv('ANDROID_RELEASE_STORE_FILE')
            if (releaseStoreFile) {
                storeFile file(releaseStoreFile)
                storePassword System.getenv('ANDROID_RELEASE_STORE_PASSWORD')
                keyAlias System.getenv('ANDROID_RELEASE_KEY_ALIAS')
                keyPassword System.getenv('ANDROID_RELEASE_KEY_PASSWORD')
            }
        }
    }`);
    g = g.replace(/(release\s*\{[^{}]*?)signingConfig\s+signingConfigs\.debug/, `$1signingConfig System.getenv('ANDROID_RELEASE_STORE_FILE') ? signingConfigs.release : signingConfigs.debug`);
    if (!g.includes('resolvedVersionCode') || !g.includes("signingConfigs.release")) {
      throw new Error('[withCaseritoaiAndroid] No se pudo aplicar versión/firma en app/build.gradle — revisar el template del SDK');
    }
    cfg.modResults.contents = g;
    return cfg;
  });
}

module.exports = function withCaseritoaiAndroid(config) {
  return conVersionYFirma(conModuloRecreate(config));
};
