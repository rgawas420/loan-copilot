#!/usr/bin/env sh
# Nightly backup of everything the app cannot rebuild quickly: the SQLite databases (consistent copies, taken while
# the app runs), the local vector index, the OCR / text-extraction cache, ad images and the
# knowledge-base documents. Run from the project folder on the server:
#   crontab -e   ->   30 2 * * * cd /opt/urban-money && ./deploy/backup.sh >> backups/backup.log 2>&1
#
# Off-site copy (recommended: a backup on the same disk does not survive losing the server): install rclone, set up
# a remote (`rclone config`, e.g. Backblaze B2 or S3 with a key that can write but not delete), and put
#   BACKUP_REMOTE=b2:my-bucket/urban-money
# in .env. Each night's folder is then copied there; set the bucket's lifecycle rules to keep 30 days of copies.
set -eu
STAMP=$(date +%Y%m%d-%H%M%S)
DEST="backups/$STAMP"
mkdir -p "$DEST/db"

for db in storage/*.db; do
  [ -f "$db" ] || continue
  [ "$(basename "$db")" = raw_index.db ] && continue   # rebuilt from the RAG package by the next KB sync
  # SQLite's online backup: safe while the app is writing
  docker compose exec -T app python -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close()" \
    "/srv/var/$(basename "$db")" "/srv/var/.backup-$(basename "$db")"
  mv "storage/.backup-$(basename "$db")" "$DEST/db/$(basename "$db")"
  gzip "$DEST/db/$(basename "$db")"          # the question log makes these large; text compresses ~10x
done

# Postgres (DATABASE_URL / DOC_CHAT_DATABASE_URL on the compose service): a consistent dump, taken while the app runs.
# Restore: docker compose exec -T postgres pg_restore -U app -d urban_money --clean --if-exists < postgres.dump
if [ -n "$(docker compose ps --status running -q postgres 2>/dev/null)" ]; then
  docker compose exec -T postgres pg_dump -U app -d urban_money -Fc > "$DEST/db/postgres.dump"   # compressed format
fi

# The local vector index (storage/vectors.npz) is saved by replacing the whole file in one step, so a plain copy is
# always a complete file. Kept uncompressed: vectors do not compress, and its text is compressed inside it.
[ -f storage/vectors.npz ] && cp storage/vectors.npz "$DEST/vectors.npz"

# Everything else: documents, ad images and the extraction cache (rebuilding that means OCR and the paid second
# reading of every scanned page again). Chat uploads and Document Chat's temporary files are left out: they are
# users' private files, deleted after their retention period, and a backup would keep them past it (documents a
# user chose to save, storage/doc_chat/retained, are backed up).
# While the app runs, SQLite creates and removes its -wal / -shm / -journal files in storage/ (left out here: the
# databases are copied above with SQLite's online backup), so tar may see the folder change and exit 1 ("file
# changed as we read it"). That is a warning, not a failed backup; any other code still stops the script.
rc=0
tar -czf "$DEST/files.tar.gz" --warning=no-file-changed \
    --exclude='storage/*.db' --exclude='storage/*.db-wal' --exclude='storage/*.db-shm' --exclude='storage/*.db-journal' \
    --exclude='storage/vectors.npz' --exclude='storage/.vectors.npz.*' \
    --exclude='storage/raw_index.db*' --exclude='storage/raw_extract' --exclude='storage/attachments' \
    --exclude='storage/doc_chat/tmp' storage kb || rc=$?
[ "$rc" -le 1 ] || { echo "backup $STAMP: tar failed ($rc)" >&2; exit "$rc"; }
find backups -maxdepth 1 -type d -name '20*' -mtime +14 -exec rm -rf {} +    # keep two weeks on the server

REMOTE=${BACKUP_REMOTE:-$(sed -n 's/^BACKUP_REMOTE=\([^ #]*\).*/\1/p' .env 2>/dev/null | tail -n 1)}
if [ -n "$REMOTE" ]; then
  command -v rclone >/dev/null || { echo "backup $STAMP: BACKUP_REMOTE is set but rclone is not installed" >&2; exit 1; }
  rclone copy "$DEST" "$REMOTE/$STAMP"      # copy, never sync: nothing is deleted off-site from here
  echo "backup $STAMP copied to $REMOTE"
fi
echo "backup $STAMP done ($(du -sh "$DEST" | cut -f1))"
