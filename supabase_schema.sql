-- ============================================================
-- ArgInfluence — Schema inicial de Supabase
-- Ejecutar en: Supabase Dashboard → SQL Editor → New query
-- ============================================================

-- ── Tabla: actors ────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS actors (
    id          TEXT PRIMARY KEY,
    nombre      TEXT NOT NULL,
    twitter     TEXT,
    categoria   TEXT NOT NULL,   -- politico | periodista | medio | influencer
    activo      BOOLEAN NOT NULL DEFAULT true,
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,  -- campos extra (partido, rss, perfil, etc.)
    creado_en   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ── Tabla: posts ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS posts (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id     TEXT NOT NULL REFERENCES actors(id) ON DELETE CASCADE,
    titulo       TEXT NOT NULL,
    url          TEXT,
    publicado    TIMESTAMPTZ,
    resumen      TEXT,
    fuente       TEXT NOT NULL,  -- rss | twitter | youtube
    scrapeado_en TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (actor_id, url)       -- evita duplicados al re-scrapear
);

-- Índices útiles para queries frecuentes
CREATE INDEX IF NOT EXISTS posts_actor_id_idx   ON posts (actor_id);
CREATE INDEX IF NOT EXISTS posts_publicado_idx  ON posts (publicado DESC);
CREATE INDEX IF NOT EXISTS posts_fuente_idx     ON posts (fuente);

-- ── RLS (Row Level Security) — NUNCA deshabilitar ────────────
ALTER TABLE actors ENABLE ROW LEVEL SECURITY;
ALTER TABLE posts  ENABLE ROW LEVEL SECURITY;

-- Políticas: la anon key puede leer e insertar (operación de scraping)
CREATE POLICY "anon_select_actors" ON actors FOR SELECT TO anon USING (true);
CREATE POLICY "anon_insert_actors" ON actors FOR INSERT TO anon WITH CHECK (true);

CREATE POLICY "anon_select_posts"  ON posts  FOR SELECT TO anon USING (true);
CREATE POLICY "anon_insert_posts"  ON posts  FOR INSERT TO anon WITH CHECK (true);
