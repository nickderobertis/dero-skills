CREATE TABLE members (id, has_left);
INSERT INTO members VALUES (1, 0), (2, 1);
CREATE TABLE loans (id, member);
INSERT INTO loans VALUES (10, 1), (20, 2), (21, 2);
