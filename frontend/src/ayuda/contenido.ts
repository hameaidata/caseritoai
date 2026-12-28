/**
 * [v2.2] Textos de ayuda de cada pantalla (ícono ⓘ). Cortos: qué es y cómo se usa.
 * Para cambiar un texto, edítalo aquí; la clave es la que usa <Ayuda id="..." />.
 */
export interface TemaAyuda { titulo: string; puntos: string[] }

export const AYUDA: Record<string, TemaAyuda> = {
  // ── Inicio ──
  inicio: {
    titulo: 'Inicio',
    puntos: [
      'Aquí ves de un vistazo cómo va tu negocio hoy.',
      'Usa «Acceso rápido» para ir a Ventas, Fiados, Stock, Compras o Reportes.',
      'En cada pantalla, toca este ícono para ver cómo se usa.',
    ],
  },

  // ── Ventas ──
  ventas: {
    titulo: 'Ventas',
    puntos: [
      'Toca + para registrar una venta.',
      'Arriba ves lo vendido hoy y, abajo, cada venta.',
      'Toca una venta para ver su detalle, corregir el pago o pedir que se anule.',
    ],
  },
  nuevaVenta: {
    titulo: 'Nueva venta',
    puntos: [
      'Busca el producto y pon la cantidad. El precio sale del inventario.',
      'O mantén presionado el micrófono y di, por ejemplo: «2 Inca Kola de 500 y un arroz de 1 kilo». Suelta y se agrega.',
      'Revisa la lista: puedes cambiar cantidades o quitar productos.',
      'Al guardar, el stock baja solo.',
    ],
  },
  ventaPago: {
    titulo: 'Cómo te pagan',
    puntos: [
      'Elige efectivo, Yape, Plin, tarjeta o fiado.',
      'Si te paga con dos métodos, divide el pago (ej. S/10 en efectivo y el resto por Yape).',
      'Con Yape o Plin se muestra el QR solo por el monto de esa parte.',
      'Fiado: elige al cliente y queda en su cuenta.',
    ],
  },
  ventaDetalle: {
    titulo: 'Detalle de la venta',
    puntos: [
      'Productos, pagos y quién registró la venta.',
      'Si te equivocaste, usa «Corregir» para el pago o los productos.',
      'El administrador puede anularla. El empleado envía la solicitud con el motivo.',
      'Abajo queda el historial de cada cambio.',
    ],
  },

  // ── Clientes y fiados ──
  clientes: {
    titulo: 'Clientes',
    puntos: [
      'Tus clientes con lo que te deben.',
      'Toca + para agregar un cliente.',
      'Toca un cliente para darle fiado o cobrarle.',
    ],
  },
  nuevoCliente: {
    titulo: 'Nuevo cliente',
    puntos: [
      'Solo el nombre es obligatorio.',
      'Con el celular puedes enviarle sus recibos por WhatsApp.',
    ],
  },
  clientePerfil: {
    titulo: 'Cuenta del cliente',
    puntos: [
      'Arriba ves cuánto te debe.',
      '«Fiado» anota lo que se lleva sin pagar. «Cobro» anota lo que te paga.',
      'El historial muestra cada fiado y cada pago, con su método.',
      '«Recordar» le envía por WhatsApp un aviso de su deuda.',
    ],
  },
  fiado: {
    titulo: 'Registrar fiado',
    puntos: [
      'Escribe el producto: te sugiere los de tu inventario y pone su precio.',
      'O mantén presionado el micrófono: «2 kilos de azúcar y una Inca Kola de 1 litro».',
      'Antes de guardar te avisa si un precio es distinto, una cantidad es rara o no hay stock.',
      'Las cantidades siempre deben ser mayores a cero.',
    ],
  },
  cobro: {
    titulo: 'Cobrar deuda',
    puntos: [
      'Toca «Todo» o escribe cuánto paga. Verás cuánto quedará debiendo.',
      'Puedes dividir el cobro entre efectivo, Yape, Plin o tarjeta.',
      'Con Yape o Plin toca «Mostrar QR» para que te pague.',
      'No se puede cobrar más de lo que debe.',
      'Al terminar, envía el recibo por WhatsApp o toca «Deshacer» si te equivocaste.',
    ],
  },

  // ── Inventario ──
  inventario: {
    titulo: 'Inventario',
    puntos: [
      'Busca tus productos y mira su stock y precio.',
      'Toca + para crear un producto. Toca uno para ver su kárdex.',
      'Para cargar muchos de una vez usa el Excel: descarga la plantilla, llénala y súbela. Si un código ya existe, se suma el stock y eliges qué nombre conservar.',
      'Si aparece el aviso de duplicados, puedes fusionarlos y sumar su stock.',
    ],
  },
  productoForm: {
    titulo: 'Producto',
    puntos: [
      'Nombre: como lo vendes y lo buscas, con su tamaño (ej. Inca Kola 500 ml).',
      'Precio de venta: por unidad. Sin precio, el producto queda bloqueado para vender.',
      'Si lo compras por caja, indica cuántas unidades trae cada caja.',
      'Stock mínimo: te avisa cuando quede menos de esa cantidad.',
    ],
  },
  productoDetalle: {
    titulo: 'Kárdex del producto',
    puntos: [
      'Precio de venta, costo promedio y cuánto ganas (margen).',
      'El kárdex lista cada entrada y salida (ventas, compras, ajustes) con el stock que quedó.',
      '«Ajustar stock» corrige el stock si al contar te salió distinto.',
      'También ves el último costo de cada proveedor y los cambios de precio.',
    ],
  },
  ajuste: {
    titulo: 'Ajustar stock',
    puntos: [
      '«Entrada» suma al stock y «Salida» resta (merma, vencido, consumo).',
      'Escribe la cantidad y, si quieres, el motivo.',
      'Revisa «Nuevo stock» antes de aplicar. El ajuste queda en el kárdex.',
    ],
  },
  preciosPendientes: {
    titulo: 'Productos sin precio',
    puntos: [
      'Estos productos no se pueden vender porque no tienen precio de venta, o porque cuestan más de lo que se venden.',
      'Escribe el precio y guarda: se desbloquean al instante.',
    ],
  },

  // ── Proveedores y compras ──
  proveedores: {
    titulo: 'Proveedores',
    puntos: [
      'Tus proveedores y cuánto les debes.',
      'Toca + para agregar uno. Toca uno para ver sus compras y pagos.',
      'Solo el administrador registra compras y pagos.',
    ],
  },
  nuevoProveedor: {
    titulo: 'Nuevo proveedor',
    puntos: [
      'Solo el nombre es obligatorio. El RUC ayuda a reconocerlo en boletas y facturas.',
      'Días de crédito: sirven para calcular cuándo vence cada compra al crédito.',
    ],
  },
  proveedorDetalle: {
    titulo: 'Cuenta del proveedor',
    puntos: [
      'Arriba ves cuánto le debes.',
      '«Compra» registra una boleta o factura. «Pago» registra lo que le pagaste, que se aplica primero a lo más antiguo.',
      'Toca una compra para ver sus productos o anularla. Si ya la pagaste, te dice cuánto debe devolverte.',
      '«Estado de cuenta (Excel)» descarga todas sus compras y pagos.',
    ],
  },
  proveedorMovimiento: {
    titulo: 'Anotar compra o pago',
    puntos: [
      'Anota rápido una compra o un pago a este proveedor, con el micrófono o escribiéndolo.',
      'Para una boleta o factura con productos (que suban al stock), usa «Compra» desde la cuenta del proveedor.',
    ],
  },
  nuevaCompra: {
    titulo: 'Registrar compra',
    puntos: [
      'Elige el proveedor y llena el comprobante: serie, número y fecha (con el calendario).',
      'Un proveedor no puede repetir la misma serie y número: te avisará.',
      'Al contado = ya pagaste. Al crédito = queda como deuda hasta su vencimiento.',
      'Puedes dictar los productos o leer el XML del comprobante (gratis).',
      'Al guardar te pregunta el precio de venta de cada producto.',
    ],
  },
  compraProductos: {
    titulo: 'Productos de la compra',
    puntos: [
      'Escribe el nombre. Si ya existe, se llena solo con su última compra (unidades por caja, costo y código).',
      'Si no existe, toca «Es nuevo» y sigue los pasos.',
      'Cantidad = cuántas cajas o paquetes llegaron. Precio = lo que pagaste por cada una.',
      'Flete, bolsas u otros gastos: márcalos como «No es mercadería».',
    ],
  },
  compraDetalle: {
    titulo: 'Detalle de la compra',
    puntos: [
      'Productos, pagos y lo que falta pagar.',
      'Si una línea quedó «por decidir», tócala para asociarla a un producto o crearlo.',
      'Para anular, toca el tacho. Verás el stock que sale, la deuda que se cancela y, si ya pagaste, cuánto debe devolverte el proveedor.',
    ],
  },
  importarCompras: {
    titulo: 'Compras desde Excel',
    puntos: [
      'Descarga la plantilla y llena una fila por producto.',
      'Sube el archivo y revisa la vista previa antes de confirmar.',
      'Los comprobantes que ya estaban registrados se omiten.',
    ],
  },
  pagoProveedor: {
    titulo: 'Pago a proveedor',
    puntos: [
      'Escribe el monto. «Pagar todo» pone la deuda completa.',
      'Elige la fecha en el calendario y el medio de pago.',
      'Si eliges un comprobante, el pago va a ese. Si no, se aplica primero al más antiguo.',
      'Si el proveedor te dio una nota de crédito, elige ese medio y pon su número.',
    ],
  },
  comprasSinProductos: {
    titulo: 'Compras sin productos',
    puntos: [
      'Son compras registradas solo con el monto.',
      'Agrégales sus productos para que suba el stock, o márcalas como «No lleva productos» (flete, servicio).',
    ],
  },
  cuentasPorPagar: {
    titulo: 'Cuentas por pagar',
    puntos: [
      'Lo que debes a todos tus proveedores y cuánto ya venció.',
      'Las alertas avisan las compras vencidas o por vencer. Toca una para ver su detalle.',
      '«Por proveedor» muestra cuánto le debes a cada uno.',
      'Desde aquí también puedes registrar una compra o cargarlas desde Excel.',
    ],
  },

  // ── Reportes y cuenta ──
  reportes: {
    titulo: 'Reportes',
    puntos: [
      'Elige una pestaña (Resumen, Fiados, Inventario o Resultados) y el período.',
      'Fiados: el semáforo muestra qué clientes llevan más días sin abonar.',
      'Inventario: valor del stock, alertas y los productos que más venden (ABC).',
      'Resultados: ingresos, costo y utilidad.',
      'Cada reporte se descarga en PDF o Excel.',
    ],
  },
  reportesContables: {
    titulo: 'Reportes para el contador',
    puntos: [
      'Elige el mes y revisa los datos del negocio (RUC y régimen).',
      'Genera el archivo y envíaselo a tu contador.',
    ],
  },
  suscripcion: {
    titulo: 'Suscripción',
    puntos: [
      'Tu plan, los días que te quedan y los minutos de voz.',
      'En la prueba gratuita (7 días): si cargas tu inventario y registras ventas, ganas 7 días más gratis. El avance se ve aquí y en Inicio.',
      'Si tu plan se activó o cambió, toca «Actualizar estado». Para dudas con tu cuenta, toca «Ayuda con mi cuenta».',
    ],
  },
};
