import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from resumx.intake import IntakeService
from resumx.migrate import connect


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'test.sqlite3'
        self.service = IntakeService(self.path)
        worker = patch('resumx.intake.start_worker')
        worker.start()
        self.addCleanup(worker.stop)
        single = patch('resumx.intake.index_single_posting')
        single.start()
        self.addCleanup(single.stop)

    def job(self, text='Use Python', **extra):
        return {'text': text, 'title': 'Analyst', 'criteria': [
            {'kind': 'requirement', 'content': text, 'source_quote': text}], **extra}

    def save_job(self, jobs):
        preview = self.service.preview_job_posting({'postings': jobs})
        self.assertTrue(preview['valid'], preview['issues'])
        args = {'draft_id': preview['draft_id'], 'confirmed': True}
        return args, self.service.save_job_posting(args)

    def test_batch_retry_and_stale_revision(self):
        args, first = self.save_job([self.job(), self.job('Use SQL')])
        again = self.service.save_job_posting(args)
        self.assertEqual(first, again)
        version_id = first['postings'][0]['job_version_id']
        revised = self.job('Use Python and SQL', replaces_job_version_id=version_id)
        _, result = self.save_job([revised])
        self.assertEqual(result['postings'][0]['version_no'], 2)
        preview = self.service.preview_job_posting({'postings': [revised]})
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.service.save_job_posting({'draft_id': preview['draft_id'], 'confirmed': True})
        with closing_connection(self.path) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM job_posting_versions').fetchone()[0], 3)
            self.assertEqual(conn.execute('SELECT count(*) FROM source_documents').fetchone()[0], 3)

    def test_repeated_quote_and_career_source(self):
        preview = self.service.preview_job_posting({'postings': [self.job('SQL SQL') | {
            'criteria': [{'kind': 'requirement', 'content': 'SQL', 'source_quote': 'SQL'}]}]})
        self.assertFalse(preview['valid'])
        with self.assertRaisesRegex(ValueError, 'issues'):
            self.service.save_job_posting({'draft_id': preview['draft_id'], 'confirmed': True})
        text = 'Analyst at Example. Built data reports.'
        preview = self.service.preview_career_history({'source_kind': 'resume', 'text': text,
            'positions': [{'title': 'Analyst', 'organization': 'Example', 'source_quote': 'Analyst at Example'}],
            'experiences': [{'kind': 'achievement', 'content': 'Built data reports.',
                             'source_quote': 'Built data reports.', 'position_index': 0}]})
        self.assertTrue(preview['valid'])
        result = self.service.save_career_history({'draft_id': preview['draft_id'], 'confirmed': True})
        with closing_connection(self.path) as conn:
            row = conn.execute('SELECT source_document_id, source_start, source_end, confirmed_at, position_id FROM experience_items').fetchone()
            self.assertEqual(row[0], result['source_document_id'])
            self.assertEqual(text[row[1]:row[2]], 'Built data reports.')
            self.assertTrue(row[3])
            self.assertEqual(row[4], result['position_ids'][0])

    def test_index_counts_cover_only_saved_records_and_refresh_on_retry(self):
        _, job = self.save_job([self.job()])
        self.assertEqual(job['postings'][0]['indexing'], {'ready': 0, 'pending': 1, 'failed': 0})
        preview = self.service.preview_career_history({
            'source_kind': 'notes', 'text': 'Built a dashboard',
            'experiences': [{'kind': 'project', 'content': 'Built a dashboard', 'source_quote': 'Built a dashboard'}],
        })
        args = {'draft_id': preview['draft_id'], 'confirmed': True}
        saved = self.service.save_career_history(args)
        self.assertEqual(saved['indexing'], {'ready': 0, 'pending': 1, 'failed': 0})
        with closing_connection(self.path) as conn:
            conn.execute('UPDATE embedding_queue SET last_error = ? WHERE experience_id = ?',
                         ('model unavailable', saved['experience_ids'][0]))
            conn.commit()
        retried = self.service.save_career_history(args)
        self.assertEqual(retried['indexing'], {'ready': 0, 'pending': 0, 'failed': 1})


def closing_connection(path):
    from contextlib import closing
    return closing(connect(path))
