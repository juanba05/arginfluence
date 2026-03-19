# ArgInfluence

Herramienta de análisis de influencia política argentina en redes sociales. Mapea quién influye a quién, detecta sincronización temática entre actores y sitúa cada voz en un eje ideológico-institucional.

---

## Qué hace

El sistema recolecta publicaciones de **65 actores políticos argentinos** — presidentes, ministros, legisladores, periodistas e influencers — desde Twitter/X y medios de comunicación, y produce tres análisis principales:

**1. Grafo de influencia**
Visualización interactiva donde cada nodo es un actor. El eje horizontal representa el espectro ideológico (extrema derecha → extrema izquierda) y el eje vertical representa el grado de institucionalidad (anti-sistema → institucional). El tamaño del nodo refleja la influencia medida.

**2. Rankings de influencia**
Dos métricas complementarias:
- *PageRank*: qué actores son más mencionados y referenciados por otros actores del ecosistema
- *Influencia Social compuesta*: combina engagement real (respuestas, likes, RT, vistas) con PageRank

**3. Detección de sincronización temática**
Identifica pares de actores que publican sobre los mismos temas en ventanas de 6 horas con frecuencia mayor a la esperada por azar. Basado en metodología académica (*Unveiling political influence through social media*, Frontiers in Political Science, 2025).

---

## Actores mapeados

65 actores distribuidos en cuatro categorías:

| Categoría | Cantidad | Ejemplos |
|---|---|---|
| Políticos | 18 | Milei, Kirchner, Macri, Kicillof, Bullrich |
| Periodistas | 16 | Feinmann, Leuco, Tenembaum, Verbitsky |
| Medios | 10 | La Nación, Infobae, TN, Clarín, Página 12 |
| Influencers digitales | 21 | Laje, Lemoine, Rosemblat, Mengolini |

El espectro ideológico cubre cinco posiciones: **ED** (extrema derecha), **CD** (centro derecha), **C** (centro), **CI** (centro izquierda), **EI** (extrema izquierda).

---

## Cómo funciona

```
Twitter/X + RSS de medios
        ↓
   Recolección de posts
        ↓
   Análisis NLP (nube)
   ├── Detección de temas     ← BART zero-shot (HuggingFace)
   ├── Análisis de sentimiento ← DistilBERT multilingual
   └── Embeddings semánticos  ← multilingual-E5-large
        ↓
   Construcción del grafo     ← NetworkX + PageRank
        ↓
   Dashboard interactivo      ← Streamlit
```

Todo el NLP corre en la nube vía HuggingFace Inference API — sin modelos descargados localmente.

---

## Stack técnico

| Capa | Tecnología |
|---|---|
| Lenguaje | Python 3.13 |
| Base de datos | Supabase (PostgreSQL en la nube) |
| Scraping Twitter | twscrape (con fallback a RSS) |
| NLP | HuggingFace Inference API |
| Grafos | NetworkX + Pyvis |
| Dashboard | Streamlit |

---

## Fuentes de datos

- **Twitter/X**: tweets directos de cada actor (hasta 200 por sesión)
- **RSS**: La Nación, Infobae, Clarín, TN, Perfil, Ámbito, Página 12
- **Documentos oficiales**: Casa Rosada, Ministerio de Economía, Boletín Oficial

---

## Estado actual

- 65 actores con etiquetas ideológicas y de contenido
- Pipeline de 11 etapas con logging por etapa
- Dashboard con 7 secciones: grafo, rankings, clusters temáticos, sincronización, docs oficiales, actores emergentes
- 134 tests automatizados
