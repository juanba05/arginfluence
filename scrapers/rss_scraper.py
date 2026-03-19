"""
rss_scraper.py — Scraper de feeds RSS para actores con fuente RSS definida.

Lee seed_actors.json, filtra actores con campo 'rss' no nulo,
descarga y parsea cada feed, y devuelve una lista de items normalizados.

Retries automáticos ante fallas de red (WiFi inestable).
Nunca se llama solo — siempre desde un botón manual o run_pipeline.py.
"""

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import feedparser

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import (
    SEED_ACTORS_PATH,
    RSS_MAX_ITEMS,
    SCRAPING_MAX_RETRIES,
    SCRAPING_RETRY_DELAY_S,
    SCRAPING_REQUEST_TIMEOUT_S,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)
from processing.sanitizer import url_es_segura

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("rss_scraper")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))


# ── Tipos ─────────────────────────────────────────────────────────────────────
ItemRSS = dict[str, Any]


# ── Funciones públicas ────────────────────────────────────────────────────────

def cargar_actores_con_rss() -> list[dict]:
    """Carga seed_actors.json y devuelve solo los actores con RSS definido y activos."""
    with open(SEED_ACTORS_PATH, encoding="utf-8") as f:
        data = json.load(f)

    actores = [
        a for a in data["actors"]
        if a.get("activo") and a.get("rss")
    ]
    logger.info(f"[rss_scraper] {len(actores)} actores con RSS encontrados")
    return actores


def fetch_feed(url: str) -> feedparser.FeedParserDict | None:
    """
    Descarga y parsea un feed RSS con reintentos automáticos.

    Valida la URL contra SSRF antes de hacer el request.
    Intenta hasta SCRAPING_MAX_RETRIES veces con SCRAPING_RETRY_DELAY_S segundos
    de espera entre intentos. Devuelve None si todos los intentos fallan.
    """
    if not url_es_segura(url):
        logger.error(f"[rss_scraper] URL bloqueada por validación de seguridad: {url}")
        return None

    for intento in range(1, SCRAPING_MAX_RETRIES + 1):
        try:
            import socket as _socket
            _prev = _socket.getdefaulttimeout()
            _socket.setdefaulttimeout(SCRAPING_REQUEST_TIMEOUT_S)
            try:
                feed = feedparser.parse(
                    url,
                    request_headers={"User-Agent": "ArgInfluence/1.0 (research)"},
                )
            finally:
                _socket.setdefaulttimeout(_prev)
            # feedparser no lanza excepción ante errores HTTP, los expone en .status
            if feed.bozo and not feed.entries:
                raise ValueError(f"Feed malformado o vacío: {feed.bozo_exception}")
            return feed
        except Exception as e:
            logger.warning(
                f"[rss_scraper] intento {intento}/{SCRAPING_MAX_RETRIES} "
                f"falló para {url}: {e}"
            )
            if intento < SCRAPING_MAX_RETRIES:
                time.sleep(SCRAPING_RETRY_DELAY_S)

    logger.error(f"[rss_scraper] todos los reintentos fallaron para {url}")
    return None


def normalizar_fecha(entry: feedparser.FeedParserDict) -> str:
    """
    Extrae y normaliza la fecha de publicación de una entrada RSS a ISO 8601 UTC.

    Usa published_parsed si está disponible, updated_parsed como fallback,
    o la fecha/hora actual si no hay ninguna.
    """
    struct = entry.get("published_parsed") or entry.get("updated_parsed")
    if struct:
        try:
            dt = datetime(*struct[:6], tzinfo=timezone.utc)
            return dt.isoformat()
        except Exception:
            pass
    return datetime.now(timezone.utc).isoformat()


def parsear_items(feed: feedparser.FeedParserDict, actor_id: str) -> list[ItemRSS]:
    """
    Convierte las entradas de un feed parseado en items normalizados.

    Cada item incluye: actor_id, titulo, url, publicado, resumen, fuente, scrapeado_en.
    Limita a RSS_MAX_ITEMS items por feed para controlar uso de memoria.
    """
    ahora = datetime.now(timezone.utc).isoformat()
    items = []

    for entry in feed.entries[:RSS_MAX_ITEMS]:
        titulo = entry.get("title", "").strip()
        url = entry.get("link", "").strip()

        if not titulo or not url:
            continue

        # Resumen: preferir 'summary', fallback a 'content'
        resumen = entry.get("summary", "")
        if not resumen and entry.get("content"):
            resumen = entry["content"][0].get("value", "")
        # Limpiar HTML básico del resumen (feedparser a veces lo deja)
        resumen = resumen.strip()[:1000]  # máximo 1000 chars

        items.append({
            "actor_id": actor_id,
            "titulo": titulo,
            "url": url,
            "publicado": normalizar_fecha(entry),
            "resumen": resumen,
            "fuente": "rss",
            "scrapeado_en": ahora,
        })

    return items


def scrapear_todos() -> list[ItemRSS]:
    """
    Punto de entrada principal. Scrape todos los actores con RSS definido.

    Itera actor por actor, loguea resultados, y devuelve todos los items
    como una lista plana. Nunca lanza excepción — errores se loguean y se continúa.
    """
    actores = cargar_actores_con_rss()
    todos_los_items: list[ItemRSS] = []

    for actor in actores:
        actor_id = actor["id"]
        nombre = actor["nombre"]
        url_rss = actor["rss"]

        logger.info(f"[rss_scraper] scrapeando {nombre} ({actor_id}) — {url_rss}")

        feed = fetch_feed(url_rss)
        if feed is None:
            logger.error(f"[rss_scraper] {actor_id}: feed no disponible, saltando")
            continue

        items = parsear_items(feed, actor_id)
        todos_los_items.extend(items)
        logger.info(f"[rss_scraper] {actor_id}: {len(items)} items recolectados")

    logger.info(
        f"[rss_scraper] scraping completo — "
        f"{len(actores)} actores, {len(todos_los_items)} items totales"
    )
    return todos_los_items


def scrapear_actor(actor_id: str) -> list[ItemRSS]:
    """
    Scrape de un único actor por su ID. Útil para pruebas o actualizaciones parciales.

    Devuelve lista vacía si el actor no existe, no tiene RSS, o el feed falla.
    """
    with open(SEED_ACTORS_PATH, encoding="utf-8") as f:
        data = json.load(f)

    actor = next(
        (a for a in data["actors"] if a["id"] == actor_id and a.get("rss")),
        None
    )
    if not actor:
        logger.warning(f"[rss_scraper] actor '{actor_id}' no encontrado o sin RSS")
        return []

    feed = fetch_feed(actor["rss"])
    if feed is None:
        return []

    items = parsear_items(feed, actor_id)
    logger.info(f"[rss_scraper] {actor_id}: {len(items)} items recolectados")
    return items
