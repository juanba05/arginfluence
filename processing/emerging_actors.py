"""
emerging_actors.py — Detección de actores emergentes no mapeados en seed_actors.json.

Lee todos los posts de Supabase, extrae @handles mencionados y filtra
los que NO están en seed_actors.json. Útil para descubrir figuras nuevas
que están ganando relevancia en el ecosistema político argentino.

El usuario decide manualmente si incorporarlos — nunca se agregan automáticamente.
"""

import json
import logging
import re
from collections import defaultdict

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import (
    SEED_ACTORS_PATH,
    SUPABASE_URL,
    SUPABASE_KEY,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)

logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("emerging_actors")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))


def _cargar_handles_conocidos() -> set[str]:
    """Devuelve el conjunto de handles Twitter conocidos (sin @, lowercase)."""
    with open(SEED_ACTORS_PATH, encoding="utf-8") as f:
        actores = json.load(f)["actors"]
    return {
        a["twitter"].lstrip("@").lower()
        for a in actores
        if a.get("twitter")
    }


def get_emerging_actors(min_mentions: int = 3) -> list[dict]:
    """
    Detecta handles mencionados en posts que no están en seed_actors.json.

    Lee todos los posts de Supabase, extrae @mentions de títulos y resúmenes,
    descarta los handles conocidos y devuelve un ranking de los más mencionados.

    Parámetros:
        min_mentions: mínimo de menciones para aparecer en el ranking (default: 3)

    Devuelve:
        Lista de dicts ordenada por menciones desc:
        [{"handle": str, "menciones": int, "mencionado_por": list[str]}]
        Lista vacía si no hay datos o Supabase no está configurado.
    """
    if not SUPABASE_URL or not SUPABASE_KEY:
        logger.warning("[emerging_actors] Supabase no configurado")
        return []

    try:
        from supabase import create_client
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        resp = client.table("posts").select("actor_id, titulo, resumen").execute()
        posts = resp.data or []
    except Exception as e:
        logger.error(f"[emerging_actors] error leyendo Supabase: {e}")
        return []

    if not posts:
        logger.info("[emerging_actors] sin posts en Supabase")
        return []

    handles_conocidos = _cargar_handles_conocidos()

    # Contar menciones y quiénes mencionan
    conteo: dict[str, int] = defaultdict(int)
    mencionado_por: dict[str, set] = defaultdict(set)

    for post in posts:
        texto = f"{post.get('titulo', '')} {post.get('resumen', '')}"
        handles_en_post = re.findall(r"@(\w+)", texto.lower())

        for handle in handles_en_post:
            if handle in handles_conocidos:
                continue  # ya está mapeado
            conteo[handle] += 1
            mencionado_por[handle].add(post.get("actor_id", "desconocido"))

    # Filtrar por mínimo de menciones y ordenar
    emergentes = [
        {
            "handle": f"@{handle}",
            "menciones": count,
            "mencionado_por": sorted(mencionado_por[handle]),
        }
        for handle, count in conteo.items()
        if count >= min_mentions
    ]
    emergentes.sort(key=lambda x: x["menciones"], reverse=True)

    logger.info(
        f"[emerging_actors] {len(emergentes)} actores emergentes "
        f"con >= {min_mentions} menciones (de {len(posts)} posts analizados)"
    )
    return emergentes
