"""Offline regressions and SQL-count benchmark; never opens the configured DB.

Run from project root with its dependencies on PYTHONPATH:
    python tools/verify_statistics.py --report docs/statistics-benchmark.json
"""

import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flask import Flask
from flask_login import LoginManager
from sqlalchemy import event, insert
from sqlalchemy.dialects import mysql

from app.extensions import db
from app.models import College, Major, Class, Student, Teacher, Course, CourseOffering, Enrollment, Grade
from app.blueprints import statistics_bp as statistics


def make_app():
    app = Flask(__name__)
    app.config.update(TESTING=True, SECRET_KEY='offline-test-only', LOGIN_DISABLED=True,
                      SQLALCHEMY_DATABASE_URI='sqlite:///:memory:')
    db.init_app(app)
    login = LoginManager(app)
    login.user_loader(lambda _: None)
    app.register_blueprint(statistics.statistics_bp, url_prefix='/statistics')
    return app


def seed(majors=3, courses=6, students=3, grades_per_student=3, edge_cases=False):
    db.create_all()
    db.session.add(College(college_id=1, college_code='C', college_name='College'))
    db.session.add(Teacher(teacher_id=1, name='Teacher'))
    db.session.add_all([Major(major_id=i, major_code=f'M{i}', major_name=f'Major{i:03}',
                             degree_type='Bachelor', college_id=1)
                        for i in range(1, majors + 1)])
    db.session.add(Class(class_id=1, class_name='Class', grade=2023, major_id=1))
    db.session.flush()
    db.session.execute(insert(Student), [dict(student_id=f'S{i}', name=f'Student{i}', gender='男',
        enrollment_year=2023, education_level='本科', major_id=1 + i % max(1, majors - 1), class_id=1)
        for i in range(students)])
    db.session.execute(insert(Course), [dict(course_id=i, course_code=f'C{i}', course_name=f'Course{i:03}',
        credits=2, hours=32, course_type='必修') for i in range(1, courses + 1)])
    db.session.execute(insert(CourseOffering), [dict(offering_id=i, course_id=i, teacher_id=1,
        academic_year='2026-2027', semester='第一学期') for i in range(1, courses + 1)])
    enrollment_rows, grade_rows = [], []
    for i in range(students):
        for j in range(grades_per_student):
            eid = len(enrollment_rows) + 1
            enrollment_rows.append(dict(enrollment_id=eid, student_id=f'S{i}',
                offering_id=1 + (i * grades_per_student + j) % courses))
            grade_rows.append(dict(grade_id=eid, enrollment_id=eid,
                                   total_score=60 + (eid % 41)))
    if edge_cases:
        # Two offerings of Course001; empty Course003 preserves a gap in x.
        db.session.add(CourseOffering(offering_id=7, course_id=1, teacher_id=1,
            academic_year='2026-2027', semester='第二学期'))
        enrollment_rows = [dict(enrollment_id=i + 1, student_id='S0', offering_id=offering)
                           for i, offering in enumerate([1, 7, 1, 2, 4, 5, 5, 6])]
        grade_rows = [dict(grade_id=i + 1, enrollment_id=i + 1, total_score=score)
                      for i, score in enumerate([0, 80, None, None, 0, 70, 90, 100])]
    db.session.execute(insert(Enrollment), enrollment_rows)
    db.session.execute(insert(Grade), grade_rows)
    db.session.commit()


def measure(call):
    statements = []
    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)
    event.listen(db.engine, 'before_cursor_execute', capture)
    try:
        result = call()
    finally:
        event.remove(db.engine, 'before_cursor_execute', capture)
    return result, statements


def response(app, endpoint):
    result = app.test_client().get('/statistics/api/' + endpoint)
    if result.status_code != 200:
        raise AssertionError(f'{endpoint}: HTTP {result.status_code}')
    return result.get_json()


def baseline_functions():
    """Extract unmodified functions from the tracked HEAD, not a rewritten baseline."""
    baseline_ref = (ROOT / 'tools/baseline_ref.txt').read_text(encoding='utf-8').strip()
    original = subprocess.check_output(['git', 'show', baseline_ref + ':app/blueprints/statistics_bp.py'],
                                       cwd=ROOT).decode('utf-8-sig')
    namespace = vars(statistics).copy()
    nodes = []
    for node in ast.parse(original).body:
        if isinstance(node, ast.FunctionDef) and node.name in ('api_major_stats', 'api_scatter'):
            node.decorator_list = []
            nodes.append(node)
    if len(nodes) != 2:
        raise AssertionError('Tracked baseline must contain both functions')
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<tracked-baseline>', 'exec'), namespace)
    return namespace, hashlib.sha256(original.encode()).hexdigest()


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.context = self.app.app_context()
        self.context.push()
        seed(edge_cases=True)

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def test_major_counts_include_empty_major(self):
        data, sql = measure(lambda: response(self.app, 'major-stats'))
        self.assertEqual(data, {'labels': ['Major001', 'Major002', 'Major003'], 'values': [2, 1, 0]})
        self.assertEqual(len(sql), 1)

    def test_same_major_names_do_not_merge(self):
        db.session.get(Major, 2).major_name = 'Major001'
        db.session.commit()
        data = response(self.app, 'major-stats')
        self.assertEqual(data['values'], [2, 1, 0])

    def test_scatter_zero_null_and_multiple_offerings(self):
        data, sql = measure(lambda: response(self.app, 'scatter'))
        self.assertEqual(data, [
            {'x': 1, 'y': 40.0, 'course': 'Course001'},
            {'x': 4, 'y': 0.0, 'course': 'Course004'},
            {'x': 5, 'y': 80.0, 'course': 'Course005'},
            {'x': 6, 'y': 100.0, 'course': 'Course006'},
        ])
        self.assertEqual(len(sql), 1)

    def test_missing_scores_return_empty_scatter(self):
        Grade.query.update({'total_score': None})
        db.session.commit()
        self.assertEqual(response(self.app, 'scatter'), [])

    def test_empty_database(self):
        db.drop_all()
        db.create_all()
        self.assertEqual(response(self.app, 'major-stats'), {'labels': [], 'values': []})
        self.assertEqual(response(self.app, 'scatter'), [])

    def test_login_still_required(self):
        self.app.config['LOGIN_DISABLED'] = False
        client = self.app.test_client()
        for endpoint in ('major-stats', 'scatter'):
            self.assertEqual(client.get('/statistics/api/' + endpoint).status_code, 401)

    def test_queries_compile_with_mysql_dialect(self):
        # Compile real statements under MySQL's dialect, including strict GROUP BY fields.
        for endpoint in ('major-stats', 'scatter'):
            compiled = []
            def capture(state):
                compiled.append(str(state.statement.compile(dialect=mysql.dialect())))
            event.listen(db.session(), 'do_orm_execute', capture)
            try:
                response(self.app, endpoint)
            finally:
                event.remove(db.session(), 'do_orm_execute', capture)
            self.assertEqual(len(compiled), 1)
            self.assertIn('GROUP BY', compiled[0])


def benchmark():
    baseline, source_hash = baseline_functions()
    cases = []
    for majors, courses, students in [(5, 10, 100), (20, 40, 300), (50, 100, 1000)]:
        app = make_app()
        with app.app_context():
            seed(majors, courses, students, grades_per_student=10)
            for endpoint, function in [('major-stats', 'api_major_stats'), ('scatter', 'api_scatter')]:
                with app.test_request_context():
                    before, sql_before = measure(lambda: baseline[function]().get_json())
                after, sql_after = measure(lambda: response(app, endpoint))
                if before != after:
                    raise AssertionError(f'Output mismatch: {endpoint}, {majors}, {courses}')
                if len(sql_after) != 1:
                    raise AssertionError('Optimized query count is not constant')
                cases.append(dict(endpoint=endpoint, majors=majors, courses=courses,
                    students=students, grades=students * 10,
                    baseline_queries=len(sql_before), optimized_queries=len(sql_after),
                    output_equal=True, baseline_sql=sql_before[0], optimized_sql=sql_after[0]))
            db.session.remove()
    return dict(environment='isolated SQLite in-memory; actual Flask routes and SQLAlchemy models',
                baseline='pinned pre-fix commit in tools/baseline_ref.txt, decorators removed for isolated execution',
                baseline_sha256=source_hash,
                scope='Application-issued SQL count; excludes authentication lookup; not MySQL latency or load testing',
                cases=cases)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(StatisticsTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        sys.exit(1)
    report = benchmark()
    report['regression_tests_passed'] = result.testsRun
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    for case in report['cases']:
        print(f"{case['endpoint']}: majors={case['majors']}, courses={case['courses']}, "
              f"SQL {case['baseline_queries']} -> {case['optimized_queries']}; outputs identical")
