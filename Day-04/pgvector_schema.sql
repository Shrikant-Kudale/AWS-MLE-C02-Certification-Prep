-- PostgreSQL with pgvector (Aurora PostgreSQL or RDS for PostgreSQL).
-- HNSW requires pgvector 0.5.0 or later.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS catalog_embeddings (
    id          text PRIMARY KEY,
    modality    text NOT NULL CHECK (modality IN ('text', 'image')),
    category    text NOT NULL,
    source_uri  text NOT NULL DEFAULT '',
    content     text NOT NULL DEFAULT '',
    embedding   vector(1024) NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now()
);

-- Operator class vector_cosine_ops serves ORDER BY embedding <=> query.
CREATE INDEX IF NOT EXISTS catalog_embeddings_hnsw
    ON catalog_embeddings
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE INDEX IF NOT EXISTS catalog_embeddings_category
    ON catalog_embeddings (category);

-- Raise for better recall at higher latency (default 40).
SET hnsw.ef_search = 100;

-- Example search: nearest neighbours of an existing row, within its category.
SELECT other.id,
       other.modality,
       1 - (other.embedding <=> seed.embedding) AS cosine_similarity
FROM (SELECT id, category, embedding FROM catalog_embeddings ORDER BY id LIMIT 1) AS seed
CROSS JOIN LATERAL (
    SELECT c.id, c.modality, c.embedding
    FROM catalog_embeddings AS c
    WHERE c.category = seed.category AND c.id <> seed.id
    ORDER BY c.embedding <=> seed.embedding
    LIMIT 5
) AS other;
