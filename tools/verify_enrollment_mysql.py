"""Real MySQL tests in a generated disposable database, never the configured DB.

Needs CREATE/DROP DATABASE and routine privileges. Optional MYSQL_TEST_URL may
select a test server; its database name is always replaced by a generated name.
Returns 2 if no MySQL connection is available (not a test pass).
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import sys
from threading import Barrier
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from config import Config


def install(connection):
    statements = [
        'CREATE TABLE student (student_id VARCHAR(20) PRIMARY KEY, status VARCHAR(20)) ENGINE=InnoDB',
        '''CREATE TABLE course_offering (offering_id INT PRIMARY KEY, course_id INT NOT NULL,
            max_students INT NOT NULL, cur_students INT NOT NULL DEFAULT 0,
            schedule VARCHAR(200), INDEX(course_id), CHECK(cur_students >= 0 AND cur_students <= max_students)) ENGINE=InnoDB''',
        '''CREATE TABLE enrollment (enrollment_id INT AUTO_INCREMENT PRIMARY KEY,
            student_id VARCHAR(20) NOT NULL, offering_id INT NOT NULL, status VARCHAR(20), enroll_date DATETIME,
            UNIQUE(student_id, offering_id), FOREIGN KEY(student_id) REFERENCES student(student_id),
            FOREIGN KEY(offering_id) REFERENCES course_offering(offering_id)) ENGINE=InnoDB''',
        '''CREATE TRIGGER trg_Enrollment_AfterInsert AFTER INSERT ON enrollment FOR EACH ROW
            UPDATE course_offering SET cur_students=cur_students+1 WHERE offering_id=NEW.offering_id''',
    ]
    for statement in statements:
        connection.exec_driver_sql(statement)
    source = (ROOT / 'sql/07_enrollment_consistency.sql').read_text(encoding='utf-8')
    body = source.split('DELIMITER //', 1)[1].rsplit('DELIMITER ;', 1)[0]
    for statement in body.split('//'):
        if statement.strip():
            connection.exec_driver_sql(statement.strip())
    for i in range(8):
        connection.execute(text("INSERT INTO student VALUES (:sid, '在读')"), {'sid': f'S{i}'})
    for oid, course, schedule in [(1, 1, 'Mon'), (2, 1, 'Tue'), (3, 2, 'Mon'), (4, 3, 'Wed')]:
        connection.execute(text('INSERT INTO course_offering VALUES (:oid,:course,1,0,:schedule)'),
                           dict(oid=oid, course=course, schedule=schedule))
    connection.commit()


def mutate(engine, kind, sid, key, barrier=None):
    with engine.connect() as c:
        # Deliberately create an old RR read view, like authentication can do.
        c.exec_driver_sql('SELECT COUNT(*) FROM student').scalar()
        if barrier:
            barrier.wait(timeout=15)
        name, parameter, success = ('proc_EnrollStudent', 'oid', '选课成功') if kind == 'enroll' else (
            'proc_DropEnrollment', 'eid', '退课成功')
        try:
            c.exec_driver_sql('SET @result = NULL')
            c.execute(text(f'CALL {name}(:sid, :{parameter}, @result)'), {'sid': sid, parameter: key})
            result = c.exec_driver_sql('SELECT @result').scalar()
            if result == success:
                c.commit()
            else:
                c.rollback()
            return result
        except Exception:
            c.rollback()
            raise


def reset(engine):
    with engine.begin() as c:
        c.exec_driver_sql('DELETE FROM enrollment')
        c.exec_driver_sql('UPDATE course_offering SET cur_students=0,max_students=1')
        c.exec_driver_sql("UPDATE student SET status='在读'")


def assert_counts(engine):
    with engine.connect() as c:
        rows = c.exec_driver_sql('''SELECT co.offering_id,co.cur_students,co.max_students,
            (SELECT COUNT(*) FROM enrollment e WHERE e.offering_id=co.offering_id AND e.status != '退课')
            FROM course_offering co''').all()
        for oid, count, maximum, actual in rows:
            assert count == actual and 0 <= count <= maximum, (oid, count, maximum, actual)


def parallel(engine, operations):
    barrier = Barrier(len(operations))
    with ThreadPoolExecutor(max_workers=len(operations)) as pool:
        futures = [pool.submit(mutate, engine, *op, barrier) for op in operations]
        return [future.result(timeout=30) for future in futures]


def checks(engine):
    passed = []
    def done(label):
        assert_counts(engine)
        passed.append(label)
    reset(engine)
    results = parallel(engine, [('enroll', f'S{i}', 1) for i in range(8)])
    assert results.count('选课成功') == 1, results
    done('8 requests competing for last seat')

    reset(engine)
    results = parallel(engine, [('enroll', 'S0', 1), ('enroll', 'S0', 2)])
    assert results.count('选课成功') == 1, results
    done('same student, same course, different offerings with stale RR snapshot')

    reset(engine)
    results = parallel(engine, [('enroll', 'S0', 1), ('enroll', 'S0', 3)])
    assert results.count('选课成功') == 1, results
    done('same student, conflicting schedules with stale RR snapshot')

    reset(engine)
    assert mutate(engine, 'enroll', 'S0', 1) == '选课成功'
    with engine.connect() as c:
        eid = c.exec_driver_sql("SELECT enrollment_id FROM enrollment WHERE student_id='S0'").scalar()
    results = parallel(engine, [('drop', 'S0', eid)] * 8)
    assert results == ['退课成功'] * 8, results
    done('8 duplicate drops decrement exactly once')

    assert mutate(engine, 'enroll', 'S1', 1) == '选课成功'
    assert mutate(engine, 'enroll', 'S0', 1) == '错误：课程容量已满'
    done('full offering rejects dropped-row reactivation')

    reset(engine)
    assert mutate(engine, 'enroll', 'S0', 1) == '选课成功'
    with engine.connect() as c:
        eid = c.exec_driver_sql("SELECT enrollment_id FROM enrollment WHERE student_id='S0'").scalar()
    assert mutate(engine, 'drop', 'S1', eid) == '错误：选课记录不存在或无权操作'
    done('foreign student cannot drop an enrollment')
    assert mutate(engine, 'drop', 'S0', eid) == '退课成功'
    assert mutate(engine, 'enroll', 'S0', 3) == '选课成功'
    assert mutate(engine, 'enroll', 'S0', 1) == '错误：与已有课程时间冲突'
    done('reactivation checks conflict before updating row')
    with engine.begin() as c:
        c.exec_driver_sql("UPDATE student SET status='毕业' WHERE student_id='S0'")
    assert '不允许选课' in mutate(engine, 'enroll', 'S0', 1)
    done('reactivation checks student status')

    reset(engine)
    assert mutate(engine, 'enroll', 'S0', 1) == '选课成功'
    with engine.begin() as c:
        c.exec_driver_sql("UPDATE enrollment SET status='未通过' WHERE student_id='S0'")
    assert mutate(engine, 'enroll', 'S0', 1) == '选课成功'
    done('same-offering failed attempt reuses already counted seat')
    assert mutate(engine, 'enroll', 'S7', 999) == '错误：开课信息不存在'
    done('missing offering has no write side effect')
    return passed


def main():
    url = make_url(os.environ.get('MYSQL_TEST_URL', Config.SQLALCHEMY_DATABASE_URI))
    if not url.drivername.startswith('mysql'):
        raise ValueError('Runner requires MySQL')
    name = 'enrollment_test_' + uuid.uuid4().hex
    if not re.fullmatch(r'enrollment_test_[a-f0-9]{32}', name):
        raise ValueError('Unsafe generated database name')
    admin = create_engine(url.set(database=None), connect_args={'connect_timeout': 3}, isolation_level='AUTOCOMMIT')
    try:
        with admin.connect() as c:
            version = c.exec_driver_sql('SELECT VERSION()').scalar()
    except Exception as exc:
        print('MySQL tests NOT RUN: connection unavailable (' + type(exc).__name__ + ')')
        admin.dispose()
        return 2
    engine = None
    created = False
    try:
        with admin.connect() as c:
            c.exec_driver_sql(f'CREATE DATABASE `{name}` CHARACTER SET utf8mb4')
            created = True
        engine = create_engine(url.set(database=name), pool_size=16, max_overflow=0,
                               isolation_level='REPEATABLE READ', connect_args={'connect_timeout': 3})
        with engine.connect() as c:
            install(c)
        passed = checks(engine)
        output = {'mysql_version': version, 'database': name, 'passed_cases': passed,
                  'scope': 'real InnoDB routines, trigger and independent connections; minimal isolated schema'}
        (ROOT / 'docs/enrollment-mysql-validation.json').write_text(json.dumps(output, indent=2), encoding='utf-8')
        print('MySQL cases passed:', len(passed))
        return 0
    finally:
        if engine:
            engine.dispose()
        if created:
            with admin.connect() as c:
                c.exec_driver_sql(f'DROP DATABASE `{name}`')
        admin.dispose()


if __name__ == '__main__':
    sys.exit(main())
