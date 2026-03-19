"""
export_viz.py — Exportación del grafo de influencia a HTML interactivo con Pyvis.

Genera un archivo HTML standalone que puede abrirse en cualquier browser.
Post-procesa el HTML de Pyvis para agregar:
  - Panel lateral de detalle (clic en nodo)
  - Leyenda fija (top-right)
  - Título y subtítulo
  - Barra de controles inferior
  - Hover highlight de aristas + tooltip mejorado

El archivo de salida es siempre data/graph_current.html (sobreescribe sin versioning).
"""

import json
import logging
from pathlib import Path

import networkx as nx
from pyvis.network import Network

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import (
    IDEOLOGY_LABELS_PATH,
    DATA_DIR,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    LOG_LEVEL,
)

logging.basicConfig(format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
logger = logging.getLogger("export_viz")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))

OUTPUT_PATH = DATA_DIR / "graph_current.html"
LAST_UPDATE_PATH = DATA_DIR / "last_update.txt"

_ORDEN_ESPECTRO = ["ED", "CD", "C", "CI", "EI"]
_NOMBRES_ESPECTRO_DEFAULT = {
    "ED": "Extrema derecha",
    "CD": "Centro derecha",
    "C": "Centro",
    "CI": "Centro izquierda",
    "EI": "Extrema izquierda",
}


# ── Helpers internos ───────────────────────────────────────────────────────────

def _cargar_ideologia() -> tuple[dict[str, str], dict[str, str]]:
    """Carga colores y escala ideológica desde ideology_labels.json."""
    with open(IDEOLOGY_LABELS_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return data["colores_grafo"], data.get("escala", {})


def _cargar_colores() -> dict[str, str]:
    """Compatibilidad: devuelve solo los colores."""
    colores, _ = _cargar_ideologia()
    return colores


def _construir_datos_js(graph: nx.DiGraph, colores: dict) -> str:
    """
    Serializa los atributos de todos los nodos del grafo a JSON.
    Incluye menciona_a / lo_mencionan para el panel de detalle.
    """
    nodes_js: dict[str, dict] = {}

    for nid, data in graph.nodes(data=True):
        espectro = data.get("espectro", "C")
        nodes_js[str(nid)] = {
            "nombre": data.get("nombre", str(nid)),
            "twitter": data.get("twitter", ""),
            "espectro": espectro,
            "color": colores.get(espectro, "#9E9E9E"),
            "categoria": data.get("categoria", ""),
            "influencia_social": round(float(data.get("influencia_social", 0.0)), 4),
            "engagement_bruto": int(data.get("engagement_bruto", 0)),
            "pagerank_score": round(float(data.get("pagerank_score", 0.0)), 6),
            "node_size": round(float(data.get("node_size", 10.0)), 1),
            "soft_tags": list(data.get("soft_tags", [])),
            "top_temas": [
                t["tema"] if isinstance(t, dict) else str(t)
                for t in data.get("top_temas", [])
            ],
            "menciona_a": [],
            "lo_mencionan": [],
        }

    for origen, destino, edata in graph.edges(data=True):
        weight = int(edata.get("weight", 1))
        sid, did = str(origen), str(destino)
        nombre_d = graph.nodes[destino].get("nombre", did)
        nombre_o = graph.nodes[origen].get("nombre", sid)
        if sid in nodes_js:
            nodes_js[sid]["menciona_a"].append(
                {"id": did, "nombre": nombre_d, "weight": weight}
            )
        if did in nodes_js:
            nodes_js[did]["lo_mencionan"].append(
                {"id": sid, "nombre": nombre_o, "weight": weight}
            )

    for nid in nodes_js:
        nodes_js[nid]["menciona_a"].sort(key=lambda x: -x["weight"])
        nodes_js[nid]["lo_mencionan"].sort(key=lambda x: -x["weight"])

    return json.dumps(nodes_js, ensure_ascii=False)


def _construir_leyenda_items(colores: dict, escala: dict) -> str:
    """Genera los items HTML de la leyenda de espectros."""
    html = ""
    for cod in _ORDEN_ESPECTRO:
        color = colores.get(cod, "#9E9E9E")
        nombre = escala.get(cod, _NOMBRES_ESPECTRO_DEFAULT.get(cod, cod))
        html += (
            '<div style="display:flex;align-items:center;margin:3px 0">'
            f'<span style="color:{color};font-size:16px;margin-right:6px">&#9679;</span>'
            f'<span>{cod} &#8212; {nombre}</span>'
            "</div>\n"
        )
    return html


# ── Template de UI (placeholders: ARGINFLUENCE_TS, ARGINFLUENCE_ND, ARGINFLUENCE_LY) ──

_UI_TEMPLATE = r"""
<!-- ===== ARGINFLUENCE UI OVERLAY ===== -->
<style>
body, html { margin: 0; padding: 0; overflow: hidden; }
#mynetwork {
  position: fixed !important;
  left: 280px !important;
  top: 48px !important;
  right: 0 !important;
  bottom: 52px !important;
  width: calc(100% - 280px) !important;
  height: calc(100% - 100px) !important;
  border: none !important;
}
#detail-panel {
  scrollbar-width: thin;
  scrollbar-color: #444 #1a1a2e;
}
#detail-panel::-webkit-scrollbar { width: 6px; }
#detail-panel::-webkit-scrollbar-track { background: #1a1a2e; }
#detail-panel::-webkit-scrollbar-thumb { background: #444; border-radius: 3px; }
.tag-badge {
  display: inline-block;
  background: #2d2d5e;
  color: #aac;
  padding: 2px 7px;
  border-radius: 10px;
  font-size: 10px;
  margin: 2px 3px 2px 0;
}
.bar-wrap {
  background: #2a2a4e;
  height: 6px;
  border-radius: 3px;
  margin: 3px 0 6px;
}
.bar-fill {
  height: 6px;
  border-radius: 3px;
  background: #FF6B35;
}
.section-label {
  font-size: 10px;
  text-transform: uppercase;
  color: #aaa;
  margin-bottom: 5px;
  letter-spacing: 0.5px;
}
.mention-item {
  font-size: 12px;
  padding: 3px 0;
  border-bottom: 1px solid #2a2a4e;
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.ctrl-btn {
  background: #2d2d5e;
  color: white;
  border: none;
  border-radius: 5px;
  padding: 7px 12px;
  cursor: pointer;
  font-size: 12px;
  white-space: nowrap;
  transition: background 0.15s;
}
.ctrl-btn:hover { background: #3d3d7e; }
</style>

<!-- PANEL DETALLE (izquierda) -->
<div id="detail-panel" style="
  position:fixed;left:0;top:0;width:280px;height:100%;
  overflow-y:auto;background:#1a1a2e;color:white;
  padding:16px;box-sizing:border-box;z-index:9998;
  border-right:1px solid #2d2d5e;
  font-family:Arial,Helvetica,sans-serif;font-size:12px;line-height:1.4">
  <div id="detail-content" style="
    min-height:100%;display:flex;align-items:center;
    justify-content:center;text-align:center;color:#555">
    <div>
      <div style="font-size:32px;margin-bottom:10px">&#8592;</div>
      <div>Hac&#233; clic en cualquier<br>nodo para ver detalles</div>
    </div>
  </div>
</div>

<!-- TÍTULO (barra superior) -->
<div id="graph-title" style="
  position:fixed;top:0;left:280px;right:0;height:48px;
  background:#1a1a2e;color:white;
  display:flex;align-items:center;padding:0 16px;
  z-index:9990;border-bottom:1px solid #2d2d5e;
  font-family:Arial,Helvetica,sans-serif">
  <div>
    <div style="font-size:15px;font-weight:bold">
      ArgInfluence &#8212; Influencia Pol&#237;tica Argentina
    </div>
    <div style="font-size:10px;color:#aaa">
      Tama&#241;o&#160;=&#160;influencia&#160;social&#160;&#183;&#160;
      Color&#160;=&#160;espectro&#160;&#183;&#160;
      Posici&#243;n&#160;=&#160;ideolog&#237;a&#160;&#183;&#160;
      L&#237;neas&#160;=&#160;menciones&#160;&#160;&#124;&#160;&#160;
      &#218;ltima actualizaci&#243;n:&#160;ARGINFLUENCE_TS
    </div>
  </div>
</div>

<!-- LEYENDA (arriba derecha) -->
<div id="legend-panel" style="
  position:fixed;top:58px;right:20px;
  background:rgba(255,255,255,0.93);border-radius:8px;
  padding:14px;font-family:Arial,Helvetica,sans-serif;font-size:12px;
  z-index:9999;box-shadow:0 2px 8px rgba(0,0,0,0.25);
  max-width:215px;color:#222;line-height:1.5">
  <div style="font-weight:bold;margin-bottom:5px;font-size:11px;text-transform:uppercase;letter-spacing:0.5px">
    C&#243;mo leer este grafo
  </div>
  <div style="border-top:1px solid #ddd;margin:5px 0"></div>
  <div style="font-weight:bold;font-size:11px;margin-bottom:3px">TAMA&#209;O DEL NODO</div>
  <div>&#9675; grande&#160;=&#160;m&#225;s influencia social</div>
  <div style="margin-bottom:4px">&#9675; chico&#160;&#160;=&#160;menos influencia social</div>
  <div style="font-size:10px;color:#666;margin-bottom:6px">(engagement + peso en la red)</div>
  <div style="border-top:1px solid #ddd;margin:5px 0"></div>
  <div style="font-weight:bold;font-size:11px;margin-bottom:5px">COLOR = espectro ideol&#243;gico</div>
  ARGINFLUENCE_LY
  <div style="border-top:1px solid #ddd;margin:5px 0"></div>
  <div style="font-size:11px;color:#555">
    <b>EJE HORIZONTAL</b><br>
    &#9668; izquierda &#160;&#160; derecha &#9658;
  </div>
  <div style="border-top:1px solid #ddd;margin:5px 0"></div>
  <div style="font-size:11px;color:#555">
    <b>EJE VERTICAL</b><br>
    &#9650; anti-sistema<br>
    &#9660; institucional
  </div>
  <div style="border-top:1px solid #ddd;margin:5px 0"></div>
  <div style="font-size:11px;color:#555">
    <b>L&#205;NEAS</b> = menciones directas<br>
    &#8594; A mencion&#243; a B &#160;|&#160; grosor = frecuencia
  </div>
  <div style="border-top:1px solid #ddd;margin:5px 0"></div>
  <div style="font-size:11px;color:#555">
    Hover &#8594; detalles r&#225;pidos<br>
    Clic &#160;&#8594; panel completo
  </div>
</div>

<!-- BARRA DE CONTROLES (inferior) -->
<div id="controls-bar" style="
  position:fixed;bottom:0;left:280px;right:0;height:52px;
  background:#0f0f24;border-top:1px solid #2d2d5e;
  display:flex;align-items:center;padding:0 16px;gap:10px;
  z-index:9990;font-family:Arial,Helvetica,sans-serif">
  <button class="ctrl-btn" onclick="resetVista()">&#8635; Resetear vista</button>
  <button class="ctrl-btn" onclick="mostrarTodos()">Mostrar todos</button>
  <button class="ctrl-btn" onclick="soloFuertes()">Solo conexiones &#8805;3</button>
  <div style="display:flex;align-items:center;gap:6px;margin-left:8px;flex:1;max-width:260px">
    <span style="color:#aaa;font-size:12px;white-space:nowrap">Buscar:</span>
    <input id="buscar-actor" type="text" placeholder="Nombre del actor..."
      oninput="buscarActor(this.value)"
      style="flex:1;padding:6px 10px;border-radius:5px;
             border:1px solid #444;background:#1a1a2e;
             color:white;font-size:12px;outline:none">
  </div>
</div>

<!-- DATOS Y MANEJADORES DE EVENTOS -->
<script type="text/javascript">
var nodeAttrData = ARGINFLUENCE_ND;

function escHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function fmtNum(n) {
  return Number(n).toLocaleString('es-AR');
}

function showEmpty() {
  document.getElementById('detail-content').innerHTML =
    '<div style="min-height:200px;display:flex;align-items:center;' +
    'justify-content:center;text-align:center;color:#555">' +
    '<div><div style="font-size:32px;margin-bottom:10px">&#8592;</div>' +
    '<div>Hac&#233; clic en cualquier<br>nodo para ver detalles</div></div></div>';
}

function buildMenciones(lista, titulo) {
  if (!lista || lista.length === 0) return '';
  var html = '<div style="margin-top:12px"><div class="section-label">' + titulo + '</div>';
  lista.slice(0, 5).forEach(function(m) {
    html += '<div class="mention-item">' +
      '<span>' + escHtml(m.nombre) + '</span>' +
      '<span style="color:#FF6B35;font-weight:bold">' + m.weight + 'x</span>' +
      '</div>';
  });
  html += '</div>';
  return html;
}

function showDetail(nodeId) {
  var d = nodeAttrData[String(nodeId)];
  if (!d) return;

  var infPct = Math.min(Math.round((d.influencia_social || 0) * 100), 100);
  var inf = (d.influencia_social || 0).toFixed(2);
  var pr  = (d.pagerank_score  || 0).toFixed(6);

  var html = '<div>';

  // Encabezado
  html += '<div style="display:flex;justify-content:space-between;' +
    'align-items:flex-start;margin-bottom:10px">';
  html += '<div style="font-size:14px;font-weight:bold;line-height:1.3;flex:1">' +
    escHtml(d.nombre) + '</div>';
  html += '<button onclick="showEmpty()" style="background:none;border:none;' +
    'color:#666;cursor:pointer;font-size:20px;padding:0;margin-left:8px;line-height:1">' +
    '&times;</button>';
  html += '</div>';

  // Metadata
  html += '<div style="font-size:11px;color:#aaa;margin-bottom:12px;' +
    'display:flex;flex-wrap:wrap;gap:5px;align-items:center">';
  if (d.twitter) {
    html += '<span style="color:#1DA1F2">' + escHtml(d.twitter) + '</span>';
  }
  html += '<span style="background:' + d.color +
    ';color:white;padding:2px 7px;border-radius:3px;font-size:10px">' +
    escHtml(d.espectro) + '</span>';
  html += '<span style="color:#888">' + escHtml(d.categoria) + '</span>';
  html += '</div>';

  // Influencia social
  html += '<div style="border-top:1px solid #2d2d5e;padding-top:10px;margin-bottom:10px">';
  html += '<div class="section-label">Influencia social</div>';
  html += '<div style="display:flex;align-items:baseline;gap:6px">';
  html += '<span style="font-size:22px;font-weight:bold;color:#FF6B35">' + inf + '</span>';
  html += '<span style="font-size:11px;color:#666">/1.00</span>';
  html += '</div>';
  html += '<div class="bar-wrap"><div class="bar-fill" style="width:' + infPct + '%"></div></div>';
  html += '</div>';

  // Engagement
  html += '<div style="margin-bottom:10px">';
  html += '<div class="section-label">Engagement total</div>';
  html += '<div style="font-size:18px;font-weight:bold">' + fmtNum(d.engagement_bruto) + '</div>';
  html += '<div style="font-size:10px;color:#888;margin-top:2px">PageRank: ' + pr + '</div>';
  html += '</div>';

  // Temas
  if (d.top_temas && d.top_temas.length > 0) {
    html += '<div style="border-top:1px solid #2d2d5e;padding-top:10px;margin-bottom:10px">';
    html += '<div class="section-label">Top temas</div>';
    d.top_temas.slice(0, 5).forEach(function(t) {
      html += '<span class="tag-badge" style="background:#1a3a4e;color:#7cc">' +
        escHtml(t) + '</span>';
    });
    html += '</div>';
  }

  // Soft tags
  if (d.soft_tags && d.soft_tags.length > 0) {
    html += '<div style="border-top:1px solid #2d2d5e;padding-top:10px;margin-bottom:10px">';
    html += '<div class="section-label">Soft tags</div>';
    d.soft_tags.forEach(function(tag) {
      html += '<span class="tag-badge">#' + escHtml(tag) + '</span>';
    });
    html += '</div>';
  }

  // Menciones
  var menHtml = buildMenciones(d.menciona_a, 'Menciona a') +
                buildMenciones(d.lo_mencionan, 'Lo mencionan');
  if (menHtml) {
    html += '<div style="border-top:1px solid #2d2d5e;padding-top:10px">' +
      menHtml + '</div>';
  }

  html += '</div>';

  document.getElementById('detail-content').innerHTML = html;
  document.getElementById('detail-panel').scrollTop = 0;
}

function resetVista() {
  network.fit({animation: {duration: 800, easingFunction: 'easeInOutQuad'}});
}

function mostrarTodos() {
  var upd = [];
  edges.getIds().forEach(function(eid) { upd.push({id: eid, hidden: false}); });
  edges.update(upd);
}

function soloFuertes() {
  var upd = [];
  edges.forEach(function(edge) {
    upd.push({id: edge.id, hidden: (edge.width || 1) < 3});
  });
  edges.update(upd);
}

function buscarActor(query) {
  if (!query || query.trim().length < 2) return;
  var q = query.trim().toLowerCase();
  for (var nid in nodeAttrData) {
    if (nodeAttrData[nid].nombre.toLowerCase().indexOf(q) >= 0) {
      network.focus(nid, {
        scale: 1.5,
        animation: {duration: 800, easingFunction: 'easeInOutQuad'}
      });
      network.selectNodes([nid]);
      showDetail(nid);
      return;
    }
  }
}

(function initNetworkEvents() {
  if (typeof network === 'undefined' || typeof edges === 'undefined') {
    setTimeout(initNetworkEvents, 100);
    return;
  }

  network.on('click', function(params) {
    if (params.nodes.length > 0) {
      showDetail(params.nodes[0]);
    }
  });

  network.on('hoverNode', function(params) {
    var connected = network.getConnectedEdges(params.node);
    var upd = [];
    edges.getIds().forEach(function(eid) {
      if (connected.indexOf(eid) >= 0) {
        upd.push({id: eid, color: {color: '#FF6B35', opacity: 1.0}});
      } else {
        upd.push({id: eid, color: {color: '#CCCCCC', opacity: 0.1}});
      }
    });
    edges.update(upd);
  });

  network.on('blurNode', function() {
    var upd = [];
    edges.getIds().forEach(function(eid) {
      upd.push({id: eid, color: {color: '#CCCCCC', opacity: 0.6}});
    });
    edges.update(upd);
  });
})();
</script>
"""


def _inyectar_ui(
    html: str,
    graph: nx.DiGraph,
    colores: dict[str, str],
    escala: dict[str, str],
    timestamp: str,
) -> str:
    """Post-procesa el HTML de Pyvis inyectando el panel de UI completo."""
    datos_js = _construir_datos_js(graph, colores)
    # Escapar </script> para que el JSON incrustado no cierre el tag prematuramente
    datos_js = datos_js.replace("</script>", "<\\/script>").replace("</Script>", "<\\/Script>")
    leyenda_items = _construir_leyenda_items(colores, escala)

    inyeccion = (
        _UI_TEMPLATE
        .replace("ARGINFLUENCE_TS", timestamp)
        .replace("ARGINFLUENCE_ND", datos_js)
        .replace("ARGINFLUENCE_LY", leyenda_items)
    )

    if "</body>" in html:
        return html.replace("</body>", inyeccion + "\n</body>", 1)
    return html + inyeccion


# ── API pública ────────────────────────────────────────────────────────────────

def export_to_html(graph: nx.DiGraph, output_path: str | None = None) -> str:
    """
    Exporta el grafo de influencia a un archivo HTML interactivo standalone.

    Configuración visual:
      - Color de nodo: espectro ideológico (ideology_labels.json)
      - Tamaño de nodo: node_size de social_influence_scores
      - Posición: x/y del spring_layout ideológico (física desactivada)
      - Tooltip hover: HTML formateado con influencia, engagement, temas, tags
      - Aristas: 1–6px, color #CCCCCC, highlight naranja en hover de nodo
      - Panel lateral (clic): detalle completo del actor
      - Leyenda fija, título, barra de controles

    Parámetros:
        graph:       nx.DiGraph construido por build_graph.build_influence_graph()
        output_path: ruta de salida (default: data/graph_current.html)

    Devuelve:
        Ruta absoluta del archivo HTML generado.
    """
    salida = Path(output_path) if output_path else OUTPUT_PATH
    salida.parent.mkdir(parents=True, exist_ok=True)

    colores, escala = _cargar_ideologia()

    timestamp = "—"
    if LAST_UPDATE_PATH.exists():
        timestamp = LAST_UPDATE_PATH.read_text(encoding="utf-8").strip()

    SCALE = 800

    net = Network(
        height="750px",
        width="100%",
        directed=True,
        bgcolor="#1a1a2e",
        font_color="white",
    )
    net.set_options("""
    {
      "physics": {"enabled": false},
      "edges": {
        "smooth": {"type": "continuous"},
        "arrows": {"to": {"enabled": true, "scaleFactor": 0.5}}
      },
      "interaction": {
        "hover": true,
        "tooltipDelay": 100,
        "hideEdgesOnDrag": false
      }
    }
    """)

    # Agregar nodos
    for node_id, data in graph.nodes(data=True):
        espectro = data.get("espectro", "C")
        color = colores.get(espectro, "#9E9E9E")
        tamanio = float(data.get("node_size", 10.0))
        influencia = float(data.get("influencia_social", 0.0))
        engagement = int(data.get("engagement_bruto", 0))
        pagerank = float(data.get("pagerank_score", 0.0))
        x = data.get("x")
        y = data.get("y")

        soft_tags = data.get("soft_tags", [])
        temas = data.get("top_temas", [])
        tags_str = " · ".join(f"#{t}" for t in soft_tags) if soft_tags else "—"
        temas_str = (
            ", ".join(t["tema"] if isinstance(t, dict) else str(t) for t in temas[:3])
            if temas else "—"
        )

        # Tooltip formateado en HTML
        nombre = data.get("nombre", str(node_id))
        categoria = data.get("categoria", "")
        tooltip = (
            f'<div style="font-family:Arial;padding:10px;max-width:220px;'
            f'background:white;border-radius:6px;color:#222">'
            f'<b style="font-size:14px">{nombre}</b><br>'
            f'<span style="color:{color}">&#9679; {espectro}</span>'
            f'<span style="color:#666;font-size:11px"> &middot; {categoria}</span>'
            f'<hr style="margin:6px 0;border:none;border-top:1px solid #eee">'
            f'<b>Influencia social:</b> {influencia:.2f}/1.00<br>'
            f'<small>&#128202; Engagement: {engagement:,}</small><br>'
            f'<hr style="margin:6px 0;border:none;border-top:1px solid #eee">'
            f'<b>Temas:</b> {temas_str}<br>'
            f'<b>Tags:</b> {tags_str}'
            f'</div>'
        )

        kwargs: dict = dict(
            label=nombre,
            color=color,
            size=tamanio,
            title=tooltip,
        )
        if x is not None and y is not None:
            kwargs["x"] = round(x * SCALE, 1)
            kwargs["y"] = round(y * SCALE, 1)

        net.add_node(node_id, **kwargs)

    # Agregar aristas
    for origen, destino, data in graph.edges(data=True):
        weight = data.get("weight", 1)
        nombre_o = graph.nodes[origen].get("nombre", str(origen))
        nombre_d = graph.nodes[destino].get("nombre", str(destino))
        net.add_edge(
            origen,
            destino,
            width=min(max(int(weight), 1), 6),
            title=f"{weight} menci&oacute;n(es) de {nombre_o} &rarr; {nombre_d}",
            color={"color": "#CCCCCC", "opacity": 0.6},
        )

    # Guardar base Pyvis y post-procesar
    net.save_graph(str(salida))
    html = salida.read_text(encoding="utf-8")
    html = _inyectar_ui(html, graph, colores, escala, timestamp)
    salida.write_text(html, encoding="utf-8")

    size_kb = salida.stat().st_size // 1024
    logger.info(
        f"[export_viz] grafo exportado → {salida} "
        f"({graph.number_of_nodes()} nodos, {graph.number_of_edges()} aristas, {size_kb} KB)"
    )
    return str(salida)


def export_filtered(
    graph: nx.DiGraph,
    espectros: list[str] | None = None,
    categorias: list[str] | None = None,
    output_path: str | None = None,
) -> str:
    """
    Exporta una versión filtrada del grafo (por espectro y/o categoría).

    Usado por el dashboard cuando el usuario cambia los filtros laterales.
    Las aristas se preservan solo si ambos extremos sobreviven el filtro.

    Parámetros:
        graph:       grafo completo
        espectros:   lista de códigos a incluir o None=todos
        categorias:  lista de categorías a incluir o None=todas
        output_path: ruta de salida (default: data/graph_current.html)

    Devuelve:
        Ruta del archivo HTML generado.
    """
    if not espectros and not categorias:
        return export_to_html(graph, output_path)

    nodos_a_mantener = [
        n for n, d in graph.nodes(data=True)
        if (not espectros or d.get("espectro") in espectros)
        and (not categorias or d.get("categoria") in categorias)
    ]

    subgrafo = graph.subgraph(nodos_a_mantener).copy()
    logger.info(
        f"[export_viz] filtro aplicado: {len(nodos_a_mantener)} nodos "
        f"(espectros={espectros}, categorias={categorias})"
    )
    return export_to_html(subgrafo, output_path)
