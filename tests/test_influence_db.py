"""
test_influence_db.py — Tests para los rankings _from_db y la resiliencia
del synchrony_detector ante columna faltante.

Sin red — todos usan mocks de Supabase/feedparser.
"""

import sys
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock, call

sys.path.insert(0, str(Path(__file__).parent.parent))


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_client_with_data(rows: list[dict]):
    """
    Crea un mock de supabase create_client que devuelve 'rows' en cualquier
    encadenamiento de .table().select().eq().execute() o .table().select().execute().
    """
    client = MagicMock()
    chain = MagicMock()
    chain.execute.return_value.data = rows
    # Soportar encadenamientos: .select().eq() y .select() directo
    chain.eq.return_value = chain
    chain.select.return_value = chain
    client.table.return_value.select.return_value = chain
    client.table.return_value.upsert.return_value.execute.return_value = MagicMock()
    return client


# ── get_influence_ranking_from_db ─────────────────────────────────────────────

class TestGetInfluenceRankingFromDb:

    def test_devuelve_lista_vacia_sin_credenciales(self, monkeypatch):
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_URL", "")
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_KEY", "")
        from processing.influence_scorer import get_influence_ranking_from_db
        assert get_influence_ranking_from_db() == []

    def test_devuelve_ranking_ordenado(self, monkeypatch):
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_KEY", "key")
        rows = [
            {"actor_id": "milei_javier",       "pagerank_score": 0.05},
            {"actor_id": "kirchner_cristina",   "pagerank_score": 0.03},
            {"actor_id": "macri_mauricio",      "pagerank_score": 0.07},
        ]
        client = _make_client_with_data(rows)
        with patch("supabase.create_client", return_value=client):
            from processing.influence_scorer import get_influence_ranking_from_db
            result = get_influence_ranking_from_db(top_n=3)

        assert len(result) == 3
        assert result[0]["posicion"] == 1
        assert result[0]["actor_id"] == "macri_mauricio"   # mayor score
        assert result[1]["posicion"] == 2
        assert result[2]["posicion"] == 3

    def test_respeta_top_n(self, monkeypatch):
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_KEY", "key")
        rows = [{"actor_id": f"actor_{i}", "pagerank_score": float(i)} for i in range(20)]
        client = _make_client_with_data(rows)
        with patch("supabase.create_client", return_value=client):
            from processing.influence_scorer import get_influence_ranking_from_db
            result = get_influence_ranking_from_db(top_n=5)
        assert len(result) == 5

    def test_filtra_por_espectro_excluye_otros(self, monkeypatch):
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_KEY", "key")
        rows = [
            {"actor_id": "milei_javier",      "pagerank_score": 0.05},
            {"actor_id": "kirchner_cristina", "pagerank_score": 0.04},
        ]
        client = _make_client_with_data(rows)
        with patch("supabase.create_client", return_value=client):
            from processing.influence_scorer import get_influence_ranking_from_db
            result_ed = get_influence_ranking_from_db(top_n=10, cluster="ED")
            result_ei = get_influence_ranking_from_db(top_n=10, cluster="EI")

        # milei es ED, kirchner es EI
        ids_ed = {r["actor_id"] for r in result_ed}
        ids_ei = {r["actor_id"] for r in result_ei}
        assert "kirchner_cristina" not in ids_ed
        assert "milei_javier" not in ids_ei

    def test_db_vacia_llama_fallback(self, monkeypatch):
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_KEY", "key")
        client = _make_client_with_data([])
        fallback_llamado = {"v": False}

        def mock_fallback(*a, **kw):
            fallback_llamado["v"] = True
            return []

        with patch("supabase.create_client", return_value=client), \
             patch("processing.influence_scorer.get_influence_ranking", side_effect=mock_fallback):
            from processing.influence_scorer import get_influence_ranking_from_db
            get_influence_ranking_from_db()

        assert fallback_llamado["v"] is True

    def test_error_supabase_devuelve_lista_vacia(self, monkeypatch):
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_KEY", "key")
        with patch("supabase.create_client", side_effect=Exception("conexión fallida")):
            from processing.influence_scorer import get_influence_ranking_from_db
            result = get_influence_ranking_from_db()
        assert result == []


# ── get_social_influence_ranking_from_db ──────────────────────────────────────

class TestGetSocialInfluenceRankingFromDb:

    def test_devuelve_lista_vacia_sin_credenciales(self, monkeypatch):
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_URL", "")
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_KEY", "")
        from processing.influence_scorer import get_social_influence_ranking_from_db
        assert get_social_influence_ranking_from_db() == []

    def test_devuelve_ranking_ordenado_por_influencia(self, monkeypatch):
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_KEY", "key")
        rows = [
            {"actor_id": "milei_javier",      "influencia_social": 0.80, "engagement_bruto": 1000, "node_size": 30},
            {"actor_id": "macri_mauricio",    "influencia_social": 0.50, "engagement_bruto": 500,  "node_size": 20},
            {"actor_id": "kirchner_cristina", "influencia_social": 0.70, "engagement_bruto": 800,  "node_size": 25},
        ]
        client = _make_client_with_data(rows)
        with patch("supabase.create_client", return_value=client):
            from processing.influence_scorer import get_social_influence_ranking_from_db
            result = get_social_influence_ranking_from_db(top_n=3)

        assert result[0]["actor_id"] == "milei_javier"        # 0.80
        assert result[1]["actor_id"] == "kirchner_cristina"   # 0.70
        assert result[2]["actor_id"] == "macri_mauricio"      # 0.50
        assert result[0]["posicion"] == 1

    def test_db_vacia_llama_fallback(self, monkeypatch):
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setattr("processing.influence_scorer.SUPABASE_KEY", "key")
        client = _make_client_with_data([])
        fallback_llamado = {"v": False}

        def mock_fallback(*a, **kw):
            fallback_llamado["v"] = True
            return []

        with patch("supabase.create_client", return_value=client), \
             patch("processing.influence_scorer.get_social_influence_ranking", side_effect=mock_fallback):
            from processing.influence_scorer import get_social_influence_ranking_from_db
            get_social_influence_ranking_from_db()

        assert fallback_llamado["v"] is True


# ── synchrony guardar_en_supabase — resiliencia a columna faltante ─────────────

class TestSynchronyGuardarResiliencia:

    def _resultados(self, n=3):
        return [
            {
                "actor_a": f"actor_a_{i}", "actor_b": f"actor_b_{i}",
                "sync_score": 0.8, "ratio": 3.5,
                "ventanas_sincronizadas": 5,
                "es_ruido_probable": False,
                "es_significativo": True,
            }
            for i in range(n)
        ]

    def test_guarda_sin_errores(self, monkeypatch):
        monkeypatch.setattr("processing.synchrony_detector.SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setattr("processing.synchrony_detector.SUPABASE_KEY", "key")
        client = MagicMock()
        client.table.return_value.upsert.return_value.execute.return_value = MagicMock()
        with patch("supabase.create_client", return_value=client):
            from processing.synchrony_detector import guardar_en_supabase
            guardar_en_supabase(self._resultados())
        client.table.return_value.upsert.assert_called_once()

    def test_reintenta_sin_columna_cuando_falla(self, monkeypatch):
        monkeypatch.setattr("processing.synchrony_detector.SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setattr("processing.synchrony_detector.SUPABASE_KEY", "key")
        client = MagicMock()
        upsert_calls = []

        def upsert_side(rows, **kw):
            upsert_calls.append(rows)
            if len(upsert_calls) == 1:
                raise Exception("column es_ruido_probable does not exist")
            mock = MagicMock()
            mock.execute.return_value = MagicMock()
            return mock

        client.table.return_value.upsert.side_effect = upsert_side
        with patch("supabase.create_client", return_value=client):
            from processing.synchrony_detector import guardar_en_supabase
            guardar_en_supabase(self._resultados())

        assert len(upsert_calls) == 2
        assert "es_ruido_probable" in upsert_calls[0][0]
        assert "es_ruido_probable" not in upsert_calls[1][0]

    def test_lista_vacia_no_toca_supabase(self, monkeypatch):
        monkeypatch.setattr("processing.synchrony_detector.SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setattr("processing.synchrony_detector.SUPABASE_KEY", "key")
        client = MagicMock()
        with patch("supabase.create_client", return_value=client):
            from processing.synchrony_detector import guardar_en_supabase
            guardar_en_supabase([])
        client.table.assert_not_called()

    def test_solo_significativos_se_guardan(self, monkeypatch):
        monkeypatch.setattr("processing.synchrony_detector.SUPABASE_URL", "https://x.supabase.co")
        monkeypatch.setattr("processing.synchrony_detector.SUPABASE_KEY", "key")
        client = MagicMock()
        client.table.return_value.upsert.return_value.execute.return_value = MagicMock()

        resultados = self._resultados(3)
        resultados[0]["es_significativo"] = False
        resultados[1]["es_significativo"] = False  # solo actor_a_2 es significativo

        with patch("supabase.create_client", return_value=client):
            from processing.synchrony_detector import guardar_en_supabase
            guardar_en_supabase(resultados)

        rows = client.table.return_value.upsert.call_args[0][0]
        assert len(rows) == 1
        assert rows[0]["actor_a"] == "actor_a_2"


# ── Timeout en scrapers ───────────────────────────────────────────────────────

class TestTimeoutScraper:

    def test_rss_scraper_setea_y_restaura_timeout(self):
        """Verifica que fetch_feed setea el timeout y lo restaura."""
        import socket
        timeouts_vistos = []
        original = socket.getdefaulttimeout()
        orig_set = socket.setdefaulttimeout

        def track_timeout(t):
            timeouts_vistos.append(t)
            orig_set(t)

        mock_feed = MagicMock()
        mock_feed.bozo = False
        mock_feed.entries = [{"title": "t", "link": "http://x.com"}]

        with patch("feedparser.parse", return_value=mock_feed), \
             patch("socket.setdefaulttimeout", side_effect=track_timeout):
            from scrapers.rss_scraper import fetch_feed
            fetch_feed("https://www.lanacion.com.ar/rss/")

        # Debe haberse seteado al menos 2 veces: una al valor de config, otra al original
        assert len(timeouts_vistos) >= 2
        # Último valor seteado = restauración del original
        assert timeouts_vistos[-1] == original

    def test_official_docs_setea_timeout(self):
        """Verifica que _fetch_rss setea timeout durante el parse."""
        timeouts_vistos = []
        orig = __import__("socket").setdefaulttimeout

        def track(t):
            timeouts_vistos.append(t)
            orig(t)

        mock_feed = MagicMock()
        mock_feed.bozo = False
        mock_feed.entries = []

        with patch("feedparser.parse", return_value=mock_feed), \
             patch("socket.setdefaulttimeout", side_effect=track):
            from scrapers.official_docs_scraper import _fetch_rss
            _fetch_rss("https://www.casarosada.gob.ar/rss/discursos.rss", 10)

        assert len(timeouts_vistos) >= 1
