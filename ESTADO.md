# ESTADO del Proyecto — ArgInfluence

## Estado actual

**Fase:** 4 — Mejoras críticas aplicadas
**Fecha última actualización:** 2026-03-15
**Estado general:** Pipeline completo de 11 etapas operativo. Dashboard Streamlit con estado del sistema. 83/83 tests pasando (sin red), 9 tests @network disponibles.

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
- [x] processing/synchrony_detector.py — similitud coseno en ventanas de 6hs, 4 filtros de ruido, campo es_ruido_probable
- [x] graph/build_graph.py — DiGraph NetworkX con layout ideológico 2D (X=espectro, Y=institucional)
- [x] graph/export_viz.py — Pyvis HTML con panel de detalle lateral, leyenda fija (ejes X e Y), título, controles, hover de aristas
- [x] dashboard/app.py — Streamlit, 7 secciones, estado del sistema (pipeline_runs), sincronización diferenciada
- [x] run_pipeline.py — orquestador 11 etapas, try/except por etapa, progress callback, logging a pipeline_runs
- [x] scrapers/official_docs_scraper.py — Casa Rosada, Min. Economía, Boletín Oficial → tabla official_docs
- [x] tests/test_e2e.py — smoke tests end-to-end: grafo, exportación HTML, pipeline, dashboard import
- [x] tests/test_official_docs.py — 14 tests para official_docs_scraper
- [x] 83/83 tests pasando (sin red), 9 tests @network disponibles
- [x] Soft tags: 20 tags (método Recfluence), todos los actores etiquetados
- [x] ideology_labels.json v1.2: campo institucional (0.0–1.0) para los 65 actores — eje Y del grafo
- [x] social_influence_scores tabla en Supabase con engagement + PageRank compuesto
- [x] synchrony_scores tabla en Supabase con campo es_ruido_probable
- [x] pipeline_runs tabla en Supabase (requiere creación manual — ver DDL abajo)

## Estado actual — datos reales (2026-03-15)

- 284 posts en Supabase (La Nación 104, Infobae 100, Perfil 50, Ámbito 20, Clarín 10)
- Grafo: 65 nodos, 18 aristas (detección por apellido + @handle)
- TOP influencia: Infobae Política (0.036), Milei (0.027), La Nación (0.020)
- Soft tags: 20 tags distintos, 65 actores etiquetados (método Recfluence)
- Sincronización: 3 pares significativos — La Nación ↔ Perfil (ratio 120x), La Nación ↔ Ámbito (60x), Ámbito ↔ Perfil (40x)
- data/graph_current.html generado y funcional

## Tablas Supabase pendientes de crear

Estas dos tablas no existen aún — crearlas en Supabase SQL Editor:

```sql
-- Tabla: pipeline_runs
CREATE TABLE pipeline_runs (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  started_at TIMESTAMPTZ NOT NULL,
  finished_at TIMESTAMPTZ,
  estado TEXT DEFAULT 'running',
  etapas_ok INTEGER,
  etapas_total INTEGER,
  etapas_detalle JSONB,
  total_posts INTEGER,
  actores_con_posts INTEGER,
  twitter_tiene_datos BOOLEAN
);

-- Tabla: official_docs
CREATE TABLE official_docs (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  fuente TEXT NOT NULL,
  titulo TEXT,
  url TEXT NOT NULL UNIQUE,
  contenido TEXT,
  publicado TIMESTAMPTZ,
  categoria TEXT,
  created_at TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE official_docs ENABLE ROW LEVEL SECURITY;
```

También agregar campo a synchrony_scores si no existe:
```sql
ALTER TABLE synchrony_scores ADD COLUMN IF NOT EXISTS es_ruido_probable BOOLEAN DEFAULT FALSE;
```

## Qué falta

1. Cuentas twscrape para Twitter — sin esto el grafo solo tiene menciones de medios RSS
2. TN, Página 12, El Destape: feeds RSS 404, sin alternativa por ahora
3. scrapers/youtube_scraper.py (opcional, baja prioridad)
4. Crear tablas Supabase: pipeline_runs, official_docs (DDL arriba)

## Bugs conocidos / limitaciones

- pyiceberg, scipy, IPython son dependencias indirectas — NO desinstalar
- Python 3.13.5 (CLAUDE.md especifica 3.11) — sin problemas hasta ahora
- HuggingFace API migró de `api-inference.huggingface.co` → `router.huggingface.co` (actualizado en config.py)
- Topic detection con free tier: 65 requests/actualización (1 por actor), posible lentitud
- synchrony_detector FILTRO 4 (min 20 posts): con datos actuales (284 posts, 5 medios RSS) la mayoría de actores individuales quedan excluidos. El umbral baja con más datos de Twitter.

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

- 2026-03-15: Mejoras críticas (MEJORAS 2-5)
  - MEJORA 2: pipeline_runs en Supabase — logging de cada run (etapas, posts, Twitter), sección estado en dashboard
  - MEJORA 3: synchrony_detector.py — 4 filtros de ruido (medio-medio, tasa_base_alta, mismo espectro, min 20 posts), campo es_ruido_probable, umbral dinámico 1.8/3.0/3.5×
  - MEJORA 4: ideology_labels.json v1.2 — campo institucional (0.0–1.0) para 65 actores; grafo 2D (X=espectro, Y=anti-sistema/institucional); leyenda con descripción de ambos ejes
  - MEJORA 5: scrapers/official_docs_scraper.py — Casa Rosada RSS, Min. Economía RSS, Boletín Oficial RSS; tabla official_docs; integrado en pipeline como etapa 1.5
  - tests/test_official_docs.py: 14 tests (sin red)
  - MEJORA 1 (pendiente usuario): configurar twscrape con cuentas reales de Twitter
  - Tablas nuevas Supabase pendientes: pipeline_runs, official_docs (DDL en ESTADO.md)
