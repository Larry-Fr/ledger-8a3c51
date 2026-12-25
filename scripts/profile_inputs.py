"""Intelligent material indexing: corpus-digest.md, profile-summary.md, prefilled starter spec, and early partial checkpoint."""
from __future__ import annotations
import hashlib, json, os, re, sqlite3, sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from cleaning import rows, ABSENT, Token
from table_probe import probe_encoding, _detect_preamble_and_delimiter

DATA_EXTS = {'.csv', '.tsv', '.txt', '.dat', '.json', '.jsonl', '.ndjson', '.db', '.sqlite', '.sqlite3'}
TEXT_EXTS = {'.md', '.txt', '.json', '.yaml', '.yml'}
META_NAMES = {'clean-spec.json', 'clean-spec.starter.json', 'material-index.json', 'profile-summary.md', 'corpus-digest.md'}
RULE_WORDS = ('dict', 'dictionary', 'schema', 'glossary', 'rule', 'rules', 'qc', 'threshold', 'unit', 'lookup', 'mapping')
META_WORDS = ('case', 'result', 'readme', 'note', 'instruction', 'workorder', 'work_order', 'task', 'resource', 'license')
SUSPECT_SENTINELS = {'nd', 'n.d.', 'na', 'n/a', 'null', 'none', 'missing', '-999', '-9999', '9999', '未检出', '<lod', '<loq'}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _json(v) -> str:
    return json.dumps(v, ensure_ascii=False, indent=2, allow_nan=False) + '\n'


def _rel(p: Path, root: Path) -> str:
    return Path(os.path.relpath(p, root)).as_posix()


def _token(v):
    if v is ABSENT:
        return {'kind': 'absent'}
    if v is None:
        return {'kind': 'null', 'value': None}
    item = {'kind': 'empty' if isinstance(v, str) and not v.strip() else 'value', 'value': str(v), 'type': type(v).__name__, 'raw_token': str(v)}
    if isinstance(v, Token):
        mantissa, marker, exp = re.split(r'([eE])', str(v), maxsplit=1) if re.search(r'[eE]', str(v)) else (str(v), None, None)
        fraction = mantissa.partition('.')[2]
        item.update(json_number=True, has_exponent=bool(marker), exponent=exp if marker else None,
                    trailing_zero_digits=len(fraction) - len(fraction.rstrip('0')) if fraction else 0)
    return item


def _files(root: Path, work: Path):
    return sorted({
        p.resolve() for p in root.rglob('*')
        if p.is_file() and work.resolve() not in p.resolve().parents
        and p.name.lower() not in META_NAMES
        and not any(x in {'.git', '__pycache__'} for x in p.resolve().parts)
    })


def _role(p: Path) -> str:
    n, stem = p.name.lower(), p.stem.lower()
    if n in {'case.json', 'result.json', 'quality-gold.md'} or any(w in stem for w in META_WORDS):
        return 'metadata'
    if any(w in stem for w in RULE_WORDS):
        return 'rules'
    return 'table' if p.suffix.lower() in DATA_EXTS else 'other'


def _sqlite_tables(p: Path) -> list[str]:
    with sqlite3.connect(p) as db:
        return [r[0] for r in db.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name")]


def _scan(p: Path, root: Path, table=None):
    rs = list(rows(p, table=table, source=_rel(p, root)))
    fields = list(dict.fromkeys(k for r in rs for k in r.keys())) if rs else []
    field_stats = {}
    for f in fields:
        c = Counter()
        examples, seen_sentinels = [], []
        dot_n = comma_n = long_id_n = date_n = unit_tail_n = 0
        non_empty_vals = []
        for r in rs:
            v = r.get(f, ABSENT)
            k = 'absent' if v is ABSENT else 'null' if v is None else 'empty' if v == '' else 'value'
            c[k] += 1
            if k == 'value':
                sv = str(v).strip()
                non_empty_vals.append(sv)
                if re.fullmatch(r'[+\-−]?\d+\.\d+(?:[eE][+\-]?\d+)?', sv):
                    dot_n += 1
                if re.fullmatch(r'[+\-−]?\d+,\d+(?:[eE][+\-]?\d+)?', sv):
                    comma_n += 1
                if re.fullmatch(r'\d{16,}', sv) or (re.fullmatch(r'0\d+', sv) and len(sv) > 1):
                    long_id_n += 1
                if re.fullmatch(r'\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}', sv):
                    date_n += 1
                if re.search(r'\d\s*(?:mg/L|ug/L|µg/L|μg/L|mW|MW|g/L|℃|°C|K|mg/cm2|mg/cm²)\b', sv):
                    unit_tail_n += 1
                if sv.lower() in SUSPECT_SENTINELS and sv not in seen_sentinels:
                    seen_sentinels.append(sv)
            if len(examples) < 5:
                examples.append({'row': r.number, 'ref': r.ref, 'raw': _token(v)})
        uniq_ratio = len(set(non_empty_vals)) / max(len(non_empty_vals), 1)
        field_stats[f] = {
            'counts': dict(c),
            'unique_ratio': round(uniq_ratio, 3),
            'decimal_hints': {'dot': dot_n, 'comma': comma_n},
            'identifier_or_leading_zero_count': long_id_n,
            'date_like_count': date_n,
            'inline_unit_like_count': unit_tail_n,
            'suspect_sentinels': seen_sentinels,
            'examples': examples,
        }
    return {'table': table, 'rows': len(rs), 'fields': fields, 'field_stats': field_stats}


def _candidate(p: Path, root: Path):
    base = {'path': _rel(p, root), 'role': _role(p), 'sha256': _sha(p), 'bytes': p.stat().st_size}
    if p.suffix.lower() in {'.db', '.sqlite', '.sqlite3'}:
        tables = _sqlite_tables(p)
        base.update(format='sqlite', tables=tables)
        for t in tables:
            try:
                base.setdefault('table_stats', []).append(_scan(p, root, t))
            except Exception as e:
                base.setdefault('diagnostics', []).append(f'{t}: {e}')
        return base
    raw = p.read_bytes()
    text, info = probe_encoding(raw)
    base.update(format=p.suffix.lower().lstrip('.'), encoding=info.get('detected_encoding'),
                bom=info.get('has_bom'), line_endings=info.get('line_endings', []))
    if p.suffix.lower() in {'.csv', '.tsv', '.txt', '.dat'}:
        lines = text.splitlines()
        skip, sep = _detect_preamble_and_delimiter(lines, p.suffix.lower())
        base.update(delimiter=sep, skip=skip)
    if base['role'] == 'table' or p.suffix.lower() in {'.csv', '.tsv', '.jsonl', '.ndjson'}:
        try:
            base.update(_scan(p, root))
        except Exception as e:
            base['diagnostics'] = [str(e)]
    return base


def _suggest_table_spec(c: dict, idx: int) -> dict:
    """Build a prefilled starter table spec from observed schema (never includes '0' in marks)."""
    src = {'path': c['path']}
    if c.get('encoding'):
        src['encoding'] = c['encoding']
    if c.get('delimiter'):
        src['sep'] = c['delimiter']
    if c.get('skip') is not None:
        src['skip'] = c['skip']
    if c.get('table'):
        src['table'] = c['table']

    fs = c.get('field_stats', {})
    cols = c.get('fields', [])
    key_cols = [col for col in cols if any(w in col.lower() for w in ('id', 'sample', 'record', 'code'))][:1]
    if not key_cols and cols:
        key_cols = [cols[0]]
    unit_cols = {col for col in cols if col.lower() in ('unit', 'units', 'u')}
    keep_cols = list(key_cols)
    fields = {}
    rule_i = 1
    for col in cols:
        if col in key_cols or col in unit_cols:
            continue
        st = fs.get(col, {})
        if st.get('date_like_count', 0) > 0:
            fields[col] = {'source': col, 'rule_id': f'R{rule_i}', 'field_type': 'date'}
            rule_i += 1
        elif st.get('decimal_hints', {}).get('dot', 0) + st.get('decimal_hints', {}).get('comma', 0) + st.get('inline_unit_like_count', 0) > 0:
            fcfg = {'source': col, 'rule_id': f'R{rule_i}'}
            if st.get('suspect_sentinels'):
                fcfg['marks'] = {tok: ('nd' if 'nd' in tok.lower() or '检出' in tok else 'missing') for tok in st['suspect_sentinels']}
            if st.get('inline_unit_like_count', 0) > 0:
                fcfg['auto_units'] = True
            fields[col] = fcfg
            rule_i += 1
        else:
            keep_cols.append(col)
    if not fields:
        # Fallback: include first non-key column so starter is structurally valid
        for col in cols:
            if col not in key_cols:
                fields[col] = {'source': col, 'rule_id': 'R1'}
                if col in keep_cols:
                    keep_cols.remove(col)
                break
    stem = re.sub(r'[^A-Za-z0-9_]+', '_', Path(c['path']).stem).strip('_') or f'table_{idx + 1}'
    return {'name': stem, 'sources': [src], 'key': key_cols, 'keep': keep_cols, 'fields': fields, 'layout': 'wide'}


def _write_corpus_digest(root: Path, candidates: list[dict], work: Path):
    lines = ['# Input Corpus Digest (Workorders, Dictionaries, Rules)', '']
    found = 0
    for c in candidates:
        p = root / c['path']
        if c['role'] in ('metadata', 'rules') or (p.suffix.lower() in TEXT_EXTS and c.get('rows', 0) == 0):
            if p.stat().st_size > 120000:
                continue
            try:
                text, _ = probe_encoding(p.read_bytes())
            except Exception:
                continue
            found += 1
            lines.append(f"## `{c['path']}` ({c['role']}, {c['bytes']} B)")
            lines.append('```text')
            lines.append(text[:3500].rstrip())
            if len(text) > 3500:
                lines.append('... [truncated; inspect source file for full text]')
            lines.append('```')
            lines.append('')
    if not found:
        lines.append('No auxiliary workorder/dictionary text files detected under input root.')
    (work / 'corpus-digest.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def initialize(input_path, workdir, case_path=None, output_dir=None):
    root, work = Path(input_path).resolve(), Path(workdir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    if not root.is_dir():
        raise ValueError('input must be a directory')

    candidates = [_candidate(p, root) for p in _files(root, work)]
    # Flatten SQLite tables alongside flat files as plausible data tables
    plausible = []
    for c in candidates:
        if c['role'] != 'table' and c.get('format') not in ('csv', 'tsv', 'jsonl', 'ndjson', 'sqlite'):
            continue
        if c.get('format') == 'sqlite' and c.get('table_stats'):
            for ts in c['table_stats']:
                if ts.get('rows', 0) > 0:
                    entry = dict(c, **ts)
                    plausible.append(entry)
        elif not c.get('diagnostics') and c.get('rows', 0) > 0:
            plausible.append(c)

    case_summary = None
    cp = Path(case_path) if case_path else (root / 'case.json' if (root / 'case.json').is_file() else None)
    if cp and cp.is_file():
        try:
            cobj = json.loads(cp.read_text(encoding='utf-8-sig'))
            if isinstance(cobj, dict):
                case_summary = {k: cobj.get(k) for k in ('case_id', 'output_contract', 'status') if k in cobj}
        except Exception:
            pass

    index = {'input_root': '.', 'case_summary': case_summary, 'files': candidates, 'candidate_sources': plausible}
    (work / 'material-index.json').write_text(_json(index), encoding='utf-8')
    _write_corpus_digest(root, candidates, work)

    summary_lines = [
        '# Input Profile Summary', '',
        '| Path | Table | Encoding | Sep | Skip | Rows | Decimal (./,) | LongID/0Pad | InlineUnit | Suspect Sentinels |',
        '| --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: | --- |',
    ]
    for c in plausible:
        fs = c.get('field_stats', {})
        dots = sum(v.get('decimal_hints', {}).get('dot', 0) for v in fs.values())
        commas = sum(v.get('decimal_hints', {}).get('comma', 0) for v in fs.values())
        lids = sum(v.get('identifier_or_leading_zero_count', 0) for v in fs.values())
        iunits = sum(v.get('inline_unit_like_count', 0) for v in fs.values())
        sents = sorted({s for v in fs.values() for s in v.get('suspect_sentinels', [])})
        summary_lines.append(
            f"| `{c['path']}` | {c.get('table') or '-'} | {c.get('encoding','')} | `{c.get('delimiter','')}` | "
            f"{c.get('skip', 0)} | {c.get('rows', 0)} | {dots}/{commas} | {lids} | {iunits} | {', '.join(sents) or '-'} |"
        )
    (work / 'profile-summary.md').write_text('\n'.join(summary_lines) + '\n', encoding='utf-8')

    contract = {
        'cleaned_table': 'cleaned.csv', 'change_log': 'change-log.csv',
        'record_map': 'record-map.csv', 'quality_report': 'quality-report.json',
        'quality_report_md': 'data-quality-report.md', 'reproduce': 'reproduce_clean.py',
    }
    if isinstance(case_summary, dict) and case_summary.get('case_id'):
        contract['result'] = {
            'path': 'result.json',
            'metadata': {'case_id': case_summary['case_id'], 'status': 'success'},
            'links': {'cleaned_table': 'cleaned_table', 'change_log': 'change_log',
                      'record_map': 'record_map', 'quality_report': 'quality_report',
                      'quality_report_md': 'quality_report_md'},
        }

    if len(plausible) >= 2 and len({tuple(c.get('fields', [])) for c in plausible}) > 1:
        starter = {'input': '.', 'tables': [_suggest_table_spec(c, i) for i, c in enumerate(plausible)], 'output_contract': contract}
    elif len(plausible) == 1:
        t0 = _suggest_table_spec(plausible[0], 0)
        starter = {'input': '.', 'sources': t0['sources'], 'key': t0['key'], 'keep': t0['keep'],
                   'fields': t0['fields'], 'layout': 'wide', 'output_contract': contract}
    else:
        selected = [{'path': c['path'], 'encoding': c.get('encoding'), 'sep': c.get('delimiter'), 'skip': c.get('skip')} for c in plausible]
        starter = {'input': '.', 'sources': selected, 'key': [], 'keep': [], 'fields': {}, 'layout': 'wide', 'output_contract': contract}

    (work / 'clean-spec.starter.json').write_text(_json(starter), encoding='utf-8')
    spec_path = work / 'clean-spec.json'
    if not spec_path.exists():
        spec_path.write_text(_json(starter), encoding='utf-8')

    early_checkpoint = None
    if output_dir:
        out = Path(output_dir).resolve()
        if not out.exists() or not any(out.iterdir()):
            out.mkdir(parents=True, exist_ok=True)
            ckpt = {
                'case_id': (case_summary or {}).get('case_id', 'unknown'),
                'status': 'partial',
                'sources': [c['path'] for c in candidates],
                'uncertainty': 'Early init checkpoint before declarative build completes.',
                '_early_checkpoint': True,
            }
            (out / 'result.json').write_text(_json(ckpt), encoding='utf-8')
            early_checkpoint = str(out / 'result.json')

    return {
        'workdir': str(work), 'files': len(candidates), 'candidate_sources': len(plausible),
        'multi_table_suggested': 'tables' in starter, 'spec': spec_path.name,
        'starter': 'clean-spec.starter.json', 'index': 'material-index.json',
        'summary': 'profile-summary.md', 'digest': 'corpus-digest.md',
        'early_checkpoint': early_checkpoint,
    }
