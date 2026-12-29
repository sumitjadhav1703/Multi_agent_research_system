-- Applied once through db/migrate.py. Historical active time was not recorded.
ALTER TABLE research_jobs ADD COLUMN model_attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE research_jobs ADD COLUMN elapsed_ms INTEGER NOT NULL DEFAULT 0;
ALTER TABLE research_jobs ADD COLUMN active_since VARCHAR(40);

-- Only known positive calls count. Ignore missing or invalid negative entries.
-- Avoid rewriting jobs without usage or overflowing the integer on corrupt history.
UPDATE research_jobs
SET model_attempts = recorded.attempts
FROM (
    SELECT job_id,
           CASE WHEN SUM(llm_calls) > 2147483647 THEN 2147483647
                ELSE SUM(llm_calls) END AS attempts
    FROM usage_ledger
    WHERE llm_calls > 0
    GROUP BY job_id
) AS recorded
WHERE research_jobs.id = recorded.job_id;
