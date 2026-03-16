"""
test_rss.py — Smoke test para el scraper RSS.

Uso: venv/Scripts/python -m pytest tests/test_rss.py -v
"""

import sys
import pytest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def test_importar_rss_scraper():
    """Verifica que el módulo se importa sin errores."""
    try:
        from scrapers.rss_scraper import (
            cargar_actores_con_rss,
            fetch_feed,
            parsear_items,
            scrapear_actor,
            scrapear_todos,
        )
    except ImportError as e:
        pytest.fail(f"No se puede importar rss_scraper: {e}")


def test_cargar_actores_con_rss():
    """Verifica que carga actores con RSS y filtra los que no tienen."""
    from scrapers.rss_scraper import cargar_actores_con_rss

    actores = cargar_actores_con_rss()

    assert isinstance(actores, list)
    assert len(actores) > 0, "Debe haber al menos un actor con RSS"

    # Todos deben tener RSS definido y ser activos
    for a in actores:
        assert a.get("rss"), f"Actor sin RSS en la lista: {a['id']}"
        assert a.get("activo"), f"Actor inactivo en la lista: {a['id']}"

    # C5N no tiene RSS — no debe aparecer
    ids = [a["id"] for a in actores]
    assert "medio_c5n" not in ids, "medio_c5n no tiene RSS y no debería estar en la lista"


def test_actores_rss_esperados():
    """Verifica que los medios con RSS conocido están presentes."""
    from scrapers.rss_scraper import cargar_actores_con_rss

    actores = cargar_actores_con_rss()
    ids = {a["id"] for a in actores}

    # TN, Página 12 y El Destape removidos: no tienen feed RSS válido (404)
    esperados = {
        "medio_lanacion",
        "medio_clarin",
        "medio_infobae",
        "medio_ambito",
        "medio_perfil",
    }
    faltantes = esperados - ids
    assert not faltantes, f"Medios con RSS que no aparecen: {faltantes}"


def test_normalizar_fecha_sin_fecha():
    """Verifica que normalizar_fecha devuelve ISO 8601 aunque la entrada no tenga fecha."""
    from scrapers.rss_scraper import normalizar_fecha
    import feedparser

    # Entrada mínima sin fecha
    entry = feedparser.FeedParserDict()
    fecha = normalizar_fecha(entry)

    assert isinstance(fecha, str)
    assert "T" in fecha, "La fecha debe estar en formato ISO 8601"


def test_parsear_items_estructura():
    """Verifica que parsear_items devuelve la estructura correcta."""
    from scrapers.rss_scraper import parsear_items
    import feedparser

    # Feed simulado mínimo
    feed = feedparser.FeedParserDict()
    feed["entries"] = [
        feedparser.FeedParserDict({
            "title": "Título de prueba",
            "link": "https://ejemplo.com/nota",
            "summary": "Resumen de prueba",
        })
    ]

    items = parsear_items(feed, "medio_test")

    assert len(items) == 1
    item = items[0]
    campos = {"actor_id", "titulo", "url", "publicado", "resumen", "fuente", "scrapeado_en"}
    assert campos == set(item.keys()), f"Campos incorrectos: {set(item.keys())}"
    assert item["actor_id"] == "medio_test"
    assert item["fuente"] == "rss"
    assert item["titulo"] == "Título de prueba"


def test_parsear_items_sin_titulo_o_url():
    """Verifica que items sin título o URL son descartados."""
    from scrapers.rss_scraper import parsear_items
    import feedparser

    feed = feedparser.FeedParserDict()
    feed["entries"] = [
        feedparser.FeedParserDict({"title": "", "link": "https://ejemplo.com"}),
        feedparser.FeedParserDict({"title": "Algo", "link": ""}),
        feedparser.FeedParserDict({"title": "Válido", "link": "https://ejemplo.com/ok"}),
    ]

    items = parsear_items(feed, "test")
    assert len(items) == 1, "Solo debe quedar el item con título y URL"


def test_scrapear_actor_inexistente():
    """Verifica que scrapear un actor sin RSS devuelve lista vacía sin crash."""
    from scrapers.rss_scraper import scrapear_actor

    resultado = scrapear_actor("actor_que_no_existe_xyz")
    assert resultado == []


def test_fetch_feed_url_invalida():
    """Verifica que fetch_feed devuelve None ante URL inválida (no lanza excepción)."""
    from scrapers.rss_scraper import fetch_feed

    # URL claramente inválida
    resultado = fetch_feed("https://url-que-no-existe-arginfluence-xyz.com/rss")
    # Puede devolver None o un feed vacío — nunca debe lanzar excepción
    # feedparser es muy permisivo, puede devolver feed con bozo=True
    assert resultado is None or hasattr(resultado, "entries")


@pytest.mark.network
def test_scrapear_actor_real():
    """
    Test de integración real — requiere conexión a internet.
    Ejecutar con: pytest tests/test_rss.py -v -m network

    Scrape Infobae (feed más estable) y verifica estructura básica.
    """
    from scrapers.rss_scraper import scrapear_actor

    items = scrapear_actor("medio_infobae")

    assert isinstance(items, list)
    if items:  # puede estar vacío si el feed falló
        item = items[0]
        assert "titulo" in item
        assert "url" in item
        assert item["url"].startswith("http")
        assert item["actor_id"] == "medio_infobae"
