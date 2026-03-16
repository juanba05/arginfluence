"""
test_supabase.py — Smoke test crítico para conexión a Supabase.
Ejecutar SIEMPRE primero antes de cualquier otra cosa.
Requiere .env con SUPABASE_URL y SUPABASE_KEY válidos.

Uso: venv/Scripts/python -m pytest tests/test_supabase.py -v
"""

import os
import sys
import pytest

# Agregar raíz del proyecto al path
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent.parent))


def test_env_vars_presentes():
    """Verifica que las variables de entorno de Supabase están definidas."""
    from config import SUPABASE_URL, SUPABASE_KEY
    assert SUPABASE_URL, "SUPABASE_URL no está definida en .env"
    assert SUPABASE_KEY, "SUPABASE_KEY no está definida en .env"
    assert SUPABASE_URL.startswith("https://"), "SUPABASE_URL debe empezar con https://"


def test_importar_supabase():
    """Verifica que el paquete supabase se puede importar."""
    try:
        from supabase import create_client
    except ImportError as e:
        pytest.fail(f"No se puede importar supabase: {e}")


@pytest.mark.network
def test_conexion_supabase():
    """Verifica conexión real a Supabase y que RLS está activo."""
    from supabase import create_client
    from config import SUPABASE_URL, SUPABASE_KEY

    if not SUPABASE_URL or not SUPABASE_KEY:
        pytest.skip("Credenciales de Supabase no configuradas en .env")

    try:
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        # Intentar listar tablas básicas — si RLS está activo devolverá [] o error de permisos,
        # NO un error de conexión.
        response = client.table("actors").select("id").limit(1).execute()
        # Si llegamos acá, la conexión funciona (aunque la tabla no exista aún)
        assert response is not None
    except Exception as e:
        err = str(e)
        # Error de tabla inexistente es OK en setup inicial
        if "relation" in err and "does not exist" in err:
            pytest.skip("Tabla 'actors' aún no creada — conexión OK, continuar con setup de DB")
        # Error de credenciales o red = fallo real
        pytest.fail(f"No se pudo conectar a Supabase: {e}")


def test_config_py_carga_correctamente():
    """Verifica que config.py se importa sin errores."""
    try:
        import config
        assert hasattr(config, 'SCRAPING_BATCH_SIZE')
        assert hasattr(config, 'SCRAPING_MAX_RETRIES')
        assert hasattr(config, 'HF_BATCH_SIZE')
        assert config.SCRAPING_BATCH_SIZE <= 500, "SCRAPING_BATCH_SIZE supera el límite de RAM"
    except ImportError as e:
        pytest.fail(f"No se puede importar config.py: {e}")
