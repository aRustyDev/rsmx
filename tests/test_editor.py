import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from resumx.editor import get_editor_data, get_job_version, save_editor_item
from resumx.intake import IntakeService
from resumx.migrate import connect


class EditorTests(TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'db.sqlite3'
        self.intake = IntakeService(self.path)
        for name in ('resumx.intake.index_single_posting', 'resumx.intake.start_worker',
                     'resumx.editor.index_single_posting', 'resumx.editor.start_worker'):
            worker_patch = patch(name)
            worker_patch.start()
            self.addCleanup(worker_patch.stop)

    def add_job(self):
        preview = self.intake.preview_job_posting({'postings': [{
            'text': 'Build pipelines', 'title': 'Engineer', 'organization': 'Acme',
            'criteria': [{'kind': 'requirement', 'content': 'Build pipelines', 'source_quote': 'Build pipelines'}],
        }]})
        return self.intake.save_job_posting({'draft_id': preview['draft_id'], 'confirmed': True})['postings'][0]

    def add_experience(self):
        preview = self.intake.preview_career_history({
            'source_kind': 'notes', 'text': 'Built a pipeline',
            'experiences': [{'kind': 'project', 'content': 'Built a pipeline', 'source_quote': 'Built a pipeline'}],
        })
        return self.intake.save_career_history({'draft_id': preview['draft_id'], 'confirmed': True})

    def test_job_edit_versions_and_preserves_hidden_fields_and_provenance(self):
        job = self.add_job()
        with connect(self.path) as conn:
            conn.execute('UPDATE job_posting_versions SET work_arrangement=?,compensation_text=? WHERE id=?', ('remote', 'Salary', job['job_version_id']))
            conn.execute('INSERT INTO job_locations(user_id,job_posting_version_id,ordinal,purpose,label) VALUES (1,?,0,?,?)', (job['job_version_id'], 'worksite', 'Remote'))
            conn.execute('INSERT INTO job_sections(user_id,job_posting_version_id,ordinal,scope,content) VALUES (1,?,0,?,?)', (job['job_version_id'], 'about_role', 'Original section'))
        draft = get_editor_data(self.path)['jobs'][0]
        stale = dict(draft)
        draft['title'] = 'Senior Engineer'
        draft['criteria'][0]['content'] = 'Build reliable pipelines'
        draft['criteria'].append({'id': None, 'kind': 'responsibility', 'priority': 'unspecified', 'content': 'Mentor staff'})
        result = save_editor_item(self.path, 'job', draft)['item']
        self.assertNotEqual(result['id'], job['job_version_id'])
        self.assertEqual(result['source_text'], 'Build pipelines')
        self.assertEqual(result['versions'], [
            {'id': result['id'], 'version_no': 2},
            {'id': job['job_version_id'], 'version_no': 1},
        ])
        previous = get_job_version(self.path, job['job_version_id'])['item']
        self.assertEqual(previous['job_posting_id'], result['job_posting_id'])
        self.assertEqual(previous['versions'], result['versions'])
        self.assertEqual(previous['title'], 'Engineer')
        self.assertEqual([c['content'] for c in previous['criteria']], ['Build pipelines'])
        self.assertEqual([entry['id'] for entry in get_editor_data(self.path)['jobs']], [result['id']])
        self.assertEqual(result['criteria'][0]['source_start'], 0)
        self.assertIsNone(result['criteria'][1]['source_start'])
        with connect(self.path) as conn:
            self.assertEqual(tuple(conn.execute('SELECT work_arrangement,compensation_text FROM job_posting_versions WHERE id=?', (result['id'],)).fetchone()), ('remote', 'Salary'))
            self.assertEqual(conn.execute('SELECT count(*) FROM job_locations WHERE job_posting_version_id=?', (result['id'],)).fetchone()[0], 1)
            self.assertEqual(conn.execute('SELECT count(*) FROM job_sections WHERE job_posting_version_id=?', (result['id'],)).fetchone()[0], 1)
            self.assertEqual(conn.execute('SELECT content FROM job_criteria WHERE id=?', (job['criterion_ids'][0],)).fetchone()[0], 'Build pipelines')
        with self.assertRaises(LookupError):
            save_editor_item(self.path, 'job', stale)
        result['criteria'].pop(0)
        third = save_editor_item(self.path, 'job', result)['item']
        self.assertEqual([c['content'] for c in third['criteria']], ['Mentor staff'])

    def test_experience_edits_preserve_source_and_detect_conflicts(self):
        created = self.add_experience()
        draft = get_editor_data(self.path)['experiences'][0]
        stale = dict(draft)
        draft['content'] = 'Built two pipelines'
        result = save_editor_item(self.path, 'experience', draft)['item']
        self.assertEqual(result['source_text'], 'Built a pipeline')
        self.assertEqual((result['source_start'], result['source_end']), (0, 16))
        self.assertEqual(result['id'], created['experience_ids'][0])
        with self.assertRaises(ValueError):
            save_editor_item(self.path, 'experience', stale)
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM embedding_queue WHERE experience_id=?', (result['id'],)).fetchone()[0], 1)

    def test_legacy_experience_without_source_and_empty_workspace(self):
        self.assertEqual(get_editor_data(self.path)['jobs'], [])
        with connect(self.path) as conn:
            conn.execute('INSERT INTO users DEFAULT VALUES')
            conn.execute("INSERT INTO experience_items(user_id,kind,content) VALUES (1,'activity','Original')")
        draft = get_editor_data(self.path)['experiences'][0]
        self.assertIsNone(draft['source_text'])
        draft['content'] = 'Updated'
        self.assertEqual(save_editor_item(self.path, 'experience', draft)['item']['content'], 'Updated')

    def test_worker_start_failure_reports_successful_save(self):
        self.add_experience()
        draft = get_editor_data(self.path)['experiences'][0]
        draft['content'] = 'Updated despite worker error'
        with patch('resumx.editor.start_worker', side_effect=OSError('cannot start')):
            result = save_editor_item(self.path, 'experience', draft)
        self.assertIn('indexing_warning', result)
        self.assertEqual(get_editor_data(self.path)['experiences'][0]['content'], draft['content'])

    def test_creation_reports_worker_failure_after_commit(self):
        job_preview = self.intake.preview_job_posting({'postings': [{
            'text': 'Build pipelines', 'title': 'Engineer',
            'criteria': [{'kind': 'requirement', 'content': 'Build pipelines', 'source_quote': 'Build pipelines'}],
        }]})
        with patch('resumx.intake.index_single_posting', side_effect=OSError('cannot start')):
            job = self.intake.save_job_posting({'draft_id': job_preview['draft_id'], 'confirmed': True})
        self.assertIn('indexing_warning', job)
        career_preview = self.intake.preview_career_history({'source_kind': 'notes', 'text': 'Built pipelines',
            'experiences': [{'kind': 'project', 'content': 'Built pipelines', 'source_quote': 'Built pipelines'}]})
        with patch('resumx.intake.start_worker', side_effect=OSError('cannot start')):
            career = self.intake.save_career_history({'draft_id': career_preview['draft_id'], 'confirmed': True})
        self.assertIn('indexing_warning', career)
        data = get_editor_data(self.path)
        self.assertEqual(len(data['jobs']), 1)
        self.assertEqual(len(data['experiences']), 1)
