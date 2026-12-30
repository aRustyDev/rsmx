"""Read and update workspace records from the interactive MCP editor."""

from contextlib import closing
from datetime import date
import hashlib
import json

from .intake import _owner, organization
from .bullet_review import read_bullets
from .migrate import connect, immediate_transaction, initialize
from .resume_editor import read_contact, read_resumes, save_contact, save_resume_version
from .worker import index_single_posting, start_worker


EDITOR_READ_SCHEMA = {'type': 'object', 'properties': {}, 'additionalProperties': False}
JOB_READ_SCHEMA = {
    'type': 'object',
    'properties': {'job_version_id': {'type': 'integer', 'minimum': 1, 'maximum': 2**63 - 1}},
    'required': ['job_version_id'],
    'additionalProperties': False,
}
EDITOR_SAVE_SCHEMA = {
    'type': 'object',
    'properties': {
        'kind': {'enum': ['job', 'position', 'experience', 'credential', 'about', 'resume']},
        'item': {'type': 'object'},
    },
    'required': ['kind', 'item'],
    'additionalProperties': False,
}


def _revision(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


_JOB_VERSION_SELECT = '''
    SELECT v.*, o.name AS organization, s.content AS source_text, s.source_uri AS source_url
    FROM job_posting_versions v
    JOIN source_documents s ON s.user_id=v.user_id AND s.id=v.source_document_id
    LEFT JOIN organizations o ON o.user_id=v.user_id AND o.id=v.organization_id
'''


def _job_record(conn, row, versions):
    owner = row['user_id']
    criteria = [dict(r) for r in conn.execute('''
        SELECT c.*, o.name AS credential_issuer FROM job_criteria c
        LEFT JOIN organizations o ON o.user_id=c.user_id AND o.id=c.credential_issuer_id
        WHERE c.user_id=? AND c.job_posting_version_id=? ORDER BY c.ordinal
    ''', (owner, row['id']))]
    sections = [dict(r) for r in conn.execute('SELECT * FROM job_sections WHERE user_id=? AND job_posting_version_id=? ORDER BY ordinal', (owner, row['id']))]
    locations = [dict(r) for r in conn.execute('SELECT * FROM job_locations WHERE user_id=? AND job_posting_version_id=? ORDER BY ordinal', (owner, row['id']))]
    revision = _revision([dict(row), criteria, sections, locations])
    return {
        'id': row['id'], 'job_posting_id': row['job_posting_id'], 'version_no': row['version_no'],
        'versions': versions, 'revision': revision, 'title': row['title'],
        'organization': row['organization'], 'source_text': row['source_text'],
        'source_url': row['source_url'],
        'criteria': [{k: c[k] for k in ('id', 'kind', 'priority', 'content', 'min_experience_months',
                     'credential_kind', 'credential_key', 'credential_issuer', 'source_start', 'source_end')}
                     for c in criteria],
    }


def get_job_version(path, version_id):
    initialize(path)
    with closing(connect(path)) as conn:
        conn.execute('BEGIN')
        owner = _owner(conn)
        row = conn.execute(_JOB_VERSION_SELECT + ' WHERE v.user_id=? AND v.id=?', (owner, version_id)).fetchone()
        if row is None:
            raise ValueError('Job posting version was not found.')
        versions = [dict(version) for version in conn.execute('''
            SELECT id, version_no FROM job_posting_versions
            WHERE user_id=? AND job_posting_id=? ORDER BY version_no DESC
        ''', (owner, row['job_posting_id']))]
        return {'item': _job_record(conn, row, versions)}


def _read_data(conn, owner):
    data = {'jobs': [], 'positions': [], 'experiences': [], 'credentials': [], 'bullets': [], 'resume_versions': [],
            'about': read_contact(conn, owner), 'resumes': []}
    if owner is None:
        return data
    versions = {}
    for version in conn.execute('''
        SELECT job_posting_id, id, version_no FROM job_posting_versions
        WHERE user_id=? ORDER BY job_posting_id, version_no DESC
    ''', (owner,)):
        versions.setdefault(version['job_posting_id'], []).append({
            'id': version['id'], 'version_no': version['version_no'],
        })
    jobs = conn.execute(_JOB_VERSION_SELECT + '''
        WHERE v.user_id=? AND v.version_no=(SELECT max(v2.version_no) FROM job_posting_versions v2
            WHERE v2.user_id=v.user_id AND v2.job_posting_id=v.job_posting_id)
        ORDER BY v.id DESC
    ''', (owner,)).fetchall()
    data['jobs'] = [_job_record(conn, row, versions[row['job_posting_id']]) for row in jobs]
    for name, query, fields in (
        ('positions', '''SELECT p.*, o.name AS organization FROM positions p
            LEFT JOIN organizations o ON o.user_id=p.user_id AND o.id=p.organization_id WHERE p.user_id=? ORDER BY p.id''',
         ('id', 'title', 'organization', 'summary', 'start_date', 'end_date', 'is_current')),
        ('experiences', '''SELECT e.*, s.content AS source_text FROM experience_items e
            LEFT JOIN source_documents s ON s.user_id=e.user_id AND s.id=e.source_document_id WHERE e.user_id=? ORDER BY e.id''',
         ('id', 'position_id', 'kind', 'content', 'start_date', 'end_date', 'source_text', 'source_start', 'source_end', 'confirmed_at')),
        ('credentials', '''SELECT c.*, o.name AS issuer, s.content AS source_text FROM credentials c
            LEFT JOIN organizations o ON o.user_id=c.user_id AND o.id=c.issuer_organization_id
            LEFT JOIN source_documents s ON s.user_id=c.user_id AND s.id=c.source_document_id WHERE c.user_id=? ORDER BY c.id''',
         ('id', 'kind', 'name', 'credential_key', 'issuer', 'description', 'issued_on', 'expires_on', 'status', 'source_text')),
    ):
        for row in conn.execute(query, (owner,)):
            item = {key: row[key] for key in fields}
            item['revision'] = _revision(dict(row))
            data[name].append(item)
    data['resumes'] = read_resumes(conn, owner)
    data['bullets'] = read_bullets(conn, owner)
    data['resume_versions'] = [dict(row) for row in conn.execute("""
        SELECT v.id, r.name, v.version_no
        FROM resume_versions v
        JOIN resumes r ON r.user_id = v.user_id AND r.id = v.resume_id
        WHERE v.user_id = ?
        ORDER BY r.name COLLATE NOCASE, r.id, v.version_no DESC
    """, (owner,))]
    return data


def get_editor_data(path):
    initialize(path)
    with closing(connect(path)) as conn:
        conn.execute('BEGIN')
        return _read_data(conn, _owner(conn))


def _validate_date(value):
    if value is None or value == '':
        return None
    if not isinstance(value, str) or len(value) not in (4, 7, 10):
        raise ValueError('Dates must use YYYY, YYYY-MM, or YYYY-MM-DD.')
    try:
        date.fromisoformat(value + ('-01-01' if len(value) == 4 else '-01' if len(value) == 7 else ''))
    except ValueError:
        raise ValueError('A date is invalid.') from None
    return value


def _required(item, name):
    value = item.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name} is required.')
    return value


def _optional(item, name):
    value = item.get(name)
    if value is None or value == '':
        return None
    if not isinstance(value, str):
        raise ValueError(f'{name} must be text.')
    return value


def _dates(item, first, last):
    start, end = _validate_date(item.get(first)), _validate_date(item.get(last))
    if start and end and start > end:
        raise ValueError(f'{first} cannot be after {last}.')
    return start, end


def save_editor_item(path, kind, item):
    if not isinstance(item, dict):
        raise ValueError('Provide a valid editor record.')
    if kind == 'about':
        return save_contact(path, item)
    if kind == 'resume':
        return save_resume_version(path, item)
    collections = {'job': 'jobs', 'position': 'positions', 'experience': 'experiences', 'credential': 'credentials'}
    if kind not in collections or type(item.get('id')) is not int:
        raise ValueError('Provide a valid editor record.')
    initialize(path)
    with closing(connect(path)) as conn, immediate_transaction(conn):
        owner = _owner(conn)
        existing = next((record for record in _read_data(conn, owner)[collections[kind]] if record['id'] == item['id']), None)
        if existing is None:
            if kind == 'job' and conn.execute(
                'SELECT 1 FROM job_posting_versions WHERE user_id=? AND id=?', (owner, item['id']),
            ).fetchone():
                raise LookupError('This record changed. Reload it before saving your edits.')
            raise LookupError('This record is no longer available in the workspace.')
        if item.get('revision') != existing['revision']:
            raise ValueError('This record changed. Reload it before saving your edits.')
        record_id = item['id']
        if kind == 'job':
            record_id = _save_job(conn, owner, item, existing)
        elif kind == 'position':
            start, end = _dates(item, 'start_date', 'end_date')
            current = item.get('is_current')
            if current not in (None, True, False, 0, 1) or (current and end):
                raise ValueError('A current position cannot have an end date.')
            org = organization(conn, owner, _optional(item, 'organization'))
            conn.execute('UPDATE positions SET title=?,organization_id=?,summary=?,start_date=?,end_date=?,is_current=? WHERE user_id=? AND id=?',
                (_required(item, 'title'), org, _optional(item, 'summary'), start, end, current, owner, record_id))
        elif kind == 'experience':
            start, end = _dates(item, 'start_date', 'end_date')
            position = item.get('position_id')
            if position is not None and (type(position) is not int or not conn.execute('SELECT 1 FROM positions WHERE user_id=? AND id=?', (owner, position)).fetchone()):
                raise ValueError('The selected position is unavailable.')
            if item.get('kind') not in ('activity', 'achievement', 'project'):
                raise ValueError('Select a valid experience kind.')
            conn.execute('UPDATE experience_items SET position_id=?,kind=?,content=?,start_date=?,end_date=? WHERE user_id=? AND id=?',
                (position, item['kind'], _required(item, 'content'), start, end, owner, record_id))
        else:
            issued, expires = _dates(item, 'issued_on', 'expires_on')
            if item.get('kind') not in ('degree', 'certification', 'license', 'certificate', 'other'):
                raise ValueError('Select a valid credential kind.')
            if item.get('status') not in (None, '', 'in_progress', 'earned', 'inactive', 'revoked'):
                raise ValueError('Select a valid credential status.')
            issuer = organization(conn, owner, _optional(item, 'issuer'))
            conn.execute('UPDATE credentials SET kind=?,name=?,credential_key=?,issuer_organization_id=?,description=?,issued_on=?,expires_on=?,status=? WHERE user_id=? AND id=?',
                (item['kind'], _required(item, 'name'), _optional(item, 'credential_key'), issuer,
                 _optional(item, 'description'), issued, expires, item.get('status') or None, owner, record_id))
        updated = next(record for record in _read_data(conn, owner)[collections[kind]] if record['id'] == record_id)
    result = {'item': updated}
    try:
        if kind == 'job':
            index_single_posting(path, record_id)
        elif kind == 'experience':
            start_worker(path)
    except OSError:
        result['indexing_warning'] = 'Saved successfully. The indexing worker could not start; retry indexing later.'
    return result


def _save_job(conn, owner, item, existing):
    criteria = item.get('criteria')
    if not isinstance(criteria, list) or not criteria or not all(isinstance(c, dict) for c in criteria):
        raise ValueError('A posting must contain at least one criterion.')
    existing_ids = {c['id'] for c in existing['criteria']}
    supplied_ids = [c.get('id') for c in criteria if c.get('id') is not None]
    if any(type(key) is not int or key not in existing_ids for key in supplied_ids) or len(set(supplied_ids)) != len(supplied_ids):
        raise ValueError('A criterion is unavailable or appears more than once.')
    values = []
    for ordinal, c in enumerate(criteria, start=1):
        label = f'Criterion {ordinal}'
        kind = c.get('kind')
        priority = c.get('priority')
        if kind not in ('responsibility', 'requirement', 'credential') or priority not in ('required', 'preferred', 'unspecified'):
            raise ValueError(f'{label}: Select a valid criterion kind and priority.')
        months = c.get('min_experience_months')
        if months is not None and (type(months) is not int or months < 1 or kind == 'credential'):
            raise ValueError(f'{label}: Experience months must be a positive integer for non-credential criteria.')
        credential_kind = c.get('credential_kind') or None
        if credential_kind not in (None, 'degree', 'certification', 'license', 'certificate', 'other'):
            raise ValueError(f'{label}: Select a valid credential kind.')
        key = _optional(c, 'credential_key')
        issuer_name = _optional(c, 'credential_issuer')
        if kind != 'credential' and (credential_kind or key or issuer_name):
            raise ValueError(f'{label}: Credential details require a credential criterion.')
        try:
            content = _required(c, 'content')
        except ValueError as error:
            raise ValueError(f'{label}: {error}') from error
        values.append((content, kind, priority, months, credential_kind, key, issuer_name))
    org = organization(conn, owner, _optional(item, 'organization'))
    old = conn.execute('SELECT * FROM job_posting_versions WHERE user_id=? AND id=?', (owner, item['id'])).fetchone()
    version_id = conn.execute('''
        INSERT INTO job_posting_versions (user_id,job_posting_id,version_no,source_document_id,extraction_revision,organization_id,title,
            career_track,seniority_label,work_arrangement,remote_eligibility,compensation_text,compensation_min_minor,compensation_max_minor,compensation_currency,compensation_period)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id
    ''', (owner, old['job_posting_id'], old['version_no'] + 1, old['source_document_id'], 'manual-editor-v1', org, _required(item, 'title'),
          old['career_track'], old['seniority_label'], old['work_arrangement'], old['remote_eligibility'], old['compensation_text'],
          old['compensation_min_minor'], old['compensation_max_minor'], old['compensation_currency'], old['compensation_period'])).fetchone()[0]
    conn.execute('''INSERT INTO job_locations SELECT user_id,?,ordinal,purpose,label,country_code,region_code,city
                    FROM job_locations WHERE user_id=? AND job_posting_version_id=?''', (version_id, owner, item['id']))
    conn.execute('''INSERT INTO job_sections (user_id,job_posting_version_id,ordinal,scope,content,source_start,source_end)
                    SELECT user_id,?,ordinal,scope,content,source_start,source_end FROM job_sections WHERE user_id=? AND job_posting_version_id=?''', (version_id, owner, item['id']))
    for ordinal, (submitted, values_row) in enumerate(zip(criteria, values, strict=True)):
        content, kind, priority, months, credential_kind, key, issuer_name = values_row
        issuer = organization(conn, owner, issuer_name)
        old_id = submitted.get('id')
        old_criterion = conn.execute('SELECT * FROM job_criteria WHERE user_id=? AND id=?', (owner, old_id)).fetchone() if old_id is not None else None
        new_id = conn.execute('''INSERT INTO job_criteria (user_id,job_posting_version_id,ordinal,kind,priority,content,min_experience_months,
            credential_kind,credential_key,credential_issuer_id,source_start,source_end) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id''',
            (owner, version_id, ordinal, kind, priority, content, months, credential_kind, key, issuer,
             old_criterion['source_start'] if old_criterion else None, old_criterion['source_end'] if old_criterion else None)).fetchone()[0]
        if old_criterion:
            conn.execute('INSERT INTO job_criterion_skills SELECT user_id,?,skill_id FROM job_criterion_skills WHERE user_id=? AND criterion_id=?', (new_id, owner, old_id))
    return version_id
