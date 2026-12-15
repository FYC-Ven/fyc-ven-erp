#!/usr/bin/env python3
"""Crea e instala el proyecto nuevo de FYC (localización de Venezuela + plan de cuentas FYC).

Solo usa la biblioteca estándar de Python 3.12 o más nuevo. Se ejecuta en la laptop, desde cualquier carpeta.

PASO 1 - preparar la carpeta del repositorio nuevo (solo toca la carpeta de destino, no publica nada):

    python instalar_proyecto_fyc.py preparar --destino C:/trabajo/FYC/fyc-ven-erp

  Después se publica a mano (lo hace la persona, no el script):
    git -C C:/trabajo/FYC/fyc-ven-erp remote add origin https://github.com/FYC-Ven/fyc-ven-erp.git
    git -C C:/trabajo/FYC/fyc-ven-erp push -u origin main

PASO 2 - con el proyecto ya creado en Odoo.sh y su primer build en verde, instalar los módulos y cargar
el plan de cuentas. Pide la clave de API del administrador (no se muestra ni se guarda):

    python instalar_proyecto_fyc.py instalar --url https://fyc-ven-erp.odoo.com            # ensayo
    python instalar_proyecto_fyc.py instalar --url https://fyc-ven-erp.odoo.com --real     # de verdad

PASO 3 - comprobar el resultado (solo lee):

    python instalar_proyecto_fyc.py verificar --url https://fyc-ven-erp.odoo.com

La clave de API se crea en Odoo: avatar > Preferencias > Seguridad de la cuenta > Nueva clave de API.
También se puede dar en la variable de entorno ODOO_API_KEY. Bórrela de Odoo al terminar.
"""
import argparse
import getpass
import json
import os
import re
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# Módulos del proyecto, en el orden en que se instalan.
MODULOS = ("l10n_ve_full", "l10n_ve_fyc_chart", "l10n_ve_bw_payroll")
# Carpetas que viajan al repositorio nuevo (l10n_ve_bw_chart entra por dependencia de la nómina).
CARPETAS = ("l10n_ve_full", "l10n_ve_bw_chart", "l10n_ve_bw_payroll", "l10n_ve_fyc_chart")
# Palabra que NO puede aparecer en el proyecto nuevo (partida para que este archivo no se bloquee a sí mismo).
PROHIBIDAS = ("aprend" + "izaje",)
# Archivos que nunca deben viajar a un repositorio (datos personales, respaldos, hojas de cálculo).
EXTENSIONES_PROHIBIDAS = (".xlsx", ".xls", ".zip", ".sql", ".dump", ".pdf", ".docx")

README = """# FYC - localización de Venezuela para Odoo 19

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
"""
GITIGNORE = """__pycache__/
*.py[cod]
*.xlsx
*.xls
*.zip
*.sql
*.dump
*.pdf
*.docx
.env
.DS_Store
"""


class Fallo(Exception):
    """Error esperado: se muestra el mensaje y se sale con código 1."""


# --------------------------------------------------------------------------------------------------
# PASO 1: preparar el repositorio
# --------------------------------------------------------------------------------------------------
def git(*args, repo=None, entrada=None):
    comando = ["git"] + (["-C", str(repo)] if repo else []) + list(args)
    try:
        return subprocess.run(comando, check=True, capture_output=True, text=True, input=entrada).stdout.strip()
    except FileNotFoundError:
        raise Fallo("No encuentro git. Ejecute este script desde Git Bash.")
    except subprocess.CalledProcessError as error:
        raise Fallo("git %s falló: %s" % (" ".join(args), (error.stderr or error.stdout).strip()))


def repo_de_origen(valor):
    if valor:
        ruta = Path(valor).expanduser()
    else:
        ruta = Path(__file__).resolve().parent
    try:
        raiz = git("rev-parse", "--show-toplevel", repo=ruta)
    except Fallo:
        raise Fallo("No encuentro el repositorio de origen. Indique --origen con la carpeta del repositorio "
                    "que tiene la carpeta l10n_ve_full.")
    return Path(raiz)


def elegir_rama(origen, pedida):
    candidatas = [pedida] if pedida else ["ambiente-2027", "origin/ambiente-2027-dev"]
    for rama in candidatas:
        try:
            git("rev-parse", "--verify", rama + "^{commit}", repo=origen)
            return rama
        except Fallo:
            continue
    raise Fallo("No encuentro la rama %s en %s. Pruebe con --rama." % (" ni ".join(candidatas), origen))


def revisar_limpieza(destino):
    problemas = []
    for archivo in sorted(destino.rglob("*")):
        if ".git" in archivo.parts or not archivo.is_file():
            continue
        relativo = archivo.relative_to(destino).as_posix()
        if archivo.suffix.lower() in EXTENSIONES_PROHIBIDAS:
            problemas.append("archivo que no debe viajar: " + relativo)
        if "datos_reales" in archivo.parts:
            problemas.append("carpeta de datos personales: " + relativo)
        texto = (relativo + "\n" + archivo.read_text(encoding="utf-8", errors="ignore")).lower()
        for palabra in PROHIBIDAS:
            if palabra in texto:
                problemas.append("dice «%s»: %s" % (palabra, relativo))
    if problemas:
        raise Fallo("El repositorio nuevo no quedó limpio:\n  - " + "\n  - ".join(problemas))


def preparar(args):
    origen = repo_de_origen(args.origen)
    destino = Path(args.destino).expanduser().resolve()
    if destino.exists() and any(destino.iterdir()):
        raise Fallo("La carpeta %s ya existe y no está vacía. Elija otra." % destino)
    try:
        git("fetch", "-q", "origin", repo=origen)  # solo lee del remoto; si no hay red, se sigue con lo local
    except Fallo:
        print("Aviso: no pude consultar GitHub; uso lo que hay en su copia local.")
    rama = elegir_rama(origen, args.rama)
    commit = git("rev-parse", "--short", rama, repo=origen)
    print("Origen: %s, rama %s (%s)" % (origen, rama, commit))
    versiones = []
    for carpeta in CARPETAS:
        git("cat-file", "-e", "%s:%s/__manifest__.py" % (rama, carpeta), repo=origen)
        manifiesto = git("show", "%s:%s/__manifest__.py" % (rama, carpeta), repo=origen)
        encontrada = re.search(r"""['"]version['"]\s*:\s*['"]([^'"]+)""", manifiesto)
        versiones.append("%s %s" % (carpeta, encontrada.group(1) if encontrada else "?"))
    destino.mkdir(parents=True, exist_ok=True)

    proceso = subprocess.Popen(["git", "-C", str(origen), "archive", "--format=tar", rama, *CARPETAS],
                               stdout=subprocess.PIPE)
    with tarfile.open(fileobj=proceso.stdout, mode="r|") as paquete:
        paquete.extractall(destino, filter="data")
    if proceso.wait() != 0:
        raise Fallo("git archive falló.")
    (destino / "herramientas").mkdir()
    (destino / "herramientas" / "instalar_proyecto_fyc.py").write_text(
        Path(__file__).read_text(encoding="utf-8"), encoding="utf-8")
    (destino / "README.md").write_text(README, encoding="utf-8")
    (destino / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    revisar_limpieza(destino)

    git("init", "-q", "-b", "main", repo=destino)
    git("add", "-A", repo=destino)
    mensaje = "Proyecto inicial FYC: localizacion de Venezuela y plan de cuentas FYC (origen %s %s)" % (rama, commit)
    git("commit", "-q", "-m", mensaje, repo=destino)
    print("\nRepositorio listo en %s" % destino)
    for linea in versiones:
        print("  " + linea)
    print("  archivos: %s" % git("ls-files", repo=destino).count("\n"))
    print("\nFalta publicarlo (lo hace usted; el script no sube nada). Cree antes el repositorio VACÍO en GitHub "
          "(sin README ni .gitignore) y ejecute:\n")
    print('git -C "%s" remote add origin https://github.com/FYC-Ven/fyc-ven-erp.git && '
          'git -C "%s" push -u origin main   # publica el proyecto nuevo' % (destino, destino))


# --------------------------------------------------------------------------------------------------
# PASO 2 y 3: hablar con Odoo (API externa JSON-2, solo biblioteca estándar)
# --------------------------------------------------------------------------------------------------
class ErrorDeOdoo(Exception):
    pass


class SinRespuesta(Exception):
    """El servidor cortó o tardó demasiado. Puede seguir trabajando por detrás."""


class Odoo:
    def __init__(self, url, clave, base=None, tiempo=900):
        partes = urllib.parse.urlsplit(url.strip())
        if not (partes.scheme == "https" or (partes.scheme == "http" and partes.hostname in ("localhost", "127.0.0.1"))) \
                or not partes.netloc:
            raise Fallo("La dirección debe empezar por https:// (por ejemplo https://fyc-ven-erp.odoo.com).")
        # Solo importa el servidor: si se pegó la dirección de una pantalla (p. ej. .../odoo) se descarta lo demás.
        url = "%s://%s" % (partes.scheme, partes.netloc)
        if partes.path.strip("/"):
            print("Aviso: uso solo %s (se descarta «%s»)." % (url, partes.path))
        self.url, self.clave, self.base, self.tiempo = url, clave, base, tiempo

    def llamar(self, modelo, metodo, ids=(), **kwargs):
        cuerpo = dict(kwargs)
        if ids:
            cuerpo["ids"] = list(ids)
        cabeceras = {"Content-Type": "application/json; charset=utf-8",
                     "Authorization": "bearer " + self.clave}
        if self.base:
            cabeceras["X-Odoo-Database"] = self.base
        peticion = urllib.request.Request("%s/json/2/%s/%s" % (self.url, modelo, metodo),
                                          data=json.dumps(cuerpo).encode("utf-8"), headers=cabeceras,
                                          method="POST")
        try:
            with urllib.request.urlopen(peticion, timeout=self.tiempo) as respuesta:
                return json.loads(respuesta.read().decode("utf-8") or "null")
        except urllib.error.HTTPError as error:
            texto = error.read().decode("utf-8", errors="replace")
            if error.code in (502, 503, 504):
                raise SinRespuesta("El servidor respondió %s." % error.code)
            if error.code == 401:
                raise Fallo("Odoo rechazó la clave de API (401). Cree una nueva y que sea de un administrador.")
            try:
                detalle = json.loads(texto).get("message") or texto
            except ValueError:
                detalle = texto[:500]
            if error.code == 404 and modelo == "fyc.instalador":
                raise Fallo("Odoo no conoce el instalador: el módulo l10n_ve_fyc_chart no está instalado "
                            "(o está en una versión anterior a 19.0.1.1.0).")
            raise ErrorDeOdoo("%s %s: %s" % (modelo, metodo, detalle))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            raise SinRespuesta(str(error))

    def comprobar_version(self):
        """Los módulos son de Odoo 19. En otra versión nada de esto sirve (otra API, otro formato de claves)."""
        try:
            with urllib.request.urlopen(self.url + "/web/version", timeout=60) as respuesta:
                version = json.loads(respuesta.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as error:
            raise Fallo("No pude consultar la versión de Odoo en %s (%s). Revise la dirección." % (self.url, error))
        mayor = (version.get("version_info") or [None])[0]
        if mayor != 19:
            raise Fallo("Ese servidor corre Odoo %s y los módulos son para Odoo 19. Cree el proyecto de nuevo "
                        "eligiendo la versión 19.0." % (version.get("version") or mayor))
        print("Odoo %s: correcto." % version.get("version"))

    def modulos(self):
        filas = self.llamar("ir.module.module", "search_read",
                            domain=[["name", "in", list(MODULOS) + ["base"]]], fields=["name", "state", "demo"])
        return {fila["name"]: fila for fila in filas}


def id_de_venezuela(odoo):
    return odoo.llamar("res.country", "search_read", domain=[["code", "=", "VE"]], fields=["code"])[0]["id"]


def modulos_de_otro_pais(odoo):
    """Módulos instalados que son propios de países distintos de Venezuela (p. ej. la nómina de EE. UU.)."""
    venezuela = id_de_venezuela(odoo)
    filas = odoo.llamar("ir.module.module", "search_read",
                        domain=[["state", "=", "installed"], ["country_ids", "!=", False]],
                        fields=["name", "country_ids"])
    return sorted(f["name"] for f in filas if venezuela not in f["country_ids"])


def contactos_de_otro_pais(odoo):
    return odoo.llamar("res.partner", "search_count",
                       domain=[["country_id", "!=", False], ["country_id", "!=", id_de_venezuela(odoo)]])


def _id_pais(valor):
    """Many2one de la API: según la versión llega como [id, nombre] o como id."""
    return valor[0] if isinstance(valor, (list, tuple)) else valor


def poner_pais(odoo, venezuela):
    """Odoo instala solos los módulos propios del país de cada compañía (p. ej. la nómina de EE. UU.), y la
    compañía de fábrica acaba en EE. UU. durante la instalación: el 2026-12-15 eso trajo l10n_us. Por eso se le
    pone el país justo antes de instalar cada módulo. venezuela=False la deja sin país."""
    companias = odoo.llamar("res.company", "search_read", domain=[], fields=["name", "country_id"])
    if len(companias) != 1:
        return
    compania = companias[0]
    actual = _id_pais(compania["country_id"])
    destino = id_de_venezuela(odoo) if venezuela else False
    print("  país de «%s»: %s" % (compania["name"], "Venezuela" if actual == id_de_venezuela(odoo)
                                  else (compania["country_id"][1] if isinstance(compania["country_id"], (list, tuple))
                                        else ("sin país" if not actual else "id %s" % actual))))
    if actual != destino:
        print("  se cambia a %s para instalar." % ("Venezuela" if venezuela else "«sin país»"))
        odoo.llamar("res.company", "write", ids=[compania["id"]], vals={"country_id": destino})


def clave_de_api():
    clave = os.environ.get("ODOO_API_KEY") or getpass.getpass(
        "Clave de API del administrador (no se muestra ni se guarda): ")
    if not clave.strip():
        raise Fallo("Hace falta la clave de API.")
    return clave.strip()


def mostrar_modulos(modulos):
    for nombre in MODULOS:
        print("  %-24s %s" % (nombre, modulos.get(nombre, {}).get("state", "NO LO VE ODOO")))


def instalar_modulo(odoo, nombre, ids, espera_minutos=20):
    print("  instalando %s (puede tardar varios minutos)..." % nombre, flush=True)
    try:
        odoo.llamar("ir.module.module", "button_immediate_install", ids=ids)
    except SinRespuesta as error:
        print("  el servidor no contestó (%s); sigue trabajando por detrás, consulto cada 15 s..." % error)
    limite = time.time() + espera_minutos * 60
    while True:
        try:
            estado = odoo.modulos().get(nombre, {}).get("state")
        except SinRespuesta:
            estado = None  # Odoo está reiniciando el registro
        if estado == "installed":
            print("  %s: instalado" % nombre)
            return
        if estado == "uninstalled":
            raise Fallo("%s quedó sin instalar. Mire el registro de Odoo.sh (Logs) para ver el error." % nombre)
        if time.time() > limite:
            raise Fallo("%s no terminó en %s minutos (estado: %s)." % (nombre, espera_minutos, estado))
        time.sleep(15)


def asegurar_modulos(odoo, permitir_demo):
    modulos = odoo.modulos()
    print("Módulos:")
    mostrar_modulos(modulos)
    faltan = [n for n in MODULOS if n not in modulos]
    if faltan:
        raise Fallo("Odoo no ve: %s. Compruebe que el repositorio se publicó y que el build del proyecto "
                    "terminó en verde (Odoo.sh > Branches > main)." % ", ".join(faltan))
    malos = [n for n in MODULOS if modulos[n]["state"] in ("uninstallable", "to remove")]
    if malos:
        raise Fallo("No se pueden instalar: %s (¿falta el código Enterprise o una dependencia?)." % ", ".join(malos))
    if modulos.get("base", {}).get("demo") and not permitir_demo:
        raise Fallo("Esta base trae DATOS DE EJEMPLO de Odoo (compañías de EE. UU., contactos, productos): no es "
                    "la base limpia que se busca. Use la rama de producción del proyecto, que no los carga. "
                    "Solo para ensayar en una rama de desarrollo, agregue --permitir-demo.")
    ajenos = modulos_de_otro_pais(odoo)
    if ajenos:
        raise Fallo("Esta base ya tiene módulos de otro país (%s), con sus contactos y datos. No sirve como base "
                    "limpia: cree el proyecto de nuevo y ejecute este script sobre la base recién creada."
                    % ", ".join(ajenos))
    primero = True
    for nombre in MODULOS:
        if modulos[nombre]["state"] != "installed":
            # El primero se instala sin país (Odoo carga entonces un plan genérico que el instalador reemplaza);
            # los demás, con Venezuela, para que no se instale nada de otro país.
            poner_pais(odoo, venezuela=not primero)
            instalar_modulo(odoo, nombre, [modulos[nombre]["id"]])
            primero = False
    ajenos = modulos_de_otro_pais(odoo)
    if ajenos:
        raise Fallo("Se instalaron módulos de otro país: %s. Avise antes de seguir." % ", ".join(ajenos))


def evaluar(diag):
    """Lista de (ok, texto) con lo que se espera de una instalación correcta."""
    resultado = []
    esperado = diag["esperado"]
    for nombre, estado in diag["modulos"].items():
        resultado.append((estado == "installed", "módulo %s instalado (estado: %s)" % (nombre, estado)))
    resultado.append((not diag["datos_de_ejemplo"], "la base no trae datos de ejemplo de Odoo"))
    ajenos = diag.get("modulos_de_otro_pais", [])
    resultado.append((not ajenos, "ningún módulo de otro país" + (" (hay: %s)" % ", ".join(ajenos) if ajenos else "")))
    contactos = diag.get("contactos_de_otro_pais", 0)
    resultado.append((not contactos, "ningún contacto de otro país (hay %s)" % contactos))
    nombres = [c["nombre"] for c in diag["companias"]]
    extra = [n for n in nombres if n not in diag["companias_fyc"]]
    resultado.append((not extra, "solo existen las compañías de FYC" + (" (sobran: %s)" % ", ".join(extra) if extra else "")))
    for nombre in diag["companias_fyc"]:
        c = next((c for c in diag["companias"] if c["nombre"] == nombre), None)
        if not c:
            resultado.append((False, "existe la compañía «%s»" % nombre))
            continue
        resultado.extend([
            (c["plan"] == "ve_fyc", "%s: plan de cuentas ve_fyc (tiene: %s)" % (nombre, c["plan"] or "ninguno")),
            (c["moneda"] == "VES", "%s: moneda VES (tiene: %s)" % (nombre, c["moneda"])),
            (c["cuentas"] == esperado["cuentas"], "%s: %s cuentas (esperadas %s)" % (nombre, c["cuentas"], esperado["cuentas"])),
            (c["grupos"] == esperado["grupos"], "%s: %s grupos (esperados %s)" % (nombre, c["grupos"], esperado["grupos"])),
            (c["asientos"] == 0, "%s: sin asientos (tiene %s)" % (nombre, c["asientos"])),
            (bool(c["cuenta_itf"]), "%s: cuenta de ITF asignada" % nombre),
        ])
    return resultado


def diagnostico_completo(odoo):
    diag = odoo.llamar("fyc.instalador", "diagnostico")
    diag["modulos_de_otro_pais"] = modulos_de_otro_pais(odoo)
    diag["contactos_de_otro_pais"] = contactos_de_otro_pais(odoo)
    return diag


def imprimir_evaluacion(diag):
    todo_bien = True
    print("\nComprobación:")
    for ok, texto in evaluar(diag):
        print("  [%s] %s" % ("OK " if ok else "FALLA", texto))
        todo_bien &= ok
    print("\n" + ("TODO CORRECTO." if todo_bien else "HAY FALLAS: no use la base hasta corregirlas."))
    return todo_bien


def instalar(args):
    odoo = Odoo(args.url, clave_de_api(), args.base)
    odoo.comprobar_version()
    asegurar_modulos(odoo, args.permitir_demo)
    diag = odoo.llamar("fyc.instalador", "diagnostico")
    print("\nCompañías antes de instalar: %s" % (", ".join(c["nombre"] for c in diag["companias"]) or "ninguna"))
    print("\n--- ENSAYO (no guarda nada) ---")
    print(odoo.llamar("fyc.instalador", "ejecutar", dry_run=True))
    if not args.real:
        print("\nEl ensayo terminó bien. Para instalar de verdad, repita el comando agregando --real")
        return 0
    print("\nVa a instalar DE VERDAD en %s: compañías, plan de cuentas, impuestos y diarios." % args.url)
    if input("Escriba INSTALAR para continuar: ").strip() != "INSTALAR":
        raise Fallo("Cancelado: no se cambió nada.")
    print("\n--- INSTALACIÓN ---")
    print(odoo.llamar("fyc.instalador", "ejecutar", dry_run=False))
    return 0 if imprimir_evaluacion(diagnostico_completo(odoo)) else 1


def verificar(args):
    odoo = Odoo(args.url, clave_de_api(), args.base)
    odoo.comprobar_version()
    return 0 if imprimir_evaluacion(diagnostico_completo(odoo)) else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="orden", required=True)
    p = sub.add_parser("preparar", help="arma la carpeta del repositorio nuevo")
    p.add_argument("--destino", required=True, help="carpeta nueva, vacía o inexistente")
    p.add_argument("--origen", help="repositorio que tiene los módulos (por defecto, el del propio script)")
    p.add_argument("--rama", help="rama o commit de origen (por defecto ambiente-2027)")
    p.set_defaults(accion=preparar)
    for nombre, ayuda, accion in (("instalar", "instala módulos y carga el plan de cuentas", instalar),
                                  ("verificar", "comprueba el resultado, solo lee", verificar)):
        p = sub.add_parser(nombre, help=ayuda)
        p.add_argument("--url", required=True, help="dirección del proyecto, https://NOMBRE.odoo.com")
        p.add_argument("--base", help="nombre de la base, solo si el servidor tiene varias")
        if nombre == "instalar":
            p.add_argument("--real", action="store_true", help="instala de verdad (sin esto solo ensaya)")
            p.add_argument("--permitir-demo", action="store_true",
                           help="acepta una base con datos de ejemplo (solo para ensayar)")
        p.set_defaults(accion=accion)
    args = parser.parse_args(argv)
    try:
        return args.accion(args) or 0
    except Fallo as error:
        print("\nERROR: %s" % error, file=sys.stderr)
        return 1
    except ErrorDeOdoo as error:
        print("\nOdoo respondió con un error:\n%s" % error, file=sys.stderr)
        return 1
    except SinRespuesta as error:
        print("\nNo pude hablar con Odoo: %s" % error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
