"""novelcore.py - archive one pixiv novel (user-generated text work).

ArchiveTeam's existing pixiv-2-grab (tracker `pixiv-2`) crawls
`pixiv.net/artworks/<id>` illustration/manga pages and static images.
It never touches `/ajax/novel/...`, so pixiv's user-generated novels
(小説) are not saved by that project.

A novel's full text is returned by `/ajax/novel/<id>` under `content`,
alongside cover image (`coverUrl`), embedded uploaded images
(`textEmbeddedImages`), and optional series metadata (`/ajax/novel/series/<id>`).
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://www.pixiv.net"
NOVEL_URL_FMT = BASE + "/ajax/novel/%s"
SERIES_URL_FMT = BASE + "/ajax/novel/series/%s"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 pixiv-novel-grab/0.1")
REFERER = "https://www.pixiv.net/"
PIXIVIMAGE_RE = re.compile(r"\[pixivimage:(\d+)(?:-\d+)?\]")
UPLOADEDIMAGE_RE = re.compile(r"\[uploadedimage:(\d+)\]")


def http_get(url, warc=None, timeout=30, log=print, extra_headers=None,
             max_retries=4):
    headers = {
        "User-Agent": UA,
        "Referer": REFERER,
        "Accept": "application/json",
        "Accept-Encoding": "identity",
    }
    headers.update(extra_headers or {})
    parsed = urllib.parse.urlsplit(url)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    request_line = "GET %s HTTP/1.1" % path
    request_headers = (
        [("Host", parsed.netloc)]
        + list(headers.items())
        + [("Connection", "close")]
    )

    tries = 0
    ip = None
    while True:
        tries += 1
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = resp.status
                resp_headers = dict(resp.getheaders())
                body = resp.read()
                try:
                    ip = resp.fp.raw._sock.getpeername()[0]
                except Exception:
                    ip = None
        except urllib.error.HTTPError as exc:
            status = exc.code
            resp_headers = dict(exc.headers or {})
            body = exc.read()
        except (OSError, TimeoutError) as exc:
            if tries >= max_retries:
                raise
            log("  retrying %s after %r (%d/%d)" % (url, exc, tries, max_retries))
            time.sleep(min(2 ** tries, 30))
            continue

        if (status == 429 or status >= 500) and tries < max_retries:
            wait = min(2 ** tries, 30)
            ra = resp_headers.get("Retry-After") or resp_headers.get("retry-after")
            if ra and str(ra).isdigit():
                wait = min(int(ra), 60)
            log("  retrying %s after HTTP %d (%d/%d)" % (url, status, tries, max_retries))
            time.sleep(wait)
            continue
        break

    if warc is not None:
        status_line = "HTTP/1.1 %d %s" % (status, "OK" if status == 200 else "")
        head_lines = [status_line] + ["%s: %s" % (k, v) for k, v in
                                      resp_headers.items()]
        http_head = ("\r\n".join(head_lines) + "\r\n\r\n").encode("utf-8", "replace")
        ctype = resp_headers.get("Content-Type") or \
            resp_headers.get("content-type") or "application/octet-stream"
        warc.write_record("response", url, body, ctype, http_head=http_head,
                          ip=ip, request_line=request_line,
                          request_headers=request_headers)
    return status, resp_headers, body


def _session_headers():
    cookie = os.environ.get("PIXIV_SESSION_COOKIE")
    return {"Cookie": cookie} if cookie else {}


def extract_pixivimage_refs(content):
    if not content:
        return []
    return sorted({m for m in PIXIVIMAGE_RE.findall(content)}, key=int)


def extract_uploadedimage_refs(content):
    if not content:
        return []
    return sorted({m for m in UPLOADEDIMAGE_RE.findall(content)}, key=int)


def write_outlinks_sidecar(path, illust_ids):
    with open(path, "a", encoding="utf-8") as fh:
        for iid in illust_ids:
            fh.write("https://www.pixiv.net/artworks/%s\n" % iid)


def fetch_novel(novel_id, warc=None, log=print):
    status, _headers, body = http_get(
        NOVEL_URL_FMT % novel_id, warc=warc, log=log,
        extra_headers=_session_headers())
    if status == 429:
        return {"status": "rate_limited", "http_status": status}
    if status >= 500:
        return {"status": "failed", "http_status": status}
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        if status == 403:
            return {"status": "failed", "http_status": status}
        return {"status": "malformed_response", "http_status": status}
    if status == 404 or data.get("error"):
        if status in (403, 429) or status >= 500:
            return {"status": "failed", "http_status": status}
        return {"status": "not_found", "http_status": status}
    if status != 200:
        return {"status": "failed", "http_status": status}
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
        "cover_url": b.get("coverUrl"),
        "embedded_images": b.get("textEmbeddedImages") or {},
    }


def archive_novel(novel_id, outlinks_path=None, warc=None, delay=0.0, log=print,
                  seen_assets=None):
    """Archive one novel id's full text, metadata, cover, and uploaded images."""
    info = fetch_novel(novel_id, warc=warc, log=log)
    time.sleep(delay)
    if info["status"] in ("rate_limited", "failed", "malformed_response"):
        return {"id": novel_id, "status": info["status"],
                "http_status": info.get("http_status")}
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

    # Archive cover image, uploaded inline images, and series metadata if present.
    asset_urls = []
    if info.get("cover_url"):
        asset_urls.append(info["cover_url"])
    for img_entry in (info.get("embedded_images") or {}).values():
        urls = (img_entry or {}).get("urls") or {}
        u = urls.get("original") or urls.get("1200x1200") or urls.get("medium")
        if u:
            asset_urls.append(u)

    if warc is not None:
        for asset_url in asset_urls:
            if not isinstance(asset_url, str) or not asset_url.startswith("http"):
                continue
            if seen_assets is not None and asset_url in seen_assets:
                continue
            try:
                http_get(asset_url, warc=warc, log=log, extra_headers=_session_headers())
                if seen_assets is not None:
                    seen_assets.add(asset_url)
            except Exception as exc:
                log("  asset %s failed: %r" % (asset_url, exc))
        sid = info.get("series_id")
        if sid and (seen_assets is None or ("series:%s" % sid) not in seen_assets):
            try:
                http_get(SERIES_URL_FMT % sid, warc=warc, log=log,
                         extra_headers=_session_headers())
                if seen_assets is not None:
                    seen_assets.add("series:%s" % sid)
            except Exception as exc:
                log("  series %s failed: %r" % (sid, exc))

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
