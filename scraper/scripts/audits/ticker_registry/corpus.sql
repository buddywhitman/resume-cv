-- Step 2 inputs for candidates.py. Run read-only against production, e.g.
--   ssh edge 'docker exec -e PGOPTIONS="-c default_transaction_read_only=on" \
--     guaq-ai-postgres-1 psql -U admin job_alerts -At -F "	" -f -' < corpus.sql
-- and split the two result sets into companies.tsv and evidence.tsv.

-- companies.tsv: company <TAB> active postings
SELECT company, count(*) FROM jobs
WHERE is_active AND company <> '' GROUP BY 1 ORDER BY 2 DESC;

-- evidence.tsv: company <TAB> host + first path segment of its busiest board. This is
-- what the reviewer reads: "SIG" on careers.sig.com is Susquehanna, not SIG Group.
WITH a AS (
    SELECT company,
           substring(url from 'https?://([^/?#]+)') AS host,
           substring(url from 'https?://[^/?#]+(/[^/?#]*)') AS p1,
           count(*) AS n
    FROM jobs WHERE is_active AND company <> '' GROUP BY 1, 2, 3
), r AS (
    SELECT company, host, p1, row_number() OVER (PARTITION BY company ORDER BY n DESC) AS rk
    FROM a
)
SELECT company, coalesce(host, '') || coalesce(p1, '') FROM r WHERE rk = 1;
