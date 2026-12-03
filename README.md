# pixiv-novel-grab

An ArchiveTeam-style warrior pipeline for pixiv's user-generated novels
(小説) -- one of the site's own four content types (alongside
illustrations, manga, and ugoira) that ArchiveTeam's existing
[pixiv-2-grab](https://github.com/ArchiveTeam/pixiv-2-grab) never touches
at all.

## Why this, why now

Confirmed directly by reading pixiv-2-grab's own `pixiv.lua`: its
`find_item`/URL-allow logic only ever matches `www.pixiv.net/artworks/<id>`
pages and `i.pximg.net` images. There is no reference anywhere in that
file to `/novel/` or `/ajax/novel/...`. Novels are a completely separate
content type with their own id space and their own endpoint, and this
project is the first to cover them.

A novel's full text comes back directly from `/ajax/novel/<id>` under the
`content` field (confirmed live against a real novel, id 129 -- note this
is NOT `text`/`novel_text`, the field names several third-party client
libraries' own type definitions use; verified against the real API, not
assumed from those libraries' code). No login is needed for an all-ages
work. The text is stored verbatim, including pixiv's own inline markup
(`[chapter:...]`, `[[rb:kanji>reading]]` ruby, `[newpage]`,
`[pixivimage:<id>]` embedded illustrations) -- this project does not
convert it to HTML or otherwise reinterpret it, since the raw field is
the actual preservation unit.

## A nice side effect: outlinks into pixiv's illustration id space

A novel's `[pixivimage:<id>]` references (illustrations the author
embedded inline) are extracted and written to an outlinks sidecar file,
on the theory that a novel's inserted illustrations are exactly the kind
of discovered id a sibling project (pixiv-2-grab, or this family's own
pixiv-ugoira-grab) could use. Confirmed live: a real novel (id 129) was
found to embed one real illustration id (6209105) this way. Submission to
ArchiveTeam's URLs project is off by default (see
`PIXIV_NOVEL_URLS_BACKFEED_KEY`; this project has no registered key of
its own).

## What's a genuine access-control gate here

A restricted (R-18/R-18G) novel's general metadata is visible anonymously
(confirmed live against a real R-18 novel: title, tags, description all
come through) but its `content` field itself comes back `null` without a
logged-in, R-18-viewing-enabled session. This project does not attempt to
get around that -- it records `restricted_needs_login`, a real and
expected outcome, not a bug. An operator may optionally supply their own
session cookie via `PIXIV_SESSION_COOKIE` (never bundled, never
defaulted, and never anyone else's credential) if they choose to cover
that content themselves.

## Item shape and outcomes

Items are `novel:<id>` -- pixiv's own separate novel id space (confirmed
live to be distinct from the illustration id space pixiv-2-grab and
pixiv-ugoira-grab use).

| status | meaning |
|---|---|
| `archived` | real full text + metadata fetched |
| `not_found` | the id doesn't exist (deleted, or never issued) |
| `restricted_needs_login` | a real novel, genuinely access-controlled (see above) |

## Deployment

`novelcore.py` and `warcutil.py` live at the repo root alongside
`pipeline.py` -- required by `grab-base-df`'s own
`Warrior.install_project()` git-clone path.

```
run-pipeline --concurrent 2 pipeline.py YOURNICKHERE
```

Environment knobs: `PIXIV_NOVEL_DELAY` (seconds between requests, default
1.0), `PIXIV_SESSION_COOKIE` (optional, operator's own),
`PIXIV_NOVEL_URLS_BACKFEED_KEY` (optional, off by default).

## Legal / etiquette

`robots.txt` is not consulted, per this warrior family's standing
"robots.txt does not bind archival preservation crawling" convention.
