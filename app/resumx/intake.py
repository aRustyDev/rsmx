"""Review and save postings and career evidence."""
from contextlib import closing
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
import threading
from urllib.parse import urlsplit
import uuid

from .migrate import connect, immediate_transaction, initialize
from .worker import index_single_posting, start_worker, queue_status


def obj(properties, required=()):
    return {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}


S = {'type': 'string', 'minLength': 1}
I = {'type': 'integer', 'minimum': 1}
QUOTE = {'source_quote': S, 'source_start': {'type': 'integer', 'minimum': 0}}
DEFAULT_CRITERION_PRIORITY = 'unspecified'
CRITERION = obj({'kind': {'enum': ['responsibility', 'requirement', 'credential']},
    'priority': {'enum': ['required', 'preferred', DEFAULT_CRITERION_PRIORITY],
                 'default': DEFAULT_CRITERION_PRIORITY}, 'content': S,
    'min_experience_months': I, 'credential_kind': {'enum': ['degree', 'certification', 'license', 'certificate', 'other']},
    'credential_key': S, 'credential_issuer': S, **QUOTE}, ('kind', 'content', 'source_quote'))
JOB_FIELDS = {'text': S, 'title': S, 'organization': S, 'source_url': S,
              'criteria': {'type': 'array', 'minItems': 1, 'items': CRITERION}}
JOB = obj({**JOB_FIELDS, 'replaces_job_version_id': I}, ('text', 'title', 'criteria'))
IMPORTED_JOB_SCHEMA = obj({'posting': obj(
    {**JOB_FIELDS, 'source_url': {**S, 'maxLength': 2048}},
    ('text', 'title', 'source_url', 'criteria'),
)}, ('posting',))
POSITION = obj({'title': S, 'organization': S, 'summary': S, 'start_date': S, 'end_date': S,
    'is_current': {'type': 'boolean'}, **QUOTE}, ('title', 'source_quote'))
EXPERIENCE = obj({'kind': {'enum': ['activity', 'achievement', 'project']}, 'content': S,
    'position_index': {'type': 'integer', 'minimum': 0}, 'position_id': I, 'start_date': S, 'end_date': S, **QUOTE},
    ('kind', 'content', 'source_quote'))
CREDENTIAL = obj({'kind': {'enum': ['degree', 'certification', 'license', 'certificate', 'other']},
    'name': S, 'credential_key': S, 'issuer': S, 'description': S,
    'status': {'enum': ['in_progress', 'earned', 'inactive', 'revoked']}, 'issued_on': S, 'expires_on': S, **QUOTE},
    ('kind', 'name', 'source_quote'))
JOB_PREVIEW_SCHEMA = obj({'postings': {'type': 'array', 'minItems': 1, 'maxItems': 20, 'items': JOB}}, ('postings',))
CAREER_PREVIEW_SCHEMA = obj({'source_kind': {'enum': ['resume', 'notes']}, 'text': S,
    'positions': {'type': 'array', 'items': POSITION}, 'experiences': {'type': 'array', 'items': EXPERIENCE},
    'credentials': {'type': 'array', 'items': CREDENTIAL}}, ('source_kind', 'text'))
SAVE_SCHEMA = obj({'draft_id': S, 'confirmed': {'type': 'boolean'}}, ('draft_id', 'confirmed'))


def _owner(conn, create=False):
    rows = conn.execute('SELECT id FROM users ORDER BY id LIMIT 2').fetchall()
    if len(rows) > 1:
        raise ValueError('The workspace has multiple users and cannot be bound automatically.')
    if rows:
        return rows[0][0]
    if create:
        return conn.execute('INSERT INTO users DEFAULT VALUES RETURNING id').fetchone()[0]
    return None


def resolve_owner(path, create=False):
    initialize(path)
    with closing(connect(path)) as conn, immediate_transaction(conn):
        return _owner(conn, create)


def source_span(text, item, label, issues):
    quote = item.get('source_quote', '')
    if not quote:
        issues.append(f'{label}: source_quote is required')
        return
    start = item.get('source_start')
    if start is None:
        start = text.find(quote)
        if start < 0 or text.find(quote, start + 1) >= 0:
            issues.append(f'{label}: quote is missing or repeated; provide a precise source_start')
            return
    if not isinstance(start, int) or isinstance(start, bool) or start < 0 or text[start:start + len(quote)] != quote:
        issues.append(f'{label}: source_start does not identify the source quote')
        return
    item['source_start'] = start
    item['source_end'] = start + len(quote)


def _review_job_postings(postings, *, include_source_spans=True):
    postings = deepcopy(postings)
    issues = []
    for index, job in enumerate(postings):
        if not job['text'].strip() or not job['title'].strip() or not job['criteria']:
            issues.append(f'Posting {index + 1}: text, title and criteria are required')
        for number, criterion in enumerate(job['criteria']):
            label = f'Posting {index + 1}, criterion {number + 1}'
            criterion.setdefault('priority', DEFAULT_CRITERION_PRIORITY)
            source_span(job['text'], criterion if include_source_spans else criterion.copy(),
                        label, issues)
            if not criterion['content'].strip():
                issues.append(f'{label}: content is required')
            if criterion['kind'] == 'credential' and criterion.get('min_experience_months'):
                issues.append(f'{label}: credential cannot specify tenure')
            if criterion['kind'] != 'credential' and any(criterion.get(k) for k in ('credential_kind', 'credential_key', 'credential_issuer')):
                issues.append(f'{label}: credential details require credential kind')
    return postings, issues


def review_imported_job_description(args):
    posting = args['posting']
    url = urlsplit(posting['source_url'])
    if url.scheme not in ('http', 'https') or not url.hostname or url.username is not None:
        raise ValueError('Enter an HTTP or HTTPS posting URL without embedded credentials.')
    reviewed, issues = _review_job_postings([posting], include_source_spans=False)
    return {'imported_job': reviewed[0], 'issues': issues}


def organization(conn, user_id, name):
    if not name:
        return None
    row = conn.execute('SELECT id FROM organizations WHERE user_id = ? AND name = ? ORDER BY id LIMIT 1', (user_id, name)).fetchone()
    return row[0] if row else conn.execute('INSERT INTO organizations(user_id, name) VALUES (?, ?) RETURNING id', (user_id, name)).fetchone()[0]


def write_confirmed_experience(conn, user_id, position, item, source_id):
    if position is not None and not conn.execute(
        'SELECT 1 FROM positions WHERE user_id=? AND id=?', (user_id, position),
    ).fetchone():
        raise ValueError('Position does not belong to this workspace.')
    return conn.execute('''
        INSERT INTO experience_items (
            user_id, position_id, kind, content, start_date, end_date, source_document_id,
            source_start, source_end, confirmed_at
        ) VALUES (?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP) RETURNING id
    ''', (user_id, position, item['kind'], item['content'], item.get('start_date'), item.get('end_date'),
          source_id, item['source_start'], item['source_end'])).fetchone()[0]


class IntakeService:
    def __init__(self, path):
        self.path = path
        self.drafts = {}
        self.lock = threading.RLock()

    def _preview(self, kind, payload, issues):
        draft_id = str(uuid.uuid4())
        expires = datetime.now(timezone.utc) + timedelta(minutes=30)
        with self.lock:
            now = datetime.now(timezone.utc)
            self.drafts = {k: v for k, v in self.drafts.items() if v['expires'] > now}
            self.drafts[draft_id] = {'kind': kind, 'payload': payload, 'issues': issues, 'expires': expires}
        return {'draft_id': draft_id, 'expires_at': expires.isoformat(), 'issues': issues, 'valid': not issues, kind: payload}

    def preview_job_posting(self, args):
        postings, issues = _review_job_postings(args['postings'])
        return self._preview('postings', postings, issues)

    def preview_career_history(self, args):
        career = deepcopy(args)
        issues = []
        if not career['text'].strip():
            issues.append('Source text is required')
        if not any(career.get(key) for key in ('positions', 'experiences', 'credentials')):
            issues.append('At least one career entry is required')
        for field in ('positions', 'experiences', 'credentials'):
            for index, item in enumerate(career.get(field, [])):
                label = f'{field} {index + 1}'
                source_span(career['text'], item, label, issues)
                required_text = {'positions': 'title', 'experiences': 'content', 'credentials': 'name'}[field]
                if not item[required_text].strip():
                    issues.append(f'{label}: {required_text} is required')
                for key in ('start_date', 'end_date', 'issued_on', 'expires_on'):
                    value = item.get(key)
                    if value:
                        try:
                            if len(value) not in (4, 7, 10):
                                raise ValueError('invalid precision')
                            date.fromisoformat(value + ('-01-01' if len(value) == 4 else '-01' if len(value) == 7 else ''))
                        except ValueError:
                            issues.append(f'{label}: invalid {key}')
                for first, last in (('start_date', 'end_date'), ('issued_on', 'expires_on')):
                    if item.get(first) and item.get(last) and item[first] > item[last]:
                        issues.append(f'{label}: {first} follows {last}')
                if item.get('is_current') and item.get('end_date'):
                    issues.append(f'{label}: a current position cannot have an end date')
                if field == 'experiences' and 'position_index' in item:
                    if 'position_id' in item or item['position_index'] >= len(career.get('positions', [])):
                        issues.append(f'{label}: invalid position reference')
        return self._preview('career', career, issues)

    def _save(self, kind, args, write):
        if args.get('confirmed') is not True:
            raise ValueError('Confirm the reviewed draft before saving.')
        draft_id = args['draft_id']
        initialize(self.path)
        with self.lock, closing(connect(self.path)) as conn, immediate_transaction(conn):
            user_id = _owner(conn, create=True)
            receipt = conn.execute('SELECT user_id, kind, result_json FROM intake_receipts WHERE draft_id = ?', (draft_id,)).fetchone()
            if receipt:
                if receipt['user_id'] != user_id or receipt['kind'] != kind:
                    raise ValueError('Draft does not belong to this workspace or tool.')
                return json.loads(receipt['result_json'])
            draft = self.drafts.get(draft_id)
            if not draft or draft['kind'] != kind or draft['expires'] <= datetime.now(timezone.utc):
                raise ValueError('Draft is missing or expired. Create a new preview.')
            if draft['issues']:
                raise ValueError('Correct the preview issues before saving.')
            result = write(conn, user_id, draft['payload'])
            conn.execute('INSERT INTO intake_receipts(draft_id,user_id,kind,result_json) VALUES (?,?,?,?)',
                         (draft_id, user_id, kind, json.dumps(result)))
            return result

    def save_job_posting(self, args):
        result = self._save('postings', args, self._write_jobs)
        try:
            if len(result['postings']) == 1:
                index_single_posting(self.path, result['postings'][0]['job_version_id'])
            else:
                start_worker(self.path)
        except OSError:
            result['indexing_warning'] = 'Saved successfully. The indexing worker could not start; retry indexing later.'
        with closing(connect(self.path)) as conn:
            owner = _owner(conn)
            for job in result['postings']:
                job['indexing'] = queue_status(conn, owner, job['job_version_id'])
                job['indexing']['ready'] = len(job['criterion_ids']) - job['indexing']['pending'] - job['indexing']['failed']
        return result

    def save_career_history(self, args):
        result = self._save('career', args, self._write_career)
        try:
            if result['experience_ids']:
                start_worker(self.path)
        except OSError:
            result['indexing_warning'] = 'Saved successfully. The indexing worker could not start; retry indexing later.'
        with closing(connect(self.path)) as conn:
            ids = result['experience_ids']
            if ids:
                placeholders = ','.join('?' for _ in ids)
                row = conn.execute(
                    f'SELECT count(*), coalesce(sum(last_error IS NOT NULL), 0) FROM embedding_queue WHERE user_id=? AND experience_id IN ({placeholders})',
                    (_owner(conn), *ids),
                ).fetchone()
                result['indexing'] = {'ready': len(ids) - row[0], 'pending': row[0] - row[1], 'failed': row[1]}
            else:
                result['indexing'] = {'ready': 0, 'pending': 0, 'failed': 0}
        return result

    @staticmethod
    def _write_jobs(conn, user_id, postings):
        results = []
        for job in postings:
            replacement = job.get('replaces_job_version_id')
            if replacement:
                row = conn.execute('SELECT job_posting_id, version_no FROM job_posting_versions WHERE user_id=? AND id=?', (user_id, replacement)).fetchone()
                if not row or conn.execute('SELECT max(version_no) FROM job_posting_versions WHERE user_id=? AND job_posting_id=?', (user_id, row[0])).fetchone()[0] != row[1]:
                    raise ValueError('Job version is missing or has changed. Create a new preview.')
                posting_id, version_no = row[0], row[1] + 1
            else:
                posting_id = conn.execute('INSERT INTO job_postings(user_id) VALUES (?) RETURNING id', (user_id,)).fetchone()[0]
                version_no = 1
            source_id = conn.execute("INSERT INTO source_documents(user_id,kind,source_uri,content) VALUES (?,'job_posting',?,?) RETURNING id", (user_id, job.get('source_url'), job['text'])).fetchone()[0]
            org = organization(conn, user_id, job.get('organization'))
            version_id = conn.execute('INSERT INTO job_posting_versions(user_id,job_posting_id,version_no,source_document_id,extraction_revision,organization_id,title) VALUES (?,?,?,?,?,?,?) RETURNING id', (user_id, posting_id, version_no, source_id, 'assistant-reviewed-v1', org, job['title'])).fetchone()[0]
            criterion_ids = []
            for ordinal, criterion in enumerate(job['criteria']):
                issuer = organization(conn, user_id, criterion.get('credential_issuer'))
                criterion_ids.append(conn.execute('INSERT INTO job_criteria(user_id,job_posting_version_id,ordinal,kind,priority,content,min_experience_months,credential_kind,credential_key,credential_issuer_id,source_start,source_end) VALUES (?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id',
                    (user_id, version_id, ordinal, criterion['kind'], criterion['priority'], criterion['content'], criterion.get('min_experience_months'), criterion.get('credential_kind'), criterion.get('credential_key'), issuer, criterion['source_start'], criterion['source_end'])).fetchone()[0])
            results.append({'job_posting_id': posting_id, 'job_version_id': version_id, 'version_no': version_no, 'criterion_ids': criterion_ids})
        return {'postings': results}

    @staticmethod
    def _write_career(conn, user_id, career):
        source_id = conn.execute('INSERT INTO source_documents(user_id,kind,content) VALUES (?,?,?) RETURNING id', (user_id, career['source_kind'], career['text'])).fetchone()[0]
        positions, experiences, credentials = [], [], []
        for item in career.get('positions', []):
            org = organization(conn, user_id, item.get('organization'))
            positions.append(conn.execute('INSERT INTO positions(user_id,organization_id,title,summary,start_date,end_date,is_current) VALUES (?,?,?,?,?,?,?) RETURNING id', (user_id, org, item['title'], item.get('summary'), item.get('start_date'), item.get('end_date'), item.get('is_current'))).fetchone()[0])
        for item in career.get('experiences', []):
            position = positions[item['position_index']] if 'position_index' in item else item.get('position_id')
            experiences.append(write_confirmed_experience(conn, user_id, position, item, source_id))
        for item in career.get('credentials', []):
            issuer = organization(conn, user_id, item.get('issuer'))
            credentials.append(conn.execute('INSERT INTO credentials(user_id,issuer_organization_id,kind,name,credential_key,description,issued_on,expires_on,status,source_document_id,confirmed_at) VALUES (?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP) RETURNING id', (user_id, issuer, item['kind'], item['name'], item.get('credential_key'), item.get('description'), item.get('issued_on'), item.get('expires_on'), item.get('status'), source_id)).fetchone()[0])
        return {'source_document_id': source_id, 'position_ids': positions, 'experience_ids': experiences, 'credential_ids': credentials}
