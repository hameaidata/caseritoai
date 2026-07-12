/**
 * Cobro de suscripción con Culqi (Checkout Custom).
 *
 * Por qué WebView: React Native no puede usar el script de Culqi Checkout
 * directamente (está pensado para un navegador). Culqi tampoco expone una
 * forma segura de tokenizar tarjetas con una simple llamada HTTP desde la
 * app — el número de tarjeta debe pasar por el formulario oficial de Culqi
 * para mantenerlo fuera de nuestro código (cumplimiento PCI). La forma
 * soportada para apps nativas es cargar su Checkout Custom dentro de un
 * WebView: la tarjeta nunca toca nuestro JS ni nuestro backend, solo vemos
 * el token de un solo uso que Culqi genera al terminar.
 */
import React, { useCallback, useState } from 'react';
import { Modal, View, Text, StyleSheet, TouchableOpacity, ActivityIndicator } from 'react-native';
import { WebView, WebViewMessageEvent } from 'react-native-webview';
import { Ionicons } from '@expo/vector-icons';
import { Colors, Typography, Spacing, moderateScale } from '../../theme';

interface CulqiCheckoutProps {
  visible: boolean;
  publicKey: string;
  amountCents: number;   // monto en céntimos, ya calculado por el backend
  title: string;          // nombre del plan, se muestra en el formulario
  email?: string;
  onToken: (tokenId: string) => void;
  onCancel: () => void;
  onError: (mensaje: string) => void;
  // Se dispara cuando la PLATAFORMA de Culqi no llega a mostrarse (sin
  // internet, dominio bloqueado, el WebView falla, o tarda demasiado en
  // cargar) — distinto de onError, que es para cuando el formulario sí se
  // mostró pero el pago en sí fue rechazado/falló. La pantalla que use este
  // componente debe usar esto para ofrecer el contacto por correo en vez de
  // un simple mensaje de error, ya que acá el usuario ni siquiera pudo
  // intentar pagar.
  onFalloPlataforma: (mensaje: string) => void;
}

// Si en este tiempo el formulario de Culqi no terminó de cargar (WebView
// colgado, script de Culqi que nunca responde), se asume que la plataforma
// no está disponible y se ofrece el contacto por correo en vez de dejar al
// usuario mirando un spinner indefinidamente.
const TIMEOUT_CARGA_MS = 15000;

function construirHtml(params: {
  publicKey: string; amountCents: number; title: string; email?: string;
}): string {
  const { publicKey, amountCents, title, email } = params;
  // JSON.stringify escapa comillas/caracteres especiales de forma segura
  // para incrustar estos valores dentro del script.
  const tituloJson = JSON.stringify(title);
  const clientJson = JSON.stringify(email ? { email } : {});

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
  <script>
    function enviarARN(payload) {
      if (window.ReactNativeWebView) {
        window.ReactNativeWebView.postMessage(JSON.stringify(payload));
      }
    }

    try {
      var settings = {
        title: ${tituloJson},
        currency: "PEN",
        amount: ${amountCents}
      };

      var client = ${clientJson};

      var options = {
        lang: "es",
        installments: false,
        modal: true,
        paymentMethods: {
          tarjeta: true,
          yape: false,
          billetera: false,
          bancaMovil: false,
          agente: false,
          cuotealo: false
        }
      };

      var appearance = {
        theme: "default",
        hiddenCulqiLogo: false,
        menuType: "select",
        buttonCardPayText: "Pagar S/" + (${amountCents} / 100).toFixed(2),
        defaultStyle: {
          bannerColor: "#2C4257",
          buttonBackground: "#2C4257",
          menuColor: "#2C4257",
          linksColor: "#2C4257",
          buttonTextColor: "#FFFFFF",
          priceColor: "#2C4257"
        }
      };

      var handleCulqiAction = function () {
        if (Culqi.token) {
          var token = Culqi.token.id;
          enviarARN({ type: "token", id: token });
        } else if (Culqi.error) {
          // Acá el formulario SÍ se mostró — es un rechazo/error del pago en
          // sí (tarjeta rechazada, datos inválidos, etc.), no una falla de
          // la plataforma. Se reporta como "error" normal.
          var err = Culqi.error || {};
          enviarARN({ type: "error", message: err.user_message || err.merchant_message || "No se pudo procesar el pago." });
        }
      };

      var config = { settings: settings, client: client, options: options, appearance: appearance };
      var Culqi = new CulqiCheckout(${JSON.stringify(publicKey)}, config);
      Culqi.culqi = handleCulqiAction;

      var elCarga = document.getElementById("estado-carga");
      if (elCarga) elCarga.style.display = "none";

      Culqi.open();
      enviarARN({ type: "abierto" });
    } catch (e) {
      // Acá la plataforma NUNCA llegó a mostrarse (el script de Culqi no
      // cargó, CulqiCheckout no existe, config inválida, etc.) — se reporta
      // como fallo de plataforma, no como error de pago.
      enviarARN({ type: "fallo_plataforma", message: "No se pudo cargar la plataforma de pago: " + (e && e.message ? e.message : String(e)) });
    }
  </script>
</body>
</html>`;
}

export const CulqiCheckout: React.FC<CulqiCheckoutProps> = ({
  visible, publicKey, amountCents, title, email, onToken, onCancel, onError, onFalloPlataforma,
}) => {
  const [cargando, setCargando] = useState(true);
  const abiertoRef = React.useRef(false);
  const timeoutRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  const html = React.useMemo(
    () => construirHtml({ publicKey, amountCents, title, email }),
    [publicKey, amountCents, title, email]
  );

  const limpiarTimeout = useCallback(() => {
    if (timeoutRef.current) {
      clearTimeout(timeoutRef.current);
      timeoutRef.current = null;
    }
  }, []);

  // Si el modal se abre y el formulario de Culqi no llega a inicializarse
  // (evento "abierto") dentro de TIMEOUT_CARGA_MS, se asume que la
  // plataforma no está disponible — evita dejar al usuario mirando un
  // spinner para siempre si el WebView se cuelga sin disparar ni onLoadEnd
  // ni onError (pasa en algunos Android con conexiones muy lentas/inestables).
  React.useEffect(() => {
    if (!visible) {
      limpiarTimeout();
      return;
    }
    abiertoRef.current = false;
    setCargando(true);
    timeoutRef.current = setTimeout(() => {
      if (!abiertoRef.current) {
        onFalloPlataforma('La plataforma de pago tardó demasiado en cargar. Puede ser un problema de conexión o que Culqi no esté disponible en este momento.');
      }
    }, TIMEOUT_CARGA_MS);
    return limpiarTimeout;
  }, [visible, onFalloPlataforma, limpiarTimeout]);

  const handleMessage = useCallback((event: WebViewMessageEvent) => {
    try {
      const data = JSON.parse(event.nativeEvent.data);
      if (data.type === 'abierto') {
        abiertoRef.current = true;
        limpiarTimeout();
      } else if (data.type === 'token' && data.id) {
        onToken(data.id);
      } else if (data.type === 'error') {
        onError(data.message || 'No se pudo procesar el pago.');
      } else if (data.type === 'fallo_plataforma') {
        limpiarTimeout();
        onFalloPlataforma(data.message || 'No se pudo cargar la plataforma de pago.');
      }
    } catch {
      onError('Respuesta inesperada del formulario de pago.');
    }
  }, [onToken, onError, onFalloPlataforma, limpiarTimeout]);

  // Fallas del WebView en sí (sin internet, dominio de Culqi bloqueado, SSL,
  // etc.) — acá ni siquiera se ejecuta el HTML/JS de arriba, por eso se
  // manejan aparte con los callbacks nativos del WebView.
  const handleWebViewError = useCallback(() => {
    limpiarTimeout();
    onFalloPlataforma('No se pudo cargar la plataforma de pago (revisa tu conexión a internet).');
  }, [onFalloPlataforma, limpiarTimeout]);

  if (!publicKey) return null;

  return (
    <Modal visible={visible} animationType="slide" onRequestClose={onCancel}>
      <View style={styles.header}>
        <TouchableOpacity onPress={onCancel} style={styles.closeBtn}>
          <Ionicons name="close" size={moderateScale(24)} color={Colors.white} />
        </TouchableOpacity>
        <Text style={styles.headerTitle}>Pago seguro · Culqi</Text>
        <View style={{ width: moderateScale(24) }} />
      </View>

      <View style={styles.webviewWrap}>
        <WebView
          source={{ html }}
          onMessage={handleMessage}
          onLoadEnd={() => setCargando(false)}
          onError={handleWebViewError}
          onHttpError={handleWebViewError}
          startInLoadingState
          javaScriptEnabled
          domStorageEnabled
          originWhitelist={['*']}
          renderLoading={() => (
            <View style={styles.loadingOverlay}>
              <ActivityIndicator color={Colors.white} size="large" />
            </View>
          )}
        />
        {cargando && (
          <View style={styles.loadingOverlay} pointerEvents="none">
            <ActivityIndicator color={Colors.white} size="large" />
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
  disclaimer: {
    fontSize: Typography.xs, color: Colors.textSecondary, textAlign: 'center',
    padding: Spacing.md, backgroundColor: Colors.white,
  },
});
