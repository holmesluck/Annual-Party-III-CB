ALTER TABLE attendees
    DROP COLUMN IF EXISTS general_award,
    DROP COLUMN IF EXISTS claim_status,
    DROP COLUMN IF EXISTS verify_hash_code;
