"""Consulta de las tasas oficiales publicadas en la página principal del BCV (www.bcv.org.ve)."""
import logging
import re

import requests
import urllib3

_logger = logging.getLogger(__name__)

BCV_URL = "https://www.bcv.org.ve/"
# código de moneda de Odoo -> id del bloque de la página del BCV
BCV_BLOCKS = {"USD": "dolar", "EUR": "euro"}


class BcvError(Exception):
    """No se pudo obtener o interpretar la tasa del BCV."""


def _download():
    """HTML de la página del BCV. El sitio del BCV suele tener problemas con su cadena de
    certificados: se intenta primero con verificación estricta y solo si falla el certificado se
    reintenta sin verificar (se deja constancia en el log)."""
    try:
        response = requests.get(BCV_URL, timeout=15)
    except requests.exceptions.SSLError:
        _logger.warning("BCV: certificado SSL no verificable, se reintenta sin verificación.")
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        response = requests.get(BCV_URL, timeout=15, verify=False)
    if response.status_code != 200:
        raise BcvError("el BCV respondió con el estado %s" % response.status_code)
    return response.text


def parse_bcv(html):
    """({'USD': tasa, 'EUR': tasa}, fecha_valor 'AAAA-MM-DD' o None) a partir del HTML de la página."""
    rates = {}
    for code, block in BCV_BLOCKS.items():
        match = re.search(r'id="%s"[\s\S]*?<strong[^>]*>\s*([\d.,]+)\s*</strong>' % block, html)
        if match:
            try:
                rates[code] = float(match.group(1).replace(".", "").replace(",", "."))
            except ValueError:
                continue
    date_match = re.search(r'Fecha Valor:\s*<span[^>]*content="(\d{4}-\d{2}-\d{2})', html)
    return rates, date_match.group(1) if date_match else None


def fetch_bcv_rates():
    """Tasas oficiales vigentes. Lanza BcvError con un motivo legible si algo falla."""
    try:
        html = _download()
    except BcvError:
        raise
    except Exception as exc:  # sin conexión, tiempo agotado, DNS, etc.
        raise BcvError("no hay conexión con el BCV (%s)" % type(exc).__name__) from exc
    rates, value_date = parse_bcv(html)
    if not rates:
        raise BcvError("no se encontró la tasa en la página del BCV (¿cambió su formato?)")
    return rates, value_date
