import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
import json

import novelcore as N


class _FakeResp:
    def __init__(self, body, status=200, headers=None):
        self._body = body
        self.status = status
        self._headers = headers or {"Content-Type": "application/json"}

    def read(self):
        return self._body

    def getheaders(self):
        return list(self._headers.items())

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _json(obj):
    return json.dumps(obj).encode("utf-8")


def test_fetch_novel_ok(monkeypatch):
    body = {"error": False, "message": "", "body": {
        "title": "A Story", "content": "Once upon a time.",
        "xRestrict": 0, "restrict": 0, "userId": "11", "userName": "author",
        "createDate": "2026-01-01T00:00:00+00:00", "textCount": 17,
        "pageCount": 1}}
    monkeypatch.setattr(N.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResp(_json(body)))
    info = N.fetch_novel("129")
    assert info["status"] == "ok"
    assert info["content"] == "Once upon a time."
    assert info["title"] == "A Story"


def test_fetch_novel_not_found(monkeypatch):
    body = {"error": True, "message": "", "body": []}
    monkeypatch.setattr(N.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResp(_json(body)))
    info = N.fetch_novel("999999999")
    assert info["status"] == "not_found"


def test_extract_pixivimage_refs_dedupes_and_sorts_numerically():
    content = "intro [pixivimage:200] middle [pixivimage:10] end [pixivimage:10]"
    assert N.extract_pixivimage_refs(content) == ["10", "200"]


def test_extract_pixivimage_refs_handles_page_suffix():
    content = "[pixivimage:12345-2] and [pixivimage:12345-3]"
    # Same underlying illust id referenced at two pages -> deduped to one.
    assert N.extract_pixivimage_refs(content) == ["12345"]


def test_extract_pixivimage_refs_empty():
    assert N.extract_pixivimage_refs("") == []
    assert N.extract_pixivimage_refs(None) == []


def test_archive_novel_not_found(monkeypatch):
    monkeypatch.setattr(N, "fetch_novel",
                        lambda nid, warc=None, log=print: {"status": "not_found"})
    result = N.archive_novel("999", delay=0)
    assert result == {"id": "999", "status": "not_found"}


def test_archive_novel_restricted_needs_login_with_flag(monkeypatch):
    monkeypatch.setattr(N, "fetch_novel", lambda nid, warc=None, log=print: {
        "status": "ok", "content": None, "x_restrict": 1, "restrict": 0,
        "title": "secret"})
    result = N.archive_novel("500", delay=0)
    assert result["status"] == "restricted_needs_login"
    assert result["title"] == "secret"
    assert "note" not in result


def test_archive_novel_restricted_needs_login_defensive_no_flag(monkeypatch):
    monkeypatch.setattr(N, "fetch_novel", lambda nid, warc=None, log=print: {
        "status": "ok", "content": "", "x_restrict": 0, "restrict": 0,
        "title": "blank"})
    result = N.archive_novel("501", delay=0)
    assert result["status"] == "restricted_needs_login"
    assert "note" in result


def test_archive_novel_success_extracts_outlinks(monkeypatch, tmp_path):
    monkeypatch.setattr(N, "fetch_novel", lambda nid, warc=None, log=print: {
        "status": "ok", "content": "see [pixivimage:555] here",
        "x_restrict": 0, "restrict": 0, "title": "T", "user_id": "1",
        "user_name": "a", "create_date": "2026-01-01T00:00:00+00:00",
        "text_count": 20, "page_count": 1, "series_id": None})
    outlinks_path = str(tmp_path / "outlinks.txt")
    result = N.archive_novel("100", outlinks_path=outlinks_path, delay=0)
    assert result["status"] == "archived"
    assert result["embedded_illust_ids"] == ["555"]
    assert result["content_chars"] == len("see [pixivimage:555] here")
    with open(outlinks_path) as fh:
        assert fh.read().strip() == "https://www.pixiv.net/artworks/555"


def test_archive_novel_success_no_illust_refs_no_sidecar_write(monkeypatch, tmp_path):
    monkeypatch.setattr(N, "fetch_novel", lambda nid, warc=None, log=print: {
        "status": "ok", "content": "plain text, nothing embedded",
        "x_restrict": 0, "restrict": 0, "title": "T"})
    outlinks_path = str(tmp_path / "outlinks.txt")
    result = N.archive_novel("100", outlinks_path=outlinks_path, delay=0)
    assert result["status"] == "archived"
    assert result["embedded_illust_ids"] == []
    import os
    assert not os.path.exists(outlinks_path)


def test_http_get_records_warc(monkeypatch):
    body = {"error": False, "body": {"content": "x"}}
    monkeypatch.setattr(N.urllib.request, "urlopen",
                        lambda req, timeout=None: _FakeResp(_json(body)))

    class FakeWarc:
        def __init__(self):
            self.records = []

        def write_record(self, rtype, target, payload, ctype, **kw):
            self.records.append((rtype, target, ctype))

    warc = FakeWarc()
    url = N.NOVEL_URL_FMT % "129"
    status, headers, raw = N.http_get(url, warc=warc)
    assert status == 200
    assert warc.records == [("response", url, "application/json")]


def test_session_cookie_env_used(monkeypatch):
    monkeypatch.setenv("PIXIV_SESSION_COOKIE", "PHPSESSID=abc123")
    assert N._session_headers() == {"Cookie": "PHPSESSID=abc123"}
    monkeypatch.delenv("PIXIV_SESSION_COOKIE")
    assert N._session_headers() == {}


def test_rate_limit_not_marked_not_found(monkeypatch):
    monkeypatch.setattr(N, "http_get",
                        lambda url, warc=None, log=print, extra_headers=None: (429, {}, b"rate limit"))
    res = N.archive_novel("100", delay=0)
    assert res["status"] == "rate_limited"
