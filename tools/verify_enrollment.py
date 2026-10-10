"""HTTP/service transaction tests; SQL routine behavior requires MySQL runner."""
import sys
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.exc import SQLAlchemyError
from app.extensions import db
from app.models import Enrollment, CourseOffering
from app.blueprints import enrollment_bp as routes
from app.services import enrollment_service as service
from verify_access import application, login_client
from verify_statistics import seed


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.session = MagicMock()
        self.session.execute.return_value.fetchone.return_value = ('选课成功',)
        self.stub = patch.object(service, 'db', SimpleNamespace(session=self.session))
        self.stub.start()

    def tearDown(self):
        self.stub.stop()

    def test_success_commits_once_after_result(self):
        self.assertEqual(service.enroll_student('S0', 1), (True, '选课成功'))
        self.session.commit.assert_called_once()
        self.session.rollback.assert_not_called()
        statements = [str(c.args[0]) for c in self.session.execute.call_args_list]
        self.assertEqual(statements, ['SET @result = NULL',
                         'CALL proc_EnrollStudent(:sid, :oid, @result)', 'SELECT @result'])
        self.assertEqual(self.session.execute.call_args_list[1].args[1], {'sid': 'S0', 'oid': 1})

    def test_business_rejection_rolls_back(self):
        for message in ('错误：课程容量已满', '错误：与已有课程时间冲突',
                        '错误：已选过该课程，不可重复选课'):
            self.session.reset_mock()
            self.session.execute.return_value.fetchone.return_value = (message,)
            self.assertFalse(service.enroll_student('S0', 1)[0])
            self.session.rollback.assert_called_once()
            self.session.commit.assert_not_called()

    def test_null_out_parameter_is_failure(self):
        self.session.execute.return_value.fetchone.return_value = (None,)
        self.assertFalse(service.enroll_student('S0', 1)[0])
        self.session.rollback.assert_called_once()

    def test_sql_errors_rollback_at_every_stage(self):
        for stage in range(3):
            self.session.reset_mock()
            responses = [MagicMock() for _ in range(3)]
            responses[stage] = SQLAlchemyError('isolated test failure')
            self.session.execute.side_effect = responses
            self.assertFalse(service.enroll_student('S0', 1)[0])
            self.session.rollback.assert_called_once()
            self.session.commit.assert_not_called()

    def test_commit_failure_rolls_back(self):
        self.session.commit.side_effect = SQLAlchemyError('isolated commit failure')
        self.assertFalse(service.enroll_student('S0', 1)[0])
        self.session.rollback.assert_called_once()

    def test_drop_uses_owner_and_record_id(self):
        self.session.execute.return_value.fetchone.return_value = ('退课成功',)
        self.assertEqual(service.drop_student_enrollment('S0', 8), (True, '退课成功'))
        call = self.session.execute.call_args_list[1]
        self.assertEqual(str(call.args[0]), 'CALL proc_DropEnrollment(:sid, :eid, @result)')
        self.assertEqual(call.args[1], {'sid': 'S0', 'eid': 8})
        self.session.commit.assert_called_once()

    def test_unauthorized_drop_rolls_back(self):
        self.session.execute.return_value.fetchone.return_value = ('错误：选课记录不存在或无权操作',)
        self.assertFalse(service.drop_student_enrollment('S0', 8)[0])
        self.session.rollback.assert_called_once()
        self.session.commit.assert_not_called()


class RouteTests(unittest.TestCase):
    def setUp(self):
        from app.models import User
        self.app = application()
        self.app.register_blueprint(routes.enrollment_bp, url_prefix='/enrollment')
        self.context = self.app.app_context()
        self.context.push()
        seed()
        db.session.add(User(user_id=1, username='student', password='unused', role='student', related_id='S0'))
        db.session.commit()
        self.client = login_client(self.app, 1)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def test_reselection_has_no_route_side_effect(self):
        old = db.session.get(Enrollment, 1)
        old.status = '退课'
        db.session.get(CourseOffering, 1).cur_students = 60
        db.session.commit()
        with patch.object(routes, 'enroll_student', return_value=(False, '课程名额已满')) as enroll:
            self.assertEqual(self.client.post('/enrollment/enroll', data={'offering_id': '1'}).status_code, 302)
            enroll.assert_called_once_with('S0', 1)
        self.assertEqual(db.session.get(Enrollment, 1).status, '退课')
        self.assertEqual(db.session.get(CourseOffering, 1).cur_students, 60)

    def test_invalid_input_never_calls_mutation(self):
        with patch.object(routes, 'enroll_student') as enroll:
            for data in ({}, {'offering_id': 'bad'}, {'offering_id': '0'}, {'offering_id': '-1'}):
                self.assertEqual(self.client.post('/enrollment/enroll', data=data).status_code, 302)
            enroll.assert_not_called()

    def test_drop_delegates_to_transaction_with_session_owner(self):
        with patch.object(routes, 'drop_student_enrollment', return_value=(True, '退课成功')) as drop:
            self.assertEqual(self.client.post('/enrollment/2/drop', data={'student_id': 'S1'}).status_code, 302)
            drop.assert_called_once_with('S0', 2)

    def test_migration_and_fresh_install_match(self):
        root = Path(__file__).resolve().parents[1]
        migration = (root / 'sql/07_enrollment_consistency.sql').read_text(encoding='utf-8')
        definitions = migration[migration.index('DELIMITER //'):].strip()
        self.assertIn(definitions, (root / 'sql/02_procedures.sql').read_text(encoding='utf-8'))


if __name__ == '__main__':
    suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(c)
                               for c in (ServiceTests, RouteTests)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(not result.wasSuccessful())
