"""
test_processing.py — Smoke tests para los módulos de processing/.

Todos los tests corren sin datos reales en Supabase (usan mocks).
Los tests @network requieren conexión real a HuggingFace API.

Uso: venv/Scripts/python -m pytest tests/test_processing.py -v -m "not network"
"""

import sys
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).parent.parent))


# ── Embeddings ────────────────────────────────────────────────────────────────

def test_importar_embeddings():
    """Verifica que embeddings.py se importa sin errores."""
    from processing.embeddings import get_embeddings


def test_get_embeddings_lista_vacia():
    """Lista vacía devuelve lista vacía sin llamar a la API."""
    from processing.embeddings import get_embeddings
    assert get_embeddings([]) == []


def test_get_embeddings_texto_vacio_ignorado():
    """Textos vacíos devuelven embedding vacío sin crash."""
    from processing.embeddings import get_embeddings

    with patch("processing.embeddings.requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [[0.1, 0.2, 0.3]]
        mock_post.return_value = mock_resp

        resultado = get_embeddings(["", "hola mundo", ""])
        assert len(resultado) == 3
        assert resultado[0] == []   # vacío en posición 0
        assert resultado[2] == []   # vacío en posición 2
        assert len(resultado[1]) == 3  # embedding válido


def test_get_embeddings_estructura(monkeypatch):
    """get_embeddings devuelve lista de listas de floats."""
    from processing.embeddings import get_embeddings

    embedding_falso = [0.1] * 384  # dimensión real del modelo MiniLM
    with patch("processing.embeddings.requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [embedding_falso, embedding_falso]
        mock_post.return_value = mock_resp

        resultado = get_embeddings(["texto uno", "texto dos"])
        assert len(resultado) == 2
        assert all(isinstance(e, list) for e in resultado)
        assert all(isinstance(v, float) for v in resultado[0])
        assert len(resultado[0]) == 384


def test_get_embeddings_retry_503():
    """Ante 503, reintenta y eventualmente devuelve lista vacía si persiste."""
    from processing.embeddings import get_embeddings

    with patch("processing.embeddings.requests.post") as mock_post, \
         patch("processing.embeddings.time.sleep"):
        mock_resp = MagicMock()
        mock_resp.status_code = 503
        mock_post.return_value = mock_resp

        resultado = get_embeddings(["texto de prueba"])
        # Todos los reintentos fallaron — devuelve lista con embedding vacío
        assert resultado == [[]]


# ── Sentiment ─────────────────────────────────────────────────────────────────

def test_importar_sentiment():
    """Verifica que sentiment.py se importa sin errores."""
    from processing.sentiment import analyze_sentiment, get_actor_sentiment_summary


def test_analyze_sentiment_lista_vacia():
    """Lista vacía devuelve lista vacía."""
    from processing.sentiment import analyze_sentiment
    assert analyze_sentiment([]) == []


def test_analyze_sentiment_estructura():
    """analyze_sentiment devuelve dicts con label y score."""
    from processing.sentiment import analyze_sentiment

    respuesta_hf = [[
        {"label": "positive", "score": 0.85},
        {"label": "negative", "score": 0.10},
        {"label": "neutral",  "score": 0.05},
    ]]

    with patch("processing.sentiment.requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = respuesta_hf
        mock_post.return_value = mock_resp

        resultado = analyze_sentiment(["El gobierno tomó medidas positivas"])
        assert len(resultado) == 1
        assert "label" in resultado[0]
        assert "score" in resultado[0]
        assert resultado[0]["label"] == "positive"
        assert 0.0 <= resultado[0]["score"] <= 1.0


def test_analyze_sentiment_labels_validos():
    """Los labels devueltos son siempre positive, negative o neutral."""
    from processing.sentiment import analyze_sentiment

    labels_validos = {"positive", "negative", "neutral"}
    respuestas = [
        [{"label": "positive", "score": 0.9}, {"label": "negative", "score": 0.1}],
        [{"label": "neutral",  "score": 0.7}, {"label": "positive", "score": 0.3}],
    ]

    with patch("processing.sentiment.requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = respuestas
        mock_post.return_value = mock_resp

        resultado = analyze_sentiment(["texto 1", "texto 2"])
        for r in resultado:
            assert r["label"] in labels_validos


def test_get_actor_sentiment_summary_sin_posts():
    """Sin posts en Supabase devuelve dict con ceros."""
    from processing.sentiment import get_actor_sentiment_summary

    mock_client = MagicMock()
    mock_client.table.return_value.select.return_value.eq.return_value\
        .limit.return_value.execute.return_value.data = []

    with patch("processing.sentiment.create_client", return_value=mock_client):
        resultado = get_actor_sentiment_summary("milei_javier")

    assert resultado["total_analizado"] == 0
    assert resultado["positivo"] == 0.0


# ── Topic Detection ───────────────────────────────────────────────────────────

def test_importar_topic_detection():
    """Verifica que topic_detection.py se importa sin errores."""
    from processing.topic_detection import get_actor_topics


def test_get_actor_topics_sin_posts():
    """Sin posts en Supabase devuelve lista vacía."""
    from processing.topic_detection import get_actor_topics

    mock_client = MagicMock()
    mock_client.table.return_value.select.return_value.eq.return_value\
        .limit.return_value.execute.return_value.data = []

    with patch("processing.topic_detection.create_client", return_value=mock_client):
        resultado = get_actor_topics("milei_javier")

    assert resultado == []


def test_get_actor_topics_estructura():
    """get_actor_topics hace 1 sola request (resumen concatenado) y devuelve estructura correcta."""
    from processing.topic_detection import get_actor_topics
    from config import TOPIC_CANDIDATES

    posts_falsos = [
        {"titulo": "El dólar subió hoy", "resumen": "Inflación récord"},
        {"titulo": "Ajuste fiscal en debate", "resumen": "El gobierno analiza recortes"},
    ]
    # HF devuelve labels+scores ordenados de mayor a menor
    respuesta_hf = {
        "labels": TOPIC_CANDIDATES,
        "scores": [0.5, 0.3] + [0.01] * (len(TOPIC_CANDIDATES) - 2),
    }

    mock_client = MagicMock()
    mock_client.table.return_value.select.return_value.eq.return_value\
        .limit.return_value.execute.return_value.data = posts_falsos

    with patch("processing.topic_detection.create_client", return_value=mock_client), \
         patch("processing.topic_detection.requests.post") as mock_post:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = respuesta_hf
        mock_post.return_value = mock_resp

        resultado = get_actor_topics("milei_javier", top_n=3)

        # Verificar que solo se hizo 1 request (no 1 por post)
        assert mock_post.call_count == 1, "Debe hacer exactamente 1 request a HuggingFace"

    assert isinstance(resultado, list)
    assert len(resultado) <= 3
    if resultado:
        assert "tema" in resultado[0]
        assert "score" in resultado[0]
        assert "peso_relativo" in resultado[0]
        assert resultado[0]["tema"] in TOPIC_CANDIDATES


# ── Influence Scorer ──────────────────────────────────────────────────────────

def test_importar_influence_scorer():
    """Verifica que influence_scorer.py se importa sin errores."""
    from processing.influence_scorer import calculate_pagerank, get_influence_ranking


def test_calculate_pagerank_sin_posts():
    """Sin posts en Supabase devuelve dict vacío."""
    from processing.influence_scorer import calculate_pagerank

    with patch("processing.influence_scorer.SUPABASE_URL", "https://fake.supabase.co"), \
         patch("processing.influence_scorer.SUPABASE_KEY", "fake_key"), \
         patch("processing.influence_scorer._leer_posts_supabase", return_value=[]):
        resultado = calculate_pagerank()

    assert resultado == {}


def test_calculate_pagerank_con_datos():
    """Con posts que contienen menciones, devuelve scores para todos los actores."""
    from processing.influence_scorer import calculate_pagerank

    # Posts simulados con menciones cruzadas
    posts_falsos = [
        {"actor_id": "milei_javier",     "titulo": "Hoy hablamos con @PatoBullrich", "resumen": ""},
        {"actor_id": "bullrich_patricia", "titulo": "Apoyo al @JMilei en esta decisión", "resumen": ""},
        {"actor_id": "kirchner_cristina", "titulo": "El @Kicillofok tiene razón", "resumen": ""},
    ]

    with patch("processing.influence_scorer._leer_posts_supabase", return_value=posts_falsos), \
         patch("processing.influence_scorer._guardar_en_supabase"):
        resultado = calculate_pagerank()

    assert isinstance(resultado, dict)
    assert len(resultado) == 65  # todos los actores son nodos
    assert all(isinstance(v, float) for v in resultado.values())
    assert abs(sum(resultado.values()) - 1.0) < 1e-4  # PageRank suma 1


def test_get_influence_ranking_top_n():
    """get_influence_ranking respeta el parámetro top_n."""
    from processing.influence_scorer import get_influence_ranking

    posts_falsos = [
        {"actor_id": "milei_javier", "titulo": "@PatoBullrich y @CFKArgentina hoy", "resumen": ""},
    ]

    with patch("processing.influence_scorer._leer_posts_supabase", return_value=posts_falsos), \
         patch("processing.influence_scorer._guardar_en_supabase"):
        ranking = get_influence_ranking(top_n=5)

    assert isinstance(ranking, list)
    assert len(ranking) <= 5
    if ranking:
        assert "posicion" in ranking[0]
        assert "actor_id" in ranking[0]
        assert "nombre" in ranking[0]
        assert "espectro" in ranking[0]
        assert "score" in ranking[0]
        assert ranking[0]["posicion"] == 1


# ── Tests de red (requieren HuggingFace API key) ──────────────────────────────

@pytest.mark.network
def test_hf_api_embeddings_real():
    """Verifica que HuggingFace responde con embedding de dimensión correcta."""
    from processing.embeddings import get_embeddings

    resultado = get_embeddings(["La Argentina enfrenta una crisis económica"])
    assert len(resultado) == 1
    assert len(resultado[0]) > 0, "Embedding vacío — verificar API key o disponibilidad"
    print(f"\nDimensión del embedding: {len(resultado[0])}")


@pytest.mark.network
def test_hf_api_sentiment_real():
    """Verifica que HuggingFace devuelve sentimiento válido."""
    from processing.sentiment import analyze_sentiment

    textos = ["El gobierno tomó buenas medidas", "La situación es un desastre"]
    resultado = analyze_sentiment(textos)

    assert len(resultado) == 2
    for r in resultado:
        assert r["label"] in {"positive", "negative", "neutral"}
        print(f"\nSentimiento: {r}")


# ── Soft Tags ─────────────────────────────────────────────────────────────────

def test_todos_los_actores_tienen_soft_tags():
    """Todos los actores en ideology_labels.json deben tener al menos 1 soft tag."""
    import json
    from config import IDEOLOGY_LABELS_PATH

    with open(IDEOLOGY_LABELS_PATH, encoding="utf-8") as f:
        data = json.load(f)

    sin_tags = [
        actor_id for actor_id, info in data["labels"].items()
        if not info.get("soft_tags")
    ]
    assert not sin_tags, f"Actores sin soft_tags: {sin_tags}"


def test_soft_tags_son_valores_validos():
    """Todos los soft_tags usados deben estar en el listado de soft_tags_validos."""
    import json
    from config import IDEOLOGY_LABELS_PATH

    with open(IDEOLOGY_LABELS_PATH, encoding="utf-8") as f:
        data = json.load(f)

    validos = set(data["soft_tags_validos"])
    invalidos = []
    for actor_id, info in data["labels"].items():
        for tag in info.get("soft_tags", []):
            if tag not in validos:
                invalidos.append(f"{actor_id}: '{tag}'")

    assert not invalidos, f"Tags inválidos encontrados: {invalidos}"


def test_get_tag_clusters_retorna_suficientes_tags():
    """get_tag_clusters() debe retornar al menos 5 tags distintos con datos reales."""
    from unittest.mock import patch, MagicMock
    import json
    from config import IDEOLOGY_LABELS_PATH

    with open(IDEOLOGY_LABELS_PATH, encoding="utf-8") as f:
        labels_data = json.load(f)

    mock_client = MagicMock()
    mock_client.table.return_value.select.return_value.eq.return_value.execute.return_value = MagicMock(data=[])

    with patch("supabase.create_client", return_value=mock_client):
        from processing.influence_scorer import get_tag_clusters
        clusters = get_tag_clusters()

    assert isinstance(clusters, dict)
    assert len(clusters) >= 5, f"Solo {len(clusters)} tags encontrados, se esperaban ≥5"


# ── Synchrony Detector ────────────────────────────────────────────────────────

def test_detect_synchrony_retorna_lista():
    """detect_synchrony() debe retornar lista (puede estar vacía sin datos)."""
    from unittest.mock import patch, MagicMock

    mock_client = MagicMock()
    mock_client.table.return_value.select.return_value.gte.return_value.execute.return_value = MagicMock(data=[])

    with patch("supabase.create_client", return_value=mock_client):
        from processing.synchrony_detector import detect_synchrony
        resultado = detect_synchrony()

    assert isinstance(resultado, list)


def test_detect_synchrony_ratio_actores_identicos():
    """Dos actores con posts idénticos deberían tener ratio > 1.0."""
    from processing.synchrony_detector import _coseno, _promedio_vectores

    v1 = [1.0, 0.0, 0.5]
    v2 = [1.0, 0.0, 0.5]
    assert _coseno(v1, v2) > 0.99

    v3 = [1.0, 0.0, 0.0]
    v4 = [0.0, 1.0, 0.0]
    assert _coseno(v3, v4) == 0.0


def test_get_synchrony_network_retorna_grafo():
    """get_synchrony_network() debe retornar un nx.Graph válido."""
    import networkx as nx
    from unittest.mock import patch, MagicMock

    mock_client = MagicMock()
    mock_client.table.return_value.select.return_value.gte.return_value.execute.return_value = MagicMock(data=[])

    with patch("supabase.create_client", return_value=mock_client):
        from processing.synchrony_detector import get_synchrony_network
        G = get_synchrony_network()

    assert isinstance(G, nx.Graph)


def test_get_actors_by_tag_retorna_lista():
    """get_actors_by_tag() debe retornar lista de actores para un tag válido."""
    from unittest.mock import patch, MagicMock

    mock_client = MagicMock()
    mock_client.table.return_value.select.return_value.eq.return_value.execute.return_value = MagicMock(data=[])

    with patch("supabase.create_client", return_value=mock_client):
        from processing.influence_scorer import get_actors_by_tag
        actores = get_actors_by_tag("libertario")

    assert isinstance(actores, list)
    assert len(actores) > 0, "Deberían existir actores con tag 'libertario'"
    assert all("actor_id" in a and "soft_tags" in a for a in actores)


# ── Social Influence Score ─────────────────────────────────────────────────────

def _mock_supabase_para_social_influence(posts_engagement=None, posts_completos=None, pageranks=None):
    """Helper: devuelve mock_client configurado para calculate_social_influence()."""
    mock_client = MagicMock()
    # influence_scores → PageRank
    pr_rows = [{"actor_id": k, "pagerank_score": v} for k, v in (pageranks or {}).items()]
    mock_client.table.return_value.select.return_value.eq.return_value.execute.return_value = MagicMock(data=pr_rows)
    # posts con engagement (gte filter)
    mock_client.table.return_value.select.return_value.gte.return_value.execute.return_value = MagicMock(data=posts_engagement or [])
    # posts completos (sin filter)
    mock_client.table.return_value.select.return_value.execute.return_value = MagicMock(data=posts_completos or [])
    # upsert
    mock_client.table.return_value.upsert.return_value.execute.return_value = MagicMock(data=[])
    return mock_client


def test_calculate_social_influence_retorna_65_actores():
    """calculate_social_influence() debe retornar dict con los 65 actor_ids."""
    from processing.influence_scorer import calculate_social_influence

    mock_client = _mock_supabase_para_social_influence()
    with patch("processing.influence_scorer.SUPABASE_URL", "https://fake.supabase.co"), \
         patch("processing.influence_scorer.SUPABASE_KEY", "fake_key"), \
         patch("supabase.create_client", return_value=mock_client):
        resultado = calculate_social_influence()

    assert isinstance(resultado, dict)
    assert len(resultado) == 65


def test_node_size_entre_10_y_55():
    """node_size de cada actor siempre debe estar entre 10 y 55."""
    from processing.influence_scorer import calculate_social_influence

    mock_client = _mock_supabase_para_social_influence()
    with patch("processing.influence_scorer.SUPABASE_URL", "https://fake.supabase.co"), \
         patch("processing.influence_scorer.SUPABASE_KEY", "fake_key"), \
         patch("supabase.create_client", return_value=mock_client):
        resultado = calculate_social_influence()

    for aid, data in resultado.items():
        size = data["node_size"]
        assert 10 <= size <= 55, f"{aid}: node_size={size} fuera de rango [10,55]"


def test_influencia_social_entre_0_y_1():
    """influencia_social de cada actor siempre debe estar en [0, 1]."""
    from processing.influence_scorer import calculate_social_influence

    mock_client = _mock_supabase_para_social_influence()
    with patch("processing.influence_scorer.SUPABASE_URL", "https://fake.supabase.co"), \
         patch("processing.influence_scorer.SUPABASE_KEY", "fake_key"), \
         patch("supabase.create_client", return_value=mock_client):
        resultado = calculate_social_influence()

    for aid, data in resultado.items():
        inf = data["influencia_social"]
        assert 0.0 <= inf <= 1.0, f"{aid}: influencia_social={inf} fuera de [0,1]"


def test_social_influence_actor_sin_datos_node_size_minimo():
    """Actor sin engagement ni PageRank recibe node_size>=10, sin excepción."""
    from processing.influence_scorer import calculate_social_influence

    mock_client = _mock_supabase_para_social_influence()
    with patch("processing.influence_scorer.SUPABASE_URL", "https://fake.supabase.co"), \
         patch("processing.influence_scorer.SUPABASE_KEY", "fake_key"), \
         patch("supabase.create_client", return_value=mock_client):
        resultado = calculate_social_influence()

    for aid, data in resultado.items():
        assert data["node_size"] is not None
        assert data["node_size"] >= 10.0


def test_social_influence_engagement_formula():
    """replies×4 + likes×3 + RT×2 + views×1 = engagement_bruto correcto."""
    from processing.influence_scorer import calculate_social_influence

    # Post de milei con engagement conocido: replies=100, likes=200, RT=50, views=1000
    # 100*4 + 200*3 + 50*2 + 1000*1 = 400 + 600 + 100 + 1000 = 2100
    posts_eng = [{
        "actor_id": "milei_javier",
        "reply_count": 100,
        "like_count": 200,
        "retweet_count": 50,
        "view_count": 1000,
    }]
    mock_client = _mock_supabase_para_social_influence(posts_engagement=posts_eng)
    with patch("processing.influence_scorer.SUPABASE_URL", "https://fake.supabase.co"), \
         patch("processing.influence_scorer.SUPABASE_KEY", "fake_key"), \
         patch("supabase.create_client", return_value=mock_client):
        resultado = calculate_social_influence()

    assert resultado["milei_javier"]["engagement_bruto"] == 2100


def test_social_influence_layout_nodos_tienen_posicion_xy():
    """Todos los nodos del grafo deben tener atributos x e y tras el layout."""
    from graph.build_graph import build_influence_graph

    with patch("graph.build_graph._leer_pagerank_supabase", return_value={}), \
         patch("graph.build_graph._leer_social_influence_supabase", return_value={}), \
         patch("graph.build_graph._leer_posts_supabase", return_value=[]):
        G = build_influence_graph()

    for aid, data in G.nodes(data=True):
        assert "x" in data, f"{aid}: falta atributo x"
        assert "y" in data, f"{aid}: falta atributo y"
        assert isinstance(data["x"], float)
        assert isinstance(data["y"], float)

    # ED debe tener x promedio mayor que EI (layout ideológico preservado en promedio)
    x_ed = [d["x"] for _, d in G.nodes(data=True) if d.get("espectro") == "ED"]
    x_ei = [d["x"] for _, d in G.nodes(data=True) if d.get("espectro") == "EI"]
    if x_ed and x_ei:
        assert sum(x_ed) / len(x_ed) > sum(x_ei) / len(x_ei), \
            "Promedio x de ED debe ser mayor que EI (derecha > izquierda)"
