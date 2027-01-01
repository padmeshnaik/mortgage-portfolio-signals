#!/bin/sh
# Run inside the PostgreSQL container. Only accept a fresh archive name.
set -eu
umask 077
action=$1
tag=$2
case "$tag" in ''|*[!a-zA-Z0-9_-]*) exit 2 ;; esac
archive="/tmp/risklens-$tag.dump"
db=${3:-$POSTGRES_DB}
psql_db() { psql -X -qAt -v ON_ERROR_STOP=1 -U postgres -d "$db" -c "$1"; }
check_archive() {
  toc=$(pg_restore --list "$archive")
  printf '%s\n' "$toc" | grep -q ' TABLE public web_sessions ' || exit 1
  if printf '%s\n' "$toc" | grep -q ' TABLE DATA public web_sessions '; then
    echo 'Unsafe archive contains authentication state' >&2
    exit 1
  fi
}
case "$action" in
  backup)
    test ! -e "$archive"
    # Reserve the name exclusively and stream the custom archive to that file.
    (set -C; pg_dump -U postgres -d "$db" -Fc --exclude-table-data=public.web_sessions > "$archive")
    check_archive
    sha256sum "$archive"
    ;;
  restore)
    check_archive
    test "$(psql_db "SELECT count(*) FROM pg_tables WHERE schemaname='public'")" = 0
    pg_restore -U postgres -d "$db" --single-transaction --exit-on-error "$archive"
    test "$(psql_db 'SELECT count(*) FROM public.web_sessions')" = 0
    echo 'Restored without authentication state'
    ;;
  *) exit 2 ;;
esac
