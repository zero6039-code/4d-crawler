import json, re, shutil, sys, pathlib
import pytest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import seo_pages as sp

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _copy(tmp_path):
    shutil.copytree(ROOT / "docs", tmp_path / "docs", ignore=shutil.ignore_patterns("*.apk", "images"))
    return tmp_path / "docs"


@pytest.fixture()
def site(tmp_path):                       # 默认配置：仅英文公司页 + 首页，不生成每日页
    docs = _copy(tmp_path)
    assert sp.build_all(str(docs))
    return docs


@pytest.fixture()
def full_site(tmp_path, monkeypatch):     # 完整配置：三语 + 30 天每日页
    monkeypatch.setattr(sp, "LANGS", ("en", "zh", "ms"))
    monkeypatch.setattr(sp, "DAYS_BACK", 30)
    docs = _copy(tmp_path)
    assert sp.build_all(str(docs))
    return docs


def test_company_page_has_numbers_in_static_html(site):
    latest = json.loads((site / "data/latest.json").read_text())
    html = (site / "magnum-4d/index.html").read_text()
    for k in ("1st", "2nd", "3rd"):
        assert latest["magnum"][k] in html          # 不靠 JS 就能读到号码


def test_default_config_is_minimal(site):
    urls = re.findall(r"<loc>https://my4d.vercel.app(/[^<]*)</loc>", (site / "sitemap.xml").read_text())
    assert len(urls) == 11 and urls[0] == "/"       # 首页 + 10 家公司
    assert not (site / "result").exists() and not (site / "zh").exists()
    assert "hreflang" not in (site / "magnum-4d/index.html").read_text()


def test_hreflang_is_reciprocal(full_site):
    for lang in ("", "zh/", "ms/"):
        h = (full_site / lang / "damacai-4d/index.html").read_text()
        assert h.count('rel="alternate" hreflang=') == 4
        assert 'hreflang="x-default" href="https://my4d.vercel.app/damacai-4d/"' in h


@pytest.mark.parametrize("which", ["site", "full_site"])
def test_sitemap_urls_exist_on_disk(which, request):
    d = request.getfixturevalue(which)
    urls = re.findall(r"<loc>https://my4d.vercel.app(/[^<]*)</loc>", (d / "sitemap.xml").read_text())
    assert len(urls) == len(set(urls)) > 10
    for u in urls:
        assert (d / u.strip("/") / "index.html").exists() or u == "/"


def test_home_title_not_overwritten_by_i18n(site):
    s = (site / "index.html").read_text()
    assert re.search(r"<title>4D Result Today", s) and "<title data-i18n" not in s


def test_idempotent(site):
    before = (site / "index.html").read_text()
    sp.build_all(str(site))
    assert (site / "index.html").read_text() == before
    assert (site / "index.html").read_text().count(sp.SNAP_START) == 1


def test_bad_data_skips_cleanly(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data/latest.json").write_text("{}")
    assert sp.build_all(str(tmp_path)) is False


def test_html_escaping():
    assert "<script>" not in sp.esc("<script>")


def test_switching_back_to_minimal_removes_stale_pages(full_site, monkeypatch):
    assert (full_site / "zh/magnum-4d/index.html").exists() and (full_site / "result").exists()
    monkeypatch.setattr(sp, "LANGS", ("en",))
    monkeypatch.setattr(sp, "DAYS_BACK", 0)
    sp.build_all(str(full_site))
    assert not (full_site / "zh").exists() and not (full_site / "ms").exists() and not (full_site / "result").exists()
    assert (full_site / "magnum-4d/index.html").exists()
