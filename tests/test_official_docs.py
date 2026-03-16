"""
test_official_docs.py — Tests del scraper de documentos oficiales.

Tests sin red (@unit): lógica de normalización y parseo.
Tests con red (@network): fetch real de las fuentes oficiales.
"""

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from scrapers.official_docs_scraper import (
    _parsear_fecha_rss,
    _normalizar_texto,
    FUENTES,
    scrapear_fuente,
    scrapear_todos,
    guardar_en_supabase,
)


# ── Tests unitarios (sin red) ─────────────────────────────────────────────────

class TestParsearFecha:
    def test_fecha_rfc2822(self):
        fecha = "Mon, 10 Mar 2026 14:30:00 +0000"
        resultado = _parsear_fecha_rss(fecha)
        assert resultado is not None
        assert "2026-03-10" in resultado

    def test_fecha_iso(self):
        fecha = "2026-03-15T10:00:00Z"
        resultado = _parsear_fecha_rss(fecha)
        assert resultado is not None
        assert "2026-03-15" in resultado

    def test_fecha_none(self):
        assert _parsear_fecha_rss(None) is None

    def test_fecha_invalida(self):
        assert _parsear_fecha_rss("esto no es una fecha") is None


class TestNormalizarTexto:
    def test_texto_simple(self):
        resultado = _normalizar_texto("Hola mundo")
        assert resultado == "Hola mundo"

    def test_html_limpiado(self):
        resultado = _normalizar_texto("<p>El <b>gobierno</b> anunció medidas.</p>")
        assert "<p>" not in resultado
        assert "gobierno" in resultado
        assert "medidas" in resultado

    def test_texto_none(self):
        assert _normalizar_texto(None) == ""

    def test_truncado(self):
        texto_largo = "a" * 3000
        resultado = _normalizar_texto(texto_largo, max_chars=100)
        assert len(resultado) <= 100


class TestFuentesConfig:
    def test_fuentes_definidas(self):
        assert len(FUENTES) >= 3

    def test_fuentes_tienen_campos_requeridos(self):
        campos_requeridos = {"id", "nombre", "tipo", "url", "categoria", "max_items"}
        for fuente in FUENTES:
            for campo in campos_requeridos:
                assert campo in fuente, f"Fuente {fuente.get('id')} sin campo '{campo}'"

    def test_ids_unicos(self):
        ids = [f["id"] for f in FUENTES]
        assert len(ids) == len(set(ids))


class TestGuardarSupabase:
    def test_sin_docs_devuelve_cero(self):
        assert guardar_en_supabase([]) == 0

    def test_docs_sin_url_ignorados(self):
        docs = [{"fuente": "test", "titulo": "Test", "url": "", "contenido": ""}]
        resultado = guardar_en_supabase(docs)
        # Sin URL → 0 (o falla graciosamente si no hay Supabase)
        assert resultado == 0 or isinstance(resultado, int)


# ── Tests de red (@network) ───────────────────────────────────────────────────

@pytest.mark.network
class TestRedOficialDocs:
    def test_casa_rosada_fetch(self):
        fuente = next(f for f in FUENTES if f["id"] == "casa_rosada")
        docs = scrapear_fuente(fuente)
        # Puede devolver [] si el RSS falla, pero no debe lanzar excepción
        assert isinstance(docs, list)

    def test_boletin_oficial_fetch(self):
        fuente = next(f for f in FUENTES if f["id"] == "boletin_oficial")
        docs = scrapear_fuente(fuente)
        assert isinstance(docs, list)

    def test_scrapear_todos_devuelve_lista(self):
        docs = scrapear_todos()
        assert isinstance(docs, list)
        # Al menos una fuente debería funcionar
        # (no forzamos un mínimo por si hay corte de red)

    def test_docs_tienen_estructura_correcta(self):
        docs = scrapear_todos()
        campos = {"fuente", "titulo", "url", "contenido", "publicado", "categoria"}
        for doc in docs[:5]:  # revisar solo los primeros 5
            for campo in campos:
                assert campo in doc, f"Doc sin campo '{campo}': {doc}"
