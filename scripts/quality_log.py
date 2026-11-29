#!/usr/bin/env python3
"""도슨트 품질 검사 결과를 회차마다 한 파일에 쌓고 집계한다.

윤문(extract, humanize)과 화면 확인(render) 결과를 JSONL 파일에 남깁니다.

  quality_log.py append --kind <kind> --doc-file <경로> --data '<JSON>'
  quality_log.py cost --doc-file <경로> --agents N --tokens N --duration-ms N
  quality_log.py backfill <폴더>
  quality_log.py report [--doc <이름>] [--last N]

기록 파일: ~/.local/state/docent/quality-log.jsonl
  시험이나 분리 실행은 DOCENT_QUALITY_LOG_PATH 로 경로를 바꾼다.
  DOCENT_QUALITY_LOG=0 이면 아무것도 쓰지 않는다.
기록 실패는 호출한 본 명령을 실패시키지 않는다. safe_record 는 예외를 삼키고 stderr 에 한 줄만 낸다.
표준 라이브러리만 쓴다. 파이썬 3.9 에서 돈다.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import html
import json
import os
import platform
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

KST = datetime.timezone(datetime.timedelta(hours=9))
KINDS = ('extract', 'humanize', 'humanize_cost', 'render')
CUT = 200
JUDGE_MIN = 15


# ---------------------------------------------------------------- 경로와 공통 칸

def log_path() -> Path:
    override = os.environ.get('DOCENT_QUALITY_LOG_PATH')
    if override:
        return Path(override).expanduser()
    return Path.home() / '.local' / 'state' / 'docent' / 'quality-log.jsonl'


def enabled() -> bool:
    return os.environ.get('DOCENT_QUALITY_LOG', '1') != '0'


def now_kst() -> str:
    return datetime.datetime.now(KST).strftime('%Y-%m-%dT%H:%M:%S+09:00')


def ts_from_epoch(seconds: float) -> str:
    return datetime.datetime.fromtimestamp(seconds, KST).strftime('%Y-%m-%dT%H:%M:%S+09:00')


def doc_name(doc_file) -> str:
    """demo-topic_20261119.html -> demo-topic"""
    name = Path(str(doc_file)).name
    stem = Path(name).stem
    stem = re.sub(r'[_-]?\d{8}.*$', '', stem)
    return stem or name


def _short_path(path) -> str:
    text = str(path)
    home = str(Path.home())
    if text == home or text.startswith(home + os.sep):
        return '~' + text[len(home):]
    return text


def make_record(kind: str, doc_file, data: dict, backfill: bool = False,
                ts: str | None = None, doc: str | None = None) -> dict:
    if kind not in KINDS:
        raise ValueError(f'알 수 없는 kind: {kind}')
    if not isinstance(data, dict):
        raise ValueError('data 는 JSON 객체여야 합니다')
    rec = {
        'ts': ts or now_kst(),
        'kind': kind,
        'doc': doc or (doc_name(doc_file) if doc_file else 'unknown'),
        'doc_file': _short_path(doc_file) if doc_file else '',
        'host': platform.node(),
        'backfill': bool(backfill),
    }
    for key, value in data.items():
        if key not in rec:
            rec[key] = value
    return rec


def write_records(records) -> int:
    """한 줄에 객체 하나. 동시 실행에 대비해 잠그고 덧붙인다."""
    if not enabled():
        return 0
    records = list(records)
    if not records:
        return 0
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in records)
    with open(path, 'a', encoding='utf-8') as fh:
        try:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        fh.write(payload)
        fh.flush()
    return len(records)


def record(kind: str, doc_file, data: dict, **kw) -> int:
    if not enabled():
        return 0
    return write_records([make_record(kind, doc_file, data, **kw)])


def safe_record(kind: str, doc_file, data_or_fn, **kw) -> None:
    """본 명령에서 부르는 입구. 어떤 예외도 밖으로 내보내지 않는다.

    data_or_fn 이 함수면 기록이 켜져 있을 때만 불러 값을 만든다 (계산 실패도 삼킨다)."""
    try:
        if not enabled():
            return
        data = data_or_fn() if callable(data_or_fn) else data_or_fn
        record(kind, doc_file, data, **kw)
    except Exception as exc:  # noqa: BLE001 - 기록은 본 명령을 막지 않는다
        msg = ' '.join(f'{type(exc).__name__}: {exc}'.split())
        print(f'경고: 품질 기록 실패, 본 명령은 계속합니다 ({kind}): {msg}', file=sys.stderr)


def read_records(path: Path | None = None) -> list:
    path = path or log_path()
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


# ---------------------------------------------------------------- 윤문 대조

def _norm(text: str) -> str:
    return re.sub(r'\s+', ' ', text).strip()


def humanize_summary(orig_nodes, edited_nodes) -> dict:
    """원문 노드와 윤문본 노드를 순서대로 대조해 고친 수와 목록을 낸다.

    노드는 id, text 를 가진 dict. 노드 수와 글자 수는 원문 기준이고
    글자 수는 --extract 출력과 같은 셈(공백 정리 뒤 길이)이다."""
    orig_nodes = list(orig_nodes)
    edited_nodes = list(edited_nodes)
    fixed = []
    for node, edit in zip(orig_nodes, edited_nodes):
        before, after = node.get('text', ''), edit.get('text', '')
        if before != after:
            fixed.append({'id': node.get('id', ''), 'before': before[:CUT], 'after': after[:CUT]})
    return {
        'nodes': len(orig_nodes),
        'chars': sum(len(_norm(n.get('text', ''))) for n in orig_nodes),
        'fixed': len(fixed),
        'fixed_nodes': fixed,
    }


# ---------------------------------------------------------------- 소급 적재

def _load_nodes(path: Path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('version') != 1:
        return None
    nodes = data.get('nodes')
    if not isinstance(nodes, list) or not nodes:
        return None
    for n in nodes:
        if not (isinstance(n, dict) and isinstance(n.get('id'), str)
                and isinstance(n.get('source_hash'), str) and isinstance(n.get('text'), str)):
            return None
    return nodes


def _keys(nodes) -> tuple:
    return tuple((n['id'], n['source_hash']) for n in nodes)


def _name_candidates(path: Path) -> list:
    """윤문본 이름에서 짝 추출본 이름 후보를 만든다. 내용 대조가 최종 판정이다."""
    stem = path.name[:-len('.json')]
    names = []
    for pat, rep in ((r'[._-]humanized', ''), (r'\.humanized', '.prose'), (r'humanized', 'prose'),
                     (r'humanized', 'extract')):
        cand = re.sub(pat, rep, stem).strip('._-')
        if cand:
            names.append(cand + '.json')
    seen, out = set(), []
    for n in names:
        if n not in seen and n != path.name:
            seen.add(n)
            out.append(n)
    return out


def _find_pair(path: Path, nodes, siblings: dict):
    want = _keys(nodes)
    for name in _name_candidates(path):
        sib = siblings.get(name)
        if sib is not None and _keys(sib[1]) == want:
            return sib
    for name in sorted(siblings):
        sib = siblings[name]
        if _keys(sib[1]) == want:
            return sib
    return None


def _guess_doc(folder: Path, edited_nodes):
    texts = [_norm(n['text']) for n in edited_nodes if len(_norm(n['text'])) >= 8]
    if not texts:
        return None
    sample = texts[:80]
    best, best_hits = None, 0
    for cand in sorted(folder.glob('*.html')):
        try:
            body = _norm(html.unescape(cand.read_text(encoding='utf-8', errors='replace')))
        except OSError:
            continue
        hits = sum(1 for t in sample if t in body)
        if hits > best_hits:
            best, best_hits = cand, hits
    if best is not None and best_hits >= max(1, int(len(sample) * 0.3)):
        return best
    return None


def backfill(folder: Path, out=sys.stdout) -> int:
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        print(f'폴더가 없습니다: {folder}', file=sys.stderr)
        return 2
    if not enabled():
        print('기록 꺼짐 (DOCENT_QUALITY_LOG=0): 아무것도 적재하지 않습니다', file=out)
        return 0
    existing = read_records()
    seen_sha = {r.get('source_sha256') for r in existing if r.get('kind') == 'humanize' and r.get('source_sha256')}
    by_folder = defaultdict(list)
    for hpath in sorted(folder.rglob('*humanized*.json')):
        if hpath.is_file():
            by_folder[hpath.parent].append(hpath)

    loaded = skipped_pair = skipped_dup = skipped_part = skipped_form = 0
    new_records = []
    for sub in sorted(by_folder):
        siblings = {}
        for p in sorted(sub.glob('*.json')):
            if 'humanized' in p.name:
                continue
            nodes = _load_nodes(p)
            if nodes is not None:
                siblings[p.name] = (p, nodes)
        pairs = []
        for hpath in by_folder[sub]:
            hnodes = _load_nodes(hpath)
            if hnodes is None:
                print(f'건너뜀(형식 다름): {_short_path(hpath)}', file=out)
                skipped_form += 1
                continue
            pair = _find_pair(hpath, hnodes, siblings)
            if pair is None:
                print(f'건너뜀(짝 없음): {_short_path(hpath)}', file=out)
                skipped_pair += 1
                continue
            pairs.append((hpath, hnodes, pair))
        # 같은 폴더에서 다른 윤문본에 통째로 들어가는 부분본(part1, part2)은 회차를 두 번 세지 않도록 뺀다
        keysets = [(hp, set(_keys(hn))) for hp, hn, _ in pairs]
        for hpath, hnodes, (ppath, pnodes) in pairs:
            mine = set(_keys(hnodes))
            if any(other is not hpath and mine < ks for other, ks in keysets):
                print(f'건너뜀(부분본): {_short_path(hpath)}', file=out)
                skipped_part += 1
                continue
            sha = hashlib.sha256(hpath.read_bytes()).hexdigest()
            if sha in seen_sha:
                print(f'건너뜀(이미 적재): {_short_path(hpath)}', file=out)
                skipped_dup += 1
                continue
            seen_sha.add(sha)
            summary = humanize_summary(pnodes, hnodes)
            summary['source_file'] = _short_path(hpath)
            summary['pair_file'] = _short_path(ppath)
            summary['source_sha256'] = sha
            doc_path = _guess_doc(sub, hnodes)
            rec = make_record('humanize', doc_path or '', summary, backfill=True,
                              ts=ts_from_epoch(hpath.stat().st_mtime))
            new_records.append(rec)
            loaded += 1
            print(f"적재: {_short_path(hpath)} -> {rec['doc']} (노드 {summary['nodes']}, 고침 {summary['fixed']})",
                  file=out)
    write_records(new_records)
    print(f'소급 적재 {loaded}건, 짝 없음 {skipped_pair}건, 부분본 {skipped_part}건, '
          f'이미 적재 {skipped_dup}건, 형식 다름 {skipped_form}건 -> {_short_path(log_path())}', file=out)
    return 0


# ---------------------------------------------------------------- 집계

def _round_key(rec: dict) -> tuple:
    m = re.search(r'(\d{8})', Path(rec.get('doc_file') or '').name)
    day = m.group(1) if m else str(rec.get('ts', ''))[:10].replace('-', '')
    return (bool(rec.get('backfill')), day)


def _warn_key(line: str) -> str:
    text = str(line).strip()
    text = re.split(r'\s*처음:', text, maxsplit=1)[0]
    return re.sub(r'\d+(?:\.\d+)?', 'N', text)


def _num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def report(doc: str | None = None, last: int | None = None, out=sys.stdout) -> int:
    records = [r for r in read_records() if r.get('kind') in KINDS]
    if doc:
        records = [r for r in records if r.get('doc') == doc]
    rounds = defaultdict(lambda: defaultdict(list))  # doc -> round -> records
    for r in records:
        rounds[r.get('doc', 'unknown')][_round_key(r)].append(r)
    if last:
        for name in list(rounds):
            keys = sorted(rounds[name], key=lambda k: max(x.get('ts', '') for x in rounds[name][k]))
            rounds[name] = {k: rounds[name][k] for k in keys[-last:]}

    measured_total = sum(1 for name in rounds for k in rounds[name] if not k[0])
    if measured_total < JUDGE_MIN:
        print(f'판정 보류, 현재 {measured_total}회 / {JUDGE_MIN}회', file=out)
    else:
        print(f'실측 {measured_total}회 (기준 {JUDGE_MIN}회 충족)', file=out)
    print(f'기록 파일: {_short_path(log_path())} ({len(records)}줄)', file=out)
    if not rounds:
        print('기록이 없습니다.', file=out)
        return 0

    labels = ((False, '실측'), (True, '소급'))
    for name in sorted(rounds):
        groups = rounds[name]
        print(f'\n[{name}]', file=out)
        line = []
        for flag, label in labels:
            line.append(f'{label} {sum(1 for k in groups if k[0] is flag)}')
        print('  회차: ' + ', '.join(line), file=out)
        for flag, label in labels:
            recs = [x for k, v in groups.items() if k[0] is flag for x in v]
            n_rounds = sum(1 for k in groups if k[0] is flag)
            if not n_rounds:
                continue
            hum = [x for x in recs if x['kind'] == 'humanize']
            nodes = sum(int(_num(x.get('nodes'))) for x in hum)
            fixed = sum(int(_num(x.get('fixed'))) for x in hum)
            ratio = f'{fixed}/{nodes} ({fixed / nodes * 100:.1f}%)' if nodes else '기록 없음'
            cost_rounds = {k: sum(_num(x.get('tokens')) for x in v if x['kind'] == 'humanize_cost')
                           for k, v in groups.items() if k[0] is flag
                           and any(x['kind'] == 'humanize_cost' for x in v)}
            tokens = (f'{sum(cost_rounds.values()) / len(cost_rounds):,.0f} (기록 {len(cost_rounds)}회)'
                      if cost_rounds else '기록 없음')
            overflow = empty = 0
            render_rounds = 0
            for k, v in groups.items():
                if k[0] is not flag:
                    continue
                ren = [x for x in v if x['kind'] == 'render']
                if ren:
                    render_rounds += 1
                if any(_num(x.get('bodyOverflow')) != 0 for x in ren):
                    overflow += 1
                if any(_num(x.get('emptyBlocks')) != 0 for x in ren):
                    empty += 1
            warns = Counter()
            for x in recs:
                if x['kind'] == 'extract':
                    warns.update(_warn_key(w) for w in x.get('register_warnings') or [])
            print(f'  [{label}] 윤문 고친 비율 {ratio}, 회차당 토큰 평균 {tokens}', file=out)
            print(f'  [{label}] 넘침 0 아닌 회차 {overflow}, 빈 구역 0 아닌 회차 {empty} '
                  f'(화면 기록 있는 회차 {render_rounds})', file=out)
            if warns:
                print(f'  [{label}] 자주 나온 경고:', file=out)
                for text, cnt in warns.most_common(5):
                    print(f'    {cnt}회  {text}', file=out)
    return 0


# ---------------------------------------------------------------- CLI

def _parse_json_obj(text: str) -> dict:
    data = json.loads(text) if text and text.strip() else {}
    if not isinstance(data, dict):
        raise ValueError('JSON 객체가 아닙니다')
    return data


def _parse_loose(text: str) -> dict:
    """playwright-cli eval 출력처럼 JSON 이거나 거의 JSON 인 객체를 읽는다."""
    text = (text or '').strip()
    if not text:
        return {}
    start = text.find('{')
    if start < 0:
        return {}
    # playwright-cli 는 결과 객체 뒤에 실행한 코드 블록을 덧붙인다. 앞의 객체 하나만 읽는다
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
        if isinstance(obj, dict):
            return obj
    except ValueError:
        pass
    depth, end = 0, -1
    for i, ch in enumerate(text[start:], start):
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                end = i
                break
    if end < 0:
        return {}
    body = text[start:end + 1]
    fixed = re.sub(r'([{,]\s*)([A-Za-z_][A-Za-z0-9_]*)\s*:', r'\1"\2":', body)
    fixed = re.sub(r"'([^'\\]*)'", r'"\1"', fixed)
    fixed = re.sub(r',\s*([}\]])', r'\1', fixed)
    return _parse_json_obj(fixed)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='도슨트 품질 검사 기록')
    sub = ap.add_subparsers(dest='cmd', required=True)

    a = sub.add_parser('append', help='기록 한 줄 추가')
    a.add_argument('--kind', required=True, choices=KINDS)
    a.add_argument('--doc-file', required=True)
    a.add_argument('--data', default='{}')
    a.add_argument('--stdin-json', action='store_true',
                   help='표준입력의 객체(JSON 또는 JS 객체 표기)를 --data 에 합친다')

    c = sub.add_parser('cost', help='윤문 비용 기록')
    c.add_argument('--doc-file', required=True)
    c.add_argument('--agents', type=int, required=True)
    c.add_argument('--tokens', type=int, required=True)
    c.add_argument('--duration-ms', type=int, required=True)

    b = sub.add_parser('backfill', help='윤문본 JSON 소급 적재')
    b.add_argument('folder', type=Path)

    r = sub.add_parser('report', help='주제별 집계')
    r.add_argument('--doc')
    r.add_argument('--last', type=int)

    args = ap.parse_args(argv)
    if args.cmd == 'report':
        return report(args.doc, args.last)
    if args.cmd == 'backfill':
        return backfill(args.folder)
    if not enabled():
        return 0
    try:
        if args.cmd == 'append':
            data = _parse_json_obj(args.data)
            if args.stdin_json:
                data.update(_parse_loose(sys.stdin.read()))
            record(args.kind, args.doc_file, data)
        elif args.cmd == 'cost':
            record('humanize_cost', args.doc_file, {
                'agents': args.agents, 'tokens': args.tokens, 'duration_ms': args.duration_ms})
    except Exception as exc:  # noqa: BLE001
        msg = ' '.join(f'{type(exc).__name__}: {exc}'.split())
        print(f'경고: 품질 기록 실패 ({args.cmd}): {msg}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
