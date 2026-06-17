from flask import session
from flask_login import current_user
from app.extensions import db


def set_audit_user():
    """在成绩修改操作前，设置 MySQL 会话变量 @current_user_id
    trg_Grade_AfterUpdate 触发器依赖此变量"""
    user_id = current_user.user_id if current_user.is_authenticated else 1
    db.session.execute(db.text("SET @current_user_id = :uid"), {"uid": user_id})
    db.session.commit()
