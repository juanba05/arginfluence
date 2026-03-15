# ESTADO del Proyecto — ArgInfluence

## Estado actual

**Fase:** 1 — Infraestructura base completa
**Fecha última actualización:** 2026-03-15
**Estado general:** Supabase configurado y operativo. Scraper RSS funcional. Todos los smoke tests pasando.

## Qué está hecho

- [x] Documentación de proyecto aprobada (v3)
- [x] CLAUDE.md con reglas del agente
- [x] seed_actors.json con 65 actores
- [x] ideology_labels.json con etiquetas iniciales
- [x] Estructura de carpetas del proyecto
- [x] Entorno virtual Python (venv) — Python 3.13.5
- [x] config.py
- [x] .gitignore
- [x] Dependencias instaladas en venv (spaCy, Supabase, etc.)
- [x] .env con credenciales reales
- [x] Cuenta Supabase configurada (tablas actors y posts creadas, RLS activo)
- [x] 65 actores cargados en Supabase
- [x] Smoke tests escritos
- [x] Smoke tests pasando (17/18 sin red, 1 skip esperado)

## Qué falta (próxima sesión)

1. scrapers/twitter_scraper.py (twscrape + fallback RSS automático)
2. scrapers/youtube_scraper.py
3. processing/embeddings.py (sentence-transformers MiniLM)
4. processing/sentiment.py (pysentimiento)
5. graph/build_graph.py (NetworkX + PageRank)
6. dashboard/app.py (Streamlit con botón "Actualizar y Analizar")

## Bugs conocidos

- Python 3.13.5 instalado (CLAUDE.md especifica 3.11). Monitorear compatibilidad al instalar paquetes NLP pesados (spaCy, pysentimiento).

## Decisiones de arquitectura importantes

- Scraping: botón manual únicamente, nunca automático
- BD principal: Supabase (nube, gratis)
- Cache local: SQLite solo para sesión activa
- Twitter: twscrape con fallback automático a RSS
- RAM target: < 2GB en procesamiento, < 300MB en reposo
- Modelos NLP: spaCy es_core_news_lg + MiniLM-L6 (liviano)

## Notas del desarrollador

- 2026-03-15: Primera sesión. Estructura base creada. venv en Python 3.13.5 (verificar compatibilidad de paquetes NLP al instalar).
