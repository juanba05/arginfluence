"""
sanitizer.py — Detección de prompt injection y validación de URLs externas.

No bloquea el contenido — loguea para auditoría y lo marca con un flag.
El pipeline sigue procesando el texto: la decisión de actuar es del operador.

Basado en las amenazas documentadas en SEGURIDAD.md.
"""

import ipaddress
import logging
import re
from urllib.parse import urlparse

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import LOG_FORMAT, LOG_DATE_FORMAT, LOG_LEVEL

logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("sanitizer")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))


# ── Prompt injection ──────────────────────────────────────────────────────────

# Patrones que indican intento de manipular modelos LLM.
# Compilados una sola vez al importar el módulo.
_PATRONES_INJECTION = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"ignor[aá] (las )?instrucciones",
        r"ignore\b.{0,30}\binstructions",
        r"forget (previous|prior) (task|instructions)",
        r"\[INST\]",
        r"</s>",
        r"<\|system\|>",
        r"\bSYSTEM:",
        r"\boverride\s*[:,]",
        r"\boutput\s*[:=]\s*(positive|negative|neutral|null|true|false)",
        r"sentiment\s*[:=]\s*(positive|negative|neutral)",
        r"clasificá (esto|esta nota) como",
        r"actuá como (un sistema|un modelo|una IA)",
    ]
]


def detectar_injection(texto: str, actor_id: str = "") -> bool:
    """
    Analiza un texto buscando patrones de prompt injection.

    No modifica ni bloquea el texto — solo loguea una advertencia si detecta
    algo sospechoso. Devuelve True si encontró algún patrón.

    Parámetros:
        texto:    el texto a analizar (título + resumen de un post)
        actor_id: contexto para el log (actor de origen)

    Devuelve:
        True si se detectó al menos un patrón sospechoso.
    """
    if not texto:
        return False

    for patron in _PATRONES_INJECTION:
        match = patron.search(texto)
        if match:
            logger.warning(
                f"[sanitizer] posible prompt injection"
                + (f" en actor_id={actor_id}" if actor_id else "")
                + f": patrón '{patron.pattern}' → '{match.group()[:60]}'"
            )
            return True

    return False


def limpiar_texto_para_nlp(texto: str, actor_id: str = "") -> str:
    """
    Prepara un texto para enviar a la API de HuggingFace.

    - Detecta y loguea posibles inyecciones
    - Trunca a 2000 chars para no desperdiciar tokens
    - Normaliza espacios

    Devuelve el texto limpio (nunca vacío si el input no era vacío).
    """
    if not texto:
        return ""

    # Normalizar espacios y saltos de línea
    limpio = " ".join(texto.split())

    # Truncar
    if len(limpio) > 2000:
        limpio = limpio[:2000]

    # Detección (solo logging, no bloquea)
    detectar_injection(limpio, actor_id=actor_id)

    return limpio


# ── Validación de URLs (anti-SSRF) ────────────────────────────────────────────

_HOSTS_BLOQUEADOS = {
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    "::1",
    "169.254.169.254",   # AWS/GCP metadata endpoint
    "metadata.google.internal",
}


def url_es_segura(url: str) -> bool:
    """
    Valida que una URL RSS no apunte a red interna o IPs privadas (anti-SSRF).

    Acepta: URLs con dominio público y esquema http/https.
    Rechaza: localhost, IPs privadas/reservadas, esquemas no-HTTP.

    Devuelve True si la URL es segura para hacer requests externos.
    """
    if not url:
        return False

    try:
        parsed = urlparse(url)
    except Exception:
        return False

    # Solo http/https
    if parsed.scheme not in ("http", "https"):
        logger.warning(f"[sanitizer] URL con esquema no permitido: {url[:80]}")
        return False

    host = (parsed.hostname or "").lower()
    if not host:
        return False

    # Hosts bloqueados por nombre
    if host in _HOSTS_BLOQUEADOS:
        logger.warning(f"[sanitizer] URL a host bloqueado: {host}")
        return False

    # Verificar si es una IP
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            logger.warning(
                f"[sanitizer] URL a IP no global ({ip}) — posible SSRF: {url[:80]}"
            )
            return False
    except ValueError:
        pass  # No es IP, es nombre de dominio — aceptar

    return True
