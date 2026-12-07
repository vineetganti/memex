-- Article vectors from the pipeline's local embedding model (pipeline/src/memex/embeddings.py: BAAI/bge-small-en-v1.5,
-- 384 numbers of unit length, so the dot product of two vectors is their cosine similarity).
--   title_vec: the title alone, for the near-duplicate check before a new article is fetched. Every article gets one,
--              the pending ones from the old pipeline included.
--   embedding: the title and the two-line summary from grading, for picking the day's 10 (phase 3).
-- pgvector goes into the extensions schema, as Supabase recommends; the pipeline names the type in full
-- (extensions.vector) and does the arithmetic itself, so nothing depends on the search path.
create schema if not exists extensions;
create extension if not exists vector with schema extensions;

alter table public.articles
  add column title_vec extensions.vector(384),
  add column embedding extensions.vector(384);
