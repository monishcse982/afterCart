-- One-time correction for a disposable database that already ingested example-v2.
-- Review the checks before running this whole script in a PostgreSQL client.
-- It keeps all 34 passages and their document IDs.

BEGIN;

-- Match the advisory lock used by app.db.policy_ingestion.
SELECT pg_advisory_xact_lock(681274309);

DO $$
BEGIN
    IF (SELECT COUNT(*) FROM policy_versions
        WHERE version = 'example-v2'
          AND policy_type IN ('return', 'damaged_item', 'cancellation')) <> 3 THEN
        RAISE EXCEPTION 'Expected three published example-v2 versions';
    END IF;

    IF EXISTS (SELECT 1 FROM policy_versions
        WHERE version = 'AFTER_CART_DECEMBER_16_1797379200') THEN
        RAISE EXCEPTION 'December policy version already exists';
    END IF;

    IF EXISTS (SELECT 1 FROM policy_versions
        WHERE version = 'example-v2'
          AND (effective_from <> TIMESTAMPTZ '2027-01-01 00:00:00+00'
               OR NOT is_published OR is_deleted)) THEN
        RAISE EXCEPTION 'example-v2 state differs from the expected state';
    END IF;

    IF EXISTS (SELECT 1 FROM policy_versions
        WHERE policy_type IN ('return', 'damaged_item', 'cancellation')
          AND is_published AND NOT is_deleted
          AND version NOT IN ('seed-v1', 'example-v2')) THEN
        RAISE EXCEPTION 'Another active policy version exists';
    END IF;

    IF (SELECT COUNT(*) FROM policy_documents d
        JOIN policy_versions v ON v.id = d.policy_version_id
        WHERE v.version = 'example-v2' AND NOT d.is_deleted) <> 3 THEN
        RAISE EXCEPTION 'Expected three example-v2 documents';
    END IF;

    IF (SELECT COUNT(*) FROM policy_passages p
        JOIN policy_documents d ON d.id = p.policy_document_id
        JOIN policy_versions v ON v.id = d.policy_version_id
        WHERE v.version = 'example-v2' AND NOT p.is_deleted) <> 34 THEN
        RAISE EXCEPTION 'Expected 34 example-v2 passages';
    END IF;

    IF EXISTS (SELECT 1 FROM policy_versions
        WHERE version = 'seed-v1'
          AND effective_from >= TIMESTAMPTZ '2026-12-16 00:00:00+00') THEN
        RAISE EXCEPTION 'A seed policy starts on or after the December date';
    END IF;
END $$;

-- Retain old seed rows for history, but exclude them from current reads.
UPDATE policy_versions
SET effective_until = TIMESTAMPTZ '2026-12-16 00:00:00+00',
    is_deleted = TRUE
WHERE version = 'seed-v1'
  AND policy_type IN ('return', 'damaged_item', 'cancellation');

UPDATE policy_versions
SET version = 'AFTER_CART_DECEMBER_16_1797379200',
    effective_from = TIMESTAMPTZ '2026-12-16 00:00:00+00'
WHERE version = 'example-v2'
  AND policy_type IN ('return', 'damaged_item', 'cancellation');

UPDATE policy_documents AS d
SET source = CASE v.policy_type
    WHEN 'return' THEN 'aftercart/policies/returns'
    WHEN 'damaged_item' THEN 'aftercart/policies/damaged-items'
    WHEN 'cancellation' THEN 'aftercart/policies/cancellations'
END
FROM policy_versions AS v
WHERE d.policy_version_id = v.id
  AND v.version = 'AFTER_CART_DECEMBER_16_1797379200';

COMMIT;

SELECT v.policy_type, v.version, COUNT(p.id) AS passages
FROM policy_versions AS v
JOIN policy_documents AS d ON d.policy_version_id = v.id
LEFT JOIN policy_passages AS p ON p.policy_document_id = d.id AND NOT p.is_deleted
WHERE v.is_published AND NOT v.is_deleted AND NOT d.is_deleted
  AND v.effective_from <= CURRENT_TIMESTAMP
  AND (v.effective_until IS NULL OR v.effective_until > CURRENT_TIMESTAMP)
GROUP BY v.id
ORDER BY v.policy_type;

-- Rerun the default ingestion command after this correction.
-- It should report 0 inserted and 34 unchanged passages.
