# ESTADO del Proyecto — ArgInfluence

## Estado actual

**Fase:** 3 — Ciclo completo end-to-end funcionando
**Fecha última actualización:** 2026-03-15
**Estado general:** Pipeline completo de 10 etapas operativo. Dashboard Streamlit listo. 69/69 tests pasando (sin red), 5 tests @network disponibles.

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
- [x] processing/topic_detection.py — zero-shot classification BART (1 req/actor)
- [x] processing/influence_scorer.py — PageRank + social influence score compuesto + get_tag_clusters + get_actors_by_tag
- [x] processing/emerging_actors.py — detecta @handles no mapeados en seed_actors
- [x] processing/synchrony_detector.py — similitud coseno en ventanas de 6hs, tabla synchrony_scores
- [x] graph/build_graph.py — DiGraph NetworkX con layout ideológico (spring_layout seeded por espectro)
- [x] graph/export_viz.py — Pyvis HTML con panel de detalle lateral, leyenda fija, título, controles, hover de aristas
- [x] dashboard/app.py — Streamlit, 6 secciones, tabs Rankings, selector tamaño nodo, filtros sidebar
- [x] run_pipeline.py — orquestador 10 etapas, try/except por etapa, progress callback
- [x] tests/test_e2e.py — smoke tests end-to-end: grafo, exportación HTML, pipeline, dashboard import
- [x] 69/69 tests pasando (sin red), 5 tests @network disponibles
- [x] Soft tags: 20 tags (método Recfluence), todos los actores etiquetados
- [x] social_influence_scores tabla en Supabase con engagement + PageRank compuesto
- [x] synchrony_scores tabla en Supabase

## Estado actual — datos reales (2026-03-15)

- 284 posts en Supabase (La Nación 104, Infobae 100, Perfil 50, Ámbito 20, Clarín 10)
- Grafo: 65 nodos, 18 aristas (detección por apellido + @handle)
- TOP influencia: Infobae Política (0.036), Milei (0.027), La Nación (0.020)
- Soft tags: 20 tags distintos, 65 actores etiquetados (método Recfluence)
- Sincronización: 3 pares significativos — La Nación ↔ Perfil (ratio 120x), La Nación ↔ Ámbito (60x), Ámbito ↔ Perfil (40x)
- data/graph_current.html generado y funcional

## Qué falta

1. Cuentas twscrape para Twitter — sin esto el grafo solo tiene menciones de medios RSS
2. TN, Página 12, El Destape: feeds RSS 404, sin alternativa por ahora
3. scrapers/youtube_scraper.py (opcional, baja prioridad)

## Bugs conocidos / limitaciones

- pyiceberg, scipy, IPython son dependencias indirectas — NO desinstalar
- Python 3.13.5 (CLAUDE.md especifica 3.11) — sin problemas hasta ahora
- HuggingFace API migró de `api-inference.huggingface.co` → `router.huggingface.co` (actualizado en config.py)
- Topic detection con free tier: 65 requests/actualización (1 por actor), posible lentitud

## Cómo correr el proyecto

```bash
# Instalar dependencias
pip install -r requirements.txt

# Dashboard (modo principal)
streamlit run dashboard/app.py

# Tests (sin red)
python -m pytest tests/ -m "not network" -q

# Pipeline standalone
python run_pipeline.py
```

## Decisiones de arquitectura importantes

- Scraping: botón manual únicamente, nunca automático
- BD principal: Supabase (nube, gratis)
- NLP: HuggingFace Inference API (sin modelos locales, sin GPU)
- Twitter: twscrape con fallback automático a RSS
- RAM target: < 2GB en procesamiento, < 300MB en reposo
- PageRank: calculado con NetworkX sobre grafo de menciones reales
- Topic detection: 1 request/actor (resumen concatenado, max 1800 chars) — no 1 request/post
- Grafo HTML: Pyvis standalone, sobreescribe data/graph_current.html sin versioning

## Notas del desarrollador

- 2026-03-15: Setup inicial, scrapers RSS y Twitter, Supabase configurado
- 2026-03-15: Pipeline NLP completo (embeddings, sentiment, topics, influence_scorer)
  - spaCy/PyTorch/BERTopic desinstalados — reemplazados por HuggingFace API
  - venv reducido de 2.3GB a ~400MB
  - scipy y pyiceberg reinstalados (dependencias de networkx y supabase)
- 2026-03-15: Ciclo completo end-to-end finalizado
  - emerging_actors.py, build_graph.py, export_viz.py, dashboard/app.py, run_pipeline.py
  - tests/test_e2e.py: 10 smoke tests, todos pasando
  - HF API URL migrada a router.huggingface.co
  - 52/52 tests totales pasando sin red
- 2026-03-15: Legibilidad completa del grafo HTML
  - export_viz.py: panel lateral de detalle al clic (nombre, influencia, engagement, tags, menciones)
  - Leyenda fija top-right (colores leídos de ideology_labels.json, no hardcodeados)
  - Título y subtítulo con timestamp de último update
  - Hover en nodo: aristas conectadas en naranja (#FF6B35), resto en 10% opacidad
  - Tooltip HTML formateado con influencia, engagement, temas, soft tags
  - Barra de controles: Resetear vista, Mostrar todos, Solo conexiones ≥3, Buscar actor
  - nodeAttrData JS embebido con menciona_a/lo_mencionan para el panel
  - 4 tests nuevos: leyenda, colores, tamaño <5MB, panel detail-panel
  - 69/69 tests pasando sin red

- 2026-03-15: Soft tags (Recfluence) + Sincronización + Social Influence Score
  - ideology_labels.json v1.1: 20 soft_tags para 65 actores
  - processing/synchrony_detector.py: 3 pares significativos detectados (120x, 60x, 40x)
  - processing/influence_scorer.py: calculate_social_influence() + get_tag_clusters() + get_actors_by_tag()
  - graph/build_graph.py: layout ideológico con spring_layout seeded por espectro
  - graph/export_viz.py: física desactivada, node_size por influencia_social, aristas 1–6px
  - dashboard/app.py: 6 secciones, tabs Rankings (PageRank + Influencia Social), selector tamaño nodo
  - Supabase: tablas social_influence_scores y synchrony_scores, columnas de engagement en posts
  - 65/65 tests pasando sin red (13 tests nuevos)
