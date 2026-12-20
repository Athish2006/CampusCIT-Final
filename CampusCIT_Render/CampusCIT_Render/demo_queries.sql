-- Run these individually in pgAdmin Query Tool while connected to campuscit.
-- 1. View departments stored by the HTML form or portal.
SELECT * FROM department ORDER BY dept_id;

-- 2. Join students and their departments.
SELECT u.full_name, u.email, d.dept_name
FROM "user" u JOIN department d ON u.dept_id = d.dept_id
WHERE u.role = 'STUDENT'
ORDER BY u.full_name;

-- 3. Schedule combining three related tables (event, event_schedule, venue).
SELECT e.event_name, s.event_date, s.start_time, s.end_time, v.venue_name
FROM event_schedule s
JOIN event e ON e.event_id = s.event_id
JOIN venue v ON v.venue_id = s.venue_id
ORDER BY s.event_date, s.start_time;

-- 4. Registration and attendance report: LEFT JOIN keeps unmarked records.
SELECT e.event_name, u.full_name, r.registration_status,
       COALESCE(a.attendance_status, 'UNMARKED') AS attendance
FROM registration r JOIN event e ON e.event_id = r.event_id
JOIN "user" u ON u.user_id = r.user_id
LEFT JOIN attendance a ON a.registration_id = r.registration_id
ORDER BY e.event_name, u.full_name;

-- 5. GROUP BY and conditional aggregation; all events including those with zero registrations.
SELECT e.event_name, e.max_participants,
       COUNT(r.registration_id) FILTER (WHERE r.registration_status='CONFIRMED') AS registered,
       COUNT(a.registration_id) FILTER (WHERE a.attendance_status='PRESENT' AND r.registration_status='CONFIRMED') AS present
FROM event e
LEFT JOIN registration r ON r.event_id=e.event_id
LEFT JOIN attendance a ON a.registration_id=r.registration_id
GROUP BY e.event_id, e.event_name, e.max_participants
ORDER BY e.event_name;

-- 6. Staff assigned to events.
SELECT u.full_name, e.event_name, a.assignment_role
FROM event_assignment a JOIN event e ON e.event_id=a.event_id
JOIN "user" u ON u.user_id=a.user_id
ORDER BY e.event_name, a.assignment_role;

-- 7. Safe transaction demonstration: the final ROLLBACK undoes the INSERT.
BEGIN;
INSERT INTO department(dept_name) VALUES ('Temporary SQL demonstration');
SELECT * FROM department WHERE dept_name='Temporary SQL demonstration';
ROLLBACK;
