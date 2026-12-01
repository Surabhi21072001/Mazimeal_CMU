-- 017: one rewrite waiting at a time, and a second approval that replaces the
-- first instead of being refused.
--
-- 015 and 016 left a dead end between them. uq_re_applied_per_recipe refuses a
-- second approved rewrite, and decide() only writes a row whose outcome IS
-- NULL, so the 409's own advice - "reject the applied rewrite first" - could
-- not be followed through the API. A recipe's first approved rewrite was its
-- last one, for good.
--
-- A decision is still written once and never revised. `outcome`, `reviewer`
-- and `decided_at` stay the record of what a person decided on a day, and that
-- record has to keep reading true after someone replaces it. Being replaced is
-- therefore a new fact about an old row, not an edit of its decision.
--
-- The other half is the queue. Running the pipeline twice used to leave two
-- undecided rewrites of one recipe with nothing to say which the reviewer
-- meant, so there is one waiting rewrite per recipe now: review it, then run
-- again. The run is refused before it spends the tokens; this is the backstop.

BEGIN;

ALTER TABLE public.recipe_enhancements
    ADD COLUMN IF NOT EXISTS superseded_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS superseded_by UUID
        REFERENCES public.recipe_enhancements(enhancement_id);

ALTER TABLE public.recipe_enhancements DROP CONSTRAINT IF EXISTS ck_re_superseded;
ALTER TABLE public.recipe_enhancements
    ADD CONSTRAINT ck_re_superseded CHECK (
        -- Both columns or neither: a replacement nobody can name is not a
        -- record of anything.
        (superseded_at IS NULL) = (superseded_by IS NULL)
        -- And only an approved rewrite can be replaced. coalesce, not a bare
        -- comparison: outcome is NULL while a rewrite is undecided,
        -- (NULL = 'applied') is NULL, and a CHECK that evaluates to NULL
        -- PASSES - the same trap 015 and 016 both fell into.
        AND (superseded_at IS NULL OR coalesce(outcome, '') = 'applied')
    );

ALTER TABLE public.recipe_enhancements DROP CONSTRAINT IF EXISTS ck_re_superseded_other;
ALTER TABLE public.recipe_enhancements
    ADD CONSTRAINT ck_re_superseded_other CHECK (
        superseded_by IS NULL OR superseded_by <> enhancement_id);

-- The approved rewrite a cook reads is the one not yet replaced. Still one per
-- recipe; the history behind it is now allowed to exist.
DROP INDEX IF EXISTS public.uq_re_applied_per_recipe;
CREATE UNIQUE INDEX IF NOT EXISTS uq_re_applied_per_recipe
    ON public.recipe_enhancements (recipe_id)
    WHERE outcome = 'applied' AND superseded_at IS NULL;

-- One rewrite awaiting review per recipe.
CREATE UNIQUE INDEX IF NOT EXISTS uq_re_pending_per_recipe
    ON public.recipe_enhancements (recipe_id)
    WHERE outcome IS NULL;

COMMENT ON COLUMN public.recipe_enhancements.superseded_at IS
    'When a later approved rewrite replaced this one. Its outcome and reviewer stay as decided.';
COMMENT ON COLUMN public.recipe_enhancements.superseded_by IS
    'The enhancement that replaced this one.';

COMMIT;
