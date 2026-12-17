"""0.53.4: /miss-report and /learning stand in the frame of ptpge.org, and name no file of the Editor's repository."""
from ptpge_mcp.learningpage import locked_html, page_html as learning_html
from ptpge_mcp.missreport import page_html as miss_html


def _pages():
    snap = {"enabled": True, "totals": {}, "misses": [], "weak": [], "colour": [], "ignored": []}
    return {"miss": miss_html(), "locked": locked_html(), "unconfigured": locked_html(True),
            "learning": learning_html(snap), "learning-curator": learning_html(snap, curatable=True)}


def test_frame_on_every_page():
    for name, h in _pages().items():
        assert h.count('<header class="pf"') == 1 and h.count('<footer class="pf"') == 1, name
        assert "noindex,nofollow" in h, name
        assert "__FRAME" not in h and "__CSS__" not in h and "__DEFAULT__" not in h, name


def test_no_file_of_the_editors_repository():
    for name, h in _pages().items():
        assert "tools/" not in h.split("<footer")[0].split("</header>")[-1], name


def test_the_door_shows_nothing():
    h = locked_html()
    assert 'type="password"' in h and "FOUND NOTHING" not in h
