#!/bin/sh
# Only the unit project's tmpfs database. Never run on a development project.
set -eu
command -v recovery >/dev/null
test "$POSTGRES_DB" = risklens_test
db() { psql -X -qAt -v ON_ERROR_STOP=1 -U postgres -d "$1" -c "$2"; }
db risklens_test "INSERT INTO web_sessions
SELECT md5(random()::text), k, jsonb_build_object('data','synthetic'), now()+interval '1 hour'
FROM (VALUES ('login'),('researcher')) AS s(k)"
test "$(db risklens_test 'SELECT count(DISTINCT kind) FROM web_sessions')" = 2
recovery backup synthetic
createdb -U postgres recovery_test
recovery restore synthetic recovery_test
test "$(db recovery_test 'SELECT count(*) FROM web_sessions')" = 0 || {
  echo 'FAIL recovery included authentication state'
  exit 1
}
for table in alembic_version datasets runs run_availability experiments rankings comparisons \
    portfolio_metrics portfolio_outcomes loan_classifications quality_checks run_events validation_results artifacts run_exports; do
  query="SELECT md5(string_agg(md5(to_jsonb(t)::text), '' ORDER BY md5(to_jsonb(t)::text))) FROM $table t"
  before=$(db risklens_test "$query")
  test -n "$before"
  test "$before" = "$(db recovery_test "$query")"
done
test "$(db recovery_test "SELECT has_table_privilege('risklens_app','web_sessions','SELECT, INSERT, DELETE')")" = t
echo 'Recovery authentication exclusion and application record comparison passed'
