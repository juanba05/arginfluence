"""
test_graph.py — Smoke test crítico para el módulo de grafos (NetworkX / Pyvis).
Ejecutar segundo, después de test_supabase.py.

Uso: venv/Scripts/python -m pytest tests/test_graph.py -v
"""

import sys
import pytest

sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent.parent))


def test_importar_networkx():
    """Verifica que NetworkX se puede importar."""
    try:
        import networkx as nx
        assert nx.__version__
    except ImportError as e:
        pytest.fail(f"No se puede importar networkx: {e}")


def test_importar_pyvis():
    """Verifica que Pyvis se puede importar."""
    try:
        from pyvis.network import Network
    except ImportError as e:
        pytest.fail(f"No se puede importar pyvis: {e}")


def test_crear_grafo_basico():
    """Verifica que se puede crear un grafo dirigido y calcular PageRank."""
    import networkx as nx
    from config import GRAPH_PAGERANK_ALPHA

    G = nx.DiGraph()
    # Nodos de ejemplo (actores políticos ficticios para test)
    actores = ["Actor_A", "Actor_B", "Actor_C", "Actor_D"]
    for a in actores:
        G.add_node(a, ideologia="test")

    # Aristas con peso (interacciones simuladas)
    G.add_edge("Actor_A", "Actor_B", weight=5)
    G.add_edge("Actor_B", "Actor_C", weight=3)
    G.add_edge("Actor_C", "Actor_A", weight=2)
    G.add_edge("Actor_D", "Actor_A", weight=1)

    assert G.number_of_nodes() == 4
    assert G.number_of_edges() == 4

    # PageRank
    pr = nx.pagerank(G, alpha=GRAPH_PAGERANK_ALPHA)
    assert len(pr) == 4
    assert abs(sum(pr.values()) - 1.0) < 1e-6, "PageRank debe sumar 1"
    assert all(v >= 0 for v in pr.values()), "PageRank no puede ser negativo"


def test_pyvis_genera_html(tmp_path):
    """Verifica que Pyvis genera un HTML sin errores."""
    import networkx as nx
    from pyvis.network import Network

    G = nx.DiGraph()
    G.add_edge("A", "B", weight=1)
    G.add_edge("B", "C", weight=2)

    net = Network(directed=True, height="400px", width="600px")
    net.from_nx(G)

    output_file = tmp_path / "test_graph.html"
    net.save_graph(str(output_file))

    assert output_file.exists(), "Pyvis no generó el archivo HTML"
    content = output_file.read_text()
    assert "vis" in content.lower(), "El HTML no contiene la librería vis.js"


def test_actors_json_carga():
    """Verifica que seed_actors.json tiene la estructura correcta."""
    import json
    from config import SEED_ACTORS_PATH

    if not SEED_ACTORS_PATH.exists():
        pytest.skip(f"seed_actors.json no encontrado en {SEED_ACTORS_PATH}")

    with open(SEED_ACTORS_PATH, encoding="utf-8") as f:
        data = json.load(f)

    assert isinstance(data, dict), "seed_actors.json debe ser un objeto con clave 'actors'"
    assert "actors" in data, "seed_actors.json debe tener clave 'actors'"
    actors = data["actors"]
    assert isinstance(actors, list), "data['actors'] debe ser una lista"
    assert len(actors) > 0, "La lista de actores está vacía"

    # Verificar campos obligatorios en los primeros actores
    required_fields = {"id", "nombre"}
    for actor in actors[:5]:  # revisar solo los primeros 5
        missing = required_fields - set(actor.keys())
        assert not missing, f"Actor sin campos requeridos: {missing} en {actor}"


def test_ideology_labels_carga():
    """Verifica que ideology_labels.json tiene la estructura correcta."""
    import json
    from config import IDEOLOGY_LABELS_PATH

    if not IDEOLOGY_LABELS_PATH.exists():
        pytest.skip(f"ideology_labels.json no encontrado en {IDEOLOGY_LABELS_PATH}")

    with open(IDEOLOGY_LABELS_PATH, encoding="utf-8") as f:
        labels = json.load(f)

    assert isinstance(labels, dict), "ideology_labels.json debe ser un diccionario"
    assert len(labels) > 0, "ideology_labels.json está vacío"
