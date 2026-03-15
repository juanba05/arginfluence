"""
influence_scorer.py — Cálculo de influencia mediante PageRank sobre grafo de menciones.

Construye un grafo dirigido donde:
  - Nodos: actores (65 figuras públicas)
  - Aristas: menciones de un actor en posts de otro actor
  - Peso: cantidad de veces que actor A menciona a actor B

Calcula PageRank con NetworkX y guarda resultados en Supabase (tabla influence_scores).
No usa NLP — solo análisis de grafos sobre datos ya recolectados.
"""

import json
import logging
import re
from datetime import datetime, timezone

import networkx as nx

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import (
    SEED_ACTORS_PATH,
    IDEOLOGY_LABELS_PATH,
    GRAPH_PAGERANK_ALPHA,
    GRAPH_MIN_EDGE_WEIGHT,
    SUPABASE_URL,
    SUPABASE_KEY,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)

logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("influence_scorer")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))


# ── Helpers ───────────────────────────────────────────────────────────────────

def _cargar_actores() -> list[dict]:
    """Carga y devuelve la lista completa de actores desde seed_actors.json."""
    with open(SEED_ACTORS_PATH, encoding="utf-8") as f:
        return json.load(f)["actors"]


def _cargar_etiquetas() -> dict:
    """Carga ideology_labels.json y devuelve el dict de etiquetas por actor_id."""
    with open(IDEOLOGY_LABELS_PATH, encoding="utf-8") as f:
        return json.load(f)["labels"]


def _handles_a_ids(actores: list[dict]) -> dict[str, str]:
    """
    Construye un mapa de handle Twitter (sin @, lowercase) → actor_id.
    Permite detectar menciones en texto libre.
    """
    return {
        a["twitter"].lstrip("@").lower(): a["id"]
        for a in actores
        if a.get("twitter")
    }


def _extraer_menciones(texto: str, handle_map: dict[str, str]) -> list[str]:
    """
    Extrae actor_ids mencionados en un texto via @handles.

    Busca patrones @handle en el texto y los mapea a actor_ids conocidos.
    """
    handles = re.findall(r"@(\w+)", texto.lower())
    return [handle_map[h] for h in handles if h in handle_map]


def _leer_posts_supabase(cluster: str | None = None) -> list[dict]:
    """
    Lee posts de Supabase, opcionalmente filtrados por espectro ideológico.

    Parámetros:
        cluster: código de espectro ("ED", "CD", "C", "CI", "EI") o None para todos.

    Devuelve lista de dicts con actor_id, titulo, resumen.
    """
    if not SUPABASE_URL or not SUPABASE_KEY:
        return []

    from supabase import create_client
    client = create_client(SUPABASE_URL, SUPABASE_KEY)

    if cluster:
        etiquetas = _cargar_etiquetas()
        ids_en_cluster = [
            aid for aid, info in etiquetas.items()
            if info.get("espectro") == cluster
        ]
        if not ids_en_cluster:
            logger.warning(f"[influence_scorer] cluster '{cluster}' sin actores conocidos")
            return []

        # Supabase no soporta IN directamente en el cliente Python con lista grande,
        # lo hacemos en lotes y concatenamos
        todos = []
        for actor_id in ids_en_cluster:
            resp = (
                client.table("posts")
                .select("actor_id, titulo, resumen")
                .eq("actor_id", actor_id)
                .execute()
            )
            todos.extend(resp.data or [])
        return todos
    else:
        resp = client.table("posts").select("actor_id, titulo, resumen").execute()
        return resp.data or []


def _construir_grafo(posts: list[dict], actores: list[dict]) -> nx.DiGraph:
    """
    Construye un grafo dirigido de influencia a partir de los posts recolectados.

    Arista A → B significa que el actor A mencionó al actor B en sus posts.
    El peso de la arista es el número de menciones.
    """
    G = nx.DiGraph()
    etiquetas = _cargar_etiquetas()

    # Agregar todos los actores como nodos
    for actor in actores:
        aid = actor["id"]
        G.add_node(aid,
                   nombre=actor["nombre"],
                   categoria=actor["categoria"],
                   espectro=etiquetas.get(aid, {}).get("espectro", "C"))

    handle_map = _handles_a_ids(actores)

    # Construir aristas a partir de menciones en posts
    for post in posts:
        origen = post.get("actor_id", "")
        if not origen or origen not in G:
            continue

        texto = f"{post.get('titulo', '')} {post.get('resumen', '')}"
        mencionados = _extraer_menciones(texto, handle_map)

        for destino in mencionados:
            if destino == origen or destino not in G:
                continue
            if G.has_edge(origen, destino):
                G[origen][destino]["weight"] += 1
            else:
                G.add_edge(origen, destino, weight=1)

    # Filtrar aristas con peso mínimo
    aristas_debiles = [
        (u, v) for u, v, d in G.edges(data=True)
        if d.get("weight", 0) < GRAPH_MIN_EDGE_WEIGHT
    ]
    G.remove_edges_from(aristas_debiles)

    logger.info(
        f"[influence_scorer] grafo: {G.number_of_nodes()} nodos, "
        f"{G.number_of_edges()} aristas"
    )
    return G


def _guardar_en_supabase(scores: dict[str, float], cluster: str | None) -> None:
    """
    Guarda los scores de PageRank en la tabla influence_scores de Supabase.

    Crea la tabla si no existe via Management API. Hace upsert de los resultados.
    """
    if not SUPABASE_URL or not SUPABASE_KEY:
        logger.warning("[influence_scorer] Supabase no configurado — scores no guardados")
        return

    # Crear tabla si no existe
    _crear_tabla_influence_scores()

    from supabase import create_client
    client = create_client(SUPABASE_URL, SUPABASE_KEY)

    ahora = datetime.now(timezone.utc).isoformat()
    rows = [
        {
            "actor_id": actor_id,
            "pagerank_score": round(score, 8),
            "cluster": cluster or "global",
            "calculado_en": ahora,
        }
        for actor_id, score in scores.items()
    ]

    try:
        client.table("influence_scores").upsert(rows).execute()
        logger.info(f"[influence_scorer] {len(rows)} scores guardados en Supabase")
    except Exception as e:
        logger.error(f"[influence_scorer] error guardando en Supabase: {e}")


def _crear_tabla_influence_scores() -> None:
    """Crea la tabla influence_scores en Supabase si no existe."""
    import os
    from dotenv import load_dotenv
    load_dotenv()

    token = os.getenv("SUPABASE_MANAGEMENT_TOKEN", "")
    if not token:
        logger.warning("[influence_scorer] sin SUPABASE_MANAGEMENT_TOKEN — tabla no creada")
        return

    import requests as req
    ref = SUPABASE_URL.replace("https://", "").replace(".supabase.co", "")
    sql = """
    CREATE TABLE IF NOT EXISTS influence_scores (
        actor_id     TEXT NOT NULL,
        cluster      TEXT NOT NULL DEFAULT 'global',
        pagerank_score FLOAT NOT NULL,
        calculado_en TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (actor_id, cluster)
    );
    ALTER TABLE influence_scores ENABLE ROW LEVEL SECURITY;
    CREATE POLICY IF NOT EXISTS "anon_select_influence" ON influence_scores
        FOR SELECT TO anon USING (true);
    CREATE POLICY IF NOT EXISTS "anon_insert_influence" ON influence_scores
        FOR INSERT TO anon WITH CHECK (true);
    CREATE POLICY IF NOT EXISTS "anon_update_influence" ON influence_scores
        FOR UPDATE TO anon USING (true);
    """
    try:
        resp = req.post(
            f"https://api.supabase.com/v1/projects/{ref}/database/query",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"query": sql},
            timeout=30,
        )
        if resp.status_code in (200, 201):
            logger.info("[influence_scorer] tabla influence_scores lista")
        else:
            logger.warning(f"[influence_scorer] respuesta al crear tabla: {resp.status_code}")
    except Exception as e:
        logger.error(f"[influence_scorer] error creando tabla: {e}")


# ── Funciones públicas ────────────────────────────────────────────────────────

def calculate_pagerank(cluster: str | None = None) -> dict[str, float]:
    """
    Calcula el PageRank de todos los actores a partir de sus menciones cruzadas.

    Parámetros:
        cluster: filtrar por espectro ideológico ("ED", "CD", "C", "CI", "EI")
                 o None para calcular sobre todos los actores.

    Devuelve:
        Dict {actor_id: pagerank_score}. Dict vacío si no hay posts en Supabase.
    """
    actores = _cargar_actores()

    try:
        posts = _leer_posts_supabase(cluster)
    except Exception as e:
        logger.error(f"[influence_scorer] error leyendo Supabase: {e}")
        return {}

    if not posts:
        logger.info("[influence_scorer] sin posts en Supabase — PageRank no calculado")
        return {}

    G = _construir_grafo(posts, actores)

    # Si el grafo no tiene aristas, PageRank es uniforme
    if G.number_of_edges() == 0:
        logger.info("[influence_scorer] grafo sin aristas — distribución uniforme")
        n = G.number_of_nodes()
        return {node: 1.0 / n for node in G.nodes()} if n > 0 else {}

    scores = nx.pagerank(G, alpha=GRAPH_PAGERANK_ALPHA, weight="weight")
    logger.info(
        f"[influence_scorer] PageRank calculado — "
        f"cluster={cluster or 'global'}, max_score={max(scores.values()):.6f}"
    )

    _guardar_en_supabase(scores, cluster)
    return scores


def get_influence_ranking(top_n: int = 10, cluster: str | None = None) -> list[dict]:
    """
    Devuelve el ranking de actores más influyentes según PageRank.

    Parámetros:
        top_n:   cuántos actores incluir en el ranking (default: 10)
        cluster: filtrar por espectro ideológico o None para todos

    Devuelve:
        Lista de dicts con: posicion, actor_id, nombre, espectro, score.
        Lista vacía si no hay datos.
    """
    scores = calculate_pagerank(cluster)
    if not scores:
        return []

    actores = {a["id"]: a for a in _cargar_actores()}
    etiquetas = _cargar_etiquetas()

    ranking_ordenado = sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_n]

    return [
        {
            "posicion": i + 1,
            "actor_id": actor_id,
            "nombre": actores.get(actor_id, {}).get("nombre", actor_id),
            "espectro": etiquetas.get(actor_id, {}).get("espectro", "?"),
            "score": round(score, 6),
        }
        for i, (actor_id, score) in enumerate(ranking_ordenado)
    ]
