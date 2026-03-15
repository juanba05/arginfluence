# ESTADO del Proyecto — ArgInfluence

## Estado actual

**Fase:** 2 — Pipeline de procesamiento completo
**Fecha última actualización:** 2026-03-15
**Estado general:** Scrapers RSS y Twitter funcionando. Pipeline NLP via HuggingFace API completo. 43/43 tests pasando.

## Qué está hecho

- [x] Documentación de proyecto aprobada (v3)
- [x] CLAUDE.md con reglas del agente
- [x] seed_actors.json con 65 actores
- [x] ideology_labels.json con etiquetas iniciales
- [x] Estructura de carpetas del proyecto
- [x] Entorno virtual Python (venv) — Python 3.13.5 — ~400MB en disco
- [x] config.py (incluye sección HuggingFace + TOPIC_CANDIDATES)
- [x] .gitignore
- [x] .env con credenciales (Supabase + HuggingFace key pendiente de completar)
- [x] Supabase configurado — tablas actors, posts, influence_scores — RLS activo
- [x] 65 actores cargados en Supabase
- [x] scrapers/rss_scraper.py — completo y testeado
- [x] scrapers/twitter_scraper.py — twscrape + fallback RSS automático
- [x] processing/embeddings.py — HuggingFace Inference API, batches, retries
- [x] processing/sentiment.py — análisis sentimiento + resumen por actor
- [x] processing/topic_detection.py — zero-shot classification BART
- [x] processing/influence_scorer.py — PageRank NetworkX + guardado en Supabase
- [x] Smoke tests: 43/43 pasando (sin red), 4 tests @network disponibles

## Qué falta (próxima sesión)

1. scrapers/youtube_scraper.py
2. processing/emerging_actors.py (detectar @handles nuevos no en seed_actors)
3. graph/build_graph.py + graph/export_viz.py (Pyvis)
4. dashboard/app.py (Streamlit — botón "Actualizar y Analizar")
5. run_pipeline.py (orquestador completo)
6. Completar HUGGINGFACE_API_KEY en .env para tests @network reales
7. Limpiar lib/, __pycache__ y actualizar .gitignore (pendiente del diagnóstico)

## Bugs conocidos

- pyiceberg y scipy son dependencias indirectas de supabase/networkx — NO desinstalar
- IPython es dependencia de Pyvis — NO desinstalar
- Python 3.13.5 (CLAUDE.md especifica 3.11) — sin problemas hasta ahora

## Decisiones de arquitectura importantes

- Scraping: botón manual únicamente, nunca automático
- BD principal: Supabase (nube, gratis)
- Cache local: SQLite solo para sesión activa
- NLP: HuggingFace Inference API (sin modelos locales, sin GPU)
- Twitter: twscrape con fallback automático a RSS
- RAM target: < 2GB en procesamiento, < 300MB en reposo
- PageRank: calculado con NetworkX sobre grafo de menciones reales

## Notas del desarrollador

- 2026-03-15: Setup inicial, scrapers RSS y Twitter, Supabase configurado
- 2026-03-15: Pipeline NLP completo (embeddings, sentiment, topics, influence_scorer)
  - spaCy/PyTorch/BERTopic desinstalados — reemplazados por HuggingFace API
  - venv reducido de 2.3GB a ~400MB
  - scipy y pyiceberg reinstalados (dependencias de networkx y supabase)
