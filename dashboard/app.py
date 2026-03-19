"""
app.py — Dashboard Streamlit de ArgInfluence.

Interfaz principal del proyecto. El scraping y procesamiento se activan
ÚNICAMENTE desde el botón "Actualizar y Analizar" — nunca de forma automática.

Secciones:
  1. Botón de actualización + progreso
  2. Grafo interactivo con filtros
  3. Rankings de influencia y temas (incl. Temas del momento on-demand)
  4. Clusters por tipo de contenido
  5. Coordinación y sincronización temática
  6. Documentos oficiales
  7. Actores emergentes (para decisión manual del usuario)
"""

import json
import sys
import logging
from pathlib import Path
from datetime import datetime

import streamlit as st
import networkx as nx

sys.path.insert(0, str(Path(__file__).parent.parent))

from config import (
    DATA_DIR,
    SEED_ACTORS_PATH,
    IDEOLOGY_LABELS_PATH,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)

logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("dashboard")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))

GRAPH_HTML_PATH = DATA_DIR / "graph_current.html"
LAST_UPDATE_PATH = DATA_DIR / "last_update.txt"

st.set_page_config(
    page_title="ArgInfluence",
    page_icon="🇦🇷",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ── Helpers ───────────────────────────────────────────────────────────────────

@st.cache_data(ttl=60)
def _cargar_actores() -> list[dict]:
    """Carga seed_actors.json (cacheado 60s)."""
    with open(SEED_ACTORS_PATH, encoding="utf-8") as f:
        return json.load(f)["actors"]


@st.cache_data(ttl=60)
def _cargar_etiquetas() -> dict:
    """Carga ideology_labels.json (cacheado 60s)."""
    with open(IDEOLOGY_LABELS_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return data


def _ultimo_update() -> str:
    """Lee el timestamp del último update desde disco."""
    if LAST_UPDATE_PATH.exists():
        return LAST_UPDATE_PATH.read_text(encoding="utf-8").strip()
    return "Nunca"


def _guardar_timestamp() -> None:
    """Guarda el timestamp del update actual."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    LAST_UPDATE_PATH.write_text(ts, encoding="utf-8")


def _cargar_ranking_supabase(top_n: int = 10, cluster: str | None = None) -> list[dict]:
    """Lee el ranking de PageRank desde Supabase (solo lectura, sin recalcular)."""
    try:
        from processing.influence_scorer import get_influence_ranking_from_db
        return get_influence_ranking_from_db(top_n=top_n, cluster=cluster or None)
    except Exception as e:
        logger.error(f"[dashboard] error cargando ranking: {e}")
        return []


def _cargar_ranking_social(top_n: int = 10, cluster: str | None = None) -> list[dict]:
    """Lee el ranking de influencia social desde Supabase (solo lectura, sin recalcular)."""
    try:
        from processing.influence_scorer import get_social_influence_ranking_from_db
        return get_social_influence_ranking_from_db(top_n=top_n, cluster=cluster or None)
    except Exception as e:
        logger.error(f"[dashboard] error cargando ranking social: {e}")
        return []


def _cargar_emergentes() -> list[dict]:
    """Lee actores emergentes desde Supabase."""
    try:
        from processing.emerging_actors import get_emerging_actors
        return get_emerging_actors(min_mentions=3)
    except Exception as e:
        logger.error(f"[dashboard] error cargando emergentes: {e}")
        return []


# ── Estado del sistema ────────────────────────────────────────────────────────

def _leer_ultimo_run() -> dict | None:
    """Lee el último registro de pipeline_runs desde Supabase."""
    try:
        from supabase import create_client
        from config import SUPABASE_URL, SUPABASE_KEY
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        resp = (
            client.table("pipeline_runs")
            .select("*")
            .order("started_at", desc=True)
            .limit(1)
            .execute()
        )
        data = resp.data or []
        return data[0] if data else None
    except Exception:
        return None


def _seccion_estado_sistema():
    """Muestra el estado del último pipeline run al tope del dashboard."""
    ultimo = _leer_ultimo_run()

    if not ultimo:
        st.info("Sin runs registrados. Ejecutá el pipeline para ver el estado del sistema.")
        return

    estado = ultimo.get("estado", "?")
    started = ultimo.get("started_at", "")[:16].replace("T", " ")
    finished = (ultimo.get("finished_at") or "")[:16].replace("T", " ")
    etapas_ok = ultimo.get("etapas_ok", 0)
    etapas_total = ultimo.get("etapas_total", 0)
    total_posts = ultimo.get("total_posts", 0)
    actores = ultimo.get("actores_con_posts", 0)
    twitter_ok = ultimo.get("twitter_tiene_datos", False)

    with st.expander("📊 Estado del sistema", expanded=(estado != "completado")):
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            icono = "✅" if estado == "completado" else ("⚠️" if estado == "parcial" else "🔄")
            st.metric("Último run", f"{icono} {estado}", delta=started)
        with col2:
            st.metric("Etapas OK", f"{etapas_ok}/{etapas_total}")
        with col3:
            st.metric("Posts totales", total_posts)
        with col4:
            st.metric("Actores con datos", actores)

        if not twitter_ok:
            st.warning(
                "⚠️ **Twitter sin datos reales** — el grafo solo incluye menciones de medios RSS. "
                "Configurá twscrape con cuentas reales para mejorar la cobertura."
            )

        # Detalle por etapa
        detalle_raw = ultimo.get("etapas_detalle")
        if detalle_raw:
            try:
                detalle = json.loads(detalle_raw) if isinstance(detalle_raw, str) else detalle_raw
                cols = st.columns(len(detalle))
                for col, (etapa, ok) in zip(cols, detalle.items()):
                    with col:
                        st.markdown(
                            f"{'✅' if ok else '❌'} <small>{etapa}</small>",
                            unsafe_allow_html=True,
                        )
            except Exception:
                pass


# ── Pipeline ──────────────────────────────────────────────────────────────────

def _correr_pipeline() -> dict[str, bool]:
    """
    Ejecuta el pipeline completo con barra de progreso por etapa.
    Si una etapa falla: loguea y continúa — nunca aborta el pipeline.
    Devuelve dict {etapa: exito}.
    """
    import run_pipeline
    return run_pipeline.run(progress_callback=_actualizar_progreso)


def _actualizar_progreso(etapa: str, paso: int, total: int) -> None:
    """Callback que actualiza la barra de progreso del Streamlit."""
    if "progreso_bar" in st.session_state:
        st.session_state.progreso_bar.progress(paso / total, text=f"⏳ {etapa}...")


# ── Sección 1: Botón principal ────────────────────────────────────────────────

def _seccion_boton():
    col1, col2 = st.columns([3, 1])
    with col1:
        st.title("🇦🇷 ArgInfluence")
        st.caption("Mapa de influencia política argentina en redes sociales")

    with col2:
        st.metric("Último update", _ultimo_update())

    st.divider()

    if st.button("🔄 Actualizar y Analizar", type="primary", use_container_width=True):
        progreso = st.progress(0, text="Iniciando pipeline...")
        st.session_state["progreso_bar"] = progreso
        estado = st.container()

        with estado:
            try:
                resultados = _correr_pipeline()
                _guardar_timestamp()
                st.cache_data.clear()

                exitosas = sum(1 for ok in resultados.values() if ok)
                total = len(resultados)

                if exitosas == total:
                    st.success(f"✅ Pipeline completo — {exitosas}/{total} etapas exitosas")
                else:
                    fallidas = [e for e, ok in resultados.items() if not ok]
                    st.warning(
                        f"⚠️ {exitosas}/{total} etapas OK. "
                        f"Fallidas: {', '.join(fallidas)}"
                    )
            except Exception as e:
                st.error(f"❌ Error en el pipeline: {e}")
                logger.error(f"[dashboard] pipeline falló: {e}")

        progreso.progress(1.0, text="✅ Listo")


# ── Sección 2: Grafo interactivo ──────────────────────────────────────────────

def _seccion_grafo():
    st.header("🕸️ Grafo de influencia")

    etiquetas_data = _cargar_etiquetas()
    actores = _cargar_actores()

    # Filtros en sidebar
    with st.sidebar:
        st.subheader("Filtros del grafo")

        espectros_disponibles = list(etiquetas_data["escala"].keys())
        espectros_labels = {k: f"{k} — {v}" for k, v in etiquetas_data["escala"].items()}

        espectros_sel = st.multiselect(
            "Espectro ideológico",
            options=espectros_disponibles,
            default=espectros_disponibles,
            format_func=lambda x: espectros_labels[x],
        )

        categorias_disponibles = list({a["categoria"] for a in actores})
        categorias_sel = st.multiselect(
            "Categoría de actor",
            options=sorted(categorias_disponibles),
            default=categorias_disponibles,
        )

        tags_disponibles = sorted(etiquetas_data.get("soft_tags_validos", []))
        tags_sel = st.multiselect(
            "Soft tags (tipo de contenido)",
            options=tags_disponibles,
            default=[],
            help="Filtra actores que tengan al menos uno de los tags seleccionados",
        )

        st.divider()
        st.subheader("Tamaño de nodo por")
        node_size_mode = st.radio(
            "Criterio",
            options=[
                "Influencia Social (default)",
                "Solo Engagement",
                "Solo PageRank",
                "Igual para todos",
            ],
            index=0,
            label_visibility="collapsed",
        )

    # Regenerar grafo filtrado si hay filtros activos
    filtros_activos = (
        len(espectros_sel) < len(espectros_disponibles)
        or len(categorias_sel) < len(categorias_disponibles)
        or len(tags_sel) > 0
        or node_size_mode != "Influencia Social (default)"
    )

    if GRAPH_HTML_PATH.exists():
        if filtros_activos:
            with st.spinner("Aplicando filtros..."):
                try:
                    import math
                    from graph.build_graph import build_filtered_graph
                    from graph.export_viz import export_filtered

                    G = build_filtered_graph(
                        tags=tags_sel if tags_sel else None,
                        espectros=espectros_sel if len(espectros_sel) < len(espectros_disponibles) else None,
                    )

                    # Ajustar tamaño de nodo según el criterio seleccionado
                    if node_size_mode != "Influencia Social (default)":
                        pr_vals = [d.get("pagerank_score", 0.0) for _, d in G.nodes(data=True)]
                        pr_max = max(pr_vals) if pr_vals else 1.0
                        eng_vals = [d.get("engagement_bruto", 0) for _, d in G.nodes(data=True)]
                        eng_max = max(eng_vals) if any(v > 0 for v in eng_vals) else 1

                        for nid, data in G.nodes(data=True):
                            if node_size_mode == "Solo Engagement":
                                norm = data.get("engagement_bruto", 0) / eng_max
                                data["node_size"] = 10 + math.log10(norm * 1000 + 1) * 15
                            elif node_size_mode == "Solo PageRank":
                                norm = data.get("pagerank_score", 0.0) / pr_max if pr_max else 0.0
                                data["node_size"] = 10 + math.log10(norm * 1000 + 1) * 15
                            elif node_size_mode == "Igual para todos":
                                data["node_size"] = 15.0

                    html_path = export_filtered(
                        G,
                        espectros=espectros_sel if len(espectros_sel) < len(espectros_disponibles) else None,
                        categorias=categorias_sel if len(categorias_sel) < len(categorias_disponibles) else None,
                    )
                    html_content = Path(html_path).read_text(encoding="utf-8")
                except Exception as e:
                    st.error(f"Error aplicando filtros: {e}")
                    html_content = GRAPH_HTML_PATH.read_text(encoding="utf-8")
        else:
            html_content = GRAPH_HTML_PATH.read_text(encoding="utf-8")

        st.components.v1.html(html_content, height=760, scrolling=False)
    else:
        st.info("📊 El grafo aún no fue generado. Presioná **Actualizar y Analizar** para crearlo.")

    # Leyenda de colores
    with st.expander("Leyenda de colores"):
        cols = st.columns(5)
        colores = etiquetas_data["colores_grafo"]
        for i, (codigo, nombre) in enumerate(etiquetas_data["escala"].items()):
            with cols[i]:
                color = colores[codigo]
                st.markdown(
                    f'<div style="background:{color};padding:6px;border-radius:4px;'
                    f'text-align:center;color:white;font-size:12px">'
                    f'<b>{codigo}</b><br>{nombre}</div>',
                    unsafe_allow_html=True,
                )


# ── Sección 3: Rankings ───────────────────────────────────────────────────────

def _seccion_rankings():
    st.header("📊 Rankings")

    etiquetas_data = _cargar_etiquetas()
    tab_pagerank, tab_social, tab_temas = st.tabs(
        ["PageRank", "Influencia Social", "Temas del momento"]
    )

    with tab_pagerank:
        cluster_sel = st.selectbox(
            "Filtrar por espectro",
            options=["Todos"] + list(etiquetas_data["escala"].keys()),
            format_func=lambda x: x if x == "Todos" else f"{x} — {etiquetas_data['escala'][x]}",
            key="cluster_pagerank",
        )
        cluster = None if cluster_sel == "Todos" else cluster_sel

        with st.spinner("Cargando ranking..."):
            ranking = _cargar_ranking_supabase(top_n=10, cluster=cluster)

        if ranking:
            for item in ranking:
                color = etiquetas_data["colores_grafo"].get(item["espectro"], "#9E9E9E")
                st.markdown(
                    f'**{item["posicion"]}.** {item["nombre"]} '
                    f'<span style="background:{color};padding:2px 6px;border-radius:3px;'
                    f'color:white;font-size:11px">{item["espectro"]}</span> '
                    f'— score: `{item["score"]:.6f}`',
                    unsafe_allow_html=True,
                )
        else:
            st.info("Sin datos de influencia aún. Corré el pipeline primero.")

    with tab_social:
        st.caption(
            "Influencia Social = Engagement normalizado × 0.6 + PageRank normalizado × 0.4. "
            "Actores: engagement = replies×4 + likes×3 + RT×2 + views×1. "
            "Medios: engagement = menciones recibidas × 1000."
        )
        cluster_sel2 = st.selectbox(
            "Filtrar por espectro",
            options=["Todos"] + list(etiquetas_data["escala"].keys()),
            format_func=lambda x: x if x == "Todos" else f"{x} — {etiquetas_data['escala'][x]}",
            key="cluster_social",
        )
        cluster2 = None if cluster_sel2 == "Todos" else cluster_sel2

        with st.spinner("Cargando ranking social..."):
            ranking_social = _cargar_ranking_social(top_n=10, cluster=cluster2)

        if ranking_social:
            rows_social = []
            for item in ranking_social:
                rows_social.append({
                    "Pos.": item["posicion"],
                    "Nombre": item["nombre"],
                    "Espectro": item["espectro"],
                    "Influencia": round(item.get("influencia_social", 0.0), 4),
                    "Engagement": item.get("engagement_bruto", 0),
                    "PageRank": round(item.get("pagerank_score", 0.0), 6),
                    "Node size": round(item.get("node_size", 10.0), 1),
                })
            st.dataframe(rows_social, use_container_width=True, hide_index=True)
        else:
            st.info("Sin datos de influencia social. Corré el pipeline primero.")

    with tab_temas:
        st.caption(
            "Temas detectados por actor usando BART zero-shot (HuggingFace API). "
            "1 request por actor — seleccioná un actor para analizar."
        )

        actores_lista = _cargar_actores()
        actores_con_rss_o_tw = [
            a for a in actores_lista
            if a.get("rss") or a.get("twitter")
        ]
        opciones = {a["nombre"]: a["id"] for a in sorted(actores_con_rss_o_tw, key=lambda x: x["nombre"])}

        actor_sel_nombre = st.selectbox(
            "Seleccioná un actor",
            options=list(opciones.keys()),
            key="actor_temas",
        )
        actor_sel_id = opciones[actor_sel_nombre]

        if st.button("🔍 Analizar temas", key="btn_temas"):
            with st.spinner(f"Analizando temas de {actor_sel_nombre}..."):
                try:
                    from processing.topic_detection import get_actor_topics
                    temas = get_actor_topics(actor_sel_id, top_n=5)
                except Exception as e:
                    temas = []
                    st.error(f"Error: {e}")

            if temas:
                st.subheader(f"Temas de {actor_sel_nombre}")
                for t in temas:
                    st.progress(
                        t["score"],
                        text=f"**{t['tema']}** — {t['peso_relativo']}%",
                    )
            else:
                st.info(f"Sin posts disponibles para {actor_sel_nombre}. Corré el pipeline primero.")


# ── Sección 4: Clusters por tipo de contenido (método Recfluence) ─────────────

def _seccion_clusters():
    st.header("🏷️ Clusters por tipo de contenido")
    st.caption(
        "Inspirado en el método Recfluence — cada actor puede tener múltiples tags. "
        "Un tag no implica posición ideológica, sino tipo de contenido."
    )

    try:
        from processing.influence_scorer import get_tag_clusters
        with st.spinner("Calculando clusters..."):
            clusters = get_tag_clusters()
    except Exception as e:
        st.error(f"Error cargando clusters: {e}")
        return

    if not clusters:
        st.info("Sin datos de clusters. Corré el pipeline primero.")
        return

    etiquetas_data = _cargar_etiquetas()
    colores = etiquetas_data["colores_grafo"]

    rows = []
    for tag, data in sorted(clusters.items(), key=lambda x: -x[1]["count"]):
        espectros_badges = " ".join(
            f'<span style="background:{colores.get(e,"#9E9E9E")};padding:1px 5px;'
            f'border-radius:3px;color:white;font-size:10px">{e}</span>'
            for e in data["espectros"]
        )
        rows.append({
            "Tag": f"#{tag}",
            "Actores": data["count"],
            "Espectros": data["espectros"],
            "Top actor": data["top_actor"] or "—",
            "PageRank top": f"{data['top_score']:.6f}",
        })

    st.dataframe(rows, use_container_width=True, hide_index=True)


# ── Sección 5: Coordinación y sincronización (método estudio francés) ─────────

def _seccion_sincronizacion():
    st.header("🔗 Coordinación y Sincronización Temática")
    st.warning(
        "⚠️ **Sincronización temática no implica coordinación intencional.** "
        "Es una señal estadística para investigar, no una conclusión."
    )
    st.caption(
        "Basado en: *Unveiling political influence through social media* "
        "(Frontiers in Political Science, 2025). "
        "Detecta pares que publican sobre los mismos temas en ventanas de 6 horas "
        "con una frecuencia mayor a la esperada por azar (umbral dinámico: 1.8× diferente espectro, 3.0× mismo espectro)."
    )

    try:
        from supabase import create_client
        from config import SUPABASE_URL, SUPABASE_KEY
        import json
        from config import SEED_ACTORS_PATH

        with open(SEED_ACTORS_PATH, encoding="utf-8") as f:
            nombres = {a["id"]: a["nombre"] for a in json.load(f)["actors"]}

        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        resp = client.table("synchrony_scores").select("*").order("ratio", desc=True).limit(20).execute()
        pares = resp.data or []
    except Exception as e:
        st.error(f"Error cargando datos de sincronización: {e}")
        return

    if not pares:
        st.info(
            "Sin datos de sincronización aún. "
            "Se calculan al correr el pipeline cuando hay suficientes posts con fechas."
        )
        return

    inusuales = [p for p in pares if not p.get("es_ruido_probable", False)]
    ruido = [p for p in pares if p.get("es_ruido_probable", False)]

    def _fila(p: dict) -> dict:
        return {
            "Actor A": nombres.get(p["actor_a"], p["actor_a"]),
            "Actor B": nombres.get(p["actor_b"], p["actor_b"]),
            "Ratio": f"{p['ratio']:.2f}x",
            "Ventanas sync": p["ventanas_sincronizadas"],
            "Similitud": f"{p['sync_score']:.3f}",
        }

    if inusuales:
        st.subheader("🔴 Sincronización inusual")
        st.caption(
            "Pares que superan el umbral estricto — sincronización entre espectros distintos "
            "o con ratio muy alto. Más relevante para análisis de coordinación."
        )
        st.dataframe([_fila(p) for p in inusuales], use_container_width=True, hide_index=True)

    if ruido:
        with st.expander(f"🔵 Sincronización esperable ({len(ruido)} pares)", expanded=False):
            st.caption(
                "Pares del mismo espectro o con alta tasa base — "
                "la coincidencia temática es estructural, no necesariamente coordinada."
            )
            st.dataframe([_fila(p) for p in ruido], use_container_width=True, hide_index=True)

    st.caption("Ratio = veces que publican sobre el mismo tema respecto a lo esperado por azar.")


# ── Sección 6: Documentos oficiales ──────────────────────────────────────────

def _seccion_docs_oficiales():
    st.header("📄 Documentos Oficiales")
    st.caption(
        "Fuentes: Casa Rosada RSS, Ministerio de Economía RSS, Boletín Oficial. "
        "Se actualizan al correr el pipeline."
    )

    try:
        from supabase import create_client
        from config import SUPABASE_URL, SUPABASE_KEY
        if not SUPABASE_URL or not SUPABASE_KEY:
            st.info("Supabase no configurado.")
            return
        client = create_client(SUPABASE_URL, SUPABASE_KEY)
        resp = (
            client.table("official_docs")
            .select("fuente, titulo, url, publicado, categoria")
            .order("publicado", desc=True)
            .limit(50)
            .execute()
        )
        docs = resp.data or []
    except Exception as e:
        if "does not exist" in str(e).lower() or "relation" in str(e).lower():
            st.warning(
                "⚠️ Tabla `official_docs` no creada aún. "
                "Ejecutá el DDL en el SQL Editor de Supabase (ver ESTADO.md)."
            )
        else:
            st.error(f"Error cargando documentos: {e}")
        return

    if not docs:
        st.info("Sin documentos oficiales aún. Corré el pipeline para scrapearlos.")
        return

    # Filtro por fuente
    fuentes = sorted({d["fuente"] for d in docs})
    fuente_sel = st.multiselect(
        "Filtrar por fuente",
        options=fuentes,
        default=fuentes,
        key="fuente_docs",
    )
    docs_filtrados = [d for d in docs if d["fuente"] in fuente_sel]

    filas = []
    for d in docs_filtrados:
        pub = (d.get("publicado") or "")[:10]
        filas.append({
            "Fecha": pub,
            "Fuente": d["fuente"],
            "Categoría": d.get("categoria") or "—",
            "Título": d.get("titulo") or "—",
            "URL": d.get("url") or "",
        })

    st.dataframe(filas, use_container_width=True, hide_index=True)
    st.caption(f"{len(docs_filtrados)} documentos mostrados.")


# ── Sección 7: Actores emergentes ─────────────────────────────────────────────

def _seccion_emergentes():
    st.header("🔍 Actores no mapeados — posibles incorporaciones")
    st.caption(
        "⚠️ El sistema **no los agrega automáticamente**. "
        "Son handles mencionados por los actores mapeados que no están en seed_actors.json. "
        "La decisión de incorporarlos es tuya."
    )

    etiquetas_data = _cargar_etiquetas()
    actores_lista = _cargar_actores()
    labels = etiquetas_data.get("labels", {})
    colores = etiquetas_data["colores_grafo"]

    # Mapas de actor_id → espectro y actor_id → nombre
    actor_espectro = {aid: info["espectro"] for aid, info in labels.items()}
    actor_nombre = {a["id"]: a["nombre"] for a in actores_lista}

    # Filtro por espectro de quien menciona
    espectros_disponibles = list(etiquetas_data["escala"].keys())
    espectros_sel = st.multiselect(
        "Filtrar por espectro de quien menciona",
        options=espectros_disponibles,
        default=espectros_disponibles,
        format_func=lambda x: f"{x} — {etiquetas_data['escala'][x]}",
        key="espectro_emergentes",
    )

    with st.spinner("Buscando actores emergentes..."):
        emergentes = _cargar_emergentes()

    if not emergentes:
        st.info("Sin actores emergentes detectados (mínimo 3 menciones).")
        return

    filas = []
    for e in emergentes:
        # Espectros de quienes mencionan
        espectros_mencionadores = [
            actor_espectro.get(aid)
            for aid in e["mencionado_por"]
            if actor_espectro.get(aid)
        ]
        espectros_unicos = sorted(set(espectros_mencionadores))

        # Filtro: si se seleccionaron espectros, skip si no hay intersección
        if espectros_sel != espectros_disponibles and not any(
            esp in espectros_sel for esp in espectros_unicos
        ):
            continue

        nombres_mencionadores = [
            actor_nombre.get(aid, aid) for aid in e["mencionado_por"]
        ]
        filas.append({
            "Handle": e["handle"],
            "Menciones": e["menciones"],
            "Espectros": ", ".join(espectros_unicos) if espectros_unicos else "—",
            "Mencionado por": ", ".join(nombres_mencionadores),
        })

    if filas:
        st.dataframe(filas, use_container_width=True, hide_index=True)
        st.caption(
            f"{len(filas)} actores emergentes mostrados. "
            "Columna 'Espectros': espectro ideológico de quienes los mencionaron."
        )
    else:
        st.info("Sin actores emergentes para los espectros seleccionados.")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    """Punto de entrada del dashboard. Renderiza todas las secciones en orden."""
    _seccion_boton()
    _seccion_estado_sistema()
    _seccion_grafo()
    st.divider()
    _seccion_rankings()
    st.divider()
    _seccion_clusters()
    st.divider()
    _seccion_sincronizacion()
    st.divider()
    _seccion_docs_oficiales()
    st.divider()
    _seccion_emergentes()


if __name__ == "__main__":
    main()
