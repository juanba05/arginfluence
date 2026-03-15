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
    """get_actor_topics devuelve lista con tema, score y peso_relativo."""
    from processing.topic_detection import get_actor_topics
    from config import TOPIC_CANDIDATES

    posts_falsos = [{"titulo": "El dólar subió hoy", "resumen": "Inflación récord"}]
    respuesta_hf = {
        "labels": TOPIC_CANDIDATES,
        "scores": [0.8, 0.1] + [0.01] * (len(TOPIC_CANDIDATES) - 2),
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
