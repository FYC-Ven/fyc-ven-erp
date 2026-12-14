# Plan de cuentas FYC

Módulo `l10n_ve_fyc_chart`. Plan definido por Contabilidad (versión 2026-12-04).

## Instalar en un proyecto nuevo, desde la laptop (recomendado)

Con el script `herramientas/instalar_proyecto_fyc.py` (explicado en su cabecera): instala los módulos, ensaya,
carga el plan en las dos compañías y comprueba el resultado. Usa el modelo `fyc.instalador` de este módulo
con una clave de API de administrador. Se niega a trabajar sobre una base con datos de ejemplo de Odoo o con
asientos contables.

## Instalar en una base nueva (Odoo.sh, desde el Shell)

En el Shell de la instancia:

```python
from odoo.addons.l10n_ve_fyc_chart.instalacion import instalar_fyc
instalar_fyc(env)                  # ensayo: no guarda nada
instalar_fyc(env, dry_run=False)   # lo hace de verdad
```

Después, en pantalla: RIF, dirección y logo de cada compañía, y el número de cuenta en cada diario de banco.

## De dónde salen los datos

`data/template/*-ve_fyc.csv` se generaron desde el Excel de Contabilidad. Si cambia el plan, se vuelven a
generar desde la hoja «Plan Cuentas Completo»; la conciliación sigue la lista acordada de 35 cuentas, no la
columna del Excel. No editar los CSV a mano sin avisar a Contabilidad.
