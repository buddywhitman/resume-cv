# A spare of the database

A second machine that follows the primary, steps in for public reads while the primary is slow or locked, and can take over. The app needs one
setting, `DATABASE_REPLICA_URL`; when it turns to the spare is in [docs/database.md](../../docs/database.md), "The spare".

**It may be a laptop that is often off.** Nothing connects to it until it is needed. When it comes back on it catches up by itself, as long as it
was not away for more than 10 GB of changes (step 1); after that, empty its data folder and start it again. Needs about 10 GB of disk.

**A managed Postgres does all of this for you** (a read replica on RDS, Cloud SQL, Neon): make one there and go to step 3.

1. **On the primary**, once, as the superuser. Without the limit, a replica that is switched off makes the primary keep its log until the disk
   is full:
   ```sql
   CREATE ROLE replicator LOGIN REPLICATION PASSWORD '...';
   ALTER SYSTEM SET max_slot_wal_keep_size = '10GB';
   SELECT pg_reload_conf();
   ```
   and one line in `pg_hba.conf` for the second machine's private address, then `SELECT pg_reload_conf();` again:
   `host replication,postgres replicator 100.64.0.2/32 scram-sha-256`
2. **On the second machine**, with this folder and Docker: `PG_MAJOR=... PRIMARY_URL=... REPLICA_BIND=<private address> docker compose up -d`.
   The first start copies the whole database.
3. **On the web server**, `DATABASE_REPLICA_URL` with an ordinary read role, then restart. `/healthz` then shows `"spare_db": {"used": false, "main": "ok", ...}`.

**Taking over.** Stop the old primary first and make sure it stays stopped: two primaries are worse than none. Then, on the replica,
`SELECT pg_promote();`, point `DATABASE_URL` at it, empty `DATABASE_REPLICA_URL`, restart the app. `start.sh` refuses to start a promoted copy
unless `ALLOW_PROMOTED=1`, so a reboot cannot turn it back by accident.

**Taking it away.** Empty `DATABASE_REPLICA_URL`, stop it, and drop its slot on the primary: `SELECT pg_drop_replication_slot('replica1');`.
