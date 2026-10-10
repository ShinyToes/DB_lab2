"""Isolated authorization regressions, including tracked vulnerable baseline."""
import ast
from datetime import datetime
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flask import Flask, g
from flask_login import LoginManager, login_required
from app.extensions import db
from app.models import User, File
from app.blueprints import file_bp as files, grade_bp as grades
from verify_statistics import seed


def application():
    app = Flask(__name__)
    app.config.update(TESTING=True, SECRET_KEY='offline', SQLALCHEMY_DATABASE_URI='sqlite:///:memory:')
    db.init_app(app)
    login = LoginManager(app)
    login.user_loader(lambda key: db.session.get(User, int(key)))
    # Tests retain an app context for the in-memory DB; clear Flask-Login's
    # app-context cache so switching clients reflects each request's session.
    @app.before_request
    def reset_test_login_cache():
        g.pop('_login_user', None)
    app.register_blueprint(files.file_bp, url_prefix='/files')
    app.register_blueprint(grades.grade_bp, url_prefix='/grades')
    return app


def login_client(app, uid):
    client = app.test_client()
    with client.session_transaction() as session:
        session['_user_id'] = str(uid)
        session['_fresh'] = True
    return client


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.app = application()
        self.context = self.app.app_context()
        self.context.push()
        seed()
        roles = [('student', 'S0'), ('student', 'S1'), ('admin', None),
                 ('counselor', None), ('teacher', '1'), ('unknown', None)]
        for uid, (role, related) in enumerate(roles, 1):
            db.session.add(User(user_id=uid, username=f'U{uid}', password='unused',
                                role=role, related_id=related))
        db.session.add(File(file_id=1, file_name='private.txt', file_type='document',
                            file_path='uploads/student/S0/private.txt',
                            related_table='student', related_id='S0', file_size=4))
        db.session.commit()
        self.clients = {uid: login_client(self.app, uid) for uid in range(1, 7)}

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def test_other_student_cannot_read_list_or_download(self):
        with patch.object(files, 'send_from_directory') as send:
            for url in ('/files/list/student/S0', '/files/1/download'):
                self.assertEqual(self.clients[2].get(url).status_code, 403)
            send.assert_not_called()

    def test_students_cannot_write_any_attachment(self):
        with patch.object(files, 'save_uploaded_file') as save, patch.object(files, 'delete_file_record') as delete:
            for uid in (1, 2):
                self.assertEqual(self.clients[uid].post('/files/upload/student/S0',
                    data={'file': (io.BytesIO(b'test'), 'a.txt')}).status_code, 403)
                self.assertEqual(self.clients[uid].post('/files/1/delete').status_code, 403)
            save.assert_not_called()
            delete.assert_not_called()
            self.assertIsNotNone(db.session.get(File, 1))

    def test_allowed_reads(self):
        for uid in (1, 3, 4):
            self.assertEqual(self.clients[uid].get('/files/list/student/S0').get_json()[0]['file_id'], 1)
            with patch.object(files.os.path, 'isfile', return_value=True), \
                 patch.object(files, 'send_from_directory', return_value='file-content'):
                self.assertEqual(self.clients[uid].get('/files/1/download').data, b'file-content')

    def test_other_roles_denied(self):
        for uid in (5, 6):
            for url in ('/files/list/student/S0', '/files/1/download',
                        '/grades/my?student_id=S0', '/grades/transcript?student_id=S0'):
                self.assertEqual(self.clients[uid].get(url).status_code, 403)
        self.assertEqual(self.clients[4].post('/files/1/delete').status_code, 403)

    def test_admin_writes_are_allowed(self):
        record = db.session.get(File, 1)
        with patch.object(files, 'save_uploaded_file', return_value=record) as save:
            response = self.clients[3].post('/files/upload/student/S0',
                data={'file': (io.BytesIO(b'test'), 'a.txt')},
                headers={'X-Requested-With': 'XMLHttpRequest'})
            self.assertEqual(response.status_code, 200)
            save.assert_called_once()
        with patch.object(files, 'delete_file_record', return_value=True) as delete:
            self.assertEqual(self.clients[3].post('/files/1/delete',
                headers={'X-Requested-With': 'XMLHttpRequest'}).status_code, 200)
            delete.assert_called_once_with(1)

    def test_invalid_targets_fail_before_writing(self):
        with patch.object(files, 'save_uploaded_file') as save:
            for url in ('/files/upload/unknown/S0', '/files/upload/student/missing',
                        '/files/upload/course/not-an-integer'):
                self.assertEqual(self.clients[3].post(url).status_code, 404)
            save.assert_not_called()

    def test_grade_query_uses_own_student_id(self):
        # Real routes and ORM; only MySQL routines/template rendering are isolated.
        with patch.object(grades, 'get_student_gpa', return_value=0) as gpa, \
             patch.object(grades, 'get_completed_credits', return_value=0), \
             patch.object(grades, 'get_class_ranking', return_value=None), \
             patch.object(grades, 'render_template', return_value='ok'):
            for url in ('/grades/my?student_id=S1', '/grades/transcript?student_id=S1'):
                self.assertEqual(self.clients[1].get(url).status_code, 200)
                self.assertEqual(gpa.call_args.args, ('S0',))
            for uid in (3, 4):
                self.assertEqual(self.clients[uid].get('/grades/my?student_id=S1').status_code, 200)
                self.assertEqual(gpa.call_args.args, ('S1',))

    def test_unauthenticated_requests_denied(self):
        client = self.app.test_client()
        for url in ('/files/list/student/S0', '/files/1/download', '/grades/my', '/grades/transcript'):
            self.assertEqual(client.get(url).status_code, 401)

    def test_tracked_baseline_reproduces_cross_student_access(self):
        root = Path(__file__).resolve().parents[1]
        baseline_ref = (root / 'tools/baseline_ref.txt').read_text(encoding='utf-8').strip()
        source = subprocess.check_output(['git', 'show', baseline_ref + ':app/blueprints/file_bp.py'], cwd=root).decode('utf-8-sig')
        ns = vars(files).copy()
        nodes = []
        for node in ast.parse(source).body:
            if isinstance(node, ast.FunctionDef) and node.name in ('list_files', 'delete_file'):
                node.decorator_list = []
                nodes.append(node)
        exec(compile(ast.Module(body=nodes, type_ignores=[]), '<tracked-baseline>', 'exec'), ns)
        for name in ('list_files', 'delete_file'):
            self.app.view_functions['file.' + name] = login_required(ns[name])
        self.assertEqual(self.clients[2].get('/files/list/student/S0').status_code, 200)
        # Substitute the destructive function: prove invocation without deleting data.
        with patch.object(files, 'delete_file_record', return_value=True) as delete:
            ns['delete_file_record'] = delete
            self.assertEqual(self.clients[2].post('/files/1/delete',
                headers={'X-Requested-With': 'XMLHttpRequest'}).status_code, 200)
            delete.assert_called_once_with(1)
        self.assertIsNotNone(db.session.get(File, 1))


if __name__ == '__main__':
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AccessTests))
    sys.exit(not result.wasSuccessful())
