"""quality_log.py 시험. 기록 파일은 늘 임시 폴더다 (DOCENT_QUALITY_LOG_PATH)."""
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('docent_quality_log', HERE / 'quality_log.py')
ql = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ql)

SRC = ('<title>t</title><style>.a{}</style>\n<div class="wrap"><h1>제목입니다</h1>'
       '<p>첫 문장입니다.</p><p>둘째 문장을 씁니다.</p><code>x = 1</code></div>\n')


@pytest.fixture(autouse=True)
def isolated_log(tmp_path, monkeypatch):
    log = tmp_path / 'log' / 'q.jsonl'
    monkeypatch.setenv('DOCENT_QUALITY_LOG_PATH', str(log))
    monkeypatch.delenv('DOCENT_QUALITY_LOG', raising=False)
    yield log


def _lines(log):
    return [json.loads(x) for x in log.read_text(encoding='utf-8').splitlines()] if log.exists() else []


def _run(args, env_extra=None, **kw):
    env = dict(os.environ)
    env.update(env_extra or {})
    return subprocess.run([sys.executable] + [str(a) for a in args], capture_output=True,
                          text=True, env=env, **kw)


def _extract(tmp_path, src_text=SRC):
    src = tmp_path / 'demo-topic_20261119.html'
    src.write_text(src_text, encoding='utf-8')
    prose = tmp_path / 'prose.json'
    r = _run([HERE / 'build_standalone.py', src, '--extract', '-o', prose])
    assert r.returncode == 0, r.stderr
    return src, prose


def test_append_one_line(isolated_log):
    assert ql.main(['append', '--kind', 'render', '--doc-file', '/x/demo-topic_20261119.html',
                    '--data', '{"theme": "light", "bodyOverflow": 0}']) == 0
    rows = _lines(isolated_log)
    assert len(rows) == 1
    row = rows[0]
    assert row['kind'] == 'render' and row['doc'] == 'demo-topic' and row['theme'] == 'light'
    assert row['backfill'] is False and row['host']
    assert re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+09:00', row['ts'])
    assert ql.main(['cost', '--doc-file', 'demo-topic_20261119.html',
                    '--agents', '2', '--tokens', '275000', '--duration-ms', '61000']) == 0
    cost = _lines(isolated_log)[1]
    assert (cost['kind'], cost['agents'], cost['tokens'], cost['duration_ms']) == ('humanize_cost', 2, 275000, 61000)


def test_doc_name():
    assert ql.doc_name('demo-topic_20261119.html') == 'demo-topic'
    assert ql.doc_name('/a/b/demo-topic_20261109_v2.html') == 'demo-topic'


def test_render_loose_stdin(isolated_log):
    raw = '{\n  bodyOverflow: 0,\n  figureScroll: [0, 3],\n  bg: "rgb(1, 2, 3)"\n}'
    r = _run([HERE / 'quality_log.py', 'append', '--kind', 'render', '--doc-file', 'a_20261119.html',
              '--data', '{"theme": "dark"}', '--stdin-json'], input=raw)
    assert r.returncode == 0, r.stderr
    row = _lines(isolated_log)[0]
    assert row['figureScroll'] == [0, 3] and row['bg'] == 'rgb(1, 2, 3)' and row['theme'] == 'dark'
    # Playwright CLI는 결과 객체 뒤에 실행한 코드 블록을 덧붙입니다.
    raw = ('{\n  "bodyOverflow": 0,\n  "emptyBlocks": 0,\n  "font": "sans-serif"\n}\n'
           "await page.evaluate('() => {\\n  return {\\n a: 1 };\\n}');\n```\n")
    r = _run([HERE / 'quality_log.py', 'append', '--kind', 'render', '--doc-file', 'a_20261119.html',
              '--data', '{"theme": "light"}', '--stdin-json'], input=raw)
    assert r.returncode == 0, r.stderr
    row = _lines(isolated_log)[1]
    assert (row['bodyOverflow'], row['emptyBlocks'], row['font']) == (0, 0, 'sans-serif')


def test_humanize_fixed_count(tmp_path, isolated_log):
    orig = [{'id': 'n0', 'text': '가'}, {'id': 'n1', 'text': '나 ' * 150}, {'id': 'n2', 'text': '다'}]
    edit = [{'id': 'n0', 'text': '가'}, {'id': 'n1', 'text': '라'}, {'id': 'n2', 'text': '다'}]
    s = ql.humanize_summary(orig, edit)
    assert (s['nodes'], s['fixed']) == (3, 1)
    assert s['fixed_nodes'][0]['id'] == 'n1' and len(s['fixed_nodes'][0]['before']) == 200

    # build_standalone apply 가 같은 계산으로 한 줄을 남긴다
    src, prose = _extract(tmp_path)
    data = json.loads(prose.read_text(encoding='utf-8'))
    data['nodes'][1]['text'] = '첫 문장이에요.'
    edited = tmp_path / 'prose_humanized.json'
    edited.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    r = _run([HERE / 'build_standalone.py', 'apply', src, edited, '-o', tmp_path / 'out.html'])
    assert r.returncode == 0, r.stderr
    rows = _lines(isolated_log)
    assert [x['kind'] for x in rows] == ['extract', 'humanize']
    assert rows[0]['nodes'] == len(data['nodes']) and rows[0]['register_warnings'] == []
    hum = rows[1]
    assert hum['fixed'] == 1 and hum['nodes'] == len(data['nodes'])
    assert hum['fixed_nodes'] == [{'id': data['nodes'][1]['id'], 'before': '첫 문장입니다.', 'after': '첫 문장이에요.'}]


def test_extract_records_register_mix(tmp_path, isolated_log):
    _extract(tmp_path, SRC.replace('둘째 문장을 씁니다.', '둘째 문장을 써요.'))
    row = _lines(isolated_log)[0]
    assert len(row['register_warnings']) == 1 and '문체가 섞였습니다' in row['register_warnings'][0]


def _write_nodes(path, nodes):
    path.write_text(json.dumps({'version': 1, 'nodes': nodes}, ensure_ascii=False), encoding='utf-8')


def test_backfill_no_duplicates(tmp_path, isolated_log):
    day = tmp_path / 'samples' / '20261119'
    day.mkdir(parents=True)
    nodes = [{'id': f'n{i:06d}', 'source_hash': f'h{i}', 'text': f'원문 문장 {i} 입니다'} for i in range(4)]
    _write_nodes(day / 'prose.json', nodes)
    full = [dict(n) for n in nodes]
    full[2]['text'] = '고친 문장입니다'
    _write_nodes(day / 'prose_humanized.json', full)
    _write_nodes(day / 'prose_part1.json', nodes[:2])
    _write_nodes(day / 'prose_part1_humanized.json', full[:2])
    _write_nodes(day / 'orphan_humanized.json', [{'id': 'z', 'source_hash': 'zz', 'text': '짝 없음'}])
    (day / 'demo-topic_20261119.html').write_text(
        '<p>원문 문장 0 입니다</p><p>원문 문장 1 입니다</p><p>고친 문장입니다</p><p>원문 문장 3 입니다</p>',
        encoding='utf-8')
    r = _run([HERE / 'quality_log.py', 'backfill', tmp_path / 'samples'])
    assert r.returncode == 0, r.stderr
    assert 'orphan_humanized.json' in r.stdout and '짝 없음' in r.stdout
    assert '부분본' in r.stdout
    rows = _lines(isolated_log)
    assert len(rows) == 1
    row = rows[0]
    assert row['backfill'] is True and row['kind'] == 'humanize' and row['doc'] == 'demo-topic'
    assert row['fixed'] == 1 and row['fixed_nodes'][0]['id'] == 'n000002'
    r2 = _run([HERE / 'quality_log.py', 'backfill', tmp_path / 'samples'])
    assert r2.returncode == 0 and '이미 적재' in r2.stdout
    assert len(_lines(isolated_log)) == 1


def test_log_failure_keeps_exit_code(tmp_path):
    bad = tmp_path / 'is_a_dir'
    bad.mkdir()
    env = {'DOCENT_QUALITY_LOG_PATH': str(bad)}
    src = tmp_path / 'demo_20261119.html'
    src.write_text(SRC, encoding='utf-8')
    r = _run([HERE / 'build_standalone.py', src, '--extract', '-o', tmp_path / 'p.json'], env)
    assert r.returncode == 0
    assert (tmp_path / 'p.json').exists()
    warn = [ln for ln in r.stderr.splitlines() if ln.strip()]
    assert len(warn) == 1 and warn[0].startswith('경고: 품질 기록 실패')
    # 본 명령이 원래 실패하는 경우 그 종료 코드가 그대로다
    broken = tmp_path / 'broken.json'
    broken.write_text('{"version": 1, "nodes": []}', encoding='utf-8')
    r = _run([HERE / 'build_standalone.py', 'apply', src, broken], env)
    assert r.returncode == 2
    # safe_record 는 예외를 삼킨다
    os.environ['DOCENT_QUALITY_LOG_PATH'] = str(bad)
    try:
        ql.safe_record('render', 'x.html', lambda: 1 / 0)
        ql.safe_record('render', 'x.html', {'a': 1})
    finally:
        os.environ['DOCENT_QUALITY_LOG_PATH'] = str(tmp_path / 'unused.jsonl')


def test_disabled_writes_nothing(tmp_path, isolated_log):
    env = {'DOCENT_QUALITY_LOG': '0'}
    src = tmp_path / 'demo_20261119.html'
    src.write_text(SRC, encoding='utf-8')
    r = _run([HERE / 'build_standalone.py', src, '--extract', '-o', tmp_path / 'p.json'], env)
    assert r.returncode == 0 and r.stderr == ''
    r = _run([HERE / 'quality_log.py', 'append', '--kind', 'render', '--doc-file', 'a.html'], env)
    assert r.returncode == 0
    assert not isolated_log.exists()


def test_report_pending_under_15(isolated_log):
    for day in ('20261117', '20261118'):
        doc = f'demo-topic_{day}.html'
        ql.record('humanize', doc, {'nodes': 100, 'chars': 1000, 'fixed': 2, 'fixed_nodes': []})
        ql.record('humanize_cost', doc, {'agents': 2, 'tokens': 1000, 'duration_ms': 1})
        ql.record('render', doc, {'theme': 'light', 'bodyOverflow': 3 if day == '20261118' else 0, 'emptyBlocks': 0})
        ql.record('extract', doc, {'register_warnings': ['  경고: 같은 종결어미가 넷 이어진 곳이 2곳이에요. 처음: 가']})
    ql.record('humanize', 'demo-topic_20261101.html',
              {'nodes': 10, 'chars': 1, 'fixed': 5, 'fixed_nodes': []}, backfill=True)
    from io import StringIO
    out = StringIO()
    ql.report(out=out)
    text = out.getvalue()
    assert text.splitlines()[0] == '판정 보류, 현재 2회 / 15회'
    assert '회차: 실측 2, 소급 1' in text
    assert '[실측] 윤문 고친 비율 4/200 (2.0%), 회차당 토큰 평균 1,000 (기록 2회)' in text
    assert '[실측] 넘침 0 아닌 회차 1, 빈 구역 0 아닌 회차 0' in text
    assert '2회  경고: 같은 종결어미가 넷 이어진 곳이 N곳이에요.' in text
    assert '[소급] 윤문 고친 비율 5/10 (50.0%)' in text
