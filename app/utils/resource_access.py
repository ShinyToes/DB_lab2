"""Explicit roles and object ownership for student records and attachments."""

import re
from flask import abort
from flask_login import current_user
from app.extensions import db
from app.models import Student, Course, MajorChange, PhysicalExam, RewardPunishment


def student_query_id(search_id=''):
    if current_user.role == 'student':
        if not current_user.related_id:
            abort(403)
        return str(current_user.related_id)
    if current_user.role in ('admin', 'counselor'):
        return search_id
    abort(403)


def authorize_attachment(table, record_id, *, write=False):
    """Admin writes; admin/counselor read; students read own student attachments."""
    role = current_user.role
    if write and role != 'admin':
        abort(403)
    if role not in ('admin', 'counselor', 'student'):
        abort(403)
    if role == 'student' and (table != 'student' or not current_user.related_id
                             or str(record_id) != str(current_user.related_id)):
        abort(403)
    models = {'student': Student, 'course': Course, 'major_change': MajorChange,
              'physical_exam': PhysicalExam, 'reward_punishment': RewardPunishment}
    model = models.get(table)
    # Route parameters also become storage path components; reject path syntax.
    if model is None or not re.fullmatch(r'[A-Za-z0-9_-]+', str(record_id)):
        abort(404)
    key = str(record_id)
    if table != 'student':
        if not key.isdigit() or int(key) <= 0:
            abort(404)
        key = int(key)
    if db.session.get(model, key) is None:
        abort(404)
