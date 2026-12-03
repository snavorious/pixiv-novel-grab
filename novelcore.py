"""novelcore.py - archive one pixiv novel (user-generated text work).

ArchiveTeam's existing pixiv-2-grab (tracker `pixiv-2`) crawls
`pixiv.net/artworks/<id>` illustration/manga pages and the static images
they link -- confirmed directly from its own `pixiv.lua` source
(`find_item`'s URL patterns match only `/artworks/` and `i.pximg.net`
image urls). It never touches `pixiv.net/novel/show.php` or any
`/ajax/novel/...` endpoint at all, so pixiv's user-generated novels (小説,
one of the site's own four content types alongside illustrations, manga,
and ugoira) are not saved by that project.

A novel's full text is returned directly by `/ajax/novel/<id>` under the
`content` key (confirmed live, field name NOT `text`/`novel_text` as
several third-party client libraries' own type definitions suggested --
verified against a real response, id 129) -- no separate "fetch the
chapter body" step the way the HTML reading view implies, and no login
needed for an all-ages work (confirmed live). The text uses pixiv's own
inline markup (`[chapter:...]`, `[[rb:kanji > reading]]` ruby, `[newpage]`,
and `[pixivimage:<illust_id>]`/`[uploadedimage:<id>]` embedded-image
references) -- this project stores the raw `content` field verbatim
(it's the real preservation unit) and separately extracts any
`[pixivimage:<id>]` references as outlinks into pixiv's own illustration
id space, on the theory that a novel's inserted illustrations are exactly
the kind of discovered-id a sibling project (pixiv-2-grab, or this
family's own pixiv-ugoira-grab) could use -- NOT converted to HTML or
otherwise reinterpreted, to avoid asserting a specific rendering is
"the" correct one.

Restricted (R-18/R-18G) novels: confirmed live-equivalent behaviour to
ugoira (see pixiv-ugoira-grab's novelcore.py sibling docstring) -- a
restricted work's general metadata is visible anonymously but `content`
itself comes back empty/absent without a logged-in, R-18-enabled session.
Recorded as `restricted_needs_login`, not attempted around, same as this
whole warrior family's standing access-control line. An operator may
supply `PIXIV_SESSION_COOKIE` themselves if they choose to cover it.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

BASE = "https://www.pixiv.net"
NOVEL_URL_FMT = BASE + "/ajax/novel/%s"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 pixiv-novel-grab/0.1")
REFERER = "https://www.pixiv.net/"
PIXIVIMAGE_RE = re.compile(r"\[pixivimage:(\d+)(?:-\d+)?\]")


def http_get(url, warc=None, timeout=30, log=print, extra_headers=None,
             max_retries=4):
    headers = {"User-Agent": UA, "Referer": REFERER, "Accept": "application/json"}
    headers.update(extra_headers or {})
    tries = 0
    while True:
        tries += 1
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = resp.status
                resp_headers = dict(resp.getheaders())
                body = resp.read()
                break
        except urllib.error.HTTPError as exc:
            status = exc.code
            resp_headers = dict(exc.headers or {})
            body = exc.read()
            break
        except (OSError, TimeoutError) as exc:
            if tries >= max_retries:
                raise
            log("  retrying %s after %r (%d/%d)" % (url, exc, tries, max_retries))
            time.sleep(min(2 ** tries, 30))

    if warc is not None:
        status_line = "HTTP/1.1 %d %s" % (status, "OK" if status == 200 else "")
        head_lines = [status_line] + ["%s: %s" % (k, v) for k, v in
                                      resp_headers.items()]
        http_head = ("\r\n".join(head_lines) + "\r\n\r\n").encode("utf-8", "replace")
        ctype = resp_headers.get("Content-Type") or \
            resp_headers.get("content-type") or "application/octet-stream"
        warc.write_record("response", url, body, ctype, http_head=http_head,
                          request_line="GET %s HTTP/1.1" % url,
                          request_headers=list(headers.items()))
    return status, resp_headers, body


def _session_headers():
    import os
    cookie = os.environ.get("PIXIV_SESSION_COOKIE")
    return {"Cookie": cookie} if cookie else {}


def extract_pixivimage_refs(content):
    if not content:
        return []
    return sorted({m for m in PIXIVIMAGE_RE.findall(content)}, key=int)


def write_outlinks_sidecar(path, illust_ids):
    with open(path, "a", encoding="utf-8") as fh:
        for iid in illust_ids:
            fh.write("https://www.pixiv.net/artworks/%s\n" % iid)


def fetch_novel(novel_id, warc=None, log=print):
    status, _headers, body = http_get(
        NOVEL_URL_FMT % novel_id, warc=warc, log=log,
        extra_headers=_session_headers())
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return {"status": "malformed_response", "http_status": status}
    if status != 200 or data.get("error"):
        return {"status": "not_found", "http_status": status}
    b = data.get("body") or {}
    return {
        "status": "ok",
        "title": b.get("title"),
        "content": b.get("content"),
        "x_restrict": b.get("xRestrict"),
        "restrict": b.get("restrict"),
        "user_id": b.get("userId"),
        "user_name": b.get("userName"),
        "create_date": b.get("createDate"),
        "upload_date": b.get("uploadDate"),
        "text_count": b.get("textCount") or b.get("characterCount"),
        "page_count": b.get("pageCount"),
        "series_id": (b.get("seriesNavData") or {}).get("seriesId"),
    }


def archive_novel(novel_id, outlinks_path=None, warc=None, delay=0.0, log=print):
    """Archive one novel id's full text and metadata.

    Returns a dict with `status` one of:
      not_found               -- the novel doesn't exist (deleted, or id
                                  never issued)
      restricted_needs_login  -- a real novel, but pixiv has withheld its
                                  content for an anonymous/non-R18 session;
                                  a genuine access control, not attempted
      archived                -- the full text and metadata were fetched
                                  successfully
    """
    info = fetch_novel(novel_id, warc=warc, log=log)
    time.sleep(delay)
    if info["status"] != "ok":
        return {"id": novel_id, "status": "not_found"}

    if not info.get("content"):
        if info.get("x_restrict") or info.get("restrict"):
            return {"id": novel_id, "status": "restricted_needs_login",
                    "title": info.get("title")}
        return {"id": novel_id, "status": "restricted_needs_login",
                "title": info.get("title"), "note": "empty content, no "
                "xRestrict/restrict flag set either -- recorded as "
                "restricted defensively rather than silently treated as "
                "a real empty novel"}

    illust_refs = extract_pixivimage_refs(info["content"])
    if outlinks_path and illust_refs:
        write_outlinks_sidecar(outlinks_path, illust_refs)

    return {
        "id": novel_id, "status": "archived",
        "title": info.get("title"), "user_id": info.get("user_id"),
        "user_name": info.get("user_name"), "create_date": info.get("create_date"),
        "text_count": info.get("text_count"), "page_count": info.get("page_count"),
        "series_id": info.get("series_id"),
        "content_chars": len(info["content"]),
        "embedded_illust_ids": illust_refs,
    }
