"""v37.7：產業決策（AI 導入）分頁與資料檔"""
import json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
D = json.load(open(os.path.join(ROOT, 'data', 'industry_ai.json'), encoding='utf-8'))


def test_view_wired():
    assert '<section data-view="ind"' in HTML and '<a href="#ind">產業決策</a>' in HTML
    assert "'ind'" in HTML and 'function renderInd' in HTML


def test_embedded_in_artifact_build():
    assert "'industry_ai'" in open(os.path.join(ROOT, 'build_artifact.py'), encoding='utf-8').read()


def test_every_company_has_source_and_valid_verdict():
    assert D['companies']
    for c in D['companies']:
        assert c['v'] in (1, 2, 3, 4) and c['role'] in D['roles'] and c['mkt'] in ('US', 'TW')
        assert c['src'] and all(s['u'].startswith('https://') for s in c['src'])
