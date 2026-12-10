-- Live-test stack only. KATO runs as kato_app so the harness (as `default`) can
-- REVOKE one privilege mid-test and GRANT it back. Users defined in users.xml
-- cannot be granted or revoked, so this one is created in SQL. Grants go to the
-- user directly, not through a role, so the role cache never delays a change.
--
-- The GRANT lines below are the canonical set: tests/livestack/stack.sh heal and
-- tests/tests/fixtures/faults.py re-read them to restore kato_app.
CREATE USER IF NOT EXISTS kato_app IDENTIFIED WITH sha256_password BY 'livetest-kato' HOST ANY;
GRANT ALL ON kato.* TO kato_app;
GRANT SELECT ON system.* TO kato_app;
GRANT SYSTEM FLUSH ON *.* TO kato_app;
