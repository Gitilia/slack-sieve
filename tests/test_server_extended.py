"""Additional HTTP API and server module coverage."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest


def _get_raw(base: str, path: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(f"{base}{path}", timeout=5) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def test_users_list(api):
    data = api["get"]("/api/users")
    assert isinstance(data["users"], list)
    if data["users"]:
        assert "id" in data["users"][0]


def test_channel_search_endpoint(api):
    data = api["get"]("/api/channels/medical/search?q=doctor")
    assert data["channel"] == "medical"
    assert isinstance(data["hits"], list)


def test_channel_messages_paged(api):
    data = api["get"]("/api/channels/zoey/messages?limit=3&offset=0")
    assert data["channel"] == "zoey"
    assert len(data["messages"]) <= 3
    assert "dates" in data


def test_channels_filter_query(api):
    data = api["get"]("/api/channels?q=med")
    names = {c["name"] for c in data["channels"]}
    assert "medical" in names


def test_file_preview_missing_rel(api):
    status, body = _get_raw(api["base"], "/api/file-preview?rel=../outside.txt")
    assert status == 404
    data = json.loads(body.decode())
    assert data["ok"] is False


def test_file_preview_traversal_blocked(api):
    status, _ = _get_raw(api["base"], "/api/file-preview?rel=..%2F..%2Fetc%2Fpasswd")
    assert status in (400, 404)


def test_file_download_bad_id(api):
    status, _ = _get_raw(api["base"], "/api/file-download?file_id=NOPE")
    assert status == 404


def test_file_download_missing_param(api):
    status, _ = _get_raw(api["base"], "/api/file-download")
    assert status == 400


def test_uploads_path_traversal(api):
    status, _ = _get_raw(api["base"], "/uploads/..%2F..%2Fetc%2Fpasswd")
    assert status == 400


def test_static_css(api):
    status, body = _get_raw(api["base"], "/static/app.css")
    assert status == 200
    assert b"message" in body or len(body) > 0


def test_options_no_cors(api):
    req = urllib.request.Request(
        f"{api['base']}/api/manifest",
        method="OPTIONS",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        assert resp.status == 204
        assert resp.headers.get("Access-Control-Allow-Origin") is None


def test_json_routes_have_no_cors_header(api):
    for path in ("/api/health", "/api/channels", "/api/channels/zoey/messages/all", "/api/manifest"):
        with urllib.request.urlopen(f"{api['base']}{path}", timeout=5) as resp:
            assert resp.status == 200
            assert resp.headers.get("Access-Control-Allow-Origin") is None

    req = urllib.request.Request(
        f"{api['base']}/api/manifest",
        data=json.dumps({"global_notes": "cors-check"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        assert resp.status == 200
        assert resp.headers.get("Access-Control-Allow-Origin") is None


def test_default_host_binds_localhost(monkeypatch):
    import server

    captured: dict[str, object] = {}

    class _FakeServer:
        def __init__(self, addr, handler_cls):
            captured["addr"] = addr

        def serve_forever(self):
            raise KeyboardInterrupt

    monkeypatch.setattr(server, "ThreadingHTTPServer", _FakeServer)
    monkeypatch.setattr(
        "sys.argv",
        ["server.py", "--export", str(__import__("pathlib").Path(__file__).resolve().parent / "fixtures/mini-export")],
    )
    rc = server.main()
    assert rc == 0
    assert captured["addr"] == ("127.0.0.1", 8765)


def test_strip_url_tokens_unit():
    import server

    assert (
        server.strip_url_tokens("https://files.slack.com/files-pri/T1-F1/a.jpg?t=xoxe-123")
        == "https://files.slack.com/files-pri/T1-F1/a.jpg"
    )
    assert (
        server.strip_url_tokens("https://files.slack.com/files-pri/T1-F1/a.jpg?token=xoxe-123&pub_secret=abc")
        == "https://files.slack.com/files-pri/T1-F1/a.jpg"
    )
    assert (
        server.strip_url_tokens("https://files.slack.com/files-pri/T1-F1/a.jpg?token=xoxe-123&download=1")
        == "https://files.slack.com/files-pri/T1-F1/a.jpg?download=1"
    )
    assert (
        server.strip_url_tokens("https://files.slack.com/files-pri/T1-F1/a.jpg")
        == "https://files.slack.com/files-pri/T1-F1/a.jpg"
    )


def test_message_apis_strip_file_url_tokens(api):
    endpoints = [
        "/api/channels/zoey/messages/all",
        "/api/channels/zoey/messages?date=2020-04-18&limit=50",
        "/api/channels/153niagara/messages/all",
        "/api/search-files?type=all&q=&limit=50",
    ]
    saw_file_url = False
    for path in endpoints:
        data = api["get"](path)
        items = data.get("messages") or data.get("hits") or []
        for msg in items:
            for key in ("files", "matching_files"):
                for f in msg.get(key) or []:
                    for url_key in ("url_private", "url_private_download"):
                        val = f.get(url_key)
                        if val:
                            saw_file_url = True
                            assert "token=" not in val
                            assert "t=" not in val
                            assert "xoxe-" not in val
    assert saw_file_url


def test_file_preview_escapes_html_and_slack_canvases(api, review_server):
    import server

    payloads = [
        '<div class="quip-canvas-content"><img src=x onerror="alert(1)"><script>alert(2)</script><p>Canvas</p></div>',
        "<!DOCTYPE html><html><body><script>alert(1)</script><h1>Title</h1></body></html>",
        "<h1><svg onload=alert(1)>Heading</h1>",
    ]
    for raw_html in payloads:
        out = server.file_preview_payload_bytes(raw_html.encode("utf-8"), "canvas.html")
        assert out["ok"] is True
        assert out["kind"] == "text"
        assert "<script>" not in out["html"]
        assert "<img" not in out["html"]
        assert "<svg" not in out["html"]
        assert "&lt;" in out["html"]

    # Also verify over HTTP /api/file-preview
    rel_dir = review_server["httpd"].RequestHandlerClass.export.paths.root
    target = rel_dir / "__uploads" / "XSS1"
    target.mkdir(parents=True, exist_ok=True)
    xss_file = target / "canvas.html"
    xss_file.write_text(payloads[0], encoding="utf-8")
    try:
        data = api["get"]("/api/file-preview?rel=__uploads/XSS1/canvas.html")
        assert data["ok"] is True
        assert data["kind"] == "text"
        assert "<script>" not in data["html"]
        assert "<img" not in data["html"]
        assert "&lt;script&gt;" in data["html"]
    finally:
        xss_file.unlink(missing_ok=True)
        try:
            target.rmdir()
        except OSError:
            pass


def test_frontend_preview_avoids_raw_innerhtml():
    app_js = (__import__("pathlib").Path(__file__).resolve().parents[1] / "static" / "app.js").read_text(
        encoding="utf-8"
    )
    assert "extractPreviewHtml" not in app_js
    assert "preview-doc-scroll\").innerHTML =" not in app_js


def test_manifest_invalid_json(api):
    req = urllib.request.Request(
        f"{api['base']}/api/manifest",
        data=b"{not valid json",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req, timeout=5)
    assert exc.value.code == 400


def test_not_found_route(api):
    status, _ = _get_raw(api["base"], "/api/does-not-exist")
    assert status == 404


def test_manifest_post_users(api):
    users_before = api["get"]("/api/users")["users"]
    assert users_before
    uid = users_before[0]["id"]
    api["post"](
        "/api/manifest",
        {
            "users": {
                uid: {
                    "import": True,
                    "notes": "mapped",
                    "mattermost_username": "testuser",
                }
            }
        },
    )
    users = api["get"]("/api/users")["users"]
    match = next((u for u in users if u["id"] == uid), None)
    assert match and match["import"] and match["mattermost_username"] == "testuser"


def test_manifest_post_invalid_channel_entry_skipped(api):
    api["post"](
        "/api/manifest",
        {"channels": {"bad": "not-a-dict", "medical": {"status": "partial", "import_mode": "pick"}}},
    )
    med = api["get"]("/api/manifest")["channels"]["medical"]
    assert med["status"] == "partial"


def test_file_download_local_upload(api, tmp_path, review_server):
    """Download endpoint serves bytes when upload is on disk."""
    import sys

    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
    from slack_export import SlackExport

    root = tmp_path / "dl_export"
    root.mkdir()
    (root / "channels.json").write_text("[]", encoding="utf-8")
    (root / "users.json").write_text("[]", encoding="utf-8")
    up = root / "__uploads" / "FID1"
    up.mkdir(parents=True)
    (up / "doc.pdf").write_bytes(b"%PDF-1.4")
    ex = SlackExport(root)
    ex.ensure_file_index()
    ex._file_index["FID1"] = {
        "id": "FID1",
        "name": "doc.pdf",
        "local_relpath": "__uploads/FID1/doc.pdf",
        "local_exists": True,
        "url_private_download": None,
    }
    review_server["httpd"].RequestHandlerClass.export = ex
    status, body = _get_raw(api["base"], "/api/file-download?file_id=FID1")
    assert status == 200
    assert body.startswith(b"%PDF")
