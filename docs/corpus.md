# What we keep for the long run: posting texts and nameless résumés

Two modules. Neither is visible to customers; the datasets they can download are in
[datasets.md](datasets.md).

## Posting descriptions (`corpus_archive.py`)

Postgres keeps one row per posting (`job_descriptions`) and overwrites it when the employer edits
the text. The archive keeps every version, each distinct text once:

| Path | Rows | Key |
|---|---|---|
| `jd_text/date=D/part-0.parquet` | texts first seen on day D | `desc_sha1` |
| `jd_versions/date=D/part-0.parquet` | postings whose text is as of day D: fingerprint, employer, title, location, url, `desc_sha1` | `fingerprint` |

Join on `desc_sha1`; a posting's text as of a day is its newest version row up to that day.
Sorted by employer, so repeated company paragraphs compress together (zstd 12).

- `jd_edits/date=D/part-0.parquet` holds the edits logged that day (below), and the day's `jd_text` file also holds the
  texts replaced that day, put back together, so a text edited twice in one day is no longer lost.
- A day is written once it is over (UTC) and not rewritten. The first run walks every day since
  the table began. A posting edited twice before its day is archived keeps only the later text.
- `python corpus_archive.py` runs daily from `ops/edge-node/bin/maintenance.sh`, after `datasets.py`.

## Versions in the database (`description_store.py`)

`job_descriptions` keeps the current text. When a read finds a different text, the old one moves to `jd_texts` and
`jd_versions` gets a row: when, `kind` (`first` for the text it had before its first edit, `format` for the same words
laid out differently, `edit` for under a third of the lines, `rewrite` for more), lines added and removed, and `changes`:
which of pay figures, years of experience, remote/hybrid/on-site and sponsorship wording moved, as the text words them.
They are read by pattern and are what the employer wrote, never a fact about the role.

- Each distinct old text is held once (copies of a role in several cities share it). Most edits touch a few lines, so it
  is stored as the lines that differ from the text that replaced it (`base_sha`, found at posting `base_fp`); when that
  saves less than 40% it is stored whole. `description_store.text_of(cur, sha)` puts one back together and
  `history(cur, fingerprint)` lists a posting's texts oldest first; `changes(cur, since, company)` lists recent edits.
- A text other texts were written against is stored whole before it leaves (`materialize`): `rewrite()` (a readable copy
  of the same posting) and `retention.py --closed-roles` do it. Retention also drops a closed role's log and old texts,
  once every one of them is in the archive; an old text another role still reads stays.
- A read that finds the same text writes nothing (the refresh used to rewrite every text it read). New evidence alone
  updates the row but leaves the stored text where it is.
- History starts when this ships: postings edited before it have no `jd_versions` rows, and the daily archive above is
  their only record. A posting whose fingerprint is moved by a migration leaves its history under the old one.
- `scripts/audits/jd_storage_bench.py` measures the room it takes and how fast it answers, on the synthetic corpus of
  `scripts/audits/jd_corpus_synth.py` (made-up employers and postings), and checks that every version rebuilds exactly.
  `description_store.HISTORY = False` switches the log off.

## Résumés (`resume_corpus.py`)

From privacy notice `privacy-2026-12-25`, adding a résumé also stores its text with the name,
contact details, address, date of birth, family and referee names, ID numbers and links removed.
The file is never kept. No separate tick box: the upload screen says it in one line, the privacy
policy and terms say it in full, and the server stores a copy only when the request carries the
current notice version. `keep()` itself refuses any other version (its `CONSENT_VERSION` must equal
`dashboard.PRIVACY_NOTICE_VERSION`) and records it on the row. Profile shows the exact stored text
with a delete button, kept out of session replays; account deletion and data export include it,
for every identity merged into the account (`account_deletion.linked_identities`).
- `users.resume_text` (the whole résumé the feed scores against) is only written by
  `POST /api/user/profile`; an absent or blank field keeps the stored one
  (`resume_corpus.profile_resume_text`). The feed's cache keys carry its SHA-256, never the text.

- `scrub()` uses fixed rules. It stores nothing when it cannot identify the person's name or a
  second pass still sees an address, phone or link. That costs samples (LaTeX files with the name
  inside a macro, résumés that open with a title); keep it that way.
- It is de-identified, not anonymous: employers, colleges and dates remain. Treat it as personal
  data.
- The archive copy `resumes/snapshot.parquet` has no account id and is rewritten whole each day,
  so a deletion reaches it within a day.

## Where it goes

| Place | When |
|---|---|
| `CORPUS_DIR` (default `scraper/corpus_store/` on the edge node, gitignored) | always |
| `/mnt/nas-ntfs/employed-corpus/` | when the external disk is mounted |
| R2 bucket `R2_PRIVATE_BUCKET`, prefix `corpus/` | when it and the R2 keys are set |

`R2_PRIVATE_BUCKET` must not be the datasets bucket (the code refuses): customers can be given
read tokens for that one. MinIO is not used: R2 and a second disk cover it without another
service to run.
