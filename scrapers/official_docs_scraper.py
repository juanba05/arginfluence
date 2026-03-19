"""
official_docs_scraper.py — Scraper de documentos oficiales del gobierno argentino.

Fuentes:
  - Casa Rosada: discursos presidenciales (RSS oficial)
  - Ministerio de Economía: comunicados de prensa (RSS + web)
  - Boletín Oficial: normas y resoluciones publicadas (RSS)

Los documentos se guardan en la tabla Supabase 'official_docs'.
Nunca se llama solo — siempre desde un botón manual o run_pipeline.py.
"""

import logging
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import (
    SCRAPING_MAX_RETRIES,
    SCRAPING_RETRY_DELAY_S,
    SCRAPING_REQUEST_TIMEOUT_S,
    SUPABASE_URL,
    SUPABASE_KEY,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)

logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("official_docs_scraper")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))

# ── Fuentes ───────────────────────────────────────────────────────────────────

FUENTES = [
    {
        "id": "casa_rosada",
        "nombre": "Casa Rosada",
        "tipo": "rss",
        "url": "https://www.casarosada.gob.ar/rss/discursos.rss",
        "categoria": "discurso",
        "max_items": 20,
    },
    {
        "id": "min_economia",
        "nombre": "Ministerio de Economía",
        "tipo": "rss",
        "url": "https://www.argentina.gob.ar/noticias/economia.rss",
        "categoria": "comunicado",
        "max_items": 20,
    },
    {
        "id": "boletin_oficial",
        "nombre": "Boletín Oficial",
        "tipo": "rss",
        "url": "https://www.boletinoficial.gob.ar/rss/1/20",
        "categoria": "norma",
        "max_items": 30,
    },
]


# ── Helpers ───────────────────────────────────────────────────────────────────

def _parsear_fecha_rss(fecha_str: str | None) -> str | None:
    """Parsea fecha RSS (RFC 2822 o ISO) a ISO 8601 UTC. Devuelve None si falla."""
    if not fecha_str:
        return None
    # Intentar RFC 2822 (formato feedparser/email)
    try:
        dt = parsedate_to_datetime(fecha_str)
        return dt.astimezone(timezone.utc).isoformat()
    except Exception:
        pass
    # Intentar ISO 8601 directo
    try:
        dt = datetime.fromisoformat(fecha_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    except Exception:
        return None


def _fetch_rss(url: str, max_items: int) -> list[dict]:
    """
    Descarga y parsea un feed RSS. Devuelve lista de items normalizados.
    Reintenta hasta SCRAPING_MAX_RETRIES veces con timeout por socket.
    """
    import socket
    import feedparser
    for intento in range(SCRAPING_MAX_RETRIES):
        try:
            _prev_timeout = socket.getdefaulttimeout()
            socket.setdefaulttimeout(SCRAPING_REQUEST_TIMEOUT_S)
            try:
                feed = feedparser.parse(url)
            finally:
                socket.setdefaulttimeout(_prev_timeout)
            if feed.bozo and not feed.entries:
                raise ValueError(f"Feed inválido: {feed.bozo_exception}")
            return feed.entries[:max_items]
        except Exception as e:
            logger.warning(f"[official_docs] intento {intento + 1} fallido para {url}: {e}")
            if intento < SCRAPING_MAX_RETRIES - 1:
                time.sleep(SCRAPING_RETRY_DELAY_S)
    return []


def _normalizar_texto(texto: str | None, max_chars: int = 2000) -> str:
    """Limpia y trunca texto HTML/crudo."""
    if not texto:
        return ""
    try:
        from bs4 import BeautifulSoup
        texto = BeautifulSoup(texto, "html.parser").get_text(" ", strip=True)
    except Exception:
        pass
    return texto[:max_chars]


# ── Funciones públicas ────────────────────────────────────────────────────────

def scrapear_fuente(fuente: dict) -> list[dict]:
    """
    Scrapea una fuente oficial y devuelve los docs normalizados.

    Cada doc tiene: fuente, titulo, url, contenido, publicado, categoria.
    """
    logger.info(f"[official_docs] scrapeando {fuente['nombre']} ({fuente['url']})")
    entries = _fetch_rss(fuente["url"], fuente.get("max_items", 20))

    docs = []
    for entry in entries:
        url = entry.get("link") or entry.get("id") or ""
        if not url:
            continue

        titulo = _normalizar_texto(entry.get("title", ""), max_chars=300)
        contenido = _normalizar_texto(
            entry.get("summary") or entry.get("content", [{}])[0].get("value", ""),
            max_chars=2000,
        )
        fecha_raw = entry.get("published") or entry.get("updated") or entry.get("dc_date")
        publicado = _parsear_fecha_rss(fecha_raw)

        docs.append({
            "fuente": fuente["id"],
            "titulo": titulo,
            "url": url,
            "contenido": contenido,
            "publicado": publicado,
            "categoria": fuente["categoria"],
        })

    logger.info(f"[official_docs] {fuente['nombre']}: {len(docs)} docs obtenidos")
    return docs


def scrapear_todos() -> list[dict]:
    """
    Scrapea todas las fuentes oficiales configuradas.
    Devuelve lista de todos los docs normalizados.
    """
    todos = []
    for fuente in FUENTES:
        try:
            docs = scrapear_fuente(fuente)
            todos.extend(docs)
        except Exception as e:
            logger.error(f"[official_docs] error en {fuente['nombre']}: {e}")
    logger.info(f"[official_docs] total: {len(todos)} docs de {len(FUENTES)} fuentes")
    return todos


def guardar_en_supabase(docs: list[dict]) -> int:
    """
    Guarda documentos oficiales en la tabla 'official_docs' de Supabase.
    Usa upsert para evitar duplicados por URL.
    Devuelve la cantidad de docs guardados.
    """
    if not docs or not SUPABASE_URL or not SUPABASE_KEY:
        return 0

    docs_validos = [d for d in docs if d.get("url")]
    if not docs_validos:
        return 0

    try:
        from supabase import create_client
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        client.table("official_docs").upsert(docs_validos, on_conflict="url").execute()
        logger.info(f"[official_docs] {len(docs_validos)} docs guardados en Supabase")
        return len(docs_validos)
    except Exception as e:
        logger.error(f"[official_docs] error guardando en Supabase: {e}")
        return 0


def scrapear_y_guardar() -> int:
    """Convenience: scrapea todas las fuentes y guarda en Supabase."""
    docs = scrapear_todos()
    return guardar_en_supabase(docs)
