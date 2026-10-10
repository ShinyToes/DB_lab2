# 学籍管理系统

基于 Flask、SQLAlchemy 和 MySQL 的课程项目，覆盖学生、课程、选课、成绩及毕业审核。支持管理员维护数据、学生查询个人信息，并提供成绩变更审计。

## 技术实现

- Flask 蓝图与服务层拆分路由和业务逻辑，使用 SQLAlchemy 建模及数据访问。
- 通过数据库分组聚合处理人数、成绩统计，避免逐项查询及全量成绩对象加载。
- 首次选课、重选统一由存储过程校验；通过行锁、状态判断和事务回滚协调名额与记录，退课重试不重复扣减。
- 附件接口统一检查角色、资源归属与关联对象；学生只读本人附件，管理员管理附件，辅导员只读。
- MySQL 触发器记录成绩修改前后数据及操作者。

## 本地运行

需要 Python 3.11+、MySQL 8.0+。从仓库根目录运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

编辑 `.env`，配置自己的数据库账号和随机 `SECRET_KEY`。不要提交该文件。

首次安装请在**独立空数据库环境**中依次执行 `sql/01_schema.sql`、`01b_college_update.sql`、`01c_physical_exam.sql`、`01d_course_weights.sql`、`02_procedures.sql`、`03_functions.sql`、`04_triggers.sql`、`06_gpa_4_3_sync.sql`。`05_test_data.sql` 是可选的课程演示数据。

**注意：`01_schema.sql` 会删除并重建 student_management 数据库，不能在已有业务库上直接执行。** 已有环境仅更新选课逻辑时，选择目标数据库后执行 `sql/07_enrollment_consistency.sql`，并同步更新应用代码。

```powershell
.\.venv\Scripts\python.exe seed.py
.\.venv\Scripts\python.exe run.py
```

默认访问 `http://127.0.0.1:5000`。`seed.py` 创建/更新课程演示账号，默认密码仅用于本地演示，使用前应修改；它还会删除旧教师/班主任演示账号，请先阅读脚本。`run.py` 启用开发调试模式，不是生产部署配置。

## 验证

```powershell
.\.venv\Scripts\python.exe tools/verify_statistics.py --report docs/statistics-benchmark.json
.\.venv\Scripts\python.exe tools/verify_access.py
.\.venv\Scripts\python.exe tools/verify_enrollment.py
```

27 项隔离回归通过，覆盖统计边界、授权限制及路由/事务提交回滚逻辑。SQLite 内存测试不连接或修改实际学生数据库。对比基线固定在 `tools/baseline_ref.txt`，克隆时需要保留该提交历史。

真实 MySQL 例程与并发测试：

```powershell
.\.venv\Scripts\python.exe tools/verify_enrollment_mysql.py
```

它在随机命名的独立测试数据库中执行，结束后清理该测试库，要求建库、例程、触发器及删库权限。当前开发环境 MySQL 不可用，此测试尚未通过实测；退出码 2 表示连接不可用，不能计作通过。

## 实现与限制

- [统计优化与验证](docs/statistics-optimization-2026-10-10.md)
- [访问控制调查与修复](docs/access-review-2026-10-10.md)
- [选课一致性修复及迁移说明](docs/enrollment-consistency-2026-10-10.md)

时间冲突目前按 schedule 字符串完全相等判断，不是时间区间重叠算法；选课人数沿用未退课记录占位的既有口径，未自动修复历史计数。

当前发布内容不包含 `.env`、学生上传附件、本地数据库、截图或实验报告。
