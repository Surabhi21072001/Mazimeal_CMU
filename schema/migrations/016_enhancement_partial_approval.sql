-- ============================================================================
--  016 · Approving some of a rewrite, not all of it
--
--  The first real pipeline run settled this. gpt-oss-120b proposed four changes
--  to one falafel recipe: crushing the garlic and resting it before heat (right),
--  soaking and fully cooking the chickpeas (arguable - the recipe never says
--  whether its chickpeas are dry or cooked), cooking the tomatoes in oil for
--  lycopene (right), and "let the batter rest for 30 minutes to develop a mild
--  fermentation (optionally using sourdough)" - which does not ferment anything
--  in 30 minutes and hedges with the word its own instructions forbid.
--
--  One change out of four needed rejecting. All-or-nothing meant throwing away
--  three good ones to refuse it, and neither the selectors' S-rules nor the
--  Chef's C-rules can catch that kind of error: they check accounting and that
--  quoted text is real, not whether a technique is adequate. That judgement is
--  the reviewer's, and it is per change.
--
--  Two recipes, kept apart
--  -----------------------
--  content          what the model proposed. The uploaded artifact, never edited.
--  applied_content  what a person approved: the original plus the changes they
--                   chose. This is what a cook reads.
--
--  Keeping both means "what did the model say" and "what did we agree to" are
--  separately answerable a year later, which one column cannot do. The applied
--  recipe is rebuilt by the API from source_content and the chosen changes
--  rather than trusted from the browser - a browser that could post the applied
--  text could post any text and call it approved.
--
--  A line the model added that no change cites (the run above added a bare
--  "breadcrumbs" ingredient) is not applied, because nothing asked for it. The
--  screen marks those lines so the choice is visible rather than silent.
--
--  Additive only. Safe to re-run.
--
--      psql "$SUPABASE_DB_URL" -f schema/migrations/016_enhancement_partial_approval.sql
-- ============================================================================

BEGIN;

ALTER TABLE public.recipe_enhancements
    ADD COLUMN IF NOT EXISTS applied_content   JSONB,
    ADD COLUMN IF NOT EXISTS applied_changes   JSONB,
    ADD COLUMN IF NOT EXISTS applied_rule_ids  TEXT[];

COMMENT ON COLUMN public.recipe_enhancements.applied_content  IS 'The recipe a cook reads: source_content plus the changes a reviewer chose. Rebuilt by the API, never posted by a browser. NULL unless outcome = applied.';
COMMENT ON COLUMN public.recipe_enhancements.applied_changes  IS 'The subset of change_log the reviewer accepted, as stored - so a partial approval says which three of four.';
COMMENT ON COLUMN public.recipe_enhancements.applied_rule_ids IS 'The rules those accepted changes cite. A rule in rule_ids but not here was proposed and refused.';

DO $$ BEGIN
    -- An approval carries the recipe it approved; a rejection carries none.
    -- Without this an "applied" row could exist with nothing for a cook to read,
    -- and the public endpoint would answer with null on an approved rewrite.
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_re_applied_content') THEN
        ALTER TABLE public.recipe_enhancements
            ADD CONSTRAINT ck_re_applied_content CHECK (
                -- coalesce, not a bare comparison: outcome is NULL while a
                -- rewrite is undecided, (NULL = 'applied') is NULL, and a CHECK
                -- that evaluates to NULL PASSES - so written the obvious way
                -- this admitted an undecided row carrying an approved recipe.
                (coalesce(outcome, '') = 'applied') = (applied_content IS NOT NULL)
            );
    END IF;

    -- Same null trap as ck_re_content in 015: a missing key makes
    -- `applied_content -> 'steps'` SQL NULL, jsonb_typeof(NULL) is NULL, and a
    -- CHECK that evaluates to NULL passes.
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_re_applied_shape') THEN
        ALTER TABLE public.recipe_enhancements
            ADD CONSTRAINT ck_re_applied_shape CHECK (
                applied_content IS NULL
                OR (jsonb_typeof(applied_content) = 'object'
                    AND coalesce(jsonb_typeof(applied_content -> 'ingredients'), '') = 'array'
                    AND coalesce(jsonb_typeof(applied_content -> 'steps'), '') = 'array')
            );
    END IF;

    -- An approval that accepted no change is a rejection wearing the wrong word.
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_re_applied_changes') THEN
        ALTER TABLE public.recipe_enhancements
            ADD CONSTRAINT ck_re_applied_changes CHECK (
                applied_changes IS NULL
                OR (jsonb_typeof(applied_changes) = 'array'
                    AND jsonb_array_length(applied_changes) > 0)
            );
    END IF;
END $$;

COMMIT;
