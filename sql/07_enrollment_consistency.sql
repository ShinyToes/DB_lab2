-- Apply to the intended database with mysql CLI after selecting it.
-- Replaces only these two routines. No data rewrite or internal COMMIT.
-- Requires existing enrollment INSERT trigger and unique(student_id, offering_id).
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
