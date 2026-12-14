"""Offline content policy checks with an isolated DuckDB and no live directory."""
import asyncio
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException, Request, UploadFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from src.db import database
from src.services import auth, crud, crud_files, iis_identity, loader


def request_for(username, domain='EXAMPLE'):
    request = Request({'type': 'http', 'query_string': b''})
    request.state.iis_account = (domain + '\\' + username, username)
    return request


class ContentAccessTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        db = folder / 'test.duckdb'
        with database.duckdb.connect(str(db)) as conn:
            conn.execute((ROOT / 'db/schema.sql').read_text(encoding='utf-8-sig'))
            conn.execute("INSERT INTO role(role) VALUES ('read_only'), ('admin')")
            for name, role in [('reader', 'read_only'), ('manager', 'admin')]:
                conn.execute("INSERT INTO auth(username,role_uuid) SELECT ?,uuid FROM role WHERE role=?",
                             [name, role])
        self.enterContext(patch.object(database, 'DB_PATH', db))
        self.enterContext(patch.object(crud_files, 'FILES_PATH', folder / 'files'))
        self.enterContext(patch.object(iis_identity, 'DOMAIN', 'EXAMPLE'))
        self.enterContext(patch.object(iis_identity, 'profile', return_value={}))
        for module in (database, auth, crud):
            self.enterContext(patch.object(module, 'IIS_MODE', True))

    def test_implicit_editor_and_legacy_reader(self):
        for username in ('visitor', 'reader'):
            request = request_for(username)
            profile = auth.get_user_full_info(request)
            self.assertEqual(profile['roles'], ['editor'])
            self.assertTrue(profile['can_edit_content'])
            self.assertFalse(profile['is_admin'])
            self.assertFalse(profile['is_read_only'])
            loader.get_screen_data('home', username)
            for resource in ('auth', 'role', 'visits'):
                for action in ('get', 'post', 'patch', 'delete'):
                    with self.assertRaises(HTTPException) as ctx:
                        crud.authorize(request, action, resource)
                    self.assertEqual(ctx.exception.status_code, 403)
        with patch.object(auth, 'IIS_MODE', False):
            self.assertEqual(auth.roles_for('visitor'), [])
            self.assertEqual(auth.roles_for('reader'), ['read_only'])

    def test_content_lifecycle(self):
        editor = request_for('visitor')
        uid = crud.create_record('updates', {'title': 'first', 'username': 'manager'}, editor)['uuid']
        crud.update_record('updates', uid, {'title': 'second'}, editor)
        item, = crud.get_records('updates', editor)
        self.assertEqual((item['title'], item['username']), ('second', 'visitor'))
        with self.assertRaises(HTTPException) as ctx:
            crud.delete_record('updates', uid, editor)
        self.assertEqual(ctx.exception.status_code, 403)
        manager = request_for('manager')
        self.assertTrue(auth.get_user_full_info(manager)['is_admin'])
        for table in ('auth', 'role'):
            self.assertTrue(crud.get_records(table, manager))
        crud.delete_record('updates', uid, manager)
        self.assertFalse(crud.get_records('updates', editor))

    def test_upload_and_fetch(self):
        editor = request_for('reader')
        file = UploadFile(io.BytesIO(b'sample'), filename='example.txt')
        result = asyncio.run(crud_files.upload_file(
            editor, file, '{}', None, None, None
        ))
        stored = crud_files.FILES_PATH / result['file_path']
        self.assertEqual(stored.read_bytes(), b'sample')
        self.assertNotEqual(stored.name, file.filename)
        response = crud_files.get_file(str(result['uuid']), request_for('visitor'))
        self.assertEqual(Path(response.path), stored)

    def test_windows_identity_required(self):
        for req, status in [(Request({'type': 'http'}), 401), (request_for('manager', 'OTHER'), 403)]:
            with self.assertRaises(HTTPException) as ctx:
                auth.current_username(req)
            self.assertEqual(ctx.exception.status_code, status)


if __name__ == '__main__':
    unittest.main()
