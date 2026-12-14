# FYC - localización de Venezuela para Odoo 19

Módulos propios (Odoo 19 Enterprise, Odoo.sh):

- `l10n_ve_full`: contabilidad venezolana (IVA, retenciones, libros, ITF/IGTF, facturas, control).
- `l10n_ve_fyc_chart`: plan de cuentas de FYC (definido por Contabilidad) y su instalador.
- `l10n_ve_bw_payroll` y `l10n_ve_bw_chart`: nómina venezolana.

## Poner en marcha una base nueva

1. Crear el proyecto en Odoo.sh con este repositorio y esperar el primer build en verde (rama `main`,
   producción: no carga datos de ejemplo ni compañías de EE. UU.).
2. Crear una clave de API de administrador en Odoo (avatar > Preferencias > Seguridad de la cuenta).
3. Desde la laptop, con Python 3:

```
python herramientas/instalar_proyecto_fyc.py instalar --url https://TU-PROYECTO.odoo.com          # ensayo
python herramientas/instalar_proyecto_fyc.py instalar --url https://TU-PROYECTO.odoo.com --real   # de verdad
python herramientas/instalar_proyecto_fyc.py verificar --url https://TU-PROYECTO.odoo.com
```

4. Completar en pantalla: RIF, dirección y logo de cada compañía, número de cuenta en cada diario de banco,
   idioma, zona horaria y tasa del BCV. Borrar la clave de API.

El instalador solo funciona en una base **sin asientos contables**. Nunca usarlo sobre datos reales.
