# 选课一致性修复

## 修复范围

- 删除路由中的直接恢复退课记录、提前修改旧记录、读后加减名额等分支；首次选课和重选统一调用 proc_EnrollStudent。
- 新增 proc_DropEnrollment，退课授权、状态校验及人数扣减放在同一事务中。
- 两个例程先锁定学生记录，串行协调同一学生的选课/退课；使用 FOR UPDATE 当前读检查重复选课、冲突及已有记录，避免请求中已有 REPEATABLE READ 快照导致读取旧状态。
- 选课锁定目标开课记录，所有校验通过后才插入或恢复记录。新插入仍由现有 AFTER INSERT 触发器增加人数；恢复退课记录手动增加一次，避免双计数。
- 退课锁定并重新检查记录，已退课请求直接成功返回，不再扣减；非本人记录拒绝；计数异常拒绝并回滚，不静默把负数钳制为零。
- Python 在成功 OUT 返回后才提交；业务失败、SQL 异常、提交异常统一回滚；每次清空连接级 OUT 变量，避免连接池复用残留值。

## 保留的业务规则与变化

- 保留原规则：在读/休学允许选课，在修/已通过禁止重复选同课程；冲突仍按非空 schedule 字符串完全相等判断，不支持真实时间区间重叠检测。
- 人数计数仍按未退课记录占位，包括已通过/未通过记录，不改变已有触发器口径。
- 同期开课的未通过记录重选已占有名额，不重复加人数；跨开课重修不再把旧未通过记录标成退课，保留历史记录，旧开课名额也保留。这是明确的行为变化。
- 同一开课恢复旧记录时沿用原有成绩关联，不提供多次考试记录拆分或自动清空旧成绩。
- 不批量修正历史计数；既有脏数据需另行核查。这里不宣称全系统其他管理入口都已遵循此锁协议。

## 安装要求

应用更新必须与数据库例程更新一起部署。只更新 Python 会因缺少 proc_DropEnrollment 而退课失败。

- 新建数据库：sql/02_procedures.sql 已同步包含新选课与退课例程；仍需按项目原流程安装 schema/functions/triggers。
- 已有数据库：选择目标数据库后执行 sql/07_enrollment_consistency.sql。它只替换两个例程，不改学生数据、不内部提交业务事务。
- mysql 客户端连接到指定数据库后执行：

```sql
source sql/07_enrollment_consistency.sql
```

不要在启用 autocommit 的连接直接 CALL 然后忽略返回值；例程依赖 Python 调用方提交/回滚。发生死锁或数据库异常时安全回滚并提示重试，未做自动重试。

可先只读核查既有计数：

```sql
SELECT co.offering_id, co.cur_students,
       COUNT(CASE WHEN e.status <> '退课' THEN 1 END) AS counted_enrollments
FROM course_offering co
LEFT JOIN enrollment e ON e.offering_id = co.offering_id
GROUP BY co.offering_id, co.cur_students
HAVING co.cur_students <> counted_enrollments;
```

## 已验证与未验证

11 项隔离路由/服务回归通过：统一重选入口无路由副作用、无效输入、退课使用登录者身份、业务失败回滚、空 OUT 失败、各 SQL 阶段异常回滚、提交失败回滚，以及新装/迁移例程一致性。
MySQL 例程在这些测试中未执行，测试不能证明 InnoDB 行锁或并发结果。
既有 9 项权限、7 项统计回归及6组统计对比继续通过。

本地配置的 MySQL 连接返回 OperationalError；Docker 引擎未运行。tools/verify_enrollment_mysql.py 已尝试，报告 NOT RUN，没有生成成功报告。

该脚本连接可用 MySQL 后，生成 enrollment_test_<UUID> 独立数据库，安装最小 InnoDB 表、真实例程及插入触发器，验证抢最后名额、同学生同课程不同开课、冲突并发、8个重复退课、满员重选、非本人退课、重选冲突、学籍状态及未通过占位等10个场景。
并发连接预先创建 RR 读取快照以验证等待锁后读取当前状态；结束后只删除此次生成的数据库。不会对配置中的业务库执行迁移。

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) '.venv/Lib/site-packages')
python tools/verify_enrollment.py
python tools/verify_enrollment_mysql.py
```

需要真实 MySQL 的建库、建表、例程、触发器及删库权限；可通过 MYSQL_TEST_URL 指定测试服务器。凭据不写入报告。
退出码 2 表示 MySQL 连接不可用，不能记为测试通过。成功执行后才会写 docs/enrollment-mysql-validation.json。

## 当前完成状态

应用代码、例程源码与验证脚本完成；真实数据库迁移和 MySQL 并发验证尚未完成。简历不增加并发成功率或性能指标。
