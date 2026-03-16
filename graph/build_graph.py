"""
build_graph.py — Construcción del grafo de influencia política.

Construye un grafo dirigido (NetworkX DiGraph) donde:
  - Nodos: los 65 actores de seed_actors.json
  - Aristas: menciones entre actores detectadas en sus posts
  - Atributos de nodo: nombre, espectro, categoria, pagerank_score
  - Atributos de arista: weight (cantidad de menciones)

Los nodos sin interacciones se incluyen igual (actores aislados).
Solo se crean aristas entre actores del conjunto conocido.
"""

import json
import logging
import random
import re

import networkx as nx

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import (
    SEED_ACTORS_PATH,
    IDEOLOGY_LABELS_PATH,
    GRAPH_PAGERANK_ALPHA,
    SUPABASE_URL,
    SUPABASE_KEY,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)

logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("build_graph")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))


def _cargar_datos_base() -> tuple[list[dict], dict, dict]:
    """
    Carga actores, etiquetas ideológicas y el mapa handle→actor_id.

    Devuelve: (lista_actores, dict_etiquetas, dict_handle_a_id)
    """
    with open(SEED_ACTORS_PATH, encoding="utf-8") as f:
        actores = json.load(f)["actors"]

    with open(IDEOLOGY_LABELS_PATH, encoding="utf-8") as f:
        etiquetas = json.load(f)["labels"]

    handle_map = {
        a["twitter"].lstrip("@").lower(): a["id"]
        for a in actores
        if a.get("twitter")
    }
    return actores, etiquetas, handle_map


def _construir_mapa_nombres(actores: list[dict]) -> dict[str, str]:
    """
    Construye un mapa de apellido/apodo → actor_id para detectar menciones
    en texto libre (artículos periodísticos, no solo @handles).

    Excluye apellidos ambiguos (ej: 'kirchner' aparece en dos actores)
    para evitar falsos positivos.
    """
    from collections import defaultdict
    candidatos: dict[str, list[str]] = defaultdict(list)
    particulas = {"de", "del", "la", "el", "los", "las", "y", "e"}

    for actor in actores:
        palabras = actor["nombre"].split()
        # Apellido: última palabra que no sea partícula y tenga >3 chars
        for palabra in reversed(palabras):
            if palabra.lower() not in particulas and len(palabra) > 3:
                candidatos[palabra.lower()].append(actor["id"])
                break
        # Apodos entre comillas simples (ej: 'Wado')
        for apodo in re.findall(r"'([^']+)'", actor["nombre"]):
            if len(apodo) > 2:
                candidatos[apodo.lower()].append(actor["id"])

    # Solo keywords que mapean a un único actor
    return {k: v[0] for k, v in candidatos.items() if len(v) == 1}


_ESPECTRO_X = {"ED": 0.9, "CD": 0.65, "C": 0.5, "CI": 0.35, "EI": 0.1}


def _leer_social_influence_supabase() -> dict[str, dict]:
    """Lee social_influence_scores de Supabase. Devuelve dict vacío si no hay datos."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        return {}
    try:
        from supabase import create_client
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        resp = client.table("social_influence_scores").select(
            "actor_id, influencia_social, engagement_bruto, node_size, pagerank_norm"
        ).execute()
        return {r["actor_id"]: r for r in (resp.data or [])}
    except Exception as e:
        logger.warning(f"[build_graph] no se pudo leer social_influence_scores: {e}")
        return {}


def _leer_pagerank_supabase() -> dict[str, float]:
    """
    Lee los PageRank scores calculados previamente desde Supabase.

    Devuelve dict vacío si no hay datos o Supabase no está disponible.
    """
    if not SUPABASE_URL or not SUPABASE_KEY:
        return {}
    try:
        from supabase import create_client
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        resp = (
            client.table("influence_scores")
            .select("actor_id, pagerank_score")
            .eq("cluster", "global")
            .execute()
        )
        return {row["actor_id"]: row["pagerank_score"] for row in (resp.data or [])}
    except Exception as e:
        logger.warning(f"[build_graph] no se pudo leer influence_scores: {e}")
        return {}


def _leer_posts_supabase() -> list[dict]:
    """Lee todos los posts de Supabase para extraer menciones."""
    if not SUPABASE_URL or not SUPABASE_KEY:
        return []
    try:
        from supabase import create_client
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        resp = client.table("posts").select("actor_id, titulo, resumen").execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"[build_graph] error leyendo posts: {e}")
        return []


def build_influence_graph() -> nx.DiGraph:
    """
    Construye el grafo dirigido de influencia política con layout ideológico.

    Pasos:
      1. Crea nodos con atributos completos (nombre, espectro, soft_tags,
         node_size e influencia_social desde social_influence_scores)
      2. Lee posts y detecta menciones cruzadas (@handle + apellido)
      3. Crea aristas ponderadas por cantidad de menciones
      4. Calcula posiciones con spring_layout seeded por espectro:
         ED → x≈0.9, CD → x≈0.65, C → x≈0.5, CI → x≈0.35, EI → x≈0.1

    Devuelve:
        nx.DiGraph con atributos x, y, node_size, influencia_social en cada nodo.
    """
    actores, etiquetas, handle_map = _cargar_datos_base()
    pageranks = _leer_pagerank_supabase()
    social = _leer_social_influence_supabase()

    G = nx.DiGraph()
    rng = random.Random(42)

    # Agregar todos los actores como nodos
    for actor in actores:
        aid = actor["id"]
        info_ideologia = etiquetas.get(aid, {})
        espectro = info_ideologia.get("espectro", "C")
        s = social.get(aid, {})

        G.add_node(
            aid,
            nombre=actor["nombre"],
            categoria=actor.get("categoria", ""),
            espectro=espectro,
            pagerank_score=pageranks.get(aid, 0.0),
            twitter=actor.get("twitter", ""),
            soft_tags=info_ideologia.get("soft_tags", []),
            node_size=s.get("node_size", 10.0),
            influencia_social=s.get("influencia_social", 0.0),
            engagement_bruto=s.get("engagement_bruto", 0),
        )

    # Construir aristas desde menciones en posts (@handles + nombres)
    nombre_map = _construir_mapa_nombres(actores)
    posts = _leer_posts_supabase()
    for post in posts:
        origen = post.get("actor_id", "")
        if not origen or origen not in G:
            continue

        texto = f"{post.get('titulo', '')} {post.get('resumen', '')}".lower()

        destinos: set[str] = set()
        for handle in re.findall(r"@(\w+)", texto):
            d = handle_map.get(handle)
            if d:
                destinos.add(d)
        for keyword, d in nombre_map.items():
            if re.search(r"\b" + re.escape(keyword) + r"\b", texto):
                destinos.add(d)

        for destino in destinos:
            if destino == origen or destino not in G:
                continue
            if G.has_edge(origen, destino):
                G[origen][destino]["weight"] += 1
            else:
                G.add_edge(origen, destino, weight=1)

    # Layout ideológico con posiciones semilla:
    #   X = espectro (ED→derecha, EI→izquierda)
    #   Y = 1.0 - institucional (anti-sistema arriba, institucional abajo)
    seed_pos = {
        aid: (
            _ESPECTRO_X.get(G.nodes[aid]["espectro"], 0.5) + rng.uniform(-0.05, 0.05),
            1.0 - etiquetas.get(aid, {}).get("institucional", 0.5) + rng.uniform(-0.05, 0.05),
        )
        for aid in G.nodes()
    }
    pos = nx.spring_layout(G, pos=seed_pos, k=0.3, iterations=50, seed=42)
    for aid, (x, y) in pos.items():
        G.nodes[aid]["x"] = round(float(x), 4)
        G.nodes[aid]["y"] = round(float(y), 4)

    n_aristas = G.number_of_edges()
    n_aislados = sum(1 for n in G.nodes() if G.degree(n) == 0)
    logger.info(
        f"[build_graph] grafo construido: {G.number_of_nodes()} nodos, "
        f"{n_aristas} aristas, {n_aislados} nodos aislados"
    )
    return G


def build_filtered_graph(
    tags: list[str] | None = None,
    espectros: list[str] | None = None,
) -> nx.DiGraph:
    """
    Construye el grafo filtrando por combinación de soft_tags y/o espectros.

    Los nodos incluidos son los que cumplen TODOS los filtros especificados.
    Las aristas se mantienen solo si AMBOS extremos están en el subgrafo.

    Parámetros:
        tags:     lista de soft_tags — incluye actores que tengan AL MENOS UNO
        espectros: lista de espectros ("ED", "CD", "C", "CI", "EI")

    Ejemplo:
        build_filtered_graph(tags=["libertario", "anti_casta"])
        build_filtered_graph(espectros=["EI"], tags=["kirchnerista"])
    """
    G = build_influence_graph()

    if not tags and not espectros:
        return G

    nodos_a_mantener = []
    for nodo, data in G.nodes(data=True):
        cumple_espectro = (not espectros) or (data.get("espectro") in espectros)
        cumple_tag = (not tags) or bool(set(tags) & set(data.get("soft_tags", [])))
        if cumple_espectro and cumple_tag:
            nodos_a_mantener.append(nodo)

    return G.subgraph(nodos_a_mantener).copy()


def get_emerging_actors_for_graph(min_mentions: int = 3) -> list[dict]:
    """
    Devuelve actores emergentes listos para mostrar en el dashboard.

    Delega en emerging_actors.get_emerging_actors() y devuelve la lista
    sin transformaciones adicionales.

    Parámetros:
        min_mentions: mínimo de menciones para aparecer (default: 3)

    Devuelve:
        Lista de dicts [{"handle": str, "menciones": int, "mencionado_por": list}]
    """
    from processing.emerging_actors import get_emerging_actors
    return get_emerging_actors(min_mentions=min_mentions)
