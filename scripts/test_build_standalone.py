import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

import pytest

spec = importlib.util.spec_from_file_location("docent_build_standalone", Path(__file__).with_name("build_standalone.py"))
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


@pytest.mark.parametrize("kind", ["relative", "absolute", "symlink"])
def test_outside_images_are_not_read(tmp_path, kind):
    base = tmp_path / "input"
    base.mkdir()
    secret = tmp_path / "secret.png"
    secret.write_bytes(b"private image")
    if kind == "relative":
        raw = "../secret.png"
    elif kind == "absolute":
        raw = str(secret)
    else:
        (base / "link.png").symlink_to(secret)
        raw = "link.png"
    source = f'<img src="{raw}">'
    with patch.object(Path, "read_bytes", side_effect=AssertionError("outside read")):
        assert builder.inline_images(source, base) == (source, 0, [], [raw])


def test_local_nested_images_and_external_sources(tmp_path):
    nested = tmp_path / "images"
    nested.mkdir()
    (nested / "ok.png").write_bytes(b"image")
    (tmp_path / "inside.png").symlink_to(nested / "ok.png")
    external = '<img src="data:image/png;base64,AA=="><img src="https://example.com/a.png"><img src="http://example.com/a.png"><img src="//example.com/a.png">'
    result, count, missing, outside = builder.inline_images('<img src="images/ok.png"><img src="inside.png">' + external + '<img src="absent.png">', tmp_path)
    assert count == 2
    assert result.count("data:image/png;base64,aW1hZ2U=") == 2
    assert external in result
    assert missing == ["absent.png"]
    assert outside == []


def test_direct_text_cells_short_duplicates_and_code_policy():
    source = ('<body><div><b>햇빛?</b>창가가 밝아요.</div>'
              '<table><tr><td>짧음</td><td>짧음</td></tr></table>'
              '<pre>제외</pre><code>제외</code><svg><text>제외</text></svg></body>')
    assert builder.prose(source) == ['햇빛?', '창가가 밝아요.', '짧음', '짧음']


@pytest.mark.parametrize('old,new', [('햇빛', '그늘'), ('짧음', '변경')])
def test_direct_text_and_cell_changes_invalidate_digest(old, new):
    source = '<div>햇빛</div><td>짧음</td>'
    assert builder.digest(source) != builder.digest(source.replace(old, new))


def test_docent_roundtrip_preserves_inline_markup_and_entities():
    source = '<title>제목</title><style>b{color:red}</style><div class="wrap"><p>이것은 <b>중요</b>해요 &amp; 좋아요.</p><code>x &lt; y</code></div>'
    payload = json.loads(builder.extract_prose(source))
    payload['nodes'][1]['text'] = '핵심'
    result = builder.apply_prose(source, json.dumps(payload))
    assert result == source.replace('<b>중요</b>', '<b>핵심</b>')
    assert '<meta charset="utf-8">' in builder.build(result)


def test_stale_source_refuses_all_edits():
    source = '<div>창가가 밝아요.</div><td>짧음</td>'
    payload = builder.extract_prose(source)
    with pytest.raises(builder.ProseMismatch, match='원문 불일치'):
        builder.apply_prose(source.replace('창가', '복도'), payload)


def test_literal_less_than_and_escaped_replacement_are_preserved():
    source = '<p>가 < 나 &amp; 다</p>'
    payload = json.loads(builder.extract_prose(source))
    assert [n['text'] for n in payload['nodes']] == ['가 ', '<', ' 나 & 다']
    payload['nodes'][2]['text'] = ' <script> & 라'
    assert builder.apply_prose(source, json.dumps(payload)) == '<p>가 < &lt;script&gt; &amp; 라</p>'


@pytest.mark.parametrize('mutation', ['missing', 'reordered', 'duplicate'])
def test_invalid_node_manifest_is_rejected(mutation):
    source = '<p>하나</p><p>둘</p>'
    payload = json.loads(builder.extract_prose(source))
    if mutation == 'missing':
        payload['nodes'].pop()
    elif mutation == 'reordered':
        payload['nodes'].reverse()
    else:
        payload['nodes'][1] = payload['nodes'][0]
    with pytest.raises(builder.ProseMismatch):
        builder.apply_prose(source, json.dumps(payload))
