"""
topic_detection.py — Detección de temas via HuggingFace zero-shot classification.

Usa el modelo facebook/bart-large-mnli para clasificar textos contra
una lista fija de temas candidatos (TOPIC_CANDIDATES en config.py).
No requiere entrenamiento previo — funciona con etiquetas en lenguaje natural.

Resultado por texto: {"tema": str, "score": float}
"""

import logging
import time

import requests
from supabase import create_client

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import (
    HUGGINGFACE_API_KEY,
    HF_API_URL_TOPICS,
    HF_RETRY_DELAY,
    HF_RATELIMIT_DELAY,
    SCRAPING_MAX_RETRIES,
    TOPIC_CANDIDATES,
    SUPABASE_URL,
    SUPABASE_KEY,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)
from processing.sanitizer import limpiar_texto_para_nlp

logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("topic_detection")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))


def _headers() -> dict:
    """Construye los headers HTTP para la API de HuggingFace."""
    headers = {"Content-Type": "application/json"}
    if HUGGINGFACE_API_KEY:
        headers["Authorization"] = f"Bearer {HUGGINGFACE_API_KEY}"
    return headers


def _classify_text(texto: str) -> dict:
    """
    Clasifica un texto contra los TOPIC_CANDIDATES usando zero-shot classification.

    Devuelve dict con listas paralelas 'labels' y 'scores', o dict vacío si falla.
    La API de bart-large-mnli procesa un texto a la vez (no soporta batches).
    """
    payload = {
        "inputs": texto,
        "parameters": {"candidate_labels": TOPIC_CANDIDATES},
        "options": {"wait_for_model": True},
    }

    for intento in range(1, SCRAPING_MAX_RETRIES + 1):
        try:
            resp = requests.post(
                HF_API_URL_TOPICS,
                headers=_headers(),
                json=payload,
                timeout=60,
            )

            if resp.status_code == 200:
                return resp.json()

            elif resp.status_code == 503:
                logger.warning(
                    f"[topic_detection] 503 modelo cargando (intento {intento}/"
                    f"{SCRAPING_MAX_RETRIES}) — esperando {HF_RETRY_DELAY}s"
                )
                time.sleep(HF_RETRY_DELAY)

            elif resp.status_code == 429:
                logger.warning(
                    f"[topic_detection] 429 rate limit — esperando {HF_RATELIMIT_DELAY}s"
                )
                time.sleep(HF_RATELIMIT_DELAY)

            else:
                logger.error(
                    f"[topic_detection] error {resp.status_code}: {resp.text[:200]}"
                )
                return {}

        except requests.exceptions.Timeout:
            logger.warning(
                f"[topic_detection] timeout en intento {intento}/{SCRAPING_MAX_RETRIES}"
            )
            if intento < SCRAPING_MAX_RETRIES:
                time.sleep(HF_RETRY_DELAY)
        except Exception as e:
            logger.error(f"[topic_detection] error inesperado: {e}")
            return {}

    return {}


MAX_RESUMEN_CHARS = 1800  # ~512 tokens en español; límite seguro para bart-large-mnli


def _construir_resumen_actor(posts: list[dict]) -> str:
    """
    Concatena los títulos y resúmenes de los posts de un actor en un único texto.

    Trunca al llegar a MAX_RESUMEN_CHARS para no superar el límite del modelo.
    Estrategia: 1 request por actor en vez de 1 request por post.
    """
    fragmentos = []
    total = 0
    for post in posts:
        fragmento = f"{post.get('titulo', '')}. {post.get('resumen', '')}".strip()
        if not fragmento or fragmento == ".":
            continue
        if total + len(fragmento) > MAX_RESUMEN_CHARS:
            # Agregar lo que cabe y parar
            restante = MAX_RESUMEN_CHARS - total
            if restante > 20:
                fragmentos.append(fragmento[:restante])
            break
        fragmentos.append(fragmento)
        total += len(fragmento)

    return " ".join(fragmentos)


def get_actor_topics(actor_id: str, top_n: int = 5) -> list[dict]:
    """
    Detecta los principales temas de un actor usando UNA sola request a HuggingFace.

    Estrategia optimizada para el free tier:
      - Concatena todos los posts del actor en un resumen de máx. 512 tokens
      - Hace 1 clasificación zero-shot sobre ese resumen (antes: 1 por post)
      - Costo: 65 requests por update completo (antes: hasta 3.250)

    Parámetros:
        actor_id: ID del actor en seed_actors.json
        top_n:    cuántos temas devolver (default: 5)

    Devuelve:
        Lista de dicts [{"tema": str, "score": float, "peso_relativo": float}]
        ordenada de mayor a menor score. Lista vacía si no hay datos.
    """
    if not SUPABASE_URL or not SUPABASE_KEY:
        logger.warning("[topic_detection] Supabase no configurado")
        return []

    try:
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        resp = (
            client.table("posts")
            .select("titulo, resumen")
            .eq("actor_id", actor_id)
            .limit(100)
            .execute()
        )
        posts = resp.data or []
    except Exception as e:
        logger.error(f"[topic_detection] error leyendo Supabase para {actor_id}: {e}")
        return []

    if not posts:
        logger.info(f"[topic_detection] {actor_id}: sin posts en Supabase")
        return []

    # Una sola request: resumen concatenado de todos los posts
    resumen = _construir_resumen_actor(posts)
    if not resumen:
        return []

    # Detección de prompt injection (logging) + normalización
    resumen = limpiar_texto_para_nlp(resumen, actor_id=actor_id)

    resultado = _classify_text(resumen)
    if not resultado:
        logger.warning(f"[topic_detection] {actor_id}: clasificación fallida")
        return []

    # El router HF puede devolver dos formatos:
    # - Nuevo: [{label, score}, ...]  (lista ordenada por score)
    # - Viejo: {labels: [...], scores: [...]}
    if isinstance(resultado, list):
        labels = [item["label"] for item in resultado]
        scores = [item["score"] for item in resultado]
    else:
        labels = resultado.get("labels", [])
        scores = resultado.get("scores", [])
    total_score = sum(scores) or 1.0

    top_temas = [
        {
            "tema": label,
            "score": round(score, 4),
            "peso_relativo": round(score / total_score * 100, 1),
        }
        for label, score in zip(labels[:top_n], scores[:top_n])
    ]

    logger.info(
        f"[topic_detection] {actor_id}: {len(posts)} posts → 1 request, "
        f"top tema: '{top_temas[0]['tema']}' ({top_temas[0]['peso_relativo']}%)"
    )
    return top_temas
