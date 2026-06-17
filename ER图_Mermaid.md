# 学籍管理系统 ER 图

> **图例**：`||--o{` = 一对多，`||--||` = 一对一，`PK` = 主键，`UK` = 唯一键，`FK` = 外键

## 一、简洁版（仅实体与联系，无属性）

```mermaid
erDiagram
    %% 学院 1 : N 专业（一个学院下设多个专业）
    College ||--o{ Major : "has (1 N)"
    %% 专业 1 : N 班级（一个专业有多个班级）
    Major ||--o{ "Class" : "has (1 N)"
    %% 专业 1 : N 学生（一个专业有多名学生）
    Major ||--o{ Student : "belongsTo (1 N)"
    %% 班级 1 : N 学生（一个班级包含多名学生）
    "Class" ||--o{ Student : "contains (1 N)"
    %% 学生 1 : N 专业变更（一个学生可多次变更专业）
    Student ||--o{ MajorChange : "changes (1 N)"
    %% 专业 1 : N 专业变更-原专业（一个专业可被多次变更为原专业）
    Major ||--o{ MajorChange : "oldMajor (1 N)"
    %% 专业 1 : N 专业变更-新专业（一个专业可被多次变更为新专业）
    Major ||--o{ MajorChange : "newMajor (1 N)"
    %% 学生 1 : N 奖惩（一个学生可有多条奖惩记录）
    Student ||--o{ RewardPunishment : "receives (1 N)"
    %% 学生 1 : N 选课（一个学生可选多门课）
    Student ||--o{ Enrollment : "enrolls (1 N)"
    %% 课程 1 : N 选课（一门课可被多名学生选修）
    Course ||--o{ Enrollment : "has (1 N)"
    %% 课程 1 : N 时间安排（一门课可安排多个时间段）
    Course ||--o{ CourseSchedule : "has (1 N)"
    %% 选课 1 : 1 成绩（一条选课记录对应一条成绩）
    Enrollment ||--|| Grade : "graded (1 1)"
    %% 学生 1 : N 体检（一个学生可有多次体检记录）
    Student ||--o{ PhysicalExam : "examines (1 N)"
```

> 共 **11 个实体**（College, Major, Class, Student, MajorChange, RewardPunishment, Course, CourseSchedule, Enrollment, Grade, PhysicalExam），**13 条联系**。
>
> 💡 双击 [ER图_Mermaid.html](ER图_Mermaid.html) 查看带完整属性的详细版，支持缩放与导出 PDF。

---

## 二、详细版（Chen 风格，带全部属性）

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart LR
    %% ==================== 实体（矩形） ====================
    CO["College 学院"]
    M["Major 专业"]
    CL["Class 班级"]
    S["Student 学生"]
    MC["MajorChange 专业变更"]
    RP["RewardPunishment 奖惩记录"]
    CR["Course 课程"]
    E["Enrollment 选课记录（Student与Course的中间表）"]
    G["Grade 成绩"]
    PE["PhysicalExam 体检记录"]
    CS["CourseSchedule 课程时间安排"]

    %% ==================== 联系（菱形） ====================
    hasM{"has 开设专业"}
    hasCL{"has 开设班级"}
    belong{"belongsTo 学生归属专业"}
    contain{"contains 班级包含学生"}
    change{"changes 学生申请专业变更"}
    oldM{"oldMajor 变更前的原专业"}
    newM{"newMajor 变更后的新专业"}
    recv{"receives 学生获得奖惩"}
    enrol{"enrolls 学生选修课程"}
    hasCR{"has 课程被选修"}
    grad{"graded 选课评定成绩"}
    exam{"examines 学生参加体检"}
    schedule{"has 课程时间安排"}

    %% ==================== 实体间连线（带基数 1 或 N） ====================
    %% 学院 1:N 专业
    CO ---|"1"| hasM ---|"N"| M
    %% 专业 1:N 班级
    M ---|"1"| hasCL ---|"N"| CL
    %% 专业 1:N 学生
    M ---|"1"| belong ---|"N"| S
    %% 班级 1:N 学生
    CL ---|"1"| contain ---|"N"| S
    %% 学生 1:N 专业变更
    S ---|"1"| change ---|"N"| MC
    %% 专业 1:N 专业变更（原专业）
    M ---|"1"| oldM ---|"N"| MC
    %% 专业 1:N 专业变更（新专业）
    M ---|"1"| newM ---|"N"| MC
    %% 学生 1:N 奖惩记录
    S ---|"1"| recv ---|"N"| RP
    %% 学生 1:N 选课记录
    S ---|"1"| enrol ---|"N"| E
    %% 课程 1:N 选课记录
    CR ---|"1"| hasCR ---|"N"| E
    %% 选课记录 1:1 成绩
    E ---|"1"| grad ---|"1"| G
    %% 课程 1:N 时间安排
    CR ---|"1"| schedule ---|"N"| CS
    %% 学生 1:N 体检记录
    S ---|"1"| exam ---|"N"| PE

    %% ==================== College 学院属性 ====================
    CO --- CO1([college_id 学院编号 PK 主键，唯一标识])
    CO --- CO2([college_code 学院代码 UK 不可重复])
    CO --- CO3([college_name 学院名称])

    %% ==================== Major 专业属性 ====================
    M --- M1([major_id 专业编号 PK 主键，唯一标识])
    M --- M2([major_code 专业代码 UK 不可重复])
    M --- M3([major_name 专业名称])
    M --- M4([college_id 所属学院 FK 外键，引用College])
    M --- M5([duration 学制/年])
    M --- M6([degree_type 学位类型 如学士/硕士])

    %% ==================== Class 班级属性 ====================
    CL --- CL1([class_id 班级编号 PK 主键，唯一标识])
    CL --- CL2([class_name 班级名称])
    CL --- CL3([grade 年级 如2024级])
    CL --- CL4([major_id 所属专业 FK 外键，引用Major])
    CL --- CL5([head_teacher 班主任])

    %% ==================== Student 学生属性 ====================
    S --- S1([student_id 学号 PK 主键，唯一标识])
    S --- S2([name 姓名])
    S --- S3([gender 性别 男/女])
    S --- S4([birth_date 出生日期])
    S --- S5([id_card 身份证号 UK 不可重复])
    S --- S6([ethnicity 民族])
    S --- S7([phone 联系电话])
    S --- S8([email 电子邮箱])
    S --- S9([native_place 籍贯])
    S --- S10([political_status 政治面貌 群众/团员/党员等])
    S --- S11([status 学籍状态 在读/休学/毕业等])
    S --- S12([major_id 所属专业 FK 外键，引用Major])
    S --- S13([class_id 所属班级 FK 外键，引用Class])

    %% ==================== MajorChange 专业变更属性 ====================
    MC --- MC1([change_id 变更编号 PK 主键，唯一标识])
    MC --- MC2([student_id 学号 FK 外键，引用Student])
    MC --- MC3([old_major_id 原专业 FK 外键，引用Major])
    MC --- MC4([new_major_id 新专业 FK 外键，引用Major])
    MC --- MC5([change_date 变更日期])
    MC --- MC6([reason 变更原因])
    MC --- MC7([approval_status 审批状态 待审/通过/驳回])

    %% ==================== RewardPunishment 奖惩属性 ====================
    RP --- RP1([record_id 记录编号 PK 主键，唯一标识])
    RP --- RP2([student_id 学号 FK 外键，引用Student])
    RP --- RP3([type 奖惩类型 奖励或惩罚])
    RP --- RP4([title 奖惩名称 如三好学生/警告])
    RP --- RP5([level 级别 校级/院级等])
    RP --- RP6([rp_date 奖惩日期])
    RP --- RP7([description 详细描述])

    %% ==================== Course 课程属性 ====================
    CR --- CR1([course_id 课程编号 PK 主键，唯一标识])
    CR --- CR2([course_code 课程代码 UK 不可重复])
    CR --- CR3([course_name 课程名称])
    CR --- CR4([credits 学分])
    CR --- CR5([hours 总学时])
    CR --- CR6([course_type 课程类型 必修/选修/公选])

    %% ==================== CourseSchedule 课程时间安排属性 ====================
    CS --- CS1([schedule_id 安排编号 PK 主键，唯一标识])
    CS --- CS2([course_id 课程编号 FK 外键，引用Course])
    CS --- CS3([day_of_week 星期几 1-7])
    CS --- CS4([start_period 开始节次 1-12])
    CS --- CS5([end_period 结束节次 1-12])

    %% ==================== Enrollment 选课属性 ====================
    E --- E1([enrollment_id 选课编号 PK 主键，唯一标识])
    E --- E2([student_id 学号 FK 外键，引用Student])
    E --- E3([course_id 课程编号 FK 外键，引用Course])
    E --- E4([enroll_date 选课日期])
    E --- E5([status 选课状态 在读/退课/已通过])

    %% ==================== Grade 成绩属性 ====================
    G --- G1([grade_id 成绩编号 PK 主键，唯一标识])
    G --- G2([enrollment_id 选课编号 FK 外键，引用Enrollment])
    G --- G3([total_score 总评成绩])
    G --- G4([gpa 绩点 如4.0/5.0制])

    %% ==================== PhysicalExam 体检属性 ====================
    PE --- PE1([exam_id 体检编号 PK 主键，唯一标识])
    PE --- PE2([student_id 学号 FK 外键，引用Student])
    PE --- PE3([exam_date 体检日期])
    PE --- PE4([height 身高/cm])
    PE --- PE5([weight 体重/kg])
    PE --- PE6([vision 视力])
    PE --- PE7([blood_type 血型])
    PE --- PE8([health_status 健康状况])
    PE --- PE9([hospital 体检医院])
```
