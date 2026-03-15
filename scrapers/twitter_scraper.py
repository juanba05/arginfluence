"""
twitter_scraper.py — Scraper de Twitter/X con fallback automático a RSS.

Orden de intentos por actor:
  1. twscrape (requiere cuentas configuradas en TWSCRAPE_ACCOUNTS)
  2. RSS propio del actor (si tiene campo 'rss')
  3. RSS del medio principal del actor (si tiene campo 'medio_principal')
  4. Falla silenciosa — se loguea y se continúa

El fallback es completamente automático; el usuario nunca necesita intervenir.
Nunca se llama solo — siempre desde botón manual o run_pipeline.py.
"""

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import os

from config import (
    SEED_ACTORS_PATH,
    TWITTER_MAX_TWEETS,
    SCRAPING_MAX_RETRIES,
    SCRAPING_RETRY_DELAY_S,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("twitter_scraper")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))

# ── Tipos ─────────────────────────────────────────────────────────────────────
ItemTwitter = dict[str, Any]


# ── Helpers internos ──────────────────────────────────────────────────────────

def _cargar_todos_los_actores() -> list[dict]:
    """Carga y devuelve todos los actores de seed_actors.json."""
    with open(SEED_ACTORS_PATH, encoding="utf-8") as f:
        return json.load(f)["actors"]


def _parsear_cuentas_twscrape() -> list[tuple[str, str, str, str]]:
    """
    Parsea TWSCRAPE_ACCOUNTS del .env al formato que twscrape necesita.

    Formato esperado en .env:
        TWSCRAPE_ACCOUNTS=usuario1:password1:email1:email_pass1,usuario2:...

    Devuelve lista de tuplas (username, password, email, email_password).
    Devuelve lista vacía si no hay cuentas configuradas o el formato es inválido.
    """
    raw = os.getenv("TWSCRAPE_ACCOUNTS", "")
    if not raw:
        return []

    cuentas = []
    for entrada in raw.split(","):
        partes = entrada.strip().split(":")
        if len(partes) == 4:
            cuentas.append(tuple(partes))
        else:
            logger.warning(
                f"[twitter_scraper] cuenta mal formateada ignorada: '{entrada.strip()}' "
                f"(formato esperado: usuario:password:email:email_password)"
            )
    return cuentas


async def _inicializar_api():
    """
    Inicializa y devuelve una instancia de twscrape.API con las cuentas del .env.

    Devuelve None si no hay cuentas configuradas o todas fallan al autenticarse.
    """
    try:
        import twscrape
    except ImportError:
        logger.error("[twitter_scraper] twscrape no instalado")
        return None

    cuentas = _parsear_cuentas_twscrape()
    if not cuentas:
        logger.info("[twitter_scraper] sin cuentas twscrape configuradas — usando fallback RSS")
        return None

    api = twscrape.API()
    for username, password, email, email_password in cuentas:
        try:
            await api.pool.add_account(username, password, email, email_password)
        except Exception as e:
            logger.warning(f"[twitter_scraper] no se pudo agregar cuenta {username}: {e}")

    try:
        await api.pool.login_all()
    except Exception as e:
        logger.warning(f"[twitter_scraper] error al autenticar cuentas: {e}")

    return api


async def _fetch_tweets_async(api, handle: str) -> list[ItemTwitter]:
    """
    Descarga tweets de un handle usando twscrape (async).

    Devuelve lista de items normalizados. Devuelve lista vacía si falla.
    """
    try:
        import twscrape
    except ImportError:
        return []

    handle_limpio = handle.lstrip("@")
    ahora = datetime.now(timezone.utc).isoformat()
    items = []

    for intento in range(1, SCRAPING_MAX_RETRIES + 1):
        try:
            user = await api.user_by_login(handle_limpio)
            if not user:
                logger.warning(f"[twitter_scraper] usuario no encontrado: {handle_limpio}")
                return []

            async for tweet in api.user_tweets(user.id, limit=TWITTER_MAX_TWEETS):
                items.append({
                    "titulo": tweet.rawContent[:280],
                    "url": f"https://x.com/{handle_limpio}/status/{tweet.id}",
                    "publicado": tweet.date.isoformat() if tweet.date else ahora,
                    "resumen": "",
                    "fuente": "twitter",
                    "scrapeado_en": ahora,
                })
            return items

        except Exception as e:
            logger.warning(
                f"[twitter_scraper] intento {intento}/{SCRAPING_MAX_RETRIES} "
                f"fallido para @{handle_limpio}: {e}"
            )
            if intento < SCRAPING_MAX_RETRIES:
                await asyncio.sleep(SCRAPING_RETRY_DELAY_S)

    return []


def _fallback_rss(actor: dict) -> list[ItemTwitter]:
    """
    Fallback RSS para cuando twscrape no está disponible o falla.

    Intenta en orden:
      1. RSS propio del actor (campo 'rss')
      2. RSS del medio_principal del actor (busca en seed_actors.json por nombre)

    Devuelve items normalizados con fuente='rss_fallback'.
    """
    from scrapers.rss_scraper import fetch_feed, parsear_items

    actor_id = actor["id"]

    # Opción 1: RSS propio
    url_rss = actor.get("rss")

    # Opción 2: RSS del medio_principal
    if not url_rss and actor.get("medio_principal"):
        todos = _cargar_todos_los_actores()
        medio_nombre = actor["medio_principal"].split("/")[0].strip()
        medio = next(
            (a for a in todos if a.get("categoria") == "medio"
             and medio_nombre.lower() in a["nombre"].lower()
             and a.get("rss")),
            None
        )
        if medio:
            url_rss = medio["rss"]
            logger.info(
                f"[twitter_scraper] {actor_id}: usando RSS de '{medio['nombre']}' como fallback"
            )

    if not url_rss:
        logger.warning(f"[twitter_scraper] {actor_id}: sin RSS disponible para fallback")
        return []

    feed = fetch_feed(url_rss)
    if not feed:
        return []

    items = parsear_items(feed, actor_id)
    # Marcar como fallback para trazabilidad
    for item in items:
        item["fuente"] = "rss_fallback"

    logger.info(f"[twitter_scraper] {actor_id}: fallback RSS devolvió {len(items)} items")
    return items


# ── Funciones públicas ────────────────────────────────────────────────────────

def scrapear_actor(actor_id: str) -> list[ItemTwitter]:
    """
    Scrape Twitter de un actor con fallback automático a RSS.

    Intenta twscrape primero. Si falla o no hay cuentas configuradas,
    cae automáticamente al RSS del actor o de su medio principal.
    """
    todos = _cargar_todos_los_actores()
    actor = next((a for a in todos if a["id"] == actor_id and a.get("activo")), None)

    if not actor:
        logger.warning(f"[twitter_scraper] actor '{actor_id}' no encontrado o inactivo")
        return []

    handle = actor.get("twitter", "")
    if not handle:
        logger.warning(f"[twitter_scraper] {actor_id}: sin handle de Twitter definido")
        return _fallback_rss(actor)

    # Intentar twscrape
    items = asyncio.run(_intentar_twscrape(actor, handle))
    if items:
        logger.info(f"[twitter_scraper] {actor_id}: {len(items)} tweets recolectados via twscrape")
        return items

    # Fallback RSS
    logger.info(f"[twitter_scraper] {actor_id}: twscrape sin resultados, activando fallback RSS")
    return _fallback_rss(actor)


async def _intentar_twscrape(actor: dict, handle: str) -> list[ItemTwitter]:
    """Intenta el scrape via twscrape. Devuelve lista vacía si falla o sin cuentas."""
    api = await _inicializar_api()
    if api is None:
        return []

    actor_id = actor["id"]
    items = await _fetch_tweets_async(api, handle)

    # Agregar actor_id a cada item
    for item in items:
        item["actor_id"] = actor_id

    return items


def scrapear_todos() -> list[ItemTwitter]:
    """
    Scrape Twitter de todos los actores activos con handle definido.

    Usa twscrape con fallback automático a RSS por actor.
    Nunca lanza excepción — errores se loguean y se continúa con el siguiente.
    """
    todos = _cargar_todos_los_actores()
    activos = [a for a in todos if a.get("activo") and a.get("twitter")]

    logger.info(f"[twitter_scraper] iniciando scrape de {len(activos)} actores")

    todos_los_items: list[ItemTwitter] = []
    for actor in activos:
        try:
            items = scrapear_actor(actor["id"])
            todos_los_items.extend(items)
        except Exception as e:
            logger.error(f"[twitter_scraper] {actor['id']}: error inesperado: {e}")

    logger.info(
        f"[twitter_scraper] scraping completo — "
        f"{len(activos)} actores, {len(todos_los_items)} items totales"
    )
    return todos_los_items
