import struct
import tempfile
from contextlib import closing
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

from resumx.__main__ import process_pending
from resumx.mcp_app import create_server
from resumx.migrate import connect


class RealMcpFlowTests(IsolatedAsyncioTestCase):
    async def test_browser_handoff_opens_an_unsaved_and_editable_review(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'resumx.sqlite3'
            async with create_connected_server_and_client_session(create_server(path)) as client:
                posting = {
                    'text': 'Use SQL to analyze data. Python is required. R is preferred.',
                    'title': 'Data analyst',
                    'source_url': 'https://example.com/jobs/analyst',
                    'criteria': [
                        {'kind': 'requirement', 'content': 'Use SQL', 'source_quote': 'Use SQL'},
                        {
                            'kind': 'requirement', 'content': 'Use Python', 'source_quote': 'Python is required.',
                            'priority': 'required',
                        },
                        {
                            'kind': 'requirement', 'content': 'Use R', 'source_quote': 'R is preferred.',
                            'priority': 'preferred',
                        },
                    ],
                }
                priorities = ['unspecified', 'required', 'preferred']
                invalid = await client.call_tool('review_imported_job_description', {
                    'posting': posting | {'source_url': 'file:///posting.txt'},
                })
                self.assertTrue(invalid.isError)
                invalid_quote = await client.call_tool('review_imported_job_description', {
                    'posting': posting | {'criteria': [{
                        'kind': 'requirement', 'content': 'Use R', 'source_quote': 'Use R',
                    }]},
                })
                self.assertFalse(invalid_quote.isError)
                self.assertTrue(invalid_quote.structuredContent['issues'])

                review = await client.call_tool('review_imported_job_description', {'posting': posting})
                self.assertFalse(review.isError, review.content)
                expected = posting | {'criteria': [
                    posting['criteria'][0] | {'priority': 'unspecified'}, *posting['criteria'][1:],
                ]}
                self.assertEqual(review.structuredContent, {'imported_job': expected, 'issues': []})
                self.assertFalse(path.exists())

                edited = review.structuredContent['imported_job'] | {'title': 'Analyst'}
                preview = await client.call_tool('preview_job_posting', {'postings': [edited]})
                self.assertTrue(preview.structuredContent['valid'])
                self.assertEqual(
                    [item['priority'] for item in preview.structuredContent['postings'][0]['criteria']], priorities,
                )
                saved = await client.call_tool('get_editor_data', {})
                self.assertEqual(saved.structuredContent['jobs'], [])

                with patch('resumx.intake.index_single_posting'):
                    result = await client.call_tool('save_job_posting', {
                        'draft_id': preview.structuredContent['draft_id'], 'confirmed': True,
                    })
                self.assertFalse(result.isError, result.content)
                saved = await client.call_tool('get_editor_data', {})
                job, = saved.structuredContent['jobs']
                self.assertEqual(job['title'], 'Analyst')
                self.assertEqual(job['source_url'], posting['source_url'])
                self.assertEqual(job['source_text'], posting['text'])
                self.assertEqual([item['priority'] for item in job['criteria']], priorities)

                with patch('resumx.editor.index_single_posting'):
                    updated = await client.call_tool('save_editor_item', {
                        'kind': 'job', 'item': job | {'title': 'Senior Analyst'},
                    })
                self.assertFalse(updated.isError, updated.content)
                old = await client.call_tool('get_job_version', {'job_version_id': job['id']})
                self.assertFalse(old.isError, old.content)
                self.assertEqual(old.structuredContent['item']['title'], 'Analyst')
                self.assertEqual([item['version_no'] for item in old.structuredContent['item']['versions']], [2, 1])

                with closing(connect(path)) as conn, conn:
                    conn.execute('INSERT INTO users(id) VALUES (2)')
                # Bind the reader to a different owner than the saved posting.
                with patch('resumx.editor._owner', return_value=2):
                    foreign = await client.call_tool('get_job_version', {'job_version_id': job['id']})
                    missing = await client.call_tool('get_job_version', {'job_version_id': 999})
                self.assertTrue(foreign.isError)
                self.assertTrue(missing.isError)
                self.assertEqual(foreign.content[0].text, missing.content[0].text)

    async def test_review_save_match_and_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'resumx.sqlite3'
            with patch('resumx.intake.index_single_posting'), patch('resumx.intake.start_worker'):
                async with create_connected_server_and_client_session(create_server(path)) as client:
                    criterion = 'Analyze data with SQL.'
                    preview = await client.call_tool('preview_job_posting', {'postings': [{
                        'text': criterion, 'title': 'Analyst', 'criteria': [{
                            'kind': 'requirement', 'content': criterion, 'source_quote': criterion,
                        }],
                    }]})
                    self.assertFalse(preview.isError, preview.content)
                    self.assertEqual(preview.structuredContent['postings'][0]['criteria'][0]['priority'], 'unspecified')
                    saved_job = await client.call_tool('save_job_posting', {
                        'draft_id': preview.structuredContent['draft_id'], 'confirmed': True,
                    })
                    self.assertFalse(saved_job.isError, saved_job.content)
                    version_id = saved_job.structuredContent['postings'][0]['job_version_id']
                    career = await client.call_tool('preview_career_history', {
                        'source_kind': 'notes', 'text': criterion,
                        'experiences': [{'kind': 'achievement', 'content': criterion, 'source_quote': criterion}],
                    })
                    self.assertFalse(career.isError, career.content)
                    saved_career = await client.call_tool('save_career_history', {
                        'draft_id': career.structuredContent['draft_id'], 'confirmed': True,
                    })
                    self.assertFalse(saved_career.isError, saved_career.content)
                    vector = struct.pack('<768f', 1.0, *([0.0] * 767))
                    with patch('resumx.__main__.model_revision', return_value='c21dd30c1e38444d3b4faa091407b6fa97221447b4965d74931d43d7f09bbbfd'), patch('resumx.__main__.embed', return_value=vector):
                        process_pending(path)
                    match = await client.call_tool('run_job_match', {'job_version_id': version_id})
                    self.assertFalse(match.isError, match.content)
                    self.assertEqual(match.structuredContent['criteria'][0]['status'], 'supported')
                    reopened = await client.call_tool('get_match_report', {'match_run_id': match.structuredContent['match_run_id']})
                    self.assertFalse(reopened.isError, reopened.content)
                    self.assertEqual(reopened.structuredContent, match.structuredContent)
                    editor = await client.call_tool('open_resumx_editor', {})
                    self.assertFalse(editor.isError, editor.content)
                    experience = editor.structuredContent['experiences'][0]
                    experience['content'] = 'Analyzed sales data using SQL.'
                    with patch('resumx.editor.start_worker'):
                        updated = await client.call_tool('save_editor_item', {'kind': 'experience', 'item': experience})
                    self.assertFalse(updated.isError, updated.content)
                    self.assertEqual(updated.structuredContent['item']['content'], 'Analyzed sales data using SQL.')
                    old_report = await client.call_tool('get_match_report', {'match_run_id': match.structuredContent['match_run_id']})
                    self.assertEqual(old_report.structuredContent, match.structuredContent)
