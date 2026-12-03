# Submission notes: pixiv-novel-grab

## 0. Why this, why now

Same originating claim as `pixiv-ugoira-grab`'s sibling SUBMISSION.md:
"ArchiveTeam's pixiv project... did not save two specific things: ugoira
and novels." Confirmed directly by reading `pixiv-2-grab`'s own
`pixiv.lua` in full -- no reference anywhere to `/novel/` or
`/ajax/novel/...`. The claim checked out for novels too.

## 1. What this project is, in brief

Two repositories, the same two-stage shape every project in this warrior
family uses:

* `pixiv-novel-items` (seeder): pixiv novel ids are their own flat,
  sequential space, separate from illustrations; walks that space and
  emits every id in range.
* `pixiv-novel-grab` (this repo): consumes `novel:<id>` items and
  archives each novel's full text (verbatim, pixiv's own markup intact)
  and metadata via `/ajax/novel/<id>`.

## 2. A real bug found and fixed in the companion seeder

Documented in full in `pixiv-novel-items`' own README/commit history, but
worth restating here since it directly affects how many real novels this
project's seeder can actually find: a first-pass frontier-detection
implementation (single-probe binary search) converged on id `229` as the
"current ceiling" -- wrong by many orders of magnitude (real novel ids
reach past 29 million as of this writing). Root cause: novel id existence
has real, scattered gaps (confirmed live: ids 230 and the whole
1,000,000-1,000,005 range don't exist even though surrounding ids do),
which a naive binary search can mistake for the true frontier. Fixed with
a coarse-step scan plus a run-confirmed (not single-probe) binary search;
re-verified live afterward to correctly detect `29792474` (close to a
directly-probed real boundary: id 29,792,474 exists, id 29,792,500
doesn't).

## 3. Test status

```
$ python3 -m pytest tests/   # pixiv-novel-grab: 20 tests, all pass
                             #   (12 novelcore, 8 pipeline)
$ python3 -m pytest tests/   # pixiv-novel-items: 10 tests, all pass
                             #   (includes a regression test for the
                             #   frontier bug above: a local gap near the
                             #   true frontier must not be mistaken for it)
```

All offline (mocked HTTP responses, stubbed seesaw); pass on a fresh
clone.

**Live-verified against the real site, not just unit-tested**:
`archive_novel()` was run directly against a real novel (id `129`,
pixiv's own 2010 announcement of the novel-posting feature) -- correctly
archived 686 characters of real text and correctly extracted one real
embedded illustration reference (`[pixivimage:6209105]`) into the
outlinks sidecar. Also run against a clearly nonexistent id
(`999999999` -> correctly `not_found`) and a real R-18 novel
(`11431226`, found via search) to confirm the restricted-content path:
the real anonymous response has `xRestrict: 1` and `content: null`,
exactly the shape `restricted_needs_login` depends on, and
`archive_novel` correctly classified it as such. All three outcomes'
WARC output confirmed readable via `warcio`'s own `ArchiveIterator`.

**`run-warrior3`-equivalent validation: done.** The actual, unmodified
`run-pipeline3` (seesaw-kit 0.10.3) was run against this project, live,
end to end, against the real live site -- only the tracker (a local mock
HTTP server) and the upload target (a local `rsync --daemon`) were
mocked. One real item (`novel:129`, the same real novel used above) went
through the complete pipeline: fetched the real text and metadata from
the live site, archived correctly, produced a real 7,857-byte WARC,
uploaded it via a real rsync transfer under the correct `<prefix>-<hash>-
<timestamp>.<project>.<dict_id>.warc.gz` naming convention, and got a
real tracker `done` confirmation.

## 4. Still open

* **No real tracker, channel, or project id.**
* **Scale is not precisely known.** The corrected frontier detection
  gives a real, live-confirmed id ceiling (~29.8 million as of this
  writing), but what fraction of that range is real, non-deleted novels
  (as opposed to gaps) was not surveyed at the same rigor as the
  frontier-detection bug fix itself -- worth a dedicated density survey
  before a real tracker launch.
* **`restricted_needs_login` works (R-18/R-18G novels) are a real,
  deliberate pixiv access control** and are recorded as skipped, not
  attempted with any workaround, matching this family's standing "never
  bypass a real access control" line. An operator may supply their own
  session cookie via `PIXIV_SESSION_COOKIE` if they choose to cover that
  content themselves; none is bundled or assumed here.
* **Pixiv novel series** (`seriesNavData`/`seriesId`, present in a
  response when a novel belongs to one) are recorded as a field in this
  project's own metadata but not separately walked/cross-linked -- a
  possible future enhancement, not attempted here to keep this pass's
  scope to what was directly asked for.
