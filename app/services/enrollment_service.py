"""
Enrollment service.

Calls MySQL stored procedures and functions related to course enrollment:
- proc_EnrollStudent(p_student_id, p_offering_id, @result)
- fn_CheckCourseConflict(p_student_id, p_offering_id)
"""

from app.extensions import db
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError


def _run_mutation(procedure, parameters, success_message):
    # Procedure names are constants selected in this module, never user input.
    try:
        db.session.execute(text('SET @result = NULL'))
        db.session.execute(text(procedure), parameters)
        row = db.session.execute(text('SELECT @result')).fetchone()
        raw = row[0] if row and row[0] else '操作失败，请稍后重试'
        if raw == success_message:
            db.session.commit()
            return True, raw
        db.session.rollback()
        return False, raw
    except SQLAlchemyError:
        db.session.rollback()
        return False, '操作失败，请稍后重试'


def enroll_student(student_id, offering_id):
    """Call proc_EnrollStudent to enroll a student in a course offering.

    Args:
        student_id: The student's ID (string).
        offering_id: The course offering ID (int).

    Returns:
        (success: bool, message: str) — success is True when the message
        equals '选课成功', False otherwise.
    """
    is_success, raw = _run_mutation('CALL proc_EnrollStudent(:sid, :oid, @result)',
                                    {'sid': student_id, 'oid': offering_id}, '选课成功')

    # 翻译错误信息为用户友好提示
    messages = {
        "选课成功": "选课成功",
        "错误：学生不存在": "该学生不存在",
        "错误：课程容量已满": "课程名额已满，请选择其他课程",
        "错误：已选过该课程，不可重复选课": "您已选过该课程，无需重复选课",
        "错误：已选过该课程的其他时间段，不可重复选课": "您已选过该课程（其他时间段），无需重复选课",
        "错误：与已有课程时间冲突": "课程时间与您已有课程冲突，请调整选课",
        "错误：学籍状态为\"毕业\"，不允许选课": "当前学籍状态不允许选课",
        "错误：学籍状态为\"休学\"，不允许选课": "当前学籍状态不允许选课",
        "错误：学籍状态为\"退学\"，不允许选课": "当前学籍状态不允许选课",
    }
    friendly = messages.get(raw, f"选课失败: {raw}")

    return is_success, friendly


def drop_student_enrollment(student_id, enrollment_id):
    success, raw = _run_mutation('CALL proc_DropEnrollment(:sid, :eid, @result)',
                                 {'sid': student_id, 'eid': enrollment_id}, '退课成功')
    messages = {'错误：选课记录不存在或无权操作': '选课记录不存在或无权操作',
                '错误：该课程当前状态不允许退课': '该课程当前状态不允许退课',
                '错误：名额计数异常': '名额计数异常，请联系管理员'}
    return success, messages.get(raw, raw)


def check_course_conflict(student_id, offering_id):
    """Call fn_CheckCourseConflict to determine if a student has a time conflict.

    Args:
        student_id: The student's ID (string).
        offering_id: The course offering ID (int).

    Returns:
        True if a conflict exists, False otherwise.
    """
    row = db.session.execute(
        text("SELECT fn_CheckCourseConflict(:sid, :oid)"),
        {"sid": student_id, "oid": offering_id},
    ).fetchone()
    return bool(row[0]) if row[0] is not None else False
