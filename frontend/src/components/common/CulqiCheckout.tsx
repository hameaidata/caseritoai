/**
 * Cobro de suscripción con Culqi (Checkout Custom + Culqi3DS).
 *
 * Por qué WebView: React Native no puede usar el script de Culqi Checkout
 * directamente (está pensado para un navegador). La tarjeta debe pasar por el
 * formulario oficial de Culqi para quedar fuera de nuestro código (PCI): la
 * tarjeta nunca toca nuestro JS ni nuestro backend, solo el token de un solo uso.
 *
 * [v2.1] Flujo completo con 3D Secure (obligatorio en Culqi):
 *   1. El WebView abre el Checkout y genera la huella del dispositivo (Culqi3DS).
 *   2. Con el token, la app llama a procesarPago() → backend → Culqi.
 *   3. Si Culqi pide 3DS (el backend responde requiere_3ds), el WebView muestra
 *      la validación del banco (Culqi3DS.initAuthentication) y devuelve
 *      parameters3DS; la app reintenta el MISMO cargo con esos datos.
 * El WebView se carga con baseUrl = nuestro dominio: Culqi3DS solo acepta
 * mensajes del mismo origen (window.location.origin) y pide un returnUrl real.
 */
import React, { useCallback, useRef, useState } from 'react';
import { Modal, View, Text, StyleSheet, TouchableOpacity, ActivityIndicator } from 'react-native';
import { WebView, WebViewMessageEvent } from 'react-native-webview';
import { Ionicons } from '@expo/vector-icons';
import { Colors, Typography, Spacing, moderateScale } from '../../theme';

// Origen desde el que "corre" la página del checkout (ver comentario de arriba).
const ORIGEN_PAGO = 'https://caseritoai.hameraidata.com';

export interface Autenticacion3DS {
  eci: string; xid?: string; cavv: string; protocolVersion: string; directoryServerTransactionId?: string;
}

export interface ResultadoPago {
  requiere_3ds: boolean;
  mensaje?: string;
}

interface CulqiCheckoutProps {
  visible: boolean;
  publicKey: string;
  amountCents: number;   // monto en céntimos, ya calculado por el backend
  title: string;          // nombre del plan, se muestra en el formulario
  email?: string;
  // Llama al backend (POST /suscripcion/pagar). Debe lanzar el error de axios si falla.
  procesarPago: (token: string, device: string | null, auth3ds?: Autenticacion3DS) => Promise<ResultadoPago>;
  onExito: (mensaje: string) => void;
  onCancel: () => void;
  onError: (mensaje: string) => void;
  // La PLATAFORMA de Culqi no llegó a mostrarse (sin internet, dominio
  // bloqueado, WebView colgado) — distinto de onError (pago rechazado).
  onFalloPlataforma: (mensaje: string) => void;
}

const TIMEOUT_CARGA_MS = 15000;

type Fase = 'formulario' | 'procesando' | '3ds';

function construirHtml(params: {
  publicKey: string; amountCents: number; title: string; email?: string;
}): string {
  const { publicKey, amountCents, title, email } = params;
  const tituloJson = JSON.stringify(title);
  const clientJson = JSON.stringify(email ? { email } : {});
  const pkJson = JSON.stringify(publicKey);
  return `<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no" />
  <style>
    html, body { margin: 0; padding: 0; background: #2C4257; height: 100%; }
    #culqi-container { min-height: 100%; }
    .estado {
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      height: 100vh; color: #F4F1EC; font-family: -apple-system, Roboto, sans-serif;
      text-align: center; padding: 24px; box-sizing: border-box;
    }
  </style>
</head>
<body>
  <div id="culqi-container">
    <div class="estado" id="estado-carga">Cargando formulario de pago seguro…</div>
  </div>
  <script src="https://js.culqi.com/checkout-js"></script>
  <script src="https://3ds.culqi.com"></script>
  <script>
    function enviarARN(payload) {
      if (window.ReactNativeWebView) window.ReactNativeWebView.postMessage(JSON.stringify(payload));
    }

    // ── [v2.1] Culqi3DS: huella del dispositivo + validación del banco ──
    var huellaPromesa = Promise.resolve(null);
    try {
      Culqi3DS.publicKey = ${pkJson};
      huellaPromesa = Culqi3DS.generateDevice().catch(function () { return null; });
    } catch (e) { /* sin 3DS disponible: el cobro sigue, Culqi decidirá */ }

    window.iniciar3DS = function (token) {
      try {
        Culqi3DS.reset();
        Culqi3DS.settings = {
          charge: { totalAmount: ${amountCents}, returnUrl: window.location.origin, currency: "PEN" },
          card: { email: ${JSON.stringify(email || '')} }
        };
        Culqi3DS.options = {
          showModal: true, showLoading: true, showIcon: true,
          closeModalAction: function () { enviarARN({ type: "3ds_error", message: "La validación del banco fue cancelada." }); },
          style: { btnColor: "#2C4257", btnTextColor: "#FFFFFF" }
        };
        Culqi3DS.initAuthentication(token);
      } catch (e) {
        enviarARN({ type: "3ds_error", message: "No se pudo iniciar la validación del banco." });
      }
    };

    window.addEventListener("message", function (event) {
      if (event.origin !== window.location.origin) return;
      var r = event.data;
      if (typeof r === "string") { try { r = JSON.parse(r); } catch (e) { return; } }
      if (!r || typeof r !== "object") return;
      if (r.parameters3DS) enviarARN({ type: "3ds_ok", params: r.parameters3DS });
      else if (r.error) enviarARN({ type: "3ds_error", message: String(r.error) });
    }, false);

    // ── Checkout Custom: formulario de tarjeta ──
    try {
      var config = {
        settings: { title: ${tituloJson}, currency: "PEN", amount: ${amountCents} },
        client: ${clientJson},
        options: {
          lang: "es", installments: false, modal: true,
          paymentMethods: { tarjeta: true, yape: false, billetera: false, bancaMovil: false, agente: false, cuotealo: false }
        },
        appearance: {
          theme: "default", hiddenCulqiLogo: false, menuType: "select",
          buttonCardPayText: "Pagar S/" + (${amountCents} / 100).toFixed(2),
          defaultStyle: {
            bannerColor: "#2C4257", buttonBackground: "#2C4257", menuColor: "#2C4257",
            linksColor: "#2C4257", buttonTextColor: "#FFFFFF", priceColor: "#2C4257"
          }
        }
      };
      var Culqi = new CulqiCheckout(${pkJson}, config);
      Culqi.culqi = function () {
        if (Culqi.token) {
          var token = Culqi.token.id;
          try { Culqi.close(); } catch (e) {}
          huellaPromesa.then(function (device) { enviarARN({ type: "token", id: token, device: device }); });
        } else if (Culqi.error) {
          var err = Culqi.error || {};
          enviarARN({ type: "error", message: err.user_message || err.merchant_message || "No se pudo procesar el pago." });
        }
      };
      var elCarga = document.getElementById("estado-carga");
      if (elCarga) elCarga.style.display = "none";
      Culqi.open();
      enviarARN({ type: "abierto" });
    } catch (e) {
      enviarARN({ type: "fallo_plataforma", message: "No se pudo cargar la plataforma de pago: " + (e && e.message ? e.message : String(e)) });
    }
  </script>
</body>
</html>`;
}

function mensajeDeError(e: any, porDefecto: string): string {
  return e?.response?.data?.detail || e?.message || porDefecto;
}

export const CulqiCheckout: React.FC<CulqiCheckoutProps> = ({
  visible, publicKey, amountCents, title, email, procesarPago, onExito, onCancel, onError, onFalloPlataforma,
}) => {
  const [cargando, setCargando] = useState(true);
  const [fase, setFase] = useState<Fase>('formulario');
  const abiertoRef = useRef(false);
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const webviewRef = useRef<WebView>(null);
  const tokenRef = useRef<{ id: string; device: string | null } | null>(null);

  const html = React.useMemo(
    () => construirHtml({ publicKey, amountCents, title, email }),
    [publicKey, amountCents, title, email]
  );

  const limpiarTimeout = useCallback(() => {
    if (timeoutRef.current) { clearTimeout(timeoutRef.current); timeoutRef.current = null; }
  }, []);

  React.useEffect(() => {
    if (!visible) { limpiarTimeout(); return; }
    abiertoRef.current = false;
    tokenRef.current = null;
    setFase('formulario');
    setCargando(true);
    timeoutRef.current = setTimeout(() => {
      if (!abiertoRef.current) {
        onFalloPlataforma('La plataforma de pago tardó demasiado en cargar. Puede ser un problema de conexión o que Culqi no esté disponible en este momento.');
      }
    }, TIMEOUT_CARGA_MS);
    return limpiarTimeout;
  }, [visible, onFalloPlataforma, limpiarTimeout]);

  // Paso 2 (y 3 con 3DS): cobrar en el backend con el token de Culqi.
  const cobrar = useCallback(async (auth3ds?: Autenticacion3DS) => {
    const t = tokenRef.current;
    if (!t) return;
    setFase('procesando');
    try {
      const res = await procesarPago(t.id, t.device, auth3ds);
      if (res.requiere_3ds && !auth3ds) {
        setFase('3ds');
        webviewRef.current?.injectJavaScript(`window.iniciar3DS(${JSON.stringify(t.id)}); true;`);
      } else if (res.requiere_3ds) {
        onError('Tu banco no confirmó la operación. Intenta de nuevo o usa otra tarjeta.');
      } else {
        onExito(res.mensaje || 'Pago exitoso');
      }
    } catch (e) {
      onError(mensajeDeError(e, 'No se pudo procesar el pago. Intenta de nuevo.'));
    }
  }, [procesarPago, onExito, onError]);

  const handleMessage = useCallback((event: WebViewMessageEvent) => {
    let data: any;
    try { data = JSON.parse(event.nativeEvent.data); } catch { onError('Respuesta inesperada del formulario de pago.'); return; }
    switch (data.type) {
      case 'abierto':
        abiertoRef.current = true;
        limpiarTimeout();
        break;
      case 'token':
        if (data.id && !tokenRef.current) {
          tokenRef.current = { id: data.id, device: data.device || null };
          cobrar();
        }
        break;
      case '3ds_ok':
        cobrar(data.params as Autenticacion3DS);
        break;
      case '3ds_error':
        onError(data.message || 'No se pudo validar la tarjeta con tu banco.');
        break;
      case 'error':
        onError(data.message || 'No se pudo procesar el pago.');
        break;
      case 'fallo_plataforma':
        limpiarTimeout();
        onFalloPlataforma(data.message || 'No se pudo cargar la plataforma de pago.');
        break;
    }
  }, [cobrar, onError, onFalloPlataforma, limpiarTimeout]);

  const handleWebViewError = useCallback(() => {
    limpiarTimeout();
    onFalloPlataforma('No se pudo cargar la plataforma de pago (revisa tu conexión a internet).');
  }, [onFalloPlataforma, limpiarTimeout]);

  // Mientras se cobra no se puede cerrar el modal (evita cerrar a mitad del cobro).
  const cerrar = useCallback(() => { if (fase !== 'procesando') onCancel(); }, [fase, onCancel]);

  if (!publicKey) return null;

  return (
    <Modal visible={visible} animationType="slide" onRequestClose={cerrar}>
      <View style={styles.header}>
        <TouchableOpacity onPress={cerrar} style={styles.closeBtn} disabled={fase === 'procesando'}>
          <Ionicons name="close" size={moderateScale(24)} color={fase === 'procesando' ? Colors.gray400 : Colors.white} />
        </TouchableOpacity>
        <Text style={styles.headerTitle}>
          {fase === '3ds' ? 'Validación de tu banco' : 'Pago seguro · Culqi'}
        </Text>
        <View style={{ width: moderateScale(24) }} />
      </View>

      <View style={styles.webviewWrap}>
        <WebView
          ref={webviewRef}
          source={{ html, baseUrl: ORIGEN_PAGO }}
          onMessage={handleMessage}
          onLoadEnd={() => setCargando(false)}
          onError={handleWebViewError}
          onHttpError={handleWebViewError}
          startInLoadingState
          javaScriptEnabled
          domStorageEnabled
          originWhitelist={['*']}
          setSupportMultipleWindows={false}
          renderLoading={() => (
            <View style={styles.loadingOverlay}>
              <ActivityIndicator color={Colors.white} size="large" />
            </View>
          )}
        />
        {(cargando || fase === 'procesando') && (
          <View style={styles.loadingOverlay} pointerEvents="none">
            <ActivityIndicator color={Colors.white} size="large" />
            {fase === 'procesando' && <Text style={styles.procesando}>Procesando tu pago…</Text>}
          </View>
        )}
      </View>

      <Text style={styles.disclaimer}>
        Tu tarjeta se procesa directamente con Culqi — CaseritoAI nunca ve ni guarda tus datos de tarjeta.
      </Text>
    </Modal>
  );
};

const styles = StyleSheet.create({
  header: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    backgroundColor: Colors.primary, paddingHorizontal: Spacing.base, paddingVertical: Spacing.md,
    paddingTop: Spacing.xl,
  },
  closeBtn: { padding: Spacing.xs },
  headerTitle: { fontSize: Typography.base, fontWeight: Typography.semibold, color: Colors.white },
  webviewWrap: { flex: 1, backgroundColor: Colors.primary },
  loadingOverlay: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: Colors.primary,
    alignItems: 'center', justifyContent: 'center',
  },
  procesando: { marginTop: Spacing.md, color: Colors.white, fontSize: Typography.base },
  disclaimer: {
    fontSize: Typography.xs, color: Colors.textSecondary, textAlign: 'center',
    padding: Spacing.md, backgroundColor: Colors.white,
  },
});
