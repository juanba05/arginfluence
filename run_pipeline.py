"""
run_pipeline.py — Orquestador del pipeline completo de ArgInfluence.

Ejecuta todas las etapas en orden. Si una etapa falla, loguea el error
y continúa con la siguiente — nunca aborta el pipeline completo.

Llamado por: dashboard/app.py (botón "Actualizar y Analizar")
Nunca llamado automáticamente — solo trigger manual.

Etapas:
  1.  RSS scraping
  1.5 Documentos oficiales (Casa Rosada, Min. Economía, Boletín Oficial)
  2.  Twitter scraping (con fallback automático)
  3.  Detección de actores emergentes
  4.  Embeddings (HuggingFace API)
  5.  Análisis de sentimiento
  6.  Detección de temas
  7.  Cálculo de PageRank
  7.5 Detección de sincronización temática
  8.  Construcción del grafo
  9.  Exportación a HTML

Cada run se registra en la tabla Supabase 'pipeline_runs'.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Callable

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    SUPABASE_URL,
    SUPABASE_KEY,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)

logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("pipeline")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))

# Tipo del callback de progreso: (etapa, paso_actual, total_pasos) -> None
ProgressCallback = Callable[[str, int, int], None]

ETAPAS = [
    "RSS scraping",
    "Documentos oficiales",
    "Twitter scraping",
    "Actores emergentes",
    "Embeddings",
    "Análisis de sentimiento",
    "Detección de temas",
    "PageRank",
    "Sincronización temática",
    "Construcción del grafo",
    "Exportación HTML",
]


def _guardar_posts(posts: list[dict]) -> int:
    """
    Guarda una lista de posts en Supabase (tabla posts).

    Usa upsert para evitar duplicados (constraint actor_id + url).
    Devuelve la cantidad de posts insertados/actualizados.
    """
    if not posts or not SUPABASE_URL or not SUPABASE_KEY:
        return 0
    try:
        from supabase import create_client
        client = create_client(SUPABASE_URL, SUPABASE_KEY)

        # Filtrar posts sin URL (no se puede hacer upsert sin el campo único)
        posts_validos = [p for p in posts if p.get("url")]
        if not posts_validos:
            return 0

        client.table("posts").upsert(posts_validos, on_conflict="actor_id,url").execute()
        return len(posts_validos)
    except Exception as e:
        logger.error(f"[pipeline] error guardando posts: {e}")
        return 0


def _leer_actor_ids_con_posts() -> list[str]:
    """Lee los actor_ids únicos que tienen posts en Supabase."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        return []
    try:
        from supabase import create_client
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        resp = client.table("posts").select("actor_id").execute()
        return list({row["actor_id"] for row in (resp.data or [])})
    except Exception as e:
        logger.error(f"[pipeline] error leyendo actor_ids: {e}")
        return []


def _contar_posts_total() -> int:
    """Cuenta el total de posts en Supabase."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        return 0
    try:
        from supabase import create_client
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        resp = client.table("posts").select("id", count="exact").execute()
        return resp.count or 0
    except Exception:
        return 0


def _iniciar_run_supabase() -> int | None:
    """Inserta un registro 'running' en pipeline_runs. Devuelve el id del run."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        return None
    try:
        from supabase import create_client
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        resp = client.table("pipeline_runs").insert({
            "started_at": datetime.now(timezone.utc).isoformat(),
            "estado": "running",
        }).execute()
        return (resp.data or [{}])[0].get("id")
    except Exception as e:
        logger.warning(f"[pipeline] no se pudo registrar inicio en pipeline_runs: {e}")
        return None


def _finalizar_run_supabase(
    run_id: int | None,
    resultados: dict[str, bool],
    total_posts: int,
    actores_con_posts: int,
    twitter_tiene_datos: bool,
) -> None:
    """Actualiza el registro del run con el resultado final."""
    if not run_id or not SUPABASE_URL or not SUPABASE_KEY:
        return
    try:
        from supabase import create_client
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        exitosas = sum(1 for ok in resultados.values() if ok)
        client.table("pipeline_runs").update({
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "estado": "completado" if exitosas == len(resultados) else "parcial",
            "etapas_ok": exitosas,
            "etapas_total": len(resultados),
            "etapas_detalle": json.dumps({k: v for k, v in resultados.items()}),
            "total_posts": total_posts,
            "actores_con_posts": actores_con_posts,
            "twitter_tiene_datos": twitter_tiene_datos,
        }).eq("id", run_id).execute()
    except Exception as e:
        logger.warning(f"[pipeline] no se pudo registrar fin en pipeline_runs: {e}")


def run(progress_callback: ProgressCallback | None = None) -> dict[str, bool]:
    """
    Ejecuta el pipeline completo de ArgInfluence.

    Parámetros:
        progress_callback: función opcional (etapa, paso, total) para actualizar UI

    Devuelve:
        Dict {nombre_etapa: bool} indicando qué etapas tuvieron éxito.
    """
    total = len(ETAPAS)
    resultados: dict[str, bool] = {e: False for e in ETAPAS}
    run_id = _iniciar_run_supabase()

    def _notificar(idx: int, nombre: str) -> None:
        logger.info(f"[pipeline] ── ETAPA {idx + 1}/{total}: {nombre} ──")
        if progress_callback:
            progress_callback(nombre, idx + 1, total)

    # ── 1. RSS scraping ───────────────────────────────────────────────────────
    etapa = "RSS scraping"
    _notificar(0, etapa)
    try:
        from scrapers.rss_scraper import scrapear_todos
        posts_rss = scrapear_todos()
        guardados = _guardar_posts(posts_rss)
        logger.info(f"[pipeline] RSS: {len(posts_rss)} items, {guardados} guardados")
        resultados[etapa] = True
    except Exception as e:
        logger.error(f"[pipeline] {etapa} falló: {e}")

    # ── 1.5. Documentos oficiales ─────────────────────────────────────────────
    etapa = "Documentos oficiales"
    _notificar(1, etapa)
    try:
        from scrapers.official_docs_scraper import scrapear_y_guardar
        guardados = scrapear_y_guardar()
        logger.info(f"[pipeline] docs oficiales: {guardados} guardados")
        resultados[etapa] = True
    except Exception as e:
        logger.error(f"[pipeline] {etapa} falló: {e}")

    # ── 2. Twitter scraping ───────────────────────────────────────────────────
    etapa = "Twitter scraping"
    _notificar(2, etapa)
    try:
        from scrapers.twitter_scraper import scrapear_todos as tw_todos
        posts_tw = tw_todos()
        guardados = _guardar_posts(posts_tw)
        logger.info(f"[pipeline] Twitter: {len(posts_tw)} items, {guardados} guardados")
        resultados[etapa] = True
    except Exception as e:
        logger.error(f"[pipeline] {etapa} falló: {e}")

    # ── 3. Actores emergentes ─────────────────────────────────────────────────
    etapa = "Actores emergentes"
    _notificar(3, etapa)
    try:
        from processing.emerging_actors import get_emerging_actors
        emergentes = get_emerging_actors(min_mentions=3)
        logger.info(f"[pipeline] emergentes detectados: {len(emergentes)}")
        resultados[etapa] = True
    except Exception as e:
        logger.error(f"[pipeline] {etapa} falló: {e}")

    # ── 4. Embeddings ─────────────────────────────────────────────────────────
    etapa = "Embeddings"
    _notificar(4, etapa)
    try:
        from processing.embeddings import get_embeddings
        from supabase import create_client

        if SUPABASE_URL and SUPABASE_KEY:
            client = create_client(SUPABASE_URL, SUPABASE_KEY)
            resp = client.table("posts").select("id, titulo, resumen").execute()
            posts = resp.data or []
            textos = [
                f"{p.get('titulo', '')} {p.get('resumen', '')}".strip()
                for p in posts
            ]
            if textos:
                embeddings = get_embeddings(textos)
                logger.info(f"[pipeline] embeddings: {sum(1 for e in embeddings if e)}/{len(textos)} generados")
        resultados[etapa] = True
    except Exception as e:
        logger.error(f"[pipeline] {etapa} falló: {e}")

    # ── 5. Análisis de sentimiento ────────────────────────────────────────────
    etapa = "Análisis de sentimiento"
    _notificar(5, etapa)
    try:
        from processing.sentiment import get_actor_sentiment_summary
        actor_ids = _leer_actor_ids_con_posts()
        for actor_id in actor_ids[:10]:  # límite conservador para free tier
            get_actor_sentiment_summary(actor_id)
        logger.info(f"[pipeline] sentimiento calculado para {min(len(actor_ids), 10)} actores")
        resultados[etapa] = True
    except Exception as e:
        logger.error(f"[pipeline] {etapa} falló: {e}")

    # ── 6. Detección de temas ─────────────────────────────────────────────────
    etapa = "Detección de temas"
    _notificar(6, etapa)
    try:
        from processing.topic_detection import get_actor_topics
        actor_ids = _leer_actor_ids_con_posts()
        for actor_id in actor_ids:
            get_actor_topics(actor_id, top_n=5)
        logger.info(f"[pipeline] temas detectados para {len(actor_ids)} actores")
        resultados[etapa] = True
    except Exception as e:
        logger.error(f"[pipeline] {etapa} falló: {e}")

    # ── 7. PageRank ───────────────────────────────────────────────────────────
    etapa = "PageRank"
    _notificar(7, etapa)
    try:
        from processing.influence_scorer import calculate_pagerank
        scores = calculate_pagerank()
        logger.info(f"[pipeline] PageRank calculado para {len(scores)} actores")
        resultados[etapa] = True
    except Exception as e:
        logger.error(f"[pipeline] {etapa} falló: {e}")

    # ── 7.5. Sincronización temática ──────────────────────────────────────────
    etapa = "Sincronización temática"
    _notificar(8, etapa)
    try:
        from processing.synchrony_detector import detect_synchrony, guardar_en_supabase
        resultados_sync = detect_synchrony(time_window_hours=6, dias=90)
        guardar_en_supabase(resultados_sync)
        significativos = sum(1 for r in resultados_sync if r["es_significativo"])
        logger.info(f"[pipeline] sincronización: {len(resultados_sync)} pares, {significativos} significativos")
        resultados[etapa] = True
    except Exception as e:
        logger.error(f"[pipeline] {etapa} falló: {e}")

    # ── 8. Construcción del grafo ─────────────────────────────────────────────
    etapa = "Construcción del grafo"
    _notificar(9, etapa)
    try:
        from graph.build_graph import build_influence_graph
        G = build_influence_graph()
        # Guardar el grafo en session para usarlo en el paso siguiente
        _grafo_actual = G
        logger.info(f"[pipeline] grafo: {G.number_of_nodes()} nodos, {G.number_of_edges()} aristas")
        resultados[etapa] = True
    except Exception as e:
        logger.error(f"[pipeline] {etapa} falló: {e}")
        _grafo_actual = None

    # ── 9. Exportación HTML ───────────────────────────────────────────────────
    etapa = "Exportación HTML"
    _notificar(10, etapa)
    try:
        from graph.export_viz import export_to_html
        if _grafo_actual is not None:
            html_path = export_to_html(_grafo_actual)
            logger.info(f"[pipeline] HTML exportado → {html_path}")
            resultados[etapa] = True
        else:
            logger.warning("[pipeline] sin grafo disponible para exportar")
    except Exception as e:
        logger.error(f"[pipeline] {etapa} falló: {e}")

    # ── Resumen final ─────────────────────────────────────────────────────────
    exitosas = sum(1 for ok in resultados.values() if ok)
    logger.info(f"[pipeline] COMPLETADO — {exitosas}/{total} etapas exitosas")
    for etapa_nombre, ok in resultados.items():
        status = "✅" if ok else "❌"
        logger.info(f"[pipeline]   {status} {etapa_nombre}")

    # Registrar resultado en Supabase
    actores_ids = _leer_actor_ids_con_posts()
    total_posts = _contar_posts_total()
    twitter_tiene_datos = resultados.get("Twitter scraping", False)
    _finalizar_run_supabase(run_id, resultados, total_posts, len(actores_ids), twitter_tiene_datos)

    return resultados


if __name__ == "__main__":
    resultados = run()
    print("\n── Resultado del pipeline ──")
    for etapa, ok in resultados.items():
        print(f"  {'✅' if ok else '❌'} {etapa}")
