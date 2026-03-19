"""
sentiment.py — Análisis de sentimiento via HuggingFace Inference API.

Usa el modelo distilbert-base-multilingual-cased-sentiments-student,
entrenado para textos en español (y otros idiomas). Corre en la nube,
sin modelos locales.

Salida por texto: {"label": "positive"|"negative"|"neutral", "score": float}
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
    HF_API_URL_SENTIMENT,
    HF_BATCH_SIZE,
    HF_RETRY_DELAY,
    HF_RATELIMIT_DELAY,
    SCRAPING_MAX_RETRIES,
    SUPABASE_URL,
    SUPABASE_KEY,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)
from processing.sanitizer import limpiar_texto_para_nlp

logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("sentiment")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))

# Etiqueta vacía que se devuelve cuando un texto falla
_VACIO: dict = {"label": "neutral", "score": 0.0}


def _headers() -> dict:
    """Construye los headers HTTP para la API de HuggingFace."""
    headers = {"Content-Type": "application/json"}
    if HUGGINGFACE_API_KEY:
        headers["Authorization"] = f"Bearer {HUGGINGFACE_API_KEY}"
    return headers


def _fetch_sentiment_batch(textos: list[str]) -> list[dict]:
    """
    Envía un batch de textos a HuggingFace y devuelve el sentimiento de cada uno.

    Maneja reintentos ante 503 (modelo cargando) y 429 (rate limit).
    Devuelve lista de dicts vacíos si todos los intentos fallan.
    """
    payload = {"inputs": textos, "options": {"wait_for_model": True}}

    for intento in range(1, SCRAPING_MAX_RETRIES + 1):
        try:
            resp = requests.post(
                HF_API_URL_SENTIMENT,
                headers=_headers(),
                json=payload,
                timeout=60,
            )

            if resp.status_code == 200:
                raw = resp.json()
                resultados = []
                for item in raw:
                    # La API devuelve lista de candidatos por texto — tomamos el mayor score
                    if isinstance(item, list):
                        mejor = max(item, key=lambda x: x.get("score", 0))
                        resultados.append({
                            "label": mejor.get("label", "neutral").lower(),
                            "score": round(mejor.get("score", 0.0), 4),
                        })
                    else:
                        resultados.append(_VACIO.copy())
                return resultados

            elif resp.status_code == 503:
                logger.warning(
                    f"[sentiment] 503 modelo cargando (intento {intento}/"
                    f"{SCRAPING_MAX_RETRIES}) — esperando {HF_RETRY_DELAY}s"
                )
                time.sleep(HF_RETRY_DELAY)

            elif resp.status_code == 429:
                logger.warning(f"[sentiment] 429 rate limit — esperando {HF_RATELIMIT_DELAY}s")
                time.sleep(HF_RATELIMIT_DELAY)

            else:
                logger.error(f"[sentiment] error {resp.status_code}: {resp.text[:200]}")
                return [_VACIO.copy() for _ in textos]

        except requests.exceptions.Timeout:
            logger.warning(f"[sentiment] timeout en intento {intento}/{SCRAPING_MAX_RETRIES}")
            if intento < SCRAPING_MAX_RETRIES:
                time.sleep(HF_RETRY_DELAY)
        except Exception as e:
            logger.error(f"[sentiment] error inesperado: {e}")
            return [_VACIO.copy() for _ in textos]

    return [_VACIO.copy() for _ in textos]


def analyze_sentiment(texts: list[str]) -> list[dict]:
    """
    Analiza el sentimiento de una lista de textos.

    Procesa en batches de HF_BATCH_SIZE. Textos vacíos devuelven neutral/0.0.

    Parámetros:
        texts: lista de strings a analizar

    Devuelve:
        Lista de dicts {"label": str, "score": float} en el mismo orden que la entrada.
    """
    if not texts:
        return []

    resultados: list[dict] = []

    for i in range(0, len(texts), HF_BATCH_SIZE):
        batch = texts[i: i + HF_BATCH_SIZE]
        textos_validos_idx = [j for j, t in enumerate(batch) if t and t.strip()]
        textos_validos = [batch[j] for j in textos_validos_idx]

        batch_resultado = [_VACIO.copy() for _ in batch]

        if textos_validos:
            sentimientos = _fetch_sentiment_batch(textos_validos)
            for pos, sent in zip(textos_validos_idx, sentimientos):
                batch_resultado[pos] = sent

        resultados.extend(batch_resultado)
        logger.info(
            f"[sentiment] batch {i // HF_BATCH_SIZE + 1}: "
            f"{len(textos_validos)} textos analizados"
        )

    return resultados


def get_actor_sentiment_summary(actor_id: str) -> dict:
    """
    Calcula el resumen de sentimiento para un actor a partir de sus posts en Supabase.

    Lee los posts del actor, analiza el sentimiento de cada título+resumen,
    y agrega los resultados en porcentajes.

    Parámetros:
        actor_id: ID del actor en seed_actors.json

    Devuelve:
        Dict con claves: positivo (%), negativo (%), neutral (%), total_analizado (int).
        Si no hay posts devuelve todos en 0.
    """
    vacio = {"positivo": 0.0, "negativo": 0.0, "neutral": 0.0, "total_analizado": 0}

    if not SUPABASE_URL or not SUPABASE_KEY:
        logger.warning("[sentiment] Supabase no configurado — sin datos para analizar")
        return vacio

    try:
        client = create_client(SUPABASE_URL, SUPABASE_KEY)

        resp = (
            client.table("posts")
            .select("titulo, resumen")
            .eq("actor_id", actor_id)
            .limit(200)
            .execute()
        )
        posts = resp.data or []
    except Exception as e:
        logger.error(f"[sentiment] error leyendo posts de Supabase para {actor_id}: {e}")
        return vacio

    if not posts:
        logger.info(f"[sentiment] {actor_id}: sin posts en Supabase")
        return vacio

    # Combinar título + resumen, normalizar y detectar injection
    textos = [
        limpiar_texto_para_nlp(
            f"{p.get('titulo', '')} {p.get('resumen', '')}".strip(),
            actor_id=actor_id,
        )
        for p in posts
    ]
    textos = [t for t in textos if t]  # descartar los que quedaron vacíos

    sentimientos = analyze_sentiment(textos)

    conteo = {"positive": 0, "negative": 0, "neutral": 0}
    for s in sentimientos:
        label = s.get("label", "neutral")
        if label in conteo:
            conteo[label] += 1
        else:
            conteo["neutral"] += 1

    total = len(sentimientos)
    resumen = {
        "positivo": round(conteo["positive"] / total * 100, 1),
        "negativo": round(conteo["negative"] / total * 100, 1),
        "neutral":  round(conteo["neutral"]  / total * 100, 1),
        "total_analizado": total,
    }

    logger.info(
        f"[sentiment] {actor_id}: {total} posts analizados — "
        f"pos={resumen['positivo']}% neg={resumen['negativo']}% neu={resumen['neutral']}%"
    )
    return resumen
