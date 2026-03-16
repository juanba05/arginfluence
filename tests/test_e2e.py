"""
test_e2e.py — Smoke test end-to-end del pipeline ArgInfluence.

Corre el pipeline completo con datos completamente mockeados:
  - 2 actores (sin Supabase real, sin red)
  - 5 posts con menciones cruzadas
  - Verifica que graph_current.html se genera y tiene contenido válido
  - Verifica que el módulo dashboard/app.py importa sin errores
  - Verifica que run_pipeline.run() devuelve el dict de resultados

NO requiere credenciales ni conexión a internet.
"""

import json
import sys
import importlib
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import networkx as nx

# ── Fixtures de datos mínimos ──────────────────────────────────────────────────

ACTORES_MINIMOS = {
    "version": "1.0",
    "total": 2,
    "actors": [
        {
            "id": "actor_a",
            "nombre": "Actor A",
            "twitter": "@actorA",
            "categoria": "politico",
            "activo": True,
            "rss_feeds": [],
            "medio_principal": None,
        },
        {
            "id": "actor_b",
            "nombre": "Actor B",
            "twitter": "@actorB",
            "categoria": "periodista",
            "activo": True,
            "rss_feeds": [],
            "medio_principal": None,
        },
    ],
}

ETIQUETAS_MINIMAS = {
    "escala": {
        "ED": "Extrema derecha",
        "CD": "Centro derecha",
        "C": "Centro",
        "CI": "Centro izquierda",
        "EI": "Extrema izquierda",
    },
    "colores_grafo": {
        "ED": "#8B0000",
        "CD": "#64B5F6",
        "C": "#9E9E9E",
        "CI": "#E57373",
        "EI": "#B71C1C",
    },
    "labels": {
        "actor_a": {"espectro": "CD", "confianza": 0.9, "criterio": "test"},
        "actor_b": {"espectro": "CI", "confianza": 0.8, "criterio": "test"},
    },
}

POSTS_MINIMOS = [
    {"actor_id": "actor_a", "titulo": "Hola @actorB ¿qué tal?", "resumen": "Mensaje de A a B"},
    {"actor_id": "actor_a", "titulo": "Otro post sin menciones", "resumen": "Solo texto"},
    {"actor_id": "actor_b", "titulo": "Respuesta a @actorA sobre economía", "resumen": ""},
    {"actor_id": "actor_b", "titulo": "Post de B sin mención", "resumen": "Solo B habla"},
    {"actor_id": "actor_a", "titulo": "Tercer post de A mencionando @actorB", "resumen": ""},
]


# ── Helpers ────────────────────────────────────────────────────────────────────

def _mock_supabase_client(posts=None, pageranks=None):
    """Devuelve un mock de supabase client con datos configurados."""
    client = MagicMock()
    posts_data = posts if posts is not None else POSTS_MINIMOS
    pageranks_data = pageranks if pageranks is not None else [
        {"actor_id": "actor_a", "pagerank_score": 0.6},
        {"actor_id": "actor_b", "pagerank_score": 0.4},
    ]

    def _table_side_effect(name):
        tbl = MagicMock()
        tbl.select.return_value = tbl
        tbl.eq.return_value = tbl
        tbl.upsert.return_value = tbl

        if name == "posts":
            tbl.execute.return_value = MagicMock(data=posts_data)
        elif name == "influence_scores":
            tbl.execute.return_value = MagicMock(data=pageranks_data)
        else:
            tbl.execute.return_value = MagicMock(data=[])
        return tbl

    client.table.side_effect = _table_side_effect
    return client


# ── Tests ─────────────────────────────────────────────────────────────────────

class TestBuildGraph:
    """Prueba la construcción del grafo con datos mínimos."""

    def test_grafo_tiene_nodos_correctos(self, tmp_path, monkeypatch):
        """El grafo debe tener exactamente 2 nodos (los actores del seed)."""
        seed_path = tmp_path / "seed_actors.json"
        labels_path = tmp_path / "ideology_labels.json"
        seed_path.write_text(json.dumps(ACTORES_MINIMOS), encoding="utf-8")
        labels_path.write_text(json.dumps(ETIQUETAS_MINIMAS), encoding="utf-8")

        monkeypatch.setenv("SUPABASE_URL", "https://fake.supabase.co")
        monkeypatch.setenv("SUPABASE_KEY", "fake-key")

        mock_client = _mock_supabase_client()

        import graph.build_graph as bg
        with (
            patch.object(bg, "SEED_ACTORS_PATH", seed_path),
            patch.object(bg, "IDEOLOGY_LABELS_PATH", labels_path),
            patch.object(bg, "SUPABASE_URL", "https://fake.supabase.co"),
            patch.object(bg, "SUPABASE_KEY", "fake-key"),
            patch("supabase.create_client", return_value=mock_client),
        ):
            G = bg.build_influence_graph()

        assert G.number_of_nodes() == 2
        assert "actor_a" in G
        assert "actor_b" in G

    def test_grafo_tiene_aristas_por_menciones(self, tmp_path, monkeypatch):
        """Actor A menciona a B → arista A→B; B menciona a A → arista B→A."""
        seed_path = tmp_path / "seed_actors.json"
        labels_path = tmp_path / "ideology_labels.json"
        seed_path.write_text(json.dumps(ACTORES_MINIMOS), encoding="utf-8")
        labels_path.write_text(json.dumps(ETIQUETAS_MINIMAS), encoding="utf-8")

        import graph.build_graph as bg
        with (
            patch.object(bg, "SEED_ACTORS_PATH", seed_path),
            patch.object(bg, "IDEOLOGY_LABELS_PATH", labels_path),
            patch.object(bg, "SUPABASE_URL", "https://fake.supabase.co"),
            patch.object(bg, "SUPABASE_KEY", "fake-key"),
            patch("supabase.create_client", return_value=_mock_supabase_client()),
        ):
            G = bg.build_influence_graph()

        # A menciona a B en 2 posts → weight=2
        assert G.has_edge("actor_a", "actor_b")
        assert G["actor_a"]["actor_b"]["weight"] == 2
        # B menciona a A en 1 post → weight=1
        assert G.has_edge("actor_b", "actor_a")
        assert G["actor_b"]["actor_a"]["weight"] == 1

    def test_atributos_de_nodo(self, tmp_path):
        """Cada nodo debe tener nombre, espectro, categoria y pagerank_score."""
        seed_path = tmp_path / "seed_actors.json"
        labels_path = tmp_path / "ideology_labels.json"
        seed_path.write_text(json.dumps(ACTORES_MINIMOS), encoding="utf-8")
        labels_path.write_text(json.dumps(ETIQUETAS_MINIMAS), encoding="utf-8")

        import graph.build_graph as bg
        with (
            patch.object(bg, "SEED_ACTORS_PATH", seed_path),
            patch.object(bg, "IDEOLOGY_LABELS_PATH", labels_path),
            patch.object(bg, "SUPABASE_URL", "https://fake.supabase.co"),
            patch.object(bg, "SUPABASE_KEY", "fake-key"),
            patch("supabase.create_client", return_value=_mock_supabase_client()),
        ):
            G = bg.build_influence_graph()

        data_a = G.nodes["actor_a"]
        assert data_a["nombre"] == "Actor A"
        assert data_a["espectro"] == "CD"
        assert data_a["categoria"] == "politico"
        assert data_a["pagerank_score"] == 0.6


class TestExportViz:
    """Prueba la exportación HTML del grafo."""

    def _make_test_graph(self) -> nx.DiGraph:
        """Crea un DiGraph mínimo con atributos correctos."""
        G = nx.DiGraph()
        G.add_node(
            "actor_a",
            nombre="Actor A",
            categoria="politico",
            espectro="CD",
            pagerank_score=0.6,
            twitter="@actorA",
        )
        G.add_node(
            "actor_b",
            nombre="Actor B",
            categoria="periodista",
            espectro="CI",
            pagerank_score=0.4,
            twitter="@actorB",
        )
        G.add_edge("actor_a", "actor_b", weight=2)
        return G

    def test_export_genera_html(self, tmp_path):
        """export_to_html debe crear un archivo HTML no vacío."""
        labels_path = tmp_path / "ideology_labels.json"
        labels_path.write_text(json.dumps(ETIQUETAS_MINIMAS), encoding="utf-8")
        output_path = tmp_path / "test_graph.html"

        import graph.export_viz as ev
        with patch.object(ev, "IDEOLOGY_LABELS_PATH", labels_path):
            result_path = ev.export_to_html(self._make_test_graph(), str(output_path))

        assert Path(result_path).exists()
        contenido = Path(result_path).read_text(encoding="utf-8")
        assert len(contenido) > 100
        assert "html" in contenido.lower()

    def test_export_contiene_nodos(self, tmp_path):
        """El HTML generado debe mencionar los nombres de los actores."""
        labels_path = tmp_path / "ideology_labels.json"
        labels_path.write_text(json.dumps(ETIQUETAS_MINIMAS), encoding="utf-8")
        output_path = tmp_path / "test_graph.html"

        import graph.export_viz as ev
        with patch.object(ev, "IDEOLOGY_LABELS_PATH", labels_path):
            result_path = ev.export_to_html(self._make_test_graph(), str(output_path))

        contenido = Path(result_path).read_text(encoding="utf-8")
        assert "Actor A" in contenido
        assert "Actor B" in contenido

    def test_export_filtered_reduce_nodos(self, tmp_path):
        """export_filtered con espectro=CD debe excluir al actor CI."""
        labels_path = tmp_path / "ideology_labels.json"
        labels_path.write_text(json.dumps(ETIQUETAS_MINIMAS), encoding="utf-8")
        output_path = tmp_path / "filtered.html"

        import graph.export_viz as ev
        with patch.object(ev, "IDEOLOGY_LABELS_PATH", labels_path):
            result_path = ev.export_filtered(
                self._make_test_graph(),
                espectros=["CD"],
                output_path=str(output_path),
            )

        contenido = Path(result_path).read_text(encoding="utf-8")
        assert "Actor A" in contenido
        assert "Actor B" not in contenido

    def test_html_contiene_leyenda(self, tmp_path):
        """El HTML generado debe contener el texto de la leyenda."""
        labels_path = tmp_path / "ideology_labels.json"
        labels_path.write_text(json.dumps(ETIQUETAS_MINIMAS), encoding="utf-8")
        output_path = tmp_path / "test_leyenda.html"

        import graph.export_viz as ev
        with patch.object(ev, "IDEOLOGY_LABELS_PATH", labels_path):
            result_path = ev.export_to_html(self._make_test_graph(), str(output_path))

        contenido = Path(result_path).read_text(encoding="utf-8")
        # La leyenda usa entidad HTML para "ó" → "&#243;"
        assert "mo leer este grafo" in contenido.lower() or "legend-panel" in contenido

    def test_html_contiene_colores_ideologicos(self, tmp_path):
        """El HTML debe contener los 5 colores del espectro de ideology_labels.json."""
        labels_path = tmp_path / "ideology_labels.json"
        labels_path.write_text(json.dumps(ETIQUETAS_MINIMAS), encoding="utf-8")
        output_path = tmp_path / "test_colores.html"

        import graph.export_viz as ev
        with patch.object(ev, "IDEOLOGY_LABELS_PATH", labels_path):
            result_path = ev.export_to_html(self._make_test_graph(), str(output_path))

        contenido = Path(result_path).read_text(encoding="utf-8")
        for color in ETIQUETAS_MINIMAS["colores_grafo"].values():
            assert color.lower() in contenido.lower(), \
                f"Color {color} no encontrado en el HTML"

    def test_html_menos_de_5mb(self, tmp_path):
        """El HTML generado debe pesar menos de 5 MB."""
        labels_path = tmp_path / "ideology_labels.json"
        labels_path.write_text(json.dumps(ETIQUETAS_MINIMAS), encoding="utf-8")
        output_path = tmp_path / "test_size.html"

        import graph.export_viz as ev
        with patch.object(ev, "IDEOLOGY_LABELS_PATH", labels_path):
            result_path = ev.export_to_html(self._make_test_graph(), str(output_path))

        size_bytes = Path(result_path).stat().st_size
        assert size_bytes < 5 * 1024 * 1024, \
            f"HTML demasiado grande: {size_bytes // 1024} KB (máx 5 MB)"

    def test_html_contiene_panel_detalle(self, tmp_path):
        """El HTML debe tener el div id='detail-panel' para el panel lateral."""
        labels_path = tmp_path / "ideology_labels.json"
        labels_path.write_text(json.dumps(ETIQUETAS_MINIMAS), encoding="utf-8")
        output_path = tmp_path / "test_panel.html"

        import graph.export_viz as ev
        with patch.object(ev, "IDEOLOGY_LABELS_PATH", labels_path):
            result_path = ev.export_to_html(self._make_test_graph(), str(output_path))

        contenido = Path(result_path).read_text(encoding="utf-8")
        assert 'id="detail-panel"' in contenido


class TestRunPipeline:
    """Prueba el orquestador run_pipeline.run() con todo mockeado."""

    def test_run_devuelve_dict_con_todas_las_etapas(self, monkeypatch):
        """run() debe devolver un dict con las 9 etapas definidas."""
        import run_pipeline

        # Mockear cada módulo que importa el pipeline
        mocks = {
            "scrapers.rss_scraper": MagicMock(scrapear_todos=MagicMock(return_value=[])),
            "scrapers.twitter_scraper": MagicMock(scrapear_todos=MagicMock(return_value=[])),
            "processing.emerging_actors": MagicMock(get_emerging_actors=MagicMock(return_value=[])),
            "processing.embeddings": MagicMock(get_embeddings=MagicMock(return_value=[])),
            "processing.sentiment": MagicMock(get_actor_sentiment_summary=MagicMock(return_value={})),
            "processing.topic_detection": MagicMock(get_actor_topics=MagicMock(return_value=[])),
            "processing.influence_scorer": MagicMock(calculate_pagerank=MagicMock(return_value={})),
            "graph.build_graph": MagicMock(build_influence_graph=MagicMock(return_value=nx.DiGraph())),
            "graph.export_viz": MagicMock(export_to_html=MagicMock(return_value="/tmp/graph.html")),
            "supabase": MagicMock(create_client=MagicMock(return_value=_mock_supabase_client())),
        }

        with patch.dict(sys.modules, mocks):
            with patch.object(run_pipeline, "SUPABASE_URL", "https://fake.supabase.co"):
                with patch.object(run_pipeline, "SUPABASE_KEY", "fake-key"):
                    resultados = run_pipeline.run()

        assert isinstance(resultados, dict)
        assert set(resultados.keys()) == set(run_pipeline.ETAPAS)

    def test_run_continua_si_etapa_falla(self, monkeypatch):
        """Si RSS scraper falla, el pipeline debe continuar con las siguientes etapas."""
        import run_pipeline

        rss_mock = MagicMock()
        rss_mock.scrapear_todos.side_effect = RuntimeError("RSS caído")

        mocks = {
            "scrapers.rss_scraper": rss_mock,
            "scrapers.twitter_scraper": MagicMock(scrapear_todos=MagicMock(return_value=[])),
            "processing.emerging_actors": MagicMock(get_emerging_actors=MagicMock(return_value=[])),
            "processing.embeddings": MagicMock(get_embeddings=MagicMock(return_value=[])),
            "processing.sentiment": MagicMock(get_actor_sentiment_summary=MagicMock(return_value={})),
            "processing.topic_detection": MagicMock(get_actor_topics=MagicMock(return_value=[])),
            "processing.influence_scorer": MagicMock(calculate_pagerank=MagicMock(return_value={})),
            "graph.build_graph": MagicMock(build_influence_graph=MagicMock(return_value=nx.DiGraph())),
            "graph.export_viz": MagicMock(export_to_html=MagicMock(return_value="/tmp/graph.html")),
            "supabase": MagicMock(create_client=MagicMock(return_value=_mock_supabase_client())),
        }

        with patch.dict(sys.modules, mocks):
            with patch.object(run_pipeline, "SUPABASE_URL", "https://fake.supabase.co"):
                with patch.object(run_pipeline, "SUPABASE_KEY", "fake-key"):
                    resultados = run_pipeline.run()

        assert resultados["RSS scraping"] is False
        # Twitter scraping debe haber continuado y salido exitoso
        assert resultados["Twitter scraping"] is True

    def test_run_llama_progress_callback(self):
        """El progress_callback debe llamarse una vez por etapa."""
        import run_pipeline

        llamadas = []

        def callback(etapa, paso, total):
            llamadas.append((etapa, paso, total))

        mocks = {
            "scrapers.rss_scraper": MagicMock(scrapear_todos=MagicMock(return_value=[])),
            "scrapers.twitter_scraper": MagicMock(scrapear_todos=MagicMock(return_value=[])),
            "processing.emerging_actors": MagicMock(get_emerging_actors=MagicMock(return_value=[])),
            "processing.embeddings": MagicMock(get_embeddings=MagicMock(return_value=[])),
            "processing.sentiment": MagicMock(get_actor_sentiment_summary=MagicMock(return_value={})),
            "processing.topic_detection": MagicMock(get_actor_topics=MagicMock(return_value=[])),
            "processing.influence_scorer": MagicMock(calculate_pagerank=MagicMock(return_value={})),
            "graph.build_graph": MagicMock(build_influence_graph=MagicMock(return_value=nx.DiGraph())),
            "graph.export_viz": MagicMock(export_to_html=MagicMock(return_value="/tmp/graph.html")),
            "supabase": MagicMock(create_client=MagicMock(return_value=_mock_supabase_client())),
        }

        with patch.dict(sys.modules, mocks):
            with patch.object(run_pipeline, "SUPABASE_URL", "https://fake.supabase.co"):
                with patch.object(run_pipeline, "SUPABASE_KEY", "fake-key"):
                    run_pipeline.run(progress_callback=callback)

        assert len(llamadas) == len(run_pipeline.ETAPAS)
        # Verificar que los pasos van de 1 a 9
        pasos = [p for _, p, _ in llamadas]
        assert pasos == list(range(1, len(run_pipeline.ETAPAS) + 1))


class TestDashboardImport:
    """Verifica que el módulo dashboard/app.py importa sin errores."""

    def test_dashboard_importa_sin_errores(self, tmp_path, monkeypatch):
        """
        Importar dashboard/app.py no debe lanzar excepciones.
        Se mockea Streamlit para evitar errores de entorno no-interactivo.
        """
        # Asegurar que el path del proyecto esté en sys.path
        proyecto_root = str(Path(__file__).parent.parent)
        if proyecto_root not in sys.path:
            sys.path.insert(0, proyecto_root)

        seed_path = tmp_path / "seed_actors.json"
        labels_path = tmp_path / "ideology_labels.json"
        seed_path.write_text(json.dumps(ACTORES_MINIMOS), encoding="utf-8")
        labels_path.write_text(json.dumps(ETIQUETAS_MINIMAS), encoding="utf-8")

        st_mock = MagicMock()
        st_mock.cache_data = MagicMock(return_value=lambda f: f)
        st_mock.cache_data.side_effect = None

        # El decorador @st.cache_data(ttl=60) necesita ser un callable
        def fake_cache_data(**kwargs):
            def decorator(func):
                return func
            return decorator

        st_mock.cache_data = MagicMock(side_effect=fake_cache_data)
        st_mock.set_page_config = MagicMock()

        with patch.dict(sys.modules, {"streamlit": st_mock}):
            # Forzar reimport si ya estaba cargado
            if "dashboard.app" in sys.modules:
                del sys.modules["dashboard.app"]
            if "dashboard" in sys.modules:
                del sys.modules["dashboard"]

            try:
                import dashboard.app  # noqa: F401
                imported = True
            except Exception as e:
                imported = False
                pytest.fail(f"dashboard/app.py falló al importar: {e}")

        assert imported
