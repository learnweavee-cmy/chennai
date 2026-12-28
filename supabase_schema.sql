-- CFRSI portal tables for Supabase (Postgres). Safe to run more than once.
CREATE TABLE IF NOT EXISTS students (
    id BIGSERIAL PRIMARY KEY,
    center_name TEXT NOT NULL,
    grow_batch_no TEXT NOT NULL,
    aspirant_id TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    counselling_status TEXT NOT NULL CHECK (counselling_status IN ('Completed','Not Completed')),
    mobile TEXT NOT NULL UNIQUE,
    skillfy_mobile TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    date_of_birth DATE NOT NULL,
    batch_start_date DATE NOT NULL,
    gender TEXT NOT NULL,
    qualification TEXT NOT NULL,
    college_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS admins (
    id BIGSERIAL PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS course_batches (
    id BIGSERIAL PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    duration_months INTEGER NOT NULL DEFAULT 3,
    learning_hours INTEGER NOT NULL DEFAULT 540,
    fee TEXT NOT NULL DEFAULT 'Zero-fee classroom training',
    eligibility TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS registrations (
    id BIGSERIAL PRIMARY KEY,
    registration_id TEXT NOT NULL UNIQUE,
    student_id BIGINT NOT NULL UNIQUE REFERENCES students(id) ON DELETE CASCADE,
    batch_id BIGINT NOT NULL REFERENCES course_batches(id),
    status TEXT NOT NULL DEFAULT 'New',
    registered_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS application_status (
    id BIGSERIAL PRIMARY KEY,
    registration_id BIGINT NOT NULL REFERENCES registrations(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    changed_by TEXT NOT NULL,
    note TEXT,
    changed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS announcements (
    id BIGSERIAL PRIMARY KEY,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    audience TEXT NOT NULL DEFAULT 'all',
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS books (
    id BIGSERIAL PRIMARY KEY,
    book_code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'General',
    total_copies INTEGER NOT NULL DEFAULT 1 CHECK(total_copies >= 0),
    description TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS book_requests (
    id BIGSERIAL PRIMARY KEY,
    student_id BIGINT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    book_id BIGINT NOT NULL REFERENCES books(id),
    request_note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK(status IN ('Pending','Approved','Rejected','Issued','Returned')),
    requested_at TEXT NOT NULL,
    reviewed_at TEXT,
    reviewed_by BIGINT REFERENCES admins(id),
    admin_note TEXT
);
CREATE INDEX IF NOT EXISTS idx_book_requests_student ON book_requests(student_id, id);
CREATE INDEX IF NOT EXISTS idx_book_requests_book_status ON book_requests(book_id, status);

-- Block Supabase's public REST API from these tables. The Flask server connects as the
-- table owner, so it is not affected.
ALTER TABLE students ENABLE ROW LEVEL SECURITY;
ALTER TABLE admins ENABLE ROW LEVEL SECURITY;
ALTER TABLE course_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE registrations ENABLE ROW LEVEL SECURITY;
ALTER TABLE application_status ENABLE ROW LEVEL SECURITY;
ALTER TABLE announcements ENABLE ROW LEVEL SECURITY;
ALTER TABLE books ENABLE ROW LEVEL SECURITY;
ALTER TABLE book_requests ENABLE ROW LEVEL SECURITY;
