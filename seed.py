"""
数据库初始化脚本
用法: python seed.py
功能: 生成真实的 bcrypt 密码哈希并设置用户关联ID（密码: 123456）
      只包含管理员和学生账号
"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from app import create_app
from app.extensions import db
from app.models import User
from werkzeug.security import generate_password_hash

app = create_app()

with app.app_context():
    password_hash = generate_password_hash('123456')

    users_data = [
        ('admin',    'admin',   None),
        ('zhangsan', 'student', '2021001'),
        ('lisi',     'student', '2021002'),
    ]

    for username, role, related_id in users_data:
        user = User.query.filter_by(username=username).first()
        if user:
            user.password = password_hash
            user.related_id = related_id
            user.role = role
            print(f"已更新 {username} (角色:{role})")
        else:
            user = User(username=username, password=password_hash,
                       role=role, related_id=related_id, is_active=True)
            db.session.add(user)
            print(f"已创建 {username} (角色:{role})")

    # 删除旧的教师/班主任账号（如果存在）
    for old_username in ['liuprof', 'zhanglaoshi']:
        old_user = User.query.filter_by(username=old_username).first()
        if old_user:
            db.session.delete(old_user)
            print(f"已删除旧账号 {old_username}")

    db.session.commit()
    print("\n初始化完成！所有用户密码: 123456")
    print("  admin / 123456 (管理员)")
    print("  zhangsan / 123456 (学生-张三)")
    print("  lisi / 123456 (学生-李四)")
