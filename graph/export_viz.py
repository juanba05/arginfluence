"""
export_viz.py — Exportación del grafo de influencia a HTML interactivo con Pyvis.

Genera un archivo HTML standalone que puede abrirse en cualquier browser.
Los nodos se colorean por espectro ideológico y se dimensionan por influencia_social.
Las posiciones respetan el layout ideológico calculado en build_graph.
Las aristas muestran dirección y peso de las menciones.

El archivo de salida es siempre data/graph_current.html (sobreescribe sin versioning).
"""

import json
import logging

import networkx as nx
from pyvis.network import Network

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import (
    IDEOLOGY_LABELS_PATH,
    DATA_DIR,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)

logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("export_viz")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))

OUTPUT_PATH = DATA_DIR / "graph_current.html"


def _cargar_colores() -> dict[str, str]:
    """Lee los colores por espectro desde ideology_labels.json."""
    with open(IDEOLOGY_LABELS_PATH, encoding="utf-8") as f:
        return json.load(f)["colores_grafo"]


def export_to_html(graph: nx.DiGraph, output_path: str | None = None) -> str:
    """
    Exporta el grafo de influencia a un archivo HTML interactivo.

    Configuración visual:
      - Color de nodo: según espectro ideológico (ideology_labels.json)
      - Tamaño de nodo: node_size calculado por calculate_social_influence()
      - Posición: x/y del spring_layout ideológico (física desactivada)
      - Tooltip (hover): nombre, espectro, influencia_social, engagement, tags
      - Aristas: grosor 1–6px proporcional al weight, flechas dirigidas

    Parámetros:
        graph:       nx.DiGraph construido por build_graph.build_influence_graph()
        output_path: ruta de salida (default: data/graph_current.html)

    Devuelve:
        Ruta absoluta del archivo HTML generado.
    """
    salida = Path(output_path) if output_path else OUTPUT_PATH
    salida.parent.mkdir(parents=True, exist_ok=True)

    colores = _cargar_colores()

    # Escalar posiciones x/y de [-1,1] a rango Pyvis [~-800, 800]
    SCALE = 800

    # Inicializar red Pyvis con física desactivada
    net = Network(
        height="750px",
        width="100%",
        directed=True,
        bgcolor="#1a1a2e",
        font_color="white",
    )
    net.set_options("""
    {
      "physics": {
        "enabled": false
      },
      "edges": {
        "smooth": { "type": "continuous" },
        "arrows": { "to": { "enabled": true, "scaleFactor": 0.5 } }
      },
      "interaction": {
        "hover": true,
        "tooltipDelay": 100
      }
    }
    """)

    # Agregar nodos
    for node_id, data in graph.nodes(data=True):
        espectro = data.get("espectro", "C")
        color = colores.get(espectro, "#9E9E9E")
        tamanio = data.get("node_size", 10.0)
        influencia = data.get("influencia_social", 0.0)
        engagement = data.get("engagement_bruto", 0)
        pagerank = data.get("pagerank_score", 0.0)

        # Posición del layout ideológico
        x = data.get("x")
        y = data.get("y")

        temas = data.get("top_temas", [])
        temas_str = (
            "<br>Temas: " + ", ".join(t["tema"] for t in temas[:3])
            if temas else ""
        )

        soft_tags = data.get("soft_tags", [])
        tags_str = (
            "<br>Tags: " + " · ".join(f"#{t}" for t in soft_tags)
            if soft_tags else ""
        )

        tooltip = (
            f"<b>{data.get('nombre', node_id)}</b><br>"
            f"Categoría: {data.get('categoria', '?')}<br>"
            f"Espectro: {espectro}<br>"
            f"Influencia: {influencia:.4f}<br>"
            f"Engagement: {engagement}<br>"
            f"PageRank: {pagerank:.6f}"
            f"{temas_str}"
            f"{tags_str}"
        )

        kwargs = dict(
            label=data.get("nombre", node_id),
            color=color,
            size=tamanio,
            title=tooltip,
        )
        if x is not None and y is not None:
            kwargs["x"] = round(x * SCALE, 1)
            kwargs["y"] = round(y * SCALE, 1)

        net.add_node(node_id, **kwargs)

    # Agregar aristas
    for origen, destino, data in graph.edges(data=True):
        weight = data.get("weight", 1)
        net.add_edge(
            origen,
            destino,
            width=min(max(weight, 1), 6),  # 1–6px
            title=f"{weight} interacción(es)",
            color={"opacity": 0.6},
        )

    net.save_graph(str(salida))
    logger.info(f"[export_viz] grafo exportado → {salida} ({graph.number_of_nodes()} nodos, {graph.number_of_edges()} aristas)")
    return str(salida)


def export_filtered(
    graph: nx.DiGraph,
    espectros: list[str] | None = None,
    categorias: list[str] | None = None,
    output_path: str | None = None,
) -> str:
    """
    Exporta una versión filtrada del grafo (por espectro y/o categoría).

    Usado por el dashboard cuando el usuario cambia los filtros laterales.
    Preserva aristas solo entre nodos que sobreviven el filtro.

    Parámetros:
        graph:      grafo completo
        espectros:  lista de códigos a incluir (["ED","CD","C","CI","EI"] o None=todos)
        categorias: lista de categorías a incluir o None=todas
        output_path: ruta de salida (default: data/graph_current.html)

    Devuelve:
        Ruta del archivo HTML generado.
    """
    if not espectros and not categorias:
        return export_to_html(graph, output_path)

    nodos_a_mantener = [
        n for n, d in graph.nodes(data=True)
        if (not espectros or d.get("espectro") in espectros)
        and (not categorias or d.get("categoria") in categorias)
    ]

    subgrafo = graph.subgraph(nodos_a_mantener).copy()
    logger.info(
        f"[export_viz] filtro aplicado: {len(nodos_a_mantener)} nodos "
        f"(espectros={espectros}, categorias={categorias})"
    )
    return export_to_html(subgrafo, output_path)
