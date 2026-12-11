"""The backend serves only the API; the Vue frontend (OrangeJudgeFrontend) is the UI."""
import pytest


def test_root_is_a_json_health_check(app):
    resp = app.test_client().get("/")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ok"


@pytest.mark.parametrize("path", ["/problems", "/problemsetting", "/login", "/static/main.js", "/problem_file/test/a.png"])
def test_legacy_pages_are_gone_and_errors_are_json(app, path):
    resp = app.test_client().get(path)
    assert resp.status_code == 404
    body = resp.get_json()
    assert body["status"] == "error" and body["error_code"] == 404


def test_legacy_form_posts_are_gone(app):
    resp = app.test_client().post("/submit", data={"pid": "test"})
    assert resp.status_code == 404
    assert resp.get_json()["error_code"] == 404


def test_statement_links_point_at_the_file_api():
    from modules import createhtml
    createhtml.parse.dirname = "p1"
    html = createhtml.run_markdown("![pic](a.png) [doc](b.pdf) [ext](https://example.com/x)")
    assert 'src="/api/problem/p1/file/a.png"' in html
    assert 'href="/api/problem/p1/file/b.pdf"' in html
    assert "/problem_file/" not in html
    assert 'href="https://example.com/x"' in html
