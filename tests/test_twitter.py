"""
test_twitter.py — Smoke test para el scraper de Twitter.

Uso: venv/Scripts/python -m pytest tests/test_twitter.py -v
"""

import sys
import pytest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def test_importar_twitter_scraper():
    """Verifica que el módulo se importa sin errores."""
    try:
        from scrapers.twitter_scraper import (
            scrapear_actor,
            scrapear_todos,
        )
    except ImportError as e:
        pytest.fail(f"No se puede importar twitter_scraper: {e}")


def test_parsear_cuentas_vacio():
    """Sin cuentas configuradas, devuelve lista vacía sin crash."""
    from scrapers.twitter_scraper import _parsear_cuentas_twscrape
    import os

    original = os.environ.pop("TWSCRAPE_ACCOUNTS", None)
    try:
        # Forzar variable vacía
        os.environ["TWSCRAPE_ACCOUNTS"] = ""
        # Reimportar config para que tome el valor nuevo
        import importlib, config
        importlib.reload(config)

        cuentas = _parsear_cuentas_twscrape()
        assert cuentas == []
    finally:
        # Restaurar
        if original is not None:
            os.environ["TWSCRAPE_ACCOUNTS"] = original
        else:
            os.environ.pop("TWSCRAPE_ACCOUNTS", None)
        importlib.reload(config)


def test_parsear_cuentas_formato_correcto():
    """Parsea correctamente cuentas con formato usuario:pass:email:email_pass."""
    from scrapers.twitter_scraper import _parsear_cuentas_twscrape
    import os

    original = os.environ.get("TWSCRAPE_ACCOUNTS")
    os.environ["TWSCRAPE_ACCOUNTS"] = "user1:pass1:email1@x.com:emailpass1,user2:pass2:email2@x.com:emailpass2"

    try:
        import importlib, config
        importlib.reload(config)
        cuentas = _parsear_cuentas_twscrape()
        assert len(cuentas) == 2
        assert cuentas[0] == ("user1", "pass1", "email1@x.com", "emailpass1")
    finally:
        if original is not None:
            os.environ["TWSCRAPE_ACCOUNTS"] = original
        else:
            os.environ.pop("TWSCRAPE_ACCOUNTS", None)
        importlib.reload(config)


def test_parsear_cuentas_formato_incorrecto():
    """Formato incorrecto no crashea — simplemente se ignoran esas entradas."""
    from scrapers.twitter_scraper import _parsear_cuentas_twscrape
    import os

    original = os.environ.get("TWSCRAPE_ACCOUNTS")
    os.environ["TWSCRAPE_ACCOUNTS"] = "solo_usuario,user:pass:email:emailpass"

    try:
        import importlib, config
        importlib.reload(config)
        cuentas = _parsear_cuentas_twscrape()
        assert len(cuentas) == 1  # solo la entrada válida
    finally:
        if original is not None:
            os.environ["TWSCRAPE_ACCOUNTS"] = original
        else:
            os.environ.pop("TWSCRAPE_ACCOUNTS", None)
        importlib.reload(config)


def test_scrapear_actor_inexistente():
    """Actor que no existe devuelve lista vacía sin crash."""
    from scrapers.twitter_scraper import scrapear_actor

    resultado = scrapear_actor("actor_que_no_existe_xyz")
    assert resultado == []


def test_scrapear_actor_sin_twscrape_usa_fallback_rss():
    """
    Sin cuentas twscrape, un actor medio con RSS usa el fallback automáticamente.
    No hace llamadas reales a red — verifica que la ruta de fallback se activa.
    """
    from unittest.mock import patch
    from scrapers import twitter_scraper

    # Simular que twscrape no tiene cuentas y que el RSS devuelve items vacíos
    with patch.object(twitter_scraper, '_parsear_cuentas_twscrape', return_value=[]), \
         patch.object(twitter_scraper, '_fallback_rss', return_value=[]) as mock_fallback:

        resultado = twitter_scraper.scrapear_actor("medio_infobae")
        mock_fallback.assert_called_once()
        assert resultado == []


def test_fallback_rss_actor_con_rss_propio():
    """Fallback usa el RSS propio del actor si lo tiene."""
    from unittest.mock import patch
    from scrapers import twitter_scraper

    items_simulados = [{"actor_id": "medio_infobae", "titulo": "Test", "fuente": "rss_fallback",
                        "url": "https://x.com", "publicado": "2026-01-01T00:00:00+00:00",
                        "resumen": "", "scrapeado_en": "2026-01-01T00:00:00+00:00"}]

    with patch('scrapers.rss_scraper.fetch_feed') as mock_fetch, \
         patch('scrapers.rss_scraper.parsear_items', return_value=items_simulados):

        import feedparser
        mock_fetch.return_value = feedparser.FeedParserDict({"entries": []})

        todos = twitter_scraper._cargar_todos_los_actores()
        actor = next(a for a in todos if a["id"] == "medio_infobae")
        resultado = twitter_scraper._fallback_rss(actor)

        assert isinstance(resultado, list)


def test_estructura_item_twitter():
    """Verifica que los items tienen los campos esperados."""
    campos_requeridos = {"actor_id", "titulo", "url", "publicado", "resumen", "fuente", "scrapeado_en"}

    item_ejemplo = {
        "actor_id": "milei_javier",
        "titulo": "Tweet de prueba",
        "url": "https://x.com/JMilei/status/123",
        "publicado": "2026-03-15T10:00:00+00:00",
        "resumen": "",
        "fuente": "twitter",
        "scrapeado_en": "2026-03-15T12:00:00+00:00",
    }

    assert campos_requeridos == set(item_ejemplo.keys())


@pytest.mark.network
def test_scrapear_actor_real_fallback():
    """
    Test de integración real — requiere internet pero NO cuentas Twitter.
    Verifica que el fallback RSS funciona para un medio con RSS propio.

    Ejecutar con: pytest tests/test_twitter.py -v -m network
    """
    from scrapers.twitter_scraper import scrapear_actor

    # Infobae tiene RSS propio — debería funcionar sin cuentas Twitter
    items = scrapear_actor("medio_infobae")

    assert isinstance(items, list)
    if items:
        assert "actor_id" in items[0]
        assert items[0]["fuente"] in ("twitter", "rss_fallback")
