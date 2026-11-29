#!/usr/bin/env python3
"""HTML 조각을 UTF-8 독립 문서로 빌드합니다.

입력에는 <title>, <style>, <div class="wrap"> 순서로 제목, 스타일, 본문을 적습니다.
빌드 전에 윤문을 마치고 --stamp로 현재 본문을 확인합니다.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import html
import json
import os
import re
import sys
from pathlib import Path
from html.parser import HTMLParser
from typing import TypedDict


def _quality_log(kind, doc_file, data_fn):
    """품질 기록 한 줄. 실패해도 본 명령의 결과와 종료 코드는 그대로다 (quality_log.py)."""
    try:
        if os.environ.get('DOCENT_QUALITY_LOG', '1') == '0':
            return
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import quality_log
        quality_log.safe_record(kind, doc_file, data_fn)
    except Exception as exc:  # noqa: BLE001
        print(f'경고: 품질 기록 실패, 본 명령은 계속합니다 ({kind}): {type(exc).__name__}: {exc}',
              file=sys.stderr)

BODY_ANCHOR = '<div class="wrap">'
MARK = 'humanized:'
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
        'link', 'meta', 'param', 'source', 'track', 'wbr'}


class ProseNode(TypedDict):
    id: str
    source_hash: str
    text: str
    start: int
    end: int


class ProseMismatch(ValueError):
    """추출 뒤 원문 또는 노드 목록이 달라졌다."""


class _ProseParser(HTMLParser):
    """텍스트 위치를 모으며 태그와 강조 구조는 원본에 남긴다."""

    def __init__(self, source: str):
        super().__init__(convert_charrefs=True)
        self.source = source
        self.lines = [0] + [m.end() for m in re.finditer('\n', source)]
        self.stack: list[str] = []
        self.nodes: list[ProseNode] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag: str, attrs) -> None:
        pass

    def handle_endtag(self, tag: str) -> None:
        if tag in self.stack:
            del self.stack[len(self.stack) - 1 - self.stack[::-1].index(tag):]

    def handle_data(self, data: str) -> None:
        # 요소의 직접 텍스트와 표 셀은 길이와 언어에 관계없이 포함합니다.
        # 코드와 SVG 라벨은 윤문 대상이 아니다. 속성, 주석, head도 제외한다.
        excluded = {'head', 'title', 'script', 'style', 'svg', 'pre', 'code',
                    'kbd', 'samp', 'var', 'tt', 'noscript', 'template'}
        if excluded.intersection(self.stack) or not data.strip():
            return
        line, col = self.getpos()
        start = self.lines[line - 1] + col
        end = self.source.find('<', start)
        if data == '<':
            end = start + 1
        if end < 0:
            end = len(self.source)
        raw = self.source[start:end]
        self.nodes.append({'id': f'n{len(self.nodes):06d}',
                           'source_hash': hashlib.sha256(raw.encode('utf-8')).hexdigest(),
                           'text': html.unescape(raw), 'start': start, 'end': end})


def prose_nodes(src_text: str) -> tuple[str, list[ProseNode]]:
    parser = _ProseParser(src_text)
    parser.feed(src_text)
    parser.close()
    return src_text, parser.nodes


def prose(src_text):
    return [re.sub(r'\s+', ' ', n['text']).strip() for n in prose_nodes(src_text)[1]]


def prose_marked(src_text):
    """기존 docent 호출용 목록. 강조 태그는 반영할 때 원본에 보존된다."""
    return prose(src_text)


def extract_prose(src_text: str) -> str:
    """ID와 원문 해시가 있는 JSON을 낸다. 에이전트는 text만 바꾼다."""
    nodes = prose_nodes(src_text)[1]
    return json.dumps({'version': 1, 'nodes': [
        {key: node[key] for key in ('id', 'source_hash', 'text')} for node in nodes
    ]}, ensure_ascii=False, indent=2)


def apply_prose(src_text: str, edited: str) -> str:
    """모든 원문 일치를 확인한 뒤 텍스트만 교체한다. 일부 반영은 하지 않는다."""
    clean, nodes = prose_nodes(src_text)
    payload = json.loads(edited)
    if not isinstance(payload, dict) or payload.get('version') != 1:
        raise ProseMismatch('지원하지 않는 추출 형식입니다')
    edits = payload.get('nodes')
    if not isinstance(edits, list) or len(edits) != len(nodes):
        raise ProseMismatch('노드 목록이 원문과 다릅니다')
    replacements = []
    for node, edit in zip(nodes, edits):
        if (not isinstance(edit, dict) or edit.get('id') != node['id']
                or edit.get('source_hash') != node['source_hash']
                or not isinstance(edit.get('text'), str)):
            raise ProseMismatch(f"원문 불일치: {node['id']}")
        if edit['text'] != node['text']:
            replacements.append((node['start'], node['end'], html.escape(edit['text'], quote=False)))
    for start, end, replacement in reversed(replacements):
        clean = clean[:start] + replacement + clean[end:]
    # 본문 반영은 윤문 이력 증명이 아니다. 의미 대조 후 별도로 stamp한다.
    return re.sub(r'<!--\s*humanized:[0-9a-f]{12}\s*-->', '', clean)


def register_mix(src_text):
    """문체가 섞였는지 확인할 수 있도록 해요체와 합쇼체 종결형을 각각 셉니다."""
    text = ' '.join(prose(src_text))
    # 활용형을 열거하는 대신 문장 부호 앞의 공통 어미를 확인합니다.
    hae = len(re.findall(r'[가-힣]요[.!?]', text))
    hap = len(re.findall(r'[가-힣]니다[.!?]', text))
    return hae, hap


def digest(src_text):
    return hashlib.sha256('\n'.join(prose(src_text)).encode('utf-8')).hexdigest()[:12]


def humanize_gate(src_text, path):
    """현재 산문 해시와 윤문 표시가 다르면 빌드를 막는다."""
    want = digest(src_text)
    m = re.search(MARK + r'([0-9a-f]{12})', src_text)
    if m and m.group(1) == want:
        return True
    if os.environ.get('DOCENT_SKIP_HUMANIZE') == '1':
        print('  [!!] 윤문 게이트를 면제했습니다 (DOCENT_SKIP_HUMANIZE=1). 발행물이면 다시 생각하세요.')
        return True
    why = '본문이 윤문 뒤에 바뀌었습니다' if m else '윤문 표시가 없습니다'
    print(f'거부: {why}.', file=sys.stderr)
    print('', file=sys.stderr)
    print('  1) SKILL.md 3절의 문장 검사 목록으로 원고를 확인합니다.', file=sys.stderr)
    print('  2) 의미를 원문과 대조한 뒤 표시를 찍습니다.', file=sys.stderr)
    print(f'     python3 {Path(__file__).name} {path} --stamp', file=sys.stderr)
    print('  3) 다시 빌드합니다.', file=sys.stderr)
    return False


_MIME = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif',
         '.webp': 'image/webp', '.svg': 'image/svg+xml'}


def inline_images(src_text: str, base_dir: Path):
    """상대경로 <img src> 를 data URI 로 바꾼다. data:, http(s):, // 는 건드리지 않는다.
    반환: (바뀐 본문, 심은 장 수, 못 찾은 경로 목록, 입력 폴더 밖의 경로 목록)."""
    import base64
    missing: list[str] = []
    outside: list[str] = []
    base = base_dir.resolve()
    count = 0

    def repl(m):
        nonlocal count
        raw = m.group(2)
        if raw.startswith(('data:', 'http://', 'https://', '//')):
            return m.group(0)
        p = (base_dir / raw).resolve()
        if not p.is_relative_to(base):
            outside.append(raw)
            return m.group(0)
        if not p.is_file():
            missing.append(raw)
            return m.group(0)
        mime = _MIME.get(p.suffix.lower())
        if not mime:
            return m.group(0)
        b64 = base64.b64encode(p.read_bytes()).decode('ascii')
        count += 1
        return f'{m.group(1)}data:{mime};base64,{b64}{m.group(3)}'

    out = re.sub(r'(<img\b[^>]*?\bsrc=["\'])([^"\']+)(["\'])', repl, src_text)
    return out, count, missing, outside


def build(src_text: str, title: str | None = None) -> str:
    if BODY_ANCHOR not in src_text:
        raise SystemExit(f'본문 시작점을 못 찾았습니다: {BODY_ANCHOR}')
    split_at = src_text.index(BODY_ANCHOR)
    head = src_text[:split_at].strip()
    body = src_text[split_at:].strip()

    if title and '<title>' not in head:
        head = f'<title>{title}</title>\n{head}'

    return (
        '<!doctype html>\n<html lang="ko">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'{head}\n</head>\n<body>\n{body}\n</body>\n</html>\n'
    )


def main() -> int:
    if sys.argv[1:2] == ['apply']:
        apply_parser = argparse.ArgumentParser(description='추출 JSON의 text를 원문 확인 후 반영')
        apply_parser.add_argument('source', type=Path)
        apply_parser.add_argument('edited', type=Path)
        apply_parser.add_argument('-o', '--out', type=Path)
        args = apply_parser.parse_args(sys.argv[2:])
        try:
            apply_src = args.source.read_text(encoding='utf-8')
            edited_text = args.edited.read_text(encoding='utf-8')
            result = apply_prose(apply_src, edited_text)
        except (ProseMismatch, json.JSONDecodeError) as exc:
            print(f'거부: {exc}', file=sys.stderr)
            return 2
        (args.out or args.source).write_text(result, encoding='utf-8')
        print('반영 완료: 의미를 원문과 대조한 뒤 --stamp를 실행하세요.')

        def _humanize_data():
            import quality_log
            orig = prose_nodes(apply_src)[1]  # 덮어쓰기(-o 없음) 전에 읽은 원문
            return quality_log.humanize_summary(orig, json.loads(edited_text)['nodes'])
        _quality_log('humanize', args.out or args.source, _humanize_data)
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument('source', type=Path)
    ap.add_argument('-o', '--out', type=Path)
    ap.add_argument('--title')
    ap.add_argument('--extract', action='store_true',
                    help='윤문할 DOM 텍스트를 ID와 원문 해시가 있는 JSON으로 뽑는다')
    ap.add_argument('--stamp', action='store_true',
                    help='윤문본을 되돌린 뒤 실행한다. 현재 본문에 맞는 윤문 표시를 찍는다')
    args = ap.parse_args()

    src = io.open(args.source, encoding='utf-8').read()

    if args.extract:
        chunks = prose_marked(src)
        dst = args.out or args.source.with_suffix('.prose.json')
        dst.write_text(extract_prose(src), encoding='utf-8')
        print(f'{dst}  ({len(chunks)}개 노드, {sum(len(c) for c in chunks)}자)')
        print('  JSON의 노드 순서, id, source_hash를 유지하고 text만 윤문합니다. 강조 태그는 원본에 보존됩니다.')
        hae, hap = register_mix(src)
        register_warnings = []
        if hae and hap:
            register_warnings.append(f'  [!!] 문체가 섞였습니다 - 해요체 {hae}곳, 합쇼체 {hap}곳.')
            print(register_warnings[0])
            print('       한 페이지 안에서는 하나로 통일합니다 (SKILL.md 3절).')
            print('       윤문에 맡기지 말고 여기서 고칩니다 - 윤문을 안 태우는 판본이면 그대로 나갑니다.')
        _quality_log('extract', args.source, lambda: {
            'nodes': len(chunks), 'chars': sum(len(c) for c in chunks),
            'register_warnings': register_warnings})
        return 0

    if args.stamp:
        # 상대경로 이미지를 심어 HTML 한 파일로 열 수 있게 합니다.
        src, n_inl, missing, outside = inline_images(src, args.source.parent)
        if n_inl:
            print(f'상대경로 이미지 {n_inl}장을 base64 로 심었습니다.')
        if missing:
            print(f'경고: 이미지 {len(missing)}장을 찾지 못했습니다 - {", ".join(missing[:5])}', file=sys.stderr)
        if outside:
            print(f'경고: 입력 폴더 밖의 이미지 {len(outside)}장을 읽지 않았습니다 - {", ".join(outside[:5])}', file=sys.stderr)
        d = digest(src)
        if MARK in src:
            stamped = re.sub(MARK + r'[0-9a-f]{12}', MARK + d, src)
        elif '</head>' in src:
            stamped = src.replace('</head>', f'<!-- {MARK}{d} -->\n</head>', 1)
        elif BODY_ANCHOR in src:
            # head가 없는 HTML 조각에서는 본문 컨테이너 앞에 표시를 넣습니다.
            stamped = src.replace(BODY_ANCHOR, f'<!-- {MARK}{d} -->\n{BODY_ANCHOR}', 1)
        else:
            print(f'거부: 표시를 넣을 자리가 없습니다 - </head> 도 {BODY_ANCHOR} 도 못 찾았습니다.',
                  file=sys.stderr)
            return 2
        io.open(args.source, 'w', encoding='utf-8').write(stamped)
        if MARK not in io.open(args.source, encoding='utf-8').read():
            print('거부: 표시를 썼는데 파일에서 다시 읽히지 않습니다.', file=sys.stderr)
            return 2
        print(f'윤문 표시를 찍었습니다: {MARK}{d} ({len(prose(src))}개 문단)')
        return 0

    if not humanize_gate(src, args.source):
        return 2
    out_path = args.out or args.source.with_name(args.source.stem + '-standalone.html')
    doc = build(src, args.title)
    io.open(out_path, 'w', encoding='utf-8').write(doc)

    # 배포본이 갖춰야 할 것만 되짚는다.
    checks = {
        'charset': 'meta charset="utf-8"' in doc,
        'viewport': 'name="viewport"' in doc,
        'no-script': '<script' not in doc,
    }
    hae, hap = register_mix(src)
    mixed = hae > 0 and hap > 0
    print(f'{out_path}  ({len(doc):,} bytes)')
    for k, ok in checks.items():
        print(f'  [{"ok" if ok else "!!"}] {k}')
    if not all(v for k, v in checks.items() if k != 'no-script'):
        return 1
    if mixed:
        print(f'  [!!] 문체가 섞였습니다 - 해요체 {hae}곳, 합쇼체 {hap}곳.')
        print('       한 페이지 안에서는 하나로 통일합니다 (SKILL.md 3절). 윤문 전에 고치세요.')
    if not checks['no-script']:
        print('  주의: 스크립트가 들어 있습니다. 스크롤 등장 효과라면 캡처·인쇄에서 빈 페이지가 됩니다.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
