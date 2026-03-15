# ESTADO del Proyecto — ArgInfluence

## Estado actual

**Fase:** 0 — Setup inicial en curso
**Fecha última actualización:** 2026-03-15
**Estado general:** Estructura de carpetas creada, venv listo, config.py y .gitignore escritos. Falta instalar dependencias y configurar Supabase.

## Qué está hecho

- [x] Documentación de proyecto aprobada (v3)
- [x] CLAUDE.md con reglas del agente
- [x] seed_actors.json con 65 actores
- [x] ideology_labels.json con etiquetas iniciales
- [x] Estructura de carpetas del proyecto
- [x] Entorno virtual Python (venv) — Python 3.13.5
- [x] config.py
- [x] .gitignore
- [ ] Dependencias instaladas en venv (spaCy, Supabase, etc.)
- [ ] .env con credenciales reales
- [ ] Cuenta Supabase configurada (tablas creadas)
- [ ] Smoke tests escritos
- [ ] Smoke tests pasando

## Qué falta (próxima sesión)

1. Crear .env con credenciales de Supabase (usuario lo hace manualmente)
2. Instalar dependencias en venv: `pip install supabase spacy feedparser twscrape streamlit pyvis networkx bertopic sentence-transformers pysentimiento python-dotenv`
3. Descargar modelo spaCy: `python -m spacy download es_core_news_lg`
4. Escribir test_supabase.py y test_graph.py
5. Crear tablas en Supabase y pasar test_supabase.py
6. Escribir scrapers/rss_scraper.py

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
