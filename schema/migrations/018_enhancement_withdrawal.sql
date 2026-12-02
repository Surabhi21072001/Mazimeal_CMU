-- 018: take an approved rewrite back off the cook screen.
--
-- 017 gave a recipe's approved rewrite a way to be replaced by a better one.
-- It had no way to be withdrawn, so a reviewer who approved something they
-- should not have could only run the pipeline again and approve a different
-- rewrite over the top. Getting back to "this recipe has no rewrite" needed
-- somebody with SQL access, which is not a thing to hand a new owner.
--
-- The asymmetry was not deliberate. recipe_content_versions - the other review
-- flow - has had this since 014: its newest decision being `rejected` means
-- nothing is published and the cook screen falls back. Rewrites had the same
-- principle (a decision is written once, never revised) without the same exit.
--
-- So, as with being superseded: the decision stays, and leaving the cook screen
-- is a separate fact. Somebody did approve this on that day. Withdrawing it
-- does not make that untrue, and the record of who withdrew it, and when, is
-- the point of doing it this way rather than deleting the row.

BEGIN;

ALTER TABLE public.recipe_enhancements
    ADD COLUMN IF NOT EXISTS withdrawn_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS withdrawn_by TEXT;

ALTER TABLE public.recipe_enhancements DROP CONSTRAINT IF EXISTS ck_re_withdrawn;
ALTER TABLE public.recipe_enhancements
    ADD CONSTRAINT ck_re_withdrawn CHECK (
        -- Both or neither, and withdrawn_by must be a real address: a
        -- withdrawal nobody is named for is the thing this column exists to
        -- prevent.
        (withdrawn_at IS NULL) = (nullif(btrim(withdrawn_by), '') IS NULL)
        -- Only an approved rewrite can be withdrawn. coalesce, not a bare
        -- comparison: outcome is NULL while a rewrite is undecided,
        -- (NULL = 'applied') is NULL, and a CHECK that evaluates to NULL
        -- PASSES - the trap 015, 016 and 017 all had to step around.
        AND (withdrawn_at IS NULL OR coalesce(outcome, '') = 'applied')
        -- And not both at once. A rewrite leaves the cook screen for exactly
        -- one reason, so the history says which without a reader having to
        -- rank two timestamps.
        AND (withdrawn_at IS NULL OR superseded_at IS NULL)
    );

-- The approved rewrite a cook reads is the one neither replaced nor withdrawn.
DROP INDEX IF EXISTS public.uq_re_applied_per_recipe;
CREATE UNIQUE INDEX IF NOT EXISTS uq_re_applied_per_recipe
    ON public.recipe_enhancements (recipe_id)
    WHERE outcome = 'applied' AND superseded_at IS NULL AND withdrawn_at IS NULL;

COMMENT ON COLUMN public.recipe_enhancements.withdrawn_at IS
    'When a reviewer took this approved rewrite back off the cook screen. Its outcome and reviewer stay as decided.';
COMMENT ON COLUMN public.recipe_enhancements.withdrawn_by IS
    'Email from the verified Supabase JWT of whoever withdrew it. Never from the body.';

COMMIT;
