# Deploying Urban Money Loan Copilot

One Linux server running two containers: the app, and Caddy in front of it for HTTPS. About 30 minutes.

```text
internet ──443──> Caddy (HTTPS, certificates renew automatically) ──> app:8000 (FastAPI + React, 1 process)
                                                                         ├── ./storage   databases, keyword + vector index, attachments
                                                                         ├── ./kb        knowledge-base documents
                                                                         └── Groq, Tavily, Razorpay (APIs)
```

## 1. What you need

| | |
|---|---|
| Server | Ubuntu 22.04/24.04, **2 vCPU, 8 GB RAM** (4 GB works but is tight: embeddings, reranker and OCR run in the app), 40 GB disk. Any provider: AWS Lightsail / EC2, DigitalOcean, Hetzner, Azure, a local VM. |
| Domain | e.g. `copilot.yourcompany.com`, with an **A record** pointing at the server's public IP. |
| Ports | 22 (SSH), 80 and 443 open. Nothing else. |
| Keys | Groq, Tavily (optional), Razorpay (for paid plans). Pinecone is not needed: with `VECTOR_STORE=local` the vectors are a file in `./storage` (about 100 MB for 32k chunks), searched in memory. |

## 2. Prepare the server

```bash
ssh ubuntu@YOUR_SERVER_IP
curl -fsSL https://get.docker.com | sudo sh          # Docker + the compose plugin
sudo usermod -aG docker $USER && newgrp docker
sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw --force enable
```

## 3. Copy the application

From your PC (PowerShell, in the folder that contains the project), or with `git clone` if it is in a repository:

```powershell
scp -r .\Urban_Money_Loan_Copilot ubuntu@YOUR_SERVER_IP:/opt/urban-money
```

`venv`, `node_modules`, `.env`, `var/` and the databases are not needed on the server (the image builds its own).

Put the knowledge-base documents in `kb/` and make the data folders writable by the app (it runs as user 1000):

```bash
cd /opt/urban-money
mkdir -p kb storage backups
cp -r "data/URBAN MONEY/." kb/        # or upload them later from Admin > Knowledge base
sudo chown -R 1000:1000 kb storage
```

## 4. Configure

```bash
cp .env.production.example .env
nano .env
```

Fill in at least `DOMAIN`, `ADMIN_API_KEY` (a long random string), `ADMIN_EMAILS` (your email), `GROQ_API_KEY`,
and for real payments `PAYMENT_PROVIDER=razorpay` with the three Razorpay values. Keep `VECTOR_STORE=local`.
Use **new** API keys: the keys in the development `.env` / `.env.example` have been in files on a PC and in chat
screenshots; rotate them in the Groq, Pinecone and Tavily dashboards.

Partners' own AI keys stay off unless you set `BYOK_ENABLED=true`; then `BYOK_ENCRYPTION_KEY` is required
(section 10).

## 5. Start

```bash
docker compose up -d --build          # first build: ~10 minutes (downloads Python packages and models)
docker compose logs -f app            # watch the first start: knowledge-base sync, then "Knowledge base ready"
```

Open `https://YOUR_DOMAIN`. Caddy gets the certificate on the first request (needs ports 80/443 and the DNS record).

**Then immediately sign up with the email in `ADMIN_EMAILS`**: that account becomes admin. With
`ALLOW_REGISTRATION=false`, everyone else is added from *Admin console > Users*.

The first start indexes every document into the local vector file `storage/vectors.npz` (and OCRs scanned files
once); progress is in *Admin console > Knowledge base*. Later starts load the file in a second or two and only
process new or changed files. Coming from Pinecone, copy its vectors instead of re-embedding (section 9).

## 6. Payments (Razorpay)

In the Razorpay dashboard, add a webhook to `https://YOUR_DOMAIN/api/webhooks/payment` with the secret you put
in `RAZORPAY_WEBHOOK_SECRET`. Test a checkout in Razorpay test mode before switching to live keys.

## 7. Backups

```bash
chmod +x deploy/backup.sh
crontab -e
# add:  30 2 * * * cd /opt/urban-money && ./deploy/backup.sh >> backups/backup.log 2>&1
```

This keeps two weeks of nightly copies of the databases (accounts, chats, usage, billing, audit), the vector file,
the text-extraction / OCR cache, attachments, ad images and the knowledge-base documents.

**Off-site copy.** A backup on the same disk does not survive losing the server. Install rclone
(`sudo apt install rclone`), add a remote with `rclone config` (Backblaze B2 or S3; use a key that can write but not
delete), and set `BACKUP_REMOTE=remote:bucket/urban-money` in `.env`. Each night's folder is then copied there; keep
30 days with the bucket's lifecycle rules. About 1.5-2 GB a night today.

| If this is lost | Recovery |
|---|---|
| `storage/vectors.npz` (deleted, corrupt, or an older copy restored) | Nothing to do: the next start re-indexes the files whose vectors are missing |
| A wrong document version was activated | *Admin console > Knowledge base > Details > Rollback* |
| A database | Stop the app, `gunzip` the copy from `backups/<date>/db/` into `storage/`, start |
| The Postgres database (when `DATABASE_URL` is set) | Stop the app, `docker compose exec -T postgres pg_restore -U app -d urban_money --clean --if-exists < backups/<date>/db/postgres.dump`, start |
| The whole server | New server (sections 2-4), restore `backups/<date>` from the off-site copy into `storage/` and `kb/`, `docker compose up -d` |

## 8. Updating

```bash
cd /opt/urban-money
# copy the new code over (scp / git pull), keeping .env, kb/ and storage/
docker compose up -d --build
```

Databases migrate themselves on start. A change to models, prompt, reranker or chunking re-runs the golden tests
(*Admin console > RAG quality*); check them after an update.

## 9. Moving from Pinecone to the local vector file

Once, on the server, with the Pinecone settings still in `.env`:

```bash
docker compose exec app python migrate_to_local_vectors.py      # copies the vectors (a few minutes, no re-embedding)
```

Then set `VECTOR_STORE=local` in `.env` and `docker compose up -d`. The admin console's *Knowledge base* tab shows
"Local file (vectors.npz, N vectors)". After a day without problems, remove `PINECONE_API_KEY`.

## 10. Partners' own AI keys (BYOK)

Off by default. To offer it (README, *Partners' own AI keys*):

```bash
docker compose exec app python -m app.services.byok generate-key     # prints a new master key
nano .env      # BYOK_ENABLED=true, BYOK_ENCRYPTION_KEY=<that key>; BYOK_OPENAI_COMPATIBLE=true only if wanted
docker compose up -d                                                  # restart with the new settings
```

With `BYOK_ENABLED=true` and no valid `BYOK_ENCRYPTION_KEY`, the app refuses to start. Back the master key up with
the other secrets: the backups hold the stored keys only in encrypted form, and without the master key partners
must add their keys again. Then choose the providers, model allowlists and daily cap in *Admin console > Billing &
usage > Settings*, and which plans allow it (*Partners may use their own API key*).

Rotating the master key:

```bash
nano .env      # BYOK_ENCRYPTION_KEY=NEW_KEY,OLD_KEY   (new first: it encrypts; both decrypt)
docker compose up -d
docker compose exec app python -m app.services.byok rotate            # re-encrypts every stored key with NEW_KEY
nano .env      # BYOK_ENCRYPTION_KEY=NEW_KEY
docker compose up -d
```

"This session only" keys live in the app's memory, so they need the single app process this setup runs (they end
on logout or restart).

## 11. Moving the databases to Postgres (optional)

Needed only before running more than one app process or server; one server runs well on the SQLite files. Postgres
then holds accounts, sessions, chats, billing, usage, the audit log, feedback, ads, RAG traces and Document Chat's
records. Search indexes and caches (`kb_index.db`, `raw_index.db`, the places cache) stay SQLite on each server: they
are rebuilt from the documents.

```bash
nano .env      # POSTGRES_PASSWORD=<long random password>
               # DATABASE_URL=postgresql://app:<password>@postgres:5432/urban_money
               # DOC_CHAT_DATABASE_URL=postgresql://app:<password>@postgres:5432/urban_money
docker compose --profile workers up -d postgres
docker compose stop app doc-worker                                    # nothing may write while the records move
docker compose run --rm app python scripts/migrate_to_postgres.py --dry-run   # counts, and values it must fix
docker compose run --rm app python scripts/migrate_to_postgres.py
docker compose up -d app                                               # (and the workers, if used)
```

The copy refuses a database that already has records, copies each database in one transaction, checks every table's
row count, and leaves the SQLite files untouched. Text in a number column (SQLite accepts it, Postgres does not) is
copied as empty and listed by `--dry-run`. Billing's check-then-write steps stay one at a time on Postgres (one
database-wide lock per transaction, as SQLite's write lock). The nightly backup adds `db/postgres.dump` while the
`postgres` service runs.

Rolling back: empty `DATABASE_URL` and `DOC_CHAT_DATABASE_URL`, `docker compose up -d app`. The app is back on the
SQLite files as they were at the copy: anything written to Postgres since (new users, chats, usage) is not in them.

Still tied to one app process after the move: "This session only" BYOK keys (in memory) and rate limits unless
`REDIS_URL` is set.

## Useful commands

| | |
|---|---|
| Status and health | `docker compose ps` (the app shows `healthy`) |
| Logs | `docker compose logs -f app` / `docker compose logs -f caddy` |
| Restart | `docker compose restart app` |
| Stop | `docker compose down` (data in `storage/` and `kb/` stays) |
| Shell in the app | `docker compose exec app bash` |

## Things to know

- **One app process.** Rate limits, the knowledge-base job queue and SQLite are in-process, so run one container
  with one worker (as configured). This comfortably serves a few hundred partners. Growing beyond that means
  moving to PostgreSQL and a shared queue first.
- **Structured lender policies** (`.yaml` uploaded under *Policies and audit*) are written into the image's
  `data/policies`. To keep uploads across rebuilds, commit them to `data/policies/` before building, or add
  `- ./policies:/srv/data/policies` to the app's volumes (copy the existing files into `./policies` first).
- **Privacy.** Chats, attachments and the admin question log (`RAG_DEBUG_LOG`) hold customer case details. Keep
  the server patched (`sudo apt update && sudo apt upgrade`), restrict SSH to keys, and limit who is admin.
