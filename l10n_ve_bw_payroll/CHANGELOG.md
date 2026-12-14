# Changelog — Venezuela: Nómina (BWEALTHICS)

Todas las modificaciones relevantes de este módulo. El formato sigue
[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y el versionado es
el de Odoo: `19.0.MAJOR.MINOR.PATCH`, donde `19.0` es la serie de Odoo.

> Las entradas desde 19.0.3.2.0 hasta 19.0.3.13.0 son las de este proyecto (FYC) y se
> reconstruyeron el 2026-11-12 a partir del historial de git. Las fechas son las del commit que
> subió la versión; los cambios que no subieron la versión por separado se agrupan en la versión
> que los publicó. Las entradas de 19.0.3.1.0 hacia atrás son las del módulo original.

## [19.0.3.16.1] - 2026-12-14

### Corregido

- La nómina no se podía instalar en una base recién creada («Rule category and structure should belong to
  the same country»): la categoría «Cesta Ticket» no fijaba su país y tomaba el de la compañía activa.

## [19.0.3.16.0] - 2026-12-07 (rama ambiente-2027)

### Agregado

- En compañías con el plan de cuentas FYC (`l10n_ve_fyc_chart`), las reglas de nómina, los conceptos, las
  provisiones y el redondeo usan las cuentas de ese plan (`models/fyc_accounts.py`) y **no se crean** las cuentas
  propias del módulo. IVSS, RPE, FAOV e INCES por pagar van separados: lo retenido al trabajador y el aporte
  patronal. En los demás planes no cambia nada.

## [19.0.3.15.3] - 2026-11-18

### Cambiado

- **El cesta ticket sale después del Neto**, no en medio de los conceptos: en el recibo de pago va en
  una tabla aparte («Beneficio pagado aparte»), con la nota de que no está incluido en el Neto a pagar; en
  la prenómina y en la pestaña «Cálculo del salario» queda después de «Neto a Pagar». El cálculo y el
  asiento no cambian (la regla sigue calculándose antes de los aportes patronales, que usan su base).

## [19.0.3.15.2] - 2026-11-18

### Corregido

- **Imprimir la prenómina y los recibos de pago** daba «Error de acceso: Departamento (hr.department)»
  cuando un trabajador tenía un departamento de la otra compañía y solo una compañía estaba activa en el
  selector. El reporte solo usa el nombre del departamento y del cargo: ahora los lee sin esa restricción.

## [19.0.3.15.1] - 2026-11-18

### Cambiado

- El concepto de la 1ª quincena y su descuento de la 2ª se llaman **«Adelanto de Sueldo»**
  (la 3.15.0 los había llamado «Anticipo de Sueldo»).
- **Sin «Asistencia»:** el recibo y la prenómina de empleados, obreros y honorarios ya no traen la
  tabla «Días trabajados». «Asistencia» no era un concepto de la nómina sino la fila que genera Odoo
  con las entradas de trabajo, y mostraba el sueldo mensual completo aunque la 1ª quincena solo
  pague el adelanto. Los recibos en borrador pierden esas filas al actualizar. Solo queda el
  detalle de conceptos (asignaciones, deducciones y neto).

## [19.0.3.15.0] - 2026-11-18

### Cambiado

- **«Anticipo de Sueldo»** reemplaza a «Adelanto de Sueldo» en el recibo y en la prenómina, y el
  descuento de la 2ª quincena se llama igual: «Anticipo de Sueldo» (antes «Descuento Adelanto de
  Sueldo»). Los recibos ya emitidos conservan el nombre con que se emitieron.
- **El anticipo es 40 % por defecto** (antes 45 %), configurable en Ajustes → Nómina Venezuela y por
  empleado en su contrato. La migración pasa a 40 % las compañías que seguían con el 45 % de
  fábrica; el % que un empleado tenga en su contrato no se toca.
- **El Sueldo Base es siempre el sueldo mensual completo** (la 1ª quincena paga solo el anticipo).
  Ya no se prorratea con las entradas de trabajo de Odoo (días trabajados, ausencias): FYC no controla
  horas. Las horas no trabajadas se descuentan con un concepto por horas, así no se descuentan dos veces.

### Agregado

- **Conceptos «Por horas»** (deducciones): el valor son horas y el monto es horas × salario por hora
  (sueldo mensual / 30 = salario diario, entre 8 horas). Se descuentan en el recibo donde se paga el
  sueldo (2ª quincena). El concepto **«Permiso no remunerado»** viene creado (inasistencia o permiso sin
  sueldo); si ya existía uno con ese nombre, no se toca.
- **Hoja «Resumen obligaciones»** al inicio del Excel de Declaraciones VE: por obligación (IVSS, RPE,
  FAOV, INCES patronal, INCES ½ % de utilidades y CEPP) y período, con su regularidad (mensual; semanal
  por lunes en obreros; trimestral el INCES patronal; anual el INCES de utilidades), lo retenido a los
  trabajadores, el aporte patronal y el total a pagar.

### Corregido

- La hoja **IVSS-TIUNA** de Declaraciones VE no incluía a los obreros (recibos de la estructura Obrero):
  ahora entran, con sus lunes.

## [19.0.3.14.2] - 2026-11-13

### Corregido

- **Nómina → Números de control** rechazaba el guardado con «El número de False cambió…»: el
  navegador no envía los campos de solo lectura y el asistente no recibía el nombre del banco ni el
  número actual (llegaba como 0). Ahora el servidor calcula siempre el nombre y el número actual, y del
  navegador solo se usa lo que el usuario edita y el número que había al abrir la pantalla. Una línea
  que el usuario no tocó nunca se modifica, aunque el número haya cambiado mientras tanto.
- La pantalla se abre como página completa (antes era una ventana flotante): al cerrarla ya no deja
  la pantalla en blanco. Tras guardar se vuelve a mostrar con los números nuevos.

## [19.0.3.14.1] - 2026-11-13

### Corregido

- **Nómina → Números de control** daba un error al guardar cuando el banco existía en más de una
  compañía: la nota del cambio se escribía en todos los bancos a la vez y Odoo solo admite una
  nota por registro. Ahora se escribe una en el banco de cada compañía. El cambio no llegaba a
  guardarse, así que ningún número quedó alterado.

## [19.0.3.14.0] - 2026-11-13

### Añadido

- **Nómina → Números de control:** pantalla corta para **RRHH** (usuarios de nómina) con el
  próximo número de control de cada banco, editable. Pide el motivo y avisa si el número cambió
  mientras la ventana estaba abierta. No muestra el RIF ni la cuenta a debitar, que siguen siendo del
  administrador de nómina. El cambio se aplica a todas las compañías.
- **Registro de cambios** del número de control en la definición del banco (quién, cuándo y de qué
  número a cuál), con el motivo cuando el cambio se hace desde la pantalla de RRHH. Generar un
  archivo, que consume un número, no se anota.
- Nota en el formulario del banco: el número es común a todas las compañías.

### Cambiado

- La etiqueta «Activo» del banco sale en español.

## [19.0.3.13.0] - 2026-11-12

### Cambiado

- **Número de control único por banco, común a todas las compañías.** Antes cada
  configuración de «Bancos de pago» (una por compañía y banco) tenía su propio
  contador y dos compañías podían generar archivos con el mismo número. Ahora
  Banesco tiene un contador y Mercantil otro, compartidos por todas las compañías:
  al generar un archivo en cualquiera, el siguiente número es el mismo para todas, y
  corregir el número en una configuración (por ejemplo, para volver a 1 al empezar un
  año) lo corrige en todas. Una configuración nueva adopta el contador vigente. La
  migración deja los contadores existentes en el mayor de cada banco.
- Tomar el número de control ya no exige permiso de escritura sobre el banco (lo
  puede hacer un usuario de nómina).

## [19.0.3.12.1] - 2026-11-11

### Corregido

- **Carga manual de pagos:** regla de multicompañía para las cargas y sus líneas. Con una
  compañía activa solo se ven las cargas de esa compañía.

## [19.0.3.12.0] - 2026-11-04

### Añadido

- **Carga manual de pagos** (Nómina → Carga manual de pagos): RRHH sube el Excel de un banco
  (Mercantil o Banesco) con una lista de pagos (bonos, etc.), la revisa y genera el TXT con el
  mismo formato que los de la nómina. Modelos `l10n.ve.manual.payment` y su línea.
  - El lector reconoce las columnas por su título (cuenta, nombre, cédula o RIF, monto, correo),
    en cualquier orden, y avisa si el total que declara el Excel no coincide con la suma.
  - Cada línea se valida: cuenta de 20 dígitos y del banco elegido, monto mayor que cero,
    nombre y cédula. Las líneas con problemas salen en rojo y no se genera el archivo hasta
    corregirlas; se pueden corregir en la misma pantalla.
  - Queda registrado el Excel original, el TXT y el número de control usado. Una carga con el
    TXT generado no se modifica ni se borra.

## [19.0.3.11.0] - 2026-11-04

### Añadido

- **TXT de Mercantil (nómina):** formato de 400 posiciones por línea, con CRLF entre líneas y
  sin salto de línea al final. El formateador se validó byte a byte contra 13 archivos reales.
- Formato «Mercantil — Nómina» en **Bancos de pago** (código de banco 0105, letra `m`) y campo
  «Código del tipo de pago» (58 por defecto).
- «Generar TXT para el banco» crea un archivo por cada banco configurado, Banesco y Mercantil.

### Cambiado

- El «Nombre de la empresa en el archivo» ya no es obligatorio: solo lo pide Banesco.

## [19.0.3.10.1] - 2026-11-03

### Corregido

- **PDF de la prenómina:** la cabecera completa de la empresa (logo, dirección y Tax ID) se
  repetía en cada página y tapaba la primera fila desde la 2ª. Ahora usa la cabecera interna
  compacta y un formato de papel propio, y el título lleva el nombre y el RIF de la empresa.

## [19.0.3.10.0] - 2026-11-03

### Añadido

- **Retención sobre conceptos elegidos.** Una deducción porcentual puede indicar «Aplica sobre»
  (los conceptos sobre los que se calcula, p. ej. el ISLR del 3 % de honorarios) en lugar de
  calcularse sobre todo.
- «Calcular sobre»: **acumulado del mes** (suma lo pagado en el mes y descuenta lo ya retenido en
  recibos anteriores, así no se retiene dos veces) o solo el recibo.
- **Cambios de tasa por fecha** en un concepto porcentual (`l10n.ve.payroll.concept.rate`): cada
  recibo usa la tasa vigente en su fecha de pago; los recibos anteriores no cambian.

## [19.0.3.9.0] - 2026-11-03

### Añadido

- **«Aplicable en 2da quincena»** en un concepto Fijo de la 1ª quincena: crea, oculto, el
  concepto contrario (asignación ↔ deducción) con el mismo valor para la 2ª quincena (p. ej. un
  adelanto y su descuento). Se mantiene sincronizado con el original y se archiva al apagar la marca.

### Cambiado

- La etiqueta de «Activo» sale en español. Las contrapartidas no aparecen en la lista de
  conceptos ni en el asistente «Agregar concepto».

## [19.0.3.8.3] - 2026-10-27

### Cambiado

- En un concepto **Fijo** desaparece la casilla «Monto fijo» (va implícita) y siempre se pide el
  monto o el porcentaje. Quitar «Fijo» lo convierte en un concepto de una sola vez.

## [19.0.3.8.2] - 2026-10-27

### Añadido

- Campo **«Porcentaje (%)»** visible en un concepto porcentual (antes se llamaba «Monto» y solo
  aparecía con «Monto fijo»). El asistente «Agregar concepto» propone el valor del concepto.

## [19.0.3.8.1] - 2026-10-27

### Corregido

- Un concepto Fijo no se podía guardar («debe tener Monto fijo»): el campo de solo lectura no se
  enviaba al guardar.

### Añadido (incluido en esta versión)

- **Conceptos de una sola vez:** un concepto no fijo con monto fijo se aplica en la próxima
  corrida que se genere; la corrida lo toma al generarse y cancelarla lo libera. Los conceptos
  pasan a ser por compañía.
- El asistente «Agregar concepto» en recibos de honorarios crea el concepto como de honorarios.
- El campo «Quincena» se muestra siempre (editable solo con «Fijo»).

## [19.0.3.8.0] - 2026-10-27

### Añadido

- **Conceptos fijos:** «Fijo» (se aplica solo), «Quincena» (ambas, 1ª o 2ª), «Monto fijo»,
  «Monto», «Monto en $» (se convierte a Bs con la tasa de la fecha de pago) y «Honorarios» (la
  regla vive solo en la estructura de honorarios). Pantalla de conceptos rehecha.
- La estructura de **honorarios admite ajustes** de recibo.

### Cambiado

- La estructura de honorarios queda **solo con el neto**: se eliminan su regla «Sueldo Base» y el
  campo «Monto Honorarios», y los honorarios se pagan con conceptos. El % en honorarios se
  calcula sobre el total de las asignaciones.

## [19.0.3.7.1] - 2026-10-21

### Cambiado

- Las cuentas de pago se vinculan también al campo estándar del empleado (Personal → Cuentas
  bancarias) para que el tablero de nómina las reconozca.

## [19.0.3.7.0] - 2026-10-20

### Cambiado

- Las cuentas de pago de los trabajadores usan los **bancos del catálogo** (`res.bank`, con
  código SUDEBAN) y las **cuentas bancarias estándar** de Odoo (`res.partner.bank`, con
  «usada para»). Se elimina el modelo propio `l10n.ve.employee.bank`: una sola fuente de verdad.
- El TXT, la carga de trabajadores y la herramienta de demo leen y crean esos registros.
  «Bancos de pago» se liga al banco del catálogo. El menú Nómina → Cuentas de pago lista las
  cuentas estándar de los trabajadores.

## [19.0.3.6.2] - 2026-10-15

### Añadido

- Lista **Nómina → Cuentas de pago** y carga de trabajadores con detalle y verificación de cuentas.

### Corregido

- Pruebas: tolerancia de un centavo en el RPE del obrero (redondeo).

## [19.0.3.6.1] - 2026-10-02

### Cambiado

- La corrida de **Honorarios es quincenal**, con las mismas fechas que Empleados.

## [19.0.3.6.0] - 2026-10-02

### Añadido

- **TXT de Banesco** (pago a proveedores) para el personal y los honorarios. El formateador se
  validó contra 14 archivos reales (10 idénticos byte a byte; los otros 4 solo difieren por
  erratas de tecleo del original).
- **Nómina → Bancos de pago:** RIF, nombre y cuenta de la empresa, contador de control y valores
  fijos del formato. Cuentas de pago por trabajador (varias, por tipo de pago), nombre para el
  banco y RIF calculado desde la cédula.
- Botón «Generar TXT para el banco» en la corrida cerrada: un archivo por banco, adjunto en la
  nómina, con nombre `b<control><p|h><aaaammdd>.txt`. Informa quién quedó sin archivo.

## [19.0.3.5.0] - 2026-10-02

### Añadido

- **Imprimir recibos de pago (PDF):** un solo PDF con todos los recibos, ordenado como la
  prenómina y guardado como adjunto de la nómina (archivo de control de RRHH).
- **Enviar recibos por email** (nómina cerrada, con confirmación): cada trabajador recibe solo su
  recibo; se omite a quien no tiene correo o ya lo recibió, y se informa en el chatter. Plantilla
  de correo y campo «Recibo enviado».

## [19.0.3.4.1] - 2026-10-02

### Añadido

- Tipo de corrida **«Empleados (pago mensual)»**: período de mes completo con la misma estructura
  Regular. Cada empleado entra solo en la corrida que corresponde a la frecuencia de su contrato.

### Cambiado

- **Formato venezolano de números** (1.234.567,89) en los PDFs (prenómina, recibo de pago, AR-C,
  estado de prestaciones) y en la bitácora de ajustes.

## [19.0.3.4.0] - 2026-09-30

### Añadido

- **Ajustes de recibo:** agregar, modificar o quitar conceptos de un recibo en borrador
  (`l10n.ve.payslip.adjust`). Los conceptos de ley piden un motivo. Los ajustes se aplican dentro
  del cálculo de la regla, así que sobreviven a «Recalcular» y el neto y las deducciones de ley
  cuadran solos. Bitácora de ajustes en el chatter de la corrida.
- **Conceptos adicionales** creados por el usuario (`l10n.ve.payroll.concept`): generan reglas en
  Empleado y Obrero; son asignación o deducción, «parte del salario» (alimenta las bases legales) y
  pueden ser % del sueldo. Cuentas provisionales 610105 y 210704.
- Asistente «Agregar concepto» (a un recibo o a toda la corrida), pestaña «Ajustes» en el recibo y
  menú Conceptos adicionales.

### Cambiado

- `tests/__init__.py` importa todas las pruebas (faltaban las de las fases 1 y 2).

## [19.0.3.3.1] - 2026-09-29

### Cambiado

- La prenómina sale ordenada por departamento, cargo y antigüedad.

## [19.0.3.3.0] - 2026-09-29

### Añadido

- **Emisión y cierre de la corrida:** «Emitir nómina» valida los recibos y genera sus asientos
  contables; «Cerrar nómina» impide modificar ningún recibo.

## [19.0.3.2.1] - 2026-09-25

### Cambiado

- El menú vuelve a llamarse «Corridas de nómina».

## [19.0.3.2.0] - 2026-09-25

Agrupa los cambios hechos entre el 2026-09-21 y el 2026-09-25 sobre el módulo original (19.0.3.1.0).

### Añadido

- **Moneda por concepto:** cada regla se expresa en bolívares o en dólares. Todo se paga y se
  contabiliza en la moneda de la compañía; los conceptos en USD se convierten a la tasa de la fecha
  de pago, y no se calcula si falta esa tasa. Menú «Moneda de los conceptos».
- **Nómina de empleados quincenal:** la 1ª quincena paga solo un **adelanto de sueldo** (% del sueldo
  mensual; 45 % por defecto, configurable en la compañía y por contrato) y la 2ª paga el mes
  completo, descuenta el adelanto cobrado y aplica todas las deducciones del mes sobre la base
  mensual. Reglas «Adelanto de Sueldo» y «Descuento Adelanto de Sueldo» (cuenta 110202). Horas
  extras, bono nocturno, feriados, comisiones, bono no salarial y retención judicial solo entran en
  la 2ª.
- Tipos de nómina **Obrero** (siempre semanal) y **Honorarios Profesionales**, con diarios de
  nómina automáticos.
- **Menú Nómina** con corridas y prenómina: la corrida calcula sus fechas al crearse, la prenómina
  muestra el detalle de conceptos por trabajador y omite los conceptos en cero.

### Cambiado

- **El sueldo del contrato es mensual** (antes se trataba como monto por período). Se ajustaron las
  provisiones y la declaración RNET.
- El RPE se calcula por lunes igual que el IVSS (confirmado por el contador).
- Pruebas reescritas para el adelanto de sueldo y el sueldo mensual.

## [19.0.3.1.0] - 2026-08-01

Correcciones de los pasivos laborales en el borde del egreso: la fracción del
finiquito y el devengo mensual daban resultados distintos para el mismo
trabajador.

### Añadido

- Campo `date` en la línea de provisión (`l10n.ve.payroll.provision.line`): los
  abonos de garantía trimestral y de días adicionales se asientan en el libro
  con la **fecha del aniversario que los causa**, no con el último día de la
  corrida. Sin fecha, se mantiene el fin de mes. Es lo que permite que un
  egreso intramensual incluya solo los depósitos ya cumplidos.

### Cambiado

- El campo del asistente de finiquito «Garantía trimestre en curso» pasa a
  llamarse **«Garantía no depositada»** y suma dos cosas: los 15 días del
  trimestre iniciado y no completado (el derecho al depósito nace al iniciar el
  trimestre, art. 142.a LOTTT) **más** los abonos del mes de egreso —trimestral
  y días adicionales— que todavía no tengan línea en el libro, porque el
  finiquito se paga dentro de los cinco días del egreso (art. 142.f) y la
  corrida del mes suele postearse después. El barrido se limita **a propósito**
  al mes de egreso: los saldos de apertura se cargan como una línea manual
  única, y contar trimestres de toda la antigüedad contra el libro pagaría dos
  veces.
- El saldo de garantía e intereses del finiquito se corta a **fin del mes de
  egreso** y no a la fecha exacta: las corridas anteriores a esta versión
  fechan sus depósitos al último día del mes, y el cierre del libro que hace
  `action_create_payslip` los compensa igual.

### Corregido

- **Días de bono vacacional del año de servicio en curso**: son `15 + años
  cumplidos` con tope 30 (art. 192 LOTTT), no `15 + (años − 1)`. La fórmula
  anterior subestimaba en un día la alícuota del bono vacacional, y con ella la
  base integral del FAOV (`_ve_bono_vacacional_days`) y el salario integral
  diario de las provisiones (`_employee_integral_daily`). Ambos quedan alineados
  con la fracción que ya calculaba el asistente de finiquito.
- La corrida de provisiones **excluye a los trabajadores ya liquidados**: si
  existe un recibo de liquidación (`VELIQ`) no cancelado dentro del empleo
  vigente, el trabajador no se provisiona; el finiquito ya pagó en efectivo
  fracciones, trimestre en curso e intereses, y volver a devengarlos dejaba
  saldos huérfanos en el libro de garantía. Un reingreso posterior a la
  liquidación sí vuelve a contar.
- Los **aniversarios posteriores a la fecha de egreso ya no devengan**: el
  cómputo de garantía trimestral y de días adicionales se corta en
  `contract_date_end` en lugar del fin del período de la corrida.
- `action_post` **vuelve a filtrar los empleados al contabilizar** y elimina las
  líneas de quien dejó de calificar. El cron genera el borrador el día 1, así
  que un finiquito firmado a mitad de mes cerraba al trabajador después del
  cálculo y sus líneas se posteaban igual.
- Pruebas actualizadas al nuevo criterio: días adicionales del segundo año con
  bono vacacional de 17 días, y egreso a exactamente seis meses cuando el
  aniversario trimestral cae en el mes de egreso y aún no está depositado.

## [19.0.3.0.0] - 2026-07-31

Primera versión publicada en el repositorio (commit `e10a611`); el árbol nace
ya en `19.0.3.0.0`. Lo que sigue es el delta frente a `19.0.2.0.0`, reconstruido
del comentario del script de migración de esta versión y de la sección «v3» del
README.

### Añadido

- Asistente **«Declaraciones VE»** (`l10n.ve.declaraciones.wizard`): un XLSX de
  siete hojas calculado desde los recibos validados del período, con los montos
  en bolívares a la **tasa BCV congelada de cada recibo** (no a la del día de
  impresión), de modo que reimprimir un período cerrado da el mismo resultado.
  Cada recibo se atribuye a un solo período por contención de `date_to`, y un
  recibo sin tasa congelada aborta la generación con `UserError` en vez de
  declarar un cero.
  - **IVSS-TIUNA**: por trabajador, con las cotizaciones de los recibos
    regulares **y** de los de vacaciones (el pago de vacaciones también cotiza),
    contando los lunes solo del recibo regular porque el de vacaciones solapa
    las mismas semanas. El salario semanal se reconstruye de los propios
    agregados de la fila, de forma que semanal × 4 % × lunes reproduce el IVSS
    retenido.
  - **FAOV**: salario integral en Bs, ahorro obligatorio del 1 % del trabajador,
    aporte patronal del 2 % y el 3 % total.
  - **INCES**: por mes, base de salario normal, 2 % patronal y ½ % retenido
    sobre utilidades, incluida la retención practicada en un finiquito.
  - **CEPP Forma 19 DPP**: agregación exacta por **trabajador y mes de pago**,
    con el piso IMI aplicado una sola vez al mes y una columna de diferencia
    contra lo devengado recibo a recibo. Cierra el hueco que dejaba el cálculo
    por recibo, que aplica el piso prorrateado y sobre-declara en un mes con
    nómina regular bajo el piso más pago de utilidades.
  - **Headcount CEPP** mensual para el informe trimestral y **RNET** con altas y
    bajas del período; el salario del RNET nunca baja del contractual
    mensualizado, para no sub-declarar por recibos prorrateados por ausencias o
    por egreso a mitad de mes.
  - **Libro de horas extra** por trabajador y año, con acumulado y alerta al
    superar las 100 h anuales (art. 178 LOTTT). El límite semanal de diez horas
    no es derivable de inputs mensuales y se controla al capturar.
- **AR-C anual** (Decreto 1.808 art. 24): informe PDF por trabajador con las
  remuneraciones gravables y el ISLR retenido mes a mes, en bolívares y en
  moneda de la compañía, para entregarlo antes del 31 de enero. Sigue el
  criterio de lo **pagado** —el ejercicio es el de `l10n_ve_payment_date`, que
  es cuando se retiene— y el asistente, sin selección explícita, toma a todos
  los trabajadores con nómina en el ejercicio.
- Aporte patronal **INCES del 2 % en la estructura de Vacaciones**
  (`rule_ve_vac_inces_pat`), mapeado a 610304 / 210506.
- `migrations/19.0.3.0.0/post-migration.py`, que reejecuta el mapeo de cuentas
  en el upgrade porque el `post_init_hook` solo corre al instalar. Es la regla
  del módulo: todo cambio de `RULE_ACCOUNTS` exige subir la versión y traer su
  script de migración.
- ACL de ambos asistentes para el grupo de usuario de nómina, con sus menús bajo
  Nómina › Venezuela.
- Pruebas de las siete hojas: filas de TIUNA, FAOV, INCES y CEPP, agregación del
  piso IMI por trabajador-mes, inclusión del recibo de vacaciones en TIUNA,
  atribución única de un recibo que cruza de mes, headcount y RNET, libro de
  horas extra, generación del XLSX y valores del AR-C.

**Alcance**: no se generan los TXT oficiales de los portales (Banavih/TIUNA).
Los portales cambian de formato sin aviso, así que se emite el soporte con los
montos exactos para transcribir; los TXT se añadirán cuando haya una planilla
real contra la cual validar el layout.

## [19.0.2.0.0]

Pasivos laborales. Versión anterior a la publicación del repositorio, sin fecha
de release registrada; se documenta a partir del script
`migrations/19.0.2.0.0/post-migration.py` —cuyo comentario la identifica como el
«upgrade v1→v2»— y de la sección «v2» del README.

### Añadido

- **Corrida mensual de provisiones** (`l10n.ve.payroll.provision` y sus líneas),
  restringida a un mes calendario exacto y sin solapes por compañía, incluso al
  reactivar una corrida cancelada. Devenga por mes las alícuotas de utilidades
  (2,5 días, art. 131), vacaciones (1,25 días, art. 190) y bono vacacional
  (1,25 días, art. 192) sobre el salario **normal** diario; la garantía de
  prestaciones de 15 días por trimestre de servicio —contado desde el
  aniversario de ingreso, no por trimestre natural— y los 2 días por año desde
  el segundo, sobre el salario **integral** diario (art. 142).
- **Intereses mensuales sobre prestaciones** (art. 143) con la tasa
  `l10n_ve_prestaciones_bcv_rate`, calculados sobre el saldo de garantía al
  **inicio** del mes y sin prorrateo intramensual. Solo se acumulan en el modo
  «contabilidad del patrono»: en fideicomiso los genera el fondo, así que la
  corrida no los devenga.
- Contabilización de la corrida en **un asiento borrador** por conceptos
  (Dr 6104xx / Cr 2106xx-2201xx) más la alimentación del libro de garantía.
  Cancelar elimina el asiento borrador y las líneas del libro que creó; si el
  asiento ya está publicado, exige reversarlo primero, y una corrida
  contabilizada no se puede eliminar.
- **Libro de garantía de prestaciones** (`l10n.ve.prestaciones.line`,
  arts. 142-144): garantía trimestral, días adicionales, intereses, anticipos y
  liquidación, con el saldo de garantía separado del de intereses porque estos
  se pagan aparte. Los anticipos deben ser negativos y no pueden exceder el
  **75 % del saldo** (art. 144); garantía y días adicionales no admiten montos
  negativos, pero los intereses sí, que es como se registra su pago anual o en
  el finiquito. Estado de cuenta imprimible desde la ficha del trabajador.
- Estructura **«Venezuela: Vacaciones»** (`VEVAC`) con los inputs de días de
  vacaciones y de bono vacacional, pagada sobre el **salario normal del mes
  anterior** al disfrute (art. 121, tomado del último recibo regular validado) y
  debitando las provisiones 210602 y 210603 en lugar de un gasto.
- Estructura **«Venezuela: Liquidación»** (`VELIQ`), con el neto a la cuenta
  210508 (Liquidaciones por Pagar) y sus inputs de finiquito.
- **Asistente de finiquito**, que aplica el art. 142.d de forma literal: el
  mayor entre la garantía depositada más el trimestre en curso y el retroactivo
  de 30 días por año —con la fracción **superior** a seis meses contada como año
  completo (art. 142.c)—, **más** los intereses, que se pagan además y no
  compiten en el máximo, más las fracciones de vacaciones, bono vacacional
  (arts. 190/192) y utilidades del ejercicio (art. 131). Crea el recibo `VELIQ`,
  cierra el contrato y el libro de garantía, y trae un guard que impide una
  segunda corrida cuando ya existe un recibo de liquidación vigente o un cierre
  de libro en el mismo período de empleo.
- **Utilidades sobre el promedio del salario normal del ejercicio** (art. 131),
  agrupando por mes los recibos regulares validados del año calendario; sin
  historial, cae al sueldo del contrato.
- **Cron mensual de provisiones, inactivo de fábrica**: solo crea el borrador
  del mes por compañía con chart `ve_bw`, nunca contabiliza. Lo activa el
  usuario cuando el flujo está validado.
- Reglas de registro multicompañía y ACL de los modelos nuevos (lectura para el
  usuario de nómina, escritura para el gerente).
- `migrations/19.0.2.0.0/post-migration.py`, que reejecuta el mapeo de cuentas
  del chart `ve_bw` sobre las reglas salariales tras cargar los XML nuevos de
  vacaciones y liquidación, porque el `post_init_hook` no corre en un `-u`.
- Pruebas de la corrida con y sin trimestre cumplido, intereses y modo
  fideicomiso, días adicionales del segundo año, las restricciones de período,
  el tope del anticipo, los montos del finiquito en sus dos ramas del art. 142.d,
  el borde de los seis meses, el cierre de libro con su contabilización y el
  guard de doble corrida.

### Cambiado

- El **pago de utilidades debita la provisión 210601** en vez del gasto 610403:
  el gasto ya se devengó mes a mes en la corrida. Si se pagan utilidades sin
  provisiones corridas, la cuenta queda temporalmente deudora hasta la corrida
  de diciembre.

---

Las versiones anteriores a la primera listada aquí no tienen registro detallado:
el módulo se desarrolló antes de adoptar este changelog. De la línea inicial
—«v1» en el README— no consta el número exacto de versión en ningún archivo
conservado; solo queda constancia indirecta en el comentario del script
`migrations/19.0.2.0.0/post-migration.py`, que la nombra como el punto de
partida del «upgrade v1→v2», y en la tabla «Qué cubre (v1)» del README:
estructuras de Nómina Regular y Utilidades, deducciones y aportes de IVSS, RPE,
FAOV e INCES, retención de ISLR según el porcentaje del AR-I (Decreto 1.808),
Contribución Especial de Protección de las Pensiones al 9 % con piso IMI, cesta
ticket indexado fuera del neto, los parámetros legales como `hr.rule.parameter`
versionados por fecha, el recibo bimonetario del art. 106 LOTTT y el
`post_init_hook` que mapea las cuentas del chart `ve_bw` por código.
