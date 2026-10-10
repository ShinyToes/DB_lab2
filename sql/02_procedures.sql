-- ============================================================
-- 学籍管理系统 - 存储过程 (Stored Procedures)
-- ============================================================

USE student_management;

-- ============================================================
-- SP1: proc_EnrollStudent — 学生选课
-- 功能: 在事务中完成选课，检查课容量、时间冲突、重复选课
-- 参数: p_student_id (学号), p_offering_id (开课ID)
-- 返回: 成功或错误信息
-- ============================================================
DELIMITER //

DROP PROCEDURE IF EXISTS proc_EnrollStudent //
CREATE PROCEDURE proc_EnrollStudent(
    IN p_student_id VARCHAR(20), IN p_offering_id INT, OUT p_result VARCHAR(200)
)
proc_label: BEGIN
    DECLARE v_student_status VARCHAR(20) DEFAULT NULL;
    DECLARE v_course_id INT DEFAULT NULL;
    DECLARE v_max INT;
    DECLARE v_current INT;
    DECLARE v_schedule VARCHAR(200);
    DECLARE v_duplicate INT DEFAULT NULL;
    DECLARE v_conflict INT DEFAULT NULL;
    DECLARE v_enrollment_id INT DEFAULT NULL;
    DECLARE v_status VARCHAR(20) DEFAULT NULL;
    DECLARE v_missing INT DEFAULT 0;
    DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_missing = 1;
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
        SET p_result = '错误：选课失败，系统异常';

    SET p_result = NULL;
    -- All enrollment/drop operations lock the student first.
    -- Serializes one student's choices even when they target different offerings.
    SELECT status INTO v_student_status FROM student
    WHERE student_id = p_student_id FOR UPDATE;
    IF v_student_status IS NULL THEN
        SET p_result = '错误：学生不存在'; LEAVE proc_label;
    END IF;
    -- Preserve the existing policy allowing 在读 and 休学.
    IF v_student_status NOT IN ('在读', '休学') THEN
        SET p_result = CONCAT('错误：学籍状态为"', v_student_status, '"，不允许选课');
        LEAVE proc_label;
    END IF;

    SELECT course_id, max_students, cur_students, schedule
    INTO v_course_id, v_max, v_current, v_schedule FROM course_offering
    WHERE offering_id = p_offering_id FOR UPDATE;
    IF v_course_id IS NULL THEN
        SET p_result = '错误：开课信息不存在'; LEAVE proc_label;
    END IF;
    IF v_current < 0 OR v_current > v_max THEN
        SET p_result = '错误：名额计数异常'; LEAVE proc_label;
    END IF;

    -- Locking reads see committed changes after waiting, even if the caller
    -- already created a REPEATABLE READ snapshot while loading its login user.
    SELECT e.enrollment_id INTO v_duplicate FROM enrollment e
    JOIN course_offering co ON co.offering_id = e.offering_id
    WHERE e.student_id = p_student_id AND co.course_id = v_course_id
      AND e.status IN ('在修', '已通过')
    ORDER BY e.enrollment_id LIMIT 1 FOR UPDATE;
    IF v_duplicate IS NOT NULL THEN
        SET p_result = '错误：已选过该课程，不可重复选课'; LEAVE proc_label;
    END IF;

    IF v_schedule IS NOT NULL AND v_schedule != '' THEN
        SELECT e.enrollment_id INTO v_conflict FROM enrollment e
        JOIN course_offering co ON co.offering_id = e.offering_id
        WHERE e.student_id = p_student_id AND e.status = '在修'
          AND co.schedule = v_schedule AND co.offering_id != p_offering_id
        ORDER BY e.enrollment_id LIMIT 1 FOR UPDATE;
        IF v_conflict IS NOT NULL THEN
            SET p_result = '错误：与已有课程时间冲突'; LEAVE proc_label;
        END IF;
    END IF;

    SELECT enrollment_id, status INTO v_enrollment_id, v_status FROM enrollment
    WHERE student_id = p_student_id AND offering_id = p_offering_id FOR UPDATE;
    IF v_enrollment_id IS NOT NULL AND (v_status IS NULL OR v_status NOT IN ('退课', '未通过')) THEN
        SET p_result = '错误：该选课状态不允许重选'; LEAVE proc_label;
    END IF;
    -- Existing 未通过 rows already occupy one seat under the original counter policy.
    IF v_status = '未通过' AND v_current <= 0 THEN
        SET p_result = '错误：名额计数异常'; LEAVE proc_label;
    END IF;
    IF v_enrollment_id IS NULL OR v_status = '退课' THEN
        IF v_current >= v_max THEN
            SET p_result = '错误：课程容量已满'; LEAVE proc_label;
        END IF;
    END IF;

    -- Do not retire failed attempts in other offerings: keep their grade history.
    IF v_enrollment_id IS NULL THEN
        INSERT INTO enrollment(student_id, offering_id, status)
        VALUES(p_student_id, p_offering_id, '在修');
        -- Existing AFTER INSERT trigger increments exactly once.
    ELSE
        UPDATE enrollment SET status = '在修', enroll_date = NOW()
        WHERE enrollment_id = v_enrollment_id;
        IF v_status = '退课' THEN
            UPDATE course_offering SET cur_students = cur_students + 1
            WHERE offering_id = p_offering_id;
        END IF;
    END IF;
    SET p_result = '选课成功';
END proc_label //

DROP PROCEDURE IF EXISTS proc_DropEnrollment //
CREATE PROCEDURE proc_DropEnrollment(
    IN p_student_id VARCHAR(20), IN p_enrollment_id INT, OUT p_result VARCHAR(200)
)
proc_label: BEGIN
    DECLARE v_student VARCHAR(20) DEFAULT NULL;
    DECLARE v_offering_id INT DEFAULT NULL;
    DECLARE v_locked_offering INT DEFAULT NULL;
    DECLARE v_status VARCHAR(20) DEFAULT NULL;
    DECLARE v_current INT;
    DECLARE v_missing INT DEFAULT 0;
    DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_missing = 1;
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
        SET p_result = '错误：退课失败，系统异常';

    SET p_result = NULL;
    SELECT student_id INTO v_student FROM student
    WHERE student_id = p_student_id FOR UPDATE;
    IF v_student IS NULL THEN
        SET p_result = '错误：选课记录不存在或无权操作'; LEAVE proc_label;
    END IF;
    SELECT offering_id INTO v_offering_id FROM enrollment
    WHERE enrollment_id = p_enrollment_id AND student_id = p_student_id FOR UPDATE;
    IF v_offering_id IS NULL THEN
        SET p_result = '错误：选课记录不存在或无权操作'; LEAVE proc_label;
    END IF;
    SELECT offering_id, cur_students INTO v_locked_offering, v_current FROM course_offering
    WHERE offering_id = v_offering_id FOR UPDATE;
    SELECT status INTO v_status FROM enrollment
    WHERE enrollment_id = p_enrollment_id AND student_id = p_student_id FOR UPDATE;
    IF v_status = '退课' THEN
        -- Idempotent retry: the first request already returned the seat.
        SET p_result = '退课成功'; LEAVE proc_label;
    END IF;
    IF v_status != '在修' OR v_status IS NULL THEN
        SET p_result = '错误：该课程当前状态不允许退课'; LEAVE proc_label;
    END IF;
    IF v_locked_offering IS NULL OR v_current <= 0 THEN
        SET p_result = '错误：名额计数异常'; LEAVE proc_label;
    END IF;
    UPDATE enrollment SET status = '退课'
    WHERE enrollment_id = p_enrollment_id AND student_id = p_student_id AND status = '在修';
    IF ROW_COUNT() != 1 THEN
        SET p_result = '错误：该课程当前状态不允许退课'; LEAVE proc_label;
    END IF;
    UPDATE course_offering SET cur_students = cur_students - 1
    WHERE offering_id = v_offering_id AND cur_students > 0;
    IF ROW_COUNT() != 1 THEN
        SET p_result = '错误：名额计数异常'; LEAVE proc_label;
    END IF;
    SET p_result = '退课成功';
END proc_label //

DELIMITER ;


-- ============================================================
-- SP2: proc_CalculateStudentGPA — 计算学生GPA
-- 功能: 计算指定学生在指定学期的GPA和累计GPA
-- ============================================================
DELIMITER //

DROP PROCEDURE IF EXISTS proc_CalculateStudentGPA //

CREATE PROCEDURE proc_CalculateStudentGPA(
    IN  p_student_id    VARCHAR(20),
    IN  p_academic_year VARCHAR(9),
    IN  p_semester      VARCHAR(10)
)
BEGIN
    SELECT
        e.student_id,
        co.academic_year,
        co.semester,
        ROUND(SUM(c.credits * g.gpa) / NULLIF(SUM(c.credits), 0), 2) AS semester_gpa,
        SUM(c.credits) AS semester_credits,
        COUNT(DISTINCT e.enrollment_id) AS course_count
    FROM enrollment e
    INNER JOIN grade g ON e.enrollment_id = g.enrollment_id
    INNER JOIN course_offering co ON e.offering_id = co.offering_id
    INNER JOIN course c ON co.course_id = c.course_id
    WHERE e.student_id = p_student_id
      AND co.academic_year = p_academic_year
      AND co.semester = p_semester
      AND e.status IN ('已通过', '在修')
      AND g.gpa IS NOT NULL
    GROUP BY e.student_id, co.academic_year, co.semester;
END //

DELIMITER ;


-- ============================================================
-- SP3: proc_ChangeMajor — 专业变更
-- 功能: 事务保护下完成专业变更(更新学生专业+记录变更+更新班级)
-- ============================================================
DELIMITER //

DROP PROCEDURE IF EXISTS proc_ChangeMajor //

CREATE PROCEDURE proc_ChangeMajor(
    IN  p_student_id    VARCHAR(20),
    IN  p_new_major_id  INT,
    IN  p_new_class_id  INT,
    IN  p_reason        TEXT,
    IN  p_attachment    VARCHAR(255),
    OUT p_result        VARCHAR(200)
)
BEGIN
    DECLARE v_old_major_id INT;
    DECLARE v_old_class_id INT;

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        SET p_result = '错误：专业变更失败，事务已回滚';
    END;

    START TRANSACTION;

    -- 1. 获取学生当前专业和班级
    SELECT major_id, class_id INTO v_old_major_id, v_old_class_id
    FROM student WHERE student_id = p_student_id;

    IF v_old_major_id IS NULL THEN
        SET p_result = '错误：学生不存在';
        ROLLBACK;
    END IF;

    -- 2. 验证目标专业和目标班级存在且匹配
    IF NOT EXISTS (
        SELECT 1 FROM class
        WHERE class_id = p_new_class_id AND major_id = p_new_major_id
    ) THEN
        SET p_result = '错误：目标班级不属于目标专业';
        ROLLBACK;
    END IF;

    -- 3. 更新学生专业和班级
    UPDATE student
    SET major_id = p_new_major_id,
        class_id = p_new_class_id,
        updated_at = NOW()
    WHERE student_id = p_student_id;

    -- 4. 记录专业变更历史
    INSERT INTO major_change (
        student_id, old_major_id, new_major_id,
        change_date, reason, approval_status,
        attachment
    ) VALUES (
        p_student_id, v_old_major_id, p_new_major_id,
        CURDATE(), p_reason, '已通过',
        p_attachment
    );

    COMMIT;
    SET p_result = '专业变更成功';
END //

DELIMITER ;


-- ============================================================
-- SP4: proc_GraduateAudit — 毕业资格审核
-- 功能: 检查学生是否满足毕业条件(必修学分+总学分+绩点)
-- ============================================================
DELIMITER //

DROP PROCEDURE IF EXISTS proc_GraduateAudit //

CREATE PROCEDURE proc_GraduateAudit(
    IN  p_student_id VARCHAR(20),
    OUT p_qualified  TINYINT,
    OUT p_message    VARCHAR(500)
)
BEGIN
    DECLARE v_total_credits     DECIMAL(6,1) DEFAULT 0;
    DECLARE v_required_credits  DECIMAL(6,1);
    DECLARE v_cumulative_gpa    DECIMAL(4,2);
    DECLARE v_failed_count      INT DEFAULT 0;
    DECLARE v_status            VARCHAR(20);

    -- 获取学生信息
    SELECT status, education_length * 16 INTO v_status, v_required_credits
    FROM student WHERE student_id = p_student_id;

    IF v_status IS NULL THEN
        SET p_qualified = 0;
        SET p_message = '学生不存在';
    END IF;

    IF v_status != '在读' THEN
        SET p_qualified = 0;
        SET p_message = CONCAT('学生当前状态为"', v_status, '"，非在读状态');
    END IF;

    -- 计算已获学分(状态为"已通过"的课程)
    SELECT IFNULL(SUM(c.credits), 0) INTO v_total_credits
    FROM enrollment e
    INNER JOIN course_offering co ON e.offering_id = co.offering_id
    INNER JOIN course c ON co.course_id = c.course_id
    WHERE e.student_id = p_student_id AND e.status = '已通过';

    -- 计算累计GPA
    SELECT IFNULL(ROUND(SUM(c.credits * g.gpa) / NULLIF(SUM(c.credits), 0), 2), 0)
    INTO v_cumulative_gpa
    FROM enrollment e
    INNER JOIN grade g ON e.enrollment_id = g.enrollment_id
    INNER JOIN course_offering co ON e.offering_id = co.offering_id
    INNER JOIN course c ON co.course_id = c.course_id
    WHERE e.student_id = p_student_id AND g.gpa IS NOT NULL;

    -- 统计未通过必修课数量
    SELECT COUNT(*) INTO v_failed_count
    FROM enrollment e
    INNER JOIN course_offering co ON e.offering_id = co.offering_id
    INNER JOIN course c ON co.course_id = c.course_id
    WHERE e.student_id = p_student_id
      AND c.course_type = '必修'
      AND e.status = '未通过';

    -- 判断毕业资格
    IF v_total_credits >= v_required_credits AND v_cumulative_gpa >= 2.0 AND v_failed_count = 0 THEN
        SET p_qualified = 1;
        SET p_message = CONCAT('审核通过。已修学分：', v_total_credits,
                               '，累计GPA：', v_cumulative_gpa,
                               '，未通过必修课：0');
    ELSE
        SET p_qualified = 0;
        SET p_message = CONCAT('不满足毕业条件。已修学分：', v_total_credits,
                               '(需', v_required_credits, ')，累计GPA：', v_cumulative_gpa,
                               '(需≥2.0，4.3制)，未通过必修课：', v_failed_count);
    END IF;
END //

DELIMITER ;
