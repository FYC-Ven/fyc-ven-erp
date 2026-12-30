# Cambios de l10n_ve_full

Empieza en la 19.0.2.2.2. Lo anterior está en el historial de git (`git log -- l10n_ve_full`).

## 19.0.2.6.1 (2026-12-30)
- Corrige el error «name '_' is not defined» al confirmar una factura en divisa.

## 19.0.2.6.0 (2026-12-30)
- Al confirmar una factura en divisa (cliente, proveedor y notas) se abre una ventana con la tasa que se usará, la
  fecha de la última tasa, cuándo y quién la actualizó, y un aviso si no es del día de la factura.

## 19.0.2.5.2 (2026-12-30)
- Factura preimpresa: los acentos y la ñ salían mal en el PDF (`DirecciÃ³n`) porque no se declaraba la codificación.

## 19.0.2.5.1 (2026-12-30)
- Retención de ISLR en un solo paso: «Confirmar» asigna el número, genera el asiento y la deja Realizada (se quita
  el botón «Realizar»). El número de comprobante ya no se puede editar después.
- La columna «Conceptos de Retención» de las facturas salía vacía: ahora muestra el concepto.

## 19.0.2.5.0 (2026-12-30)
- Retención de ISLR con los criterios de la de IVA: campo «N° de Factura» (se puede buscar), correlativo de
  proveedores con año y mes de la fecha contable y sin huecos, y 14 digitos obligatorios en el comprobante del cliente.
- «Número de Comprobante» es ahora el del comprobante (antes la referencia interna RE/ISLR, que pasa a llamarse
  «Referencia interna»; la de clientes usa su propia secuencia).
- Las notas de crédito ya aparecen en los menús. Cada factura de un comprobante guarda su propio asiento (antes
  todas quedaban con el de la última y al cancelar no se anulaban los demás).

## 19.0.2.4.2 (2026-12-30)
- Retención de IVA de proveedores: un solo correlativo para facturas, notas de débito y de crédito (las notas de
  débito usaban otra secuencia y podían repetir un número), con año y mes de la fecha contable y sin huecos.
  La secuencia que sobra queda archivada.
- El número de comprobante de un cliente debe tener 14 dígitos para poder confirmar.

## 19.0.2.4.1 (2026-12-30)
- El campo «Descripción» de la retención de IVA pasa a ser «N° de Factura» y muestra el número de la factura retenida
  (el del proveedor en compras), para poder ubicarla buscando por ese número. Antes decía «IVA WH ... - ORIGIN ...».
  La migración actualiza las retenciones que ya existen.
- Al confirmar una retención de proveedor, el número respaldado solo se reutiliza si es del mismo proveedor y compañía
  (antes bastaba con que la descripción coincidiera).

## 19.0.2.4.0 (2026-12-07, rama ambiente-2027)
- En compañías con el plan de cuentas FYC (`l10n_ve_fyc_chart`), las cuentas de IVA, retenciones de IVA e ISLR,
  ITF e IGTF salen de ese plan (no se crean cuentas). La retención de ISLR de ventas usa una cuenta de activo y la
  de compras una de pasivo. En los demás planes no cambia nada.

## 19.0.2.3.1 (2026-11-18)
- Corrige el error al imprimir la factura preimpresa: `AttributeError: 'res.partner' object has no attribute
  'mobile'`. En Odoo 19 el contacto solo tiene `phone`. Agrega pruebas con una factura de cliente real.

## 19.0.2.3.0 (2026-11-18)
- **Factura preimpresa (carta):** nueva entrada «Factura preimpresa (carta)» en Imprimir de las facturas de clientes
  (Contabilidad → Clientes → Facturas). Hay dos formas, según la moneda de la factura: bolívares y dólares (u otra
  moneda). Solo imprime los datos variables: no dibuja el encabezado (logo, datos de la empresa, «Forma libre» y
  «N° de control»), el pie de la imprenta ni el recuadro «Emitir el cheque…», porque el papel ya los trae.
- La forma en otra moneda agrega la cuenta para cobros en dólares, la tasa del BCV y las equivalencias en bolívares
  (base imponible, exento, no sujeto, IVA y total).
- Ajustes → Contabilidad → «Factura preimpresa»: cuenta para cobros en dólares y desplazamiento horizontal y
  vertical en milímetros para ajustar el papel en la impresora.
- Solo facturas de clientes; caben 18 renglones. «PDF de la factura» y «PDF sin pago» no cambian.

## 19.0.2.2.5 (2026-11-17)
- La lista **Contabilidad → Configuración → Concepto de Retención ISLR** muestra la columna «Códigos SENIAT»:
  los códigos de las tasas de cada concepto, sin repetir y separados por coma. No cambia datos.

## 19.0.2.2.4 (2026-11-17)
- **VES es la moneda por defecto de Venezuela**, no VEF: el país `base.ve` usa VES y VES queda activa
  (`data/res_country_ve.xml`). Solo afecta a las compañías que se creen después.
- Al actualizar, las compañías sin asientos que sigan en VEF pasan a VES, y VEF se archiva si ninguna compañía
  la usa (`hooks.retire_vef`). Migración `19.0.2.2.4`. Una compañía con asientos no se toca (Odoo no lo permite).

## 19.0.2.2.3 (2026-11-17)
- Los **libros de Ventas y de Compras** salen en orden cronológico (fecha de emisión y hora de registro del
  documento); las notas de crédito y de débito van después de su factura. Migración `19.0.2.2.3`: reordena los
  libros en borrador; los confirmados no se tocan.

## 19.0.2.2.2 (2026-11-17)
- **Número de comprobante obligatorio** en la retención de IVA de clientes: en el formulario, al confirmar y en el
  asistente «Registrar Retención de IVA». Los comprobantes de proveedores no cambian.
