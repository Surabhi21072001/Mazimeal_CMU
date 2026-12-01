-- ============================================================================
--  015 · AI-rewritten recipes, uploaded and then reviewed
--
--  The rules engine says what a recipe should do differently. It does not do
--  it: the text a cook reads is still the original recipe plus a tip beside
--  it. A separate batch pipeline (pipeline/, approach B) now rewrites the
--  recipe itself - it moves the garlic crushing before the heat, it adds the
--  lemon juice to the ingredient list and works it into a step - and returns
--  the rewritten recipe with a change log citing the rule behind each edit.
--
--  That pipeline runs offline, against a paid model with a daily budget, in
--  its own Python environment (dspy needs pydantic >= 2.11; the API pins
--  2.10.4). It cannot run inside this API and it is not reachable from it.
--  What crosses the gap is one JSON file per recipe, uploaded here by a
--  signed-in reviewer. That is the whole integration: no key in this service,
--  no network call to the pipeline, nothing to run for the deployment to be
--  complete. A system handed on with no model account still serves every
--  enhancement already stored, and still accepts a file from whoever has one.
--
--  Why not recipe_content_versions
--  -------------------------------
--  That table is suggestion TEXT - which tips to show, in which order, with
--  whose status call. This is a proposed alternative RECIPE. The two differ in
--  more than shape: ck_rcv_outcome_on_review says a version above 1 must
--  carry an outcome and a reviewer, because every row there IS a decision. An
--  uploaded rewrite is the opposite - it arrives undecided, and recording it
--  as version 2 would mean claiming somebody had already approved it.
--
--  Append-only, and reviewed, for the same reason as the versions table
--  ---------------------------------------------------------------------
--  A row is the uploaded artifact and is never edited. The decision is three
--  columns written once, together, by a reviewer taken from the verified JWT -
--  never from the request body, the same rule as recipe_content_versions,
--  rule_change_requests and the nutrition verdicts. Until that decision
--  exists the rewrite is a proposal: the cook screen must not show it. The
--  pipeline has no human stage of its own, and a rewrite can be wrong without
--  being numerically wrong, so this is the stage that catches it.
--
--  checks is what the API verified on upload, kept so a reader knows what was
--  and was not proven about a file that came from outside: that every original
--  line survives or is named in the change log, that every text_after is
--  really in the uploaded recipe, that every rule_id exists in business_rules.
--  Nutrition is deliberately NOT among them: an added ingredient changes the
--  numbers and nothing recomputes recipe_nutrition, so a reviewer is told the
--  figures beside a rewrite are the original's.
--
--  Additive only. Safe to re-run.
--
--      psql "$SUPABASE_DB_URL" -f schema/migrations/015_recipe_enhancements.sql
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS public.recipe_enhancements (
    enhancement_id    UUID        NOT NULL DEFAULT public.gen_ulid(),
    recipe_id         UUID        NOT NULL,

    -- 'model:<name>', from the uploaded file. Never a person: a model writes
    -- an enhancement, a person decides about it, and those are two columns.
    author            TEXT        NOT NULL,

    -- The rewritten recipe: {"title": str, "ingredients": [str], "steps": [str]}.
    content           JSONB       NOT NULL,

    -- The recipe as it was when this rewrite was made, in the pipeline's own
    -- wording: {"ingredients": [str], "steps": [str]}. Stored rather than
    -- re-read, because a diff has to show what the model actually changed. A
    -- recipe edited afterwards would otherwise make the rewrite look like it
    -- had done something it never did - the same reason
    -- recipe_content_versions keeps inputs_fingerprint.
    source_content    JSONB       NOT NULL,

    -- One entry per edit: {"rule_ids": [str], "text_before": str, "text_after": str}.
    -- Empty is refused. The pipeline returns the ORIGINAL recipe with an empty
    -- change log when its governance rejected every attempt, and storing that
    -- would put a "rewrite" on screen identical to the recipe it rewrote.
    change_log        JSONB       NOT NULL,

    -- Suggestions the model made but did not apply, and the sources behind the
    -- rules it did apply. Both are shown next to the diff; neither is edited.
    adaptation_notes  JSONB       NOT NULL DEFAULT '[]'::jsonb,
    evidence_sources  JSONB       NOT NULL DEFAULT '{}'::jsonb,

    -- The pipeline's own per-stage governance report, kept verbatim. It is the
    -- only record of what the model was asked, what it declined and why.
    stage_reports     JSONB       NOT NULL DEFAULT '[]'::jsonb,

    -- The rules the change log cites, flattened, so the screen can line a
    -- rewrite up against the rules the engine matched without parsing jsonb.
    rule_ids          TEXT[]      NOT NULL DEFAULT '{}',

    -- What the API checked when the file was uploaded. See the header.
    checks            JSONB       NOT NULL DEFAULT '{}'::jsonb,

    -- Email from the verified JWT of whoever uploaded the file. Not the author:
    -- uploading is custody, not authorship.
    uploaded_by       TEXT        NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- The decision. All three NULL until somebody makes one.
    outcome           TEXT,
    reviewer          TEXT,
    note              TEXT,
    decided_at        TIMESTAMPTZ,

    CONSTRAINT pk_recipe_enhancements PRIMARY KEY (enhancement_id),
    CONSTRAINT fk_re_recipe FOREIGN KEY (recipe_id)
        REFERENCES public.recipes (recipe_id) ON DELETE CASCADE,

    CONSTRAINT ck_re_author   CHECK (author LIKE 'model:%'),
    CONSTRAINT ck_re_uploader CHECK (nullif(btrim(uploaded_by), '') IS NOT NULL),
    CONSTRAINT ck_re_changes  CHECK (
        jsonb_typeof(change_log) = 'array' AND jsonb_array_length(change_log) > 0
    ),
    -- coalesce, not a bare jsonb_typeof: a missing key makes `content -> 'key'`
    -- SQL NULL, jsonb_typeof(NULL) is NULL, and a CHECK that evaluates to NULL
    -- PASSES. Written the obvious way this constraint admitted content with no
    -- steps at all.
    CONSTRAINT ck_re_content  CHECK (
        jsonb_typeof(content) = 'object'
        AND coalesce(jsonb_typeof(content -> 'ingredients'), '') = 'array'
        AND coalesce(jsonb_typeof(content -> 'steps'), '') = 'array'
    ),
    CONSTRAINT ck_re_source   CHECK (
        jsonb_typeof(source_content) = 'object'
        AND coalesce(jsonb_typeof(source_content -> 'ingredients'), '') = 'array'
        AND coalesce(jsonb_typeof(source_content -> 'steps'), '') = 'array'
    ),
    CONSTRAINT ck_re_outcome  CHECK (outcome IS NULL OR outcome IN ('applied', 'rejected')),
    -- A decision is one event: the verdict, who reached it and when, together
    -- or not at all. Half a decision is not auditable.
    CONSTRAINT ck_re_decision CHECK (
        (outcome IS NULL AND reviewer IS NULL AND decided_at IS NULL)
        OR (outcome IS NOT NULL
            AND nullif(btrim(reviewer), '') IS NOT NULL
            AND decided_at IS NOT NULL)
    )
);

COMMENT ON TABLE  public.recipe_enhancements                  IS 'AI-rewritten recipes from the offline pipeline, uploaded by a reviewer and then approved or rejected. Only an applied row may reach a cook.';
COMMENT ON COLUMN public.recipe_enhancements.author           IS 'model:<name> from the uploaded file. Who wrote the rewrite, never who uploaded it.';
COMMENT ON COLUMN public.recipe_enhancements.uploaded_by      IS 'Email from the verified Supabase JWT. Never taken from the request body.';
COMMENT ON COLUMN public.recipe_enhancements.reviewer         IS 'Email from the verified Supabase JWT of whoever decided. Never from the body.';
COMMENT ON COLUMN public.recipe_enhancements.checks           IS 'What the API verified on upload: surviving lines, text_after present, rule ids known. Nutrition is NOT verified - an added ingredient makes recipe_nutrition stale.';
COMMENT ON COLUMN public.recipe_enhancements.source_content   IS 'The recipe as it was when the rewrite was made. The diff is read against this, not against the recipe today.';
COMMENT ON COLUMN public.recipe_enhancements.change_log       IS 'One entry per edit, citing rule_ids. Never empty: an empty log means the pipeline gave up and returned the original.';

-- At most one applied rewrite per recipe. Two approved rewrites of one recipe
-- have no defined winner, and the cook screen would have to invent one.
CREATE UNIQUE INDEX IF NOT EXISTS uq_re_applied_per_recipe
    ON public.recipe_enhancements (recipe_id) WHERE outcome = 'applied';

-- The review queue: everything still undecided, oldest first.
CREATE INDEX IF NOT EXISTS ix_re_pending
    ON public.recipe_enhancements (created_at) WHERE outcome IS NULL;

-- Every rewrite of one recipe, newest first, for the recipe's own screen.
CREATE INDEX IF NOT EXISTS ix_re_recipe
    ON public.recipe_enhancements (recipe_id, created_at DESC);

-- API-only, like recipe_content_versions and recipe_nutrition_reviews: RLS on
-- with no policy, so no browser key reaches this table. A reviewer identity a
-- browser could set is not an identity, and an unreviewed rewrite that a
-- browser could mark applied is not a review.
ALTER TABLE public.recipe_enhancements ENABLE ROW LEVEL SECURITY;

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON public.recipe_enhancements FROM anon, authenticated;
    END IF;
END $$;

COMMIT;
