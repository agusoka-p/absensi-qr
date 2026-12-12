SET NAMES utf8mb4;
SET time_zone = '+00:00';

DROP DATABASE IF EXISTS db_absenqr_sql;
CREATE DATABASE db_absenqr_sql
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;
USE db_absenqr_sql;

-- =============================================================================
-- 1. TABLES (8 Tabel 3NF — Master, Organisasi, Kegiatan, Sesi, Peserta)
-- =============================================================================

CREATE TABLE users (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    full_name     VARCHAR(150)    NOT NULL,
    email         VARCHAR(150)    NOT NULL,
    password_hash VARCHAR(255)    NOT NULL,
    role          ENUM('admin', 'organizer', 'student') NOT NULL,
    status        ENUM('active', 'inactive', 'suspended') NOT NULL DEFAULT 'active',
    created_at    DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    updated_at    DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
    PRIMARY KEY (id),
    UNIQUE KEY uq_users_email (email),
    CONSTRAINT chk_users_email_format CHECK (email LIKE '%@%.%')
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE faculties (
    id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
    code       VARCHAR(20)  NOT NULL,
    name       VARCHAR(150) NOT NULL,
    created_at DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    updated_at DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
    PRIMARY KEY (id),
    UNIQUE KEY uq_faculties_code (code),
    UNIQUE KEY uq_faculties_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE study_programs (
    id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
    faculty_id INT UNSIGNED NOT NULL,
    code       VARCHAR(20)  NOT NULL,
    name       VARCHAR(150) NOT NULL,
    created_at DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    updated_at DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
    PRIMARY KEY (id),
    UNIQUE KEY uq_study_programs_code (code),
    UNIQUE KEY uq_study_programs_faculty_name (faculty_id, name),
    CONSTRAINT fk_study_programs_faculty
        FOREIGN KEY (faculty_id) REFERENCES faculties (id)
        ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE students (
    user_id          BIGINT UNSIGNED   NOT NULL,
    nim              VARCHAR(30)       NOT NULL,
    study_program_id INT UNSIGNED      NOT NULL,
    semester         TINYINT UNSIGNED  NOT NULL,
    entry_year       SMALLINT UNSIGNED NOT NULL,
    phone            VARCHAR(20)       NULL,
    created_at       DATETIME(3)       NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    updated_at       DATETIME(3)       NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
    PRIMARY KEY (user_id),
    UNIQUE KEY uq_students_nim (nim),
    CONSTRAINT fk_students_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT fk_students_prodi
        FOREIGN KEY (study_program_id) REFERENCES study_programs (id)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT chk_students_semester CHECK (semester BETWEEN 1 AND 14),
    CONSTRAINT chk_students_entry_year CHECK (entry_year BETWEEN 2000 AND 2100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE organizers (
    user_id           BIGINT UNSIGNED NOT NULL,
    organization_name VARCHAR(150)    NOT NULL,
    organization_type ENUM('bem', 'hmj', 'ukm', 'fakultas', 'kampus', 'lainnya') NOT NULL,
    phone             VARCHAR(20)     NULL,
    created_at        DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    updated_at        DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
    PRIMARY KEY (user_id),
    CONSTRAINT fk_organizers_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE events (
    id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    title        VARCHAR(200)    NOT NULL,
    description  TEXT            NULL,
    organizer_id BIGINT UNSIGNED NOT NULL,
    status       ENUM('draft', 'published', 'completed', 'cancelled') NOT NULL DEFAULT 'draft',
    created_at   DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    updated_at   DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
    PRIMARY KEY (id),
    CONSTRAINT fk_events_organizer
        FOREIGN KEY (organizer_id) REFERENCES users (id)
        ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE event_sessions (
    id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    event_id          BIGINT UNSIGNED NOT NULL,
    title             VARCHAR(200)    NOT NULL,
    location_name     VARCHAR(150)    NOT NULL,
    latitude          DECIMAL(9, 6)   NULL,
    longitude         DECIMAL(9, 6)   NULL,
    radius_m          INT UNSIGNED    NULL,
    checkin_open_at   DATETIME(3)     NOT NULL,
    late_after        DATETIME(3)     NOT NULL,
    checkin_close_at  DATETIME(3)     NOT NULL,
    checkout_open_at  DATETIME(3)     NULL,
    checkout_close_at DATETIME(3)     NULL,
    status            ENUM('active', 'cancelled') NOT NULL DEFAULT 'active',
    is_finalized      BOOLEAN         NOT NULL DEFAULT FALSE,
    created_at        DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    updated_at        DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
    PRIMARY KEY (id),
    CONSTRAINT fk_sessions_event
        FOREIGN KEY (event_id) REFERENCES events (id)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT chk_sessions_lat CHECK (latitude IS NULL OR latitude BETWEEN -90.000000 AND 90.000000),
    CONSTRAINT chk_sessions_lng CHECK (longitude IS NULL OR longitude BETWEEN -180.000000 AND 180.000000),
    CONSTRAINT chk_sessions_radius CHECK (radius_m IS NULL OR radius_m BETWEEN 5 AND 5000),
    CONSTRAINT chk_sessions_geo_bundle CHECK (
        (latitude IS NULL AND longitude IS NULL AND radius_m IS NULL)
        OR (latitude IS NOT NULL AND longitude IS NOT NULL AND radius_m IS NOT NULL)
    ),
    CONSTRAINT chk_sessions_time_order CHECK (
        checkin_open_at <= late_after
        AND late_after <= checkin_close_at
        AND checkin_open_at < checkin_close_at
    ),
    CONSTRAINT chk_sessions_checkout_order CHECK (
        (checkout_open_at IS NULL AND checkout_close_at IS NULL)
        OR (
            checkout_open_at IS NOT NULL
            AND checkout_close_at IS NOT NULL
            AND checkin_close_at <= checkout_open_at
            AND checkout_open_at < checkout_close_at
        )
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE event_participants (
    event_id      BIGINT UNSIGNED NOT NULL,
    student_id    BIGINT UNSIGNED NOT NULL,
    registered_at DATETIME(3)     NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    PRIMARY KEY (event_id, student_id),
    CONSTRAINT fk_participants_event
        FOREIGN KEY (event_id) REFERENCES events (id)
        ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT fk_participants_student
        FOREIGN KEY (student_id) REFERENCES students (user_id)
        ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- =============================================================================
-- 2. INDEXES
-- =============================================================================

CREATE INDEX idx_users_role_status       ON users (role, status);
CREATE INDEX idx_students_prodi_sem      ON students (study_program_id, semester);
CREATE INDEX idx_events_org_status       ON events (organizer_id, status);
CREATE INDEX idx_sessions_event_checkin  ON event_sessions (event_id, checkin_open_at);
CREATE INDEX idx_sessions_status_checkin ON event_sessions (status, checkin_open_at);
CREATE INDEX idx_participants_student    ON event_participants (student_id);

-- =============================================================================
-- 3. TRIGGERS (Penegakan Spesialisasi Role)
-- =============================================================================

DELIMITER $$

CREATE TRIGGER trg_students_check_role
BEFORE INSERT ON students
FOR EACH ROW
BEGIN
    DECLARE v_role VARCHAR(20);
    SELECT role INTO v_role FROM users WHERE id = NEW.user_id;
    IF v_role IS NULL OR v_role <> 'student' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Profil mahasiswa hanya boleh terhubung ke pengguna dengan role student';
    END IF;
END$$

CREATE TRIGGER trg_organizers_check_role
BEFORE INSERT ON organizers
FOR EACH ROW
BEGIN
    DECLARE v_role VARCHAR(20);
    SELECT role INTO v_role FROM users WHERE id = NEW.user_id;
    IF v_role IS NULL OR v_role <> 'organizer' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Profil panitia hanya boleh terhubung ke pengguna dengan role organizer';
    END IF;
END$$

DELIMITER ;

-- =============================================================================
-- 4. SEED DATA (Password seluruh akun: password123)
-- =============================================================================

INSERT INTO faculties (id, code, name) VALUES
    (1, 'FTK', 'Fakultas Teknik dan Kejuruan'),
    (2, 'FE',  'Fakultas Ekonomi');

INSERT INTO study_programs (id, faculty_id, code, name) VALUES
    (1, 1, 'TI',  'Teknik Informatika'),
    (2, 1, 'SI',  'Sistem Informasi'),
    (3, 2, 'MNJ', 'Manajemen');

INSERT INTO users (id, full_name, email, password_hash, role, status) VALUES
    (1, 'Admin Kampus',     'admin@kampus.ac.id',          'scrypt$f24d020f071191ede65039efcec92d59$dcbdf31eea06cdff83d5f27b310e6f9cc452b66db41c087ea5f6262fb38ba4b27e87584fa4af54d849375c4b4807d8aefae308091de9113a06d0fe18e41300e3', 'admin',     'active'),
    (2, 'Ketua BEM',        'bem@kampus.ac.id',            'scrypt$5c26dbc425cdf3ae2e6a72721586ff75$d564a32ec2f54bd252f19dd85e9249a36f5e540256b16d150f5db8749ca122ba6cc385516e1692948cb4459fc5e023c5147c6e440ef35492f7414846eeb857c7', 'organizer', 'active'),
    (3, 'Panitia HMJ TI',   'hmjti@kampus.ac.id',          'scrypt$7dce6a2bc3ca4d99842448fb4081b4b4$47da18e7ca0f3481dab31d5a8c9e975d1eb5600a1a8335e871a3db778c1dc1dad1b3a44eba031b12eeb413040fc4f2defa996eae2dd0aa19b05b542239a9fef8', 'organizer', 'active'),
    (4, 'Komang Adi',       'komang@student.kampus.ac.id', 'scrypt$a002b519449318930a6ea15e57ae3139$149d8834a442e0a608d1b997b7a8074b4a2a799d9cb3bb90f18208bb5c3f84cfe08beb0d5f18091174efcda24a9411bcec7796868708d29023b178dea05f900c', 'student',   'active'),
    (5, 'Putu Sari',        'putu@student.kampus.ac.id',   'scrypt$fc561a25fd8860718d513bbe4276346f$17f6135994d76e013d8ebff830f1875053694ab42f1587f86bad20a5b0791a4b24ff2467d0568281186f618efff2b6e25b232afd283e755280f4370b1cb66a16', 'student',   'active'),
    (6, 'Made Wijaya',      'made@student.kampus.ac.id',   'scrypt$4fbe8597f477fa7f7977da2fd6245b93$a53f0ed7f9cc81a5dc5ed058a778a2afc65520950fe9fd544404290775d0f1b9773d4347f54b8bb18f674cca92767dea4efb639f706c6b3ca2eebefc6f3124a3', 'student',   'active');

INSERT INTO students (user_id, nim, study_program_id, semester, entry_year, phone) VALUES
    (4, '2315101001', 1, 5, 2024, '081234567001'),
    (5, '2315101002', 2, 5, 2024, '081234567002'),
    (6, '2315102003', 3, 3, 2025, '081234567003');

INSERT INTO organizers (user_id, organization_name, organization_type, phone) VALUES
    (2, 'BEM Universitas',        'bem', '081299887701'),
    (3, 'HMJ Teknik Informatika', 'hmj', '081299887702');

INSERT INTO events (id, title, description, organizer_id, status) VALUES
    (1, 'Seminar Nasional AI Kampus',  'Seminar implementasi kecerdasan buatan di dunia industri.', 2, 'published'),
    (2, 'Workshop Database Polyglot',  'Praktik arsitektur gabungan MySQL dan MongoDB.',          3, 'completed');

INSERT INTO event_sessions (id, event_id, title, location_name, latitude, longitude, radius_m, checkin_open_at, late_after, checkin_close_at, checkout_open_at, checkout_close_at, status, is_finalized) VALUES
    (1, 1, 'Sesi Utama Pagi',    'Auditorium Kampus',  -8.116500, 115.088200, 100, DATE_SUB(UTC_TIMESTAMP(3), INTERVAL 30 MINUTE), DATE_ADD(UTC_TIMESTAMP(3), INTERVAL 15 MINUTE), DATE_ADD(UTC_TIMESTAMP(3), INTERVAL 4 HOUR), NULL,                      NULL,                      'active', FALSE),
    (2, 2, 'Sesi Praktik Siang', 'Gedung Seminar FTK', NULL,      NULL,       NULL, '2026-12-11 04:30:00.000', '2026-12-11 05:15:00.000', '2026-12-11 06:00:00.000', '2026-12-11 07:30:00.000', '2026-12-11 08:30:00.000', 'active', TRUE);

INSERT INTO event_participants (event_id, student_id) VALUES
    (1, 4),
    (1, 5),
    (1, 6),
    (2, 4),
    (2, 5);
