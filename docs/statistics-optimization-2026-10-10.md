# 统计接口优化与验证

## 发现的问题

`app/blueprints/statistics_bp.py` 原有两个统计接口存在 N+1 查询：

- `/api/major-stats`：加载专业列表后逐专业查询学生人数，发出 1+专业数 次 SQL。
- `/api/scatter`：加载课程列表后逐课程加载成绩 ORM 对象，在 Python 中算均值，发出 1+课程数 次 SQL。原代码使用成绩真值判断，零分被排除；只有空成绩或零分时可能除零。

毕业审核也存在逐学生调用例程和关联懒加载；此次未修改审核规则或真实数据库。

## 实现

- 人数统计改为 LEFT JOIN + GROUP BY + COUNT(student_id)，保留零人数专业；按专业 ID 分组，防止同名专业合并。
- 成绩统计通过子查询按课程聚合 AVG，再 LEFT JOIN 课程列表，单次 SQL 返回均值；避免将全部成绩 ORM 对象传回应用。
- AVG 忽略 NULL、保留零分；无有效成绩课程不绘制散点，后续课程的 x 坐标保持原列表位置。
- 保留原 JSON 结构、路由和登录约束。

## 隔离验证结果

使用真实 SQLAlchemy 模型和 Flask 路由、SQLite 内存数据库。未连接项目配置中的 MySQL，未读取或修改现有学生数据。
基线函数通过 AST 从本项目 Git HEAD 提取，只移除装饰器，使用同一批合成数据执行。
计数捕获 SQLAlchemy `before_cursor_execute` 事件，仅计入统计业务发出的 SQL，不包括身份认证查询，也不代表存储引擎内部执行次数。

| 专业 / 课程 / 学生 / 成绩数量 | 专业人数统计 SQL | 课程均分统计 SQL | 正常数据返回值 |
| --- | --- | --- | --- |
| 5 / 10 / 100 / 1,000 | 6 → 1 | 11 → 1 | 与原实现一致 |
| 20 / 40 / 300 / 3,000 | 21 → 1 | 41 → 1 | 与原实现一致 |
| 50 / 100 / 1,000 / 10,000 | 51 → 1 | 101 → 1 | 与原实现一致 |

7 项回归全部通过：零人数专业、同名专业、零分/NULL/多期开课、全空成绩、空数据库、未登录访问限制及 MySQL 方言编译。
MySQL 方言编译仅检查语句生成，未在真实 MySQL 上验证执行计划、索引命中、响应时间或并发吞吐。

## 复现

在项目根目录，使用安装了 requirements.txt 的 Python 环境运行：

```powershell
python tools/verify_statistics.py --report docs/statistics-benchmark.json
```

当前 `.venv` 启动器引用的 Python 路径不存在，已用系统 Python 3.13 配合 `.venv/Lib/site-packages` 中现有依赖完成验证，无需安装新包：

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) '.venv/Lib/site-packages')
python tools/verify_statistics.py --report docs/statistics-benchmark.json
```

基准依赖 Git HEAD 中的原实现；将修复提交后，需保留或指定修复前的基线提交再做前后对比。

## 简历表述

针对统计接口 N+1 查询，使用 JOIN 与 GROUP BY 将逐项查询改为数据库聚合；20 个专业、40 门课程的离线数据下，两接口 SQL 次数分别由 21、41 次降至 1 次。

此表述证明数据库访问次数下降和数据传输方式改善，不宣称线上耗时或吞吐百分比。
