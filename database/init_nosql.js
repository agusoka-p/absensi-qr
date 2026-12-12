// Skrip inisialisasi database MongoDB: db_absenqr_nosql
// Jalankan: mongosh --file database/init_nosql.js

db = db.getSiblingDB("db_absenqr_nosql");
db.dropDatabase();

// =============================================================================
// 1. COLLECTIONS + $jsonSchema VALIDATORS
// =============================================================================

db.createCollection("qr_tokens", {
    validationLevel: "strict",
    validationAction: "error",
    validator: {
        $jsonSchema: {
            bsonType: "object",
            required: ["session_id", "event_id", "token_hash", "issued_by", "expires_at", "created_at"],
            additionalProperties: false,
            properties: {
                _id: { bsonType: "objectId" },
                session_id: { bsonType: ["int", "long"], minimum: 1 },
                event_id: { bsonType: ["int", "long"], minimum: 1 },
                token_hash: { bsonType: "string", minLength: 64, maxLength: 64 },
                issued_by: { bsonType: ["int", "long"], minimum: 1 },
                expires_at: { bsonType: "date" },
                created_at: { bsonType: "date" }
            }
        }
    }
});

db.createCollection("attendances", {
    validationLevel: "strict",
    validationAction: "error",
    validator: {
        $jsonSchema: {
            bsonType: "object",
            required: [
                "session_id", "event_id", "student_id", "student_snapshot",
                "status", "check_in_at", "check_out_at", "gps",
                "qr_verification", "manual_correction", "created_at", "updated_at"
            ],
            additionalProperties: false,
            properties: {
                _id: { bsonType: "objectId" },
                session_id: { bsonType: ["int", "long"], minimum: 1 },
                event_id: { bsonType: ["int", "long"], minimum: 1 },
                student_id: { bsonType: ["int", "long"], minimum: 1 },
                student_snapshot: {
                    bsonType: "object",
                    required: ["nim", "full_name", "study_program_code", "faculty_code", "semester"],
                    additionalProperties: false,
                    properties: {
                        nim: { bsonType: "string", minLength: 1 },
                        full_name: { bsonType: "string", minLength: 1 },
                        study_program_code: { bsonType: "string", minLength: 1 },
                        faculty_code: { bsonType: "string", minLength: 1 },
                        semester: { bsonType: ["int", "long"], minimum: 1, maximum: 14 }
                    }
                },
                status: { enum: ["present", "late", "excused", "absent"] },
                check_in_at: { bsonType: ["date", "null"] },
                check_out_at: { bsonType: ["date", "null"] },
                gps: {
                    bsonType: ["object", "null"],
                    required: ["point", "distance_m"],
                    additionalProperties: false,
                    properties: {
                        point: {
                            bsonType: "object",
                            required: ["type", "coordinates"],
                            additionalProperties: false,
                            properties: {
                                type: { enum: ["Point"] },
                                coordinates: {
                                    bsonType: "array",
                                    minItems: 2,
                                    maxItems: 2,
                                    items: { bsonType: ["double", "int", "long", "decimal"] }
                                }
                            }
                        },
                        distance_m: { bsonType: ["double", "int", "long", "decimal"], minimum: 0 }
                    }
                },
                qr_verification: {
                    bsonType: ["object", "null"],
                    required: ["qr_token_id", "device_hash", "verified_at"],
                    additionalProperties: false,
                    properties: {
                        qr_token_id: { bsonType: "string", minLength: 1 },
                        device_hash: { bsonType: "string", minLength: 8, maxLength: 64 },
                        verified_at: { bsonType: "date" }
                    }
                },
                manual_correction: {
                    bsonType: ["object", "null"],
                    required: ["note", "updated_by", "updated_at"],
                    additionalProperties: false,
                    properties: {
                        note: { bsonType: "string", minLength: 1 },
                        updated_by: { bsonType: ["int", "long"], minimum: 1 },
                        updated_at: { bsonType: "date" }
                    }
                },
                created_at: { bsonType: "date" },
                updated_at: { bsonType: "date" }
            }
        }
    }
});

db.createCollection("verification_logs", {
    validationLevel: "strict",
    validationAction: "error",
    validator: {
        $jsonSchema: {
            bsonType: "object",
            required: ["session_id", "event_id", "student_id", "attempt_result", "gps_distance_m", "device_hash", "reason", "created_at"],
            additionalProperties: false,
            properties: {
                _id: { bsonType: "objectId" },
                session_id: { bsonType: ["int", "long"], minimum: 1 },
                event_id: { bsonType: ["int", "long"], minimum: 1 },
                student_id: { bsonType: ["int", "long"], minimum: 1 },
                attempt_result: {
                    enum: [
                        "accepted",
                        "rejected_out_of_radius",
                        "rejected_invalid_qr",
                        "rejected_expired_qr",
                        "rejected_device_used",
                        "rejected_session_closed",
                        "rejected_not_participant",
                        "rejected_duplicate"
                    ]
                },
                gps_distance_m: { bsonType: ["double", "int", "long", "decimal", "null"], minimum: 0 },
                device_hash: { bsonType: ["string", "null"] },
                reason: { bsonType: ["string", "null"] },
                created_at: { bsonType: "date" }
            }
        }
    }
});

// =============================================================================
// 2. INDEXES & TTL
// =============================================================================

db.qr_tokens.createIndex({ token_hash: 1 }, { unique: true, name: "uq_qr_token_hash" });
db.qr_tokens.createIndex({ session_id: 1, expires_at: -1 }, { name: "idx_qr_session_expiry" });
db.qr_tokens.createIndex({ expires_at: 1 }, { expireAfterSeconds: 0, name: "ttl_qr_expires" });

db.attendances.createIndex({ session_id: 1, student_id: 1 }, { unique: true, name: "uq_att_session_student" });
db.attendances.createIndex(
    { session_id: 1, "qr_verification.device_hash": 1 },
    {
        unique: true,
        partialFilterExpression: { "qr_verification.device_hash": { $type: "string" } },
        name: "uq_att_session_device"
    }
);
db.attendances.createIndex({ event_id: 1, status: 1 }, { name: "idx_att_event_status" });
db.attendances.createIndex({ student_id: 1, check_in_at: -1 }, { name: "idx_att_student_checkin" });
db.attendances.createIndex({ "gps.point": "2dsphere" }, { sparse: true, name: "idx_att_gps_2dsphere" });

db.verification_logs.createIndex({ session_id: 1, created_at: -1 }, { name: "idx_vlog_session_time" });
db.verification_logs.createIndex({ student_id: 1, created_at: -1 }, { name: "idx_vlog_student_time" });
db.verification_logs.createIndex({ created_at: 1 }, { expireAfterSeconds: 7776000, name: "ttl_vlog_90d" });

// =============================================================================
// 3. SEED DATA (ID referensi selaras dengan db_absenqr_sql)
// =============================================================================

const now = new Date();

db.attendances.insertMany([
    {
        session_id: NumberInt(1),
        event_id: NumberInt(1),
        student_id: NumberInt(4),
        student_snapshot: {
            nim: "2315101001",
            full_name: "Komang Adi",
            study_program_code: "TI",
            faculty_code: "FTK",
            semester: NumberInt(5)
        },
        status: "present",
        check_in_at: new Date("2026-12-12T01:05:00Z"),
        check_out_at: null,
        gps: {
            point: { type: "Point", coordinates: [115.088210, -8.116510] },
            distance_m: 1.6
        },
        qr_verification: {
            qr_token_id: "seed_qr_1_4",
            device_hash: "seed-device-student-4",
            verified_at: new Date("2026-12-12T01:05:00Z")
        },
        manual_correction: null,
        created_at: new Date("2026-12-12T01:05:00Z"),
        updated_at: new Date("2026-12-12T01:05:00Z")
    },
    {
        session_id: NumberInt(1),
        event_id: NumberInt(1),
        student_id: NumberInt(5),
        student_snapshot: {
            nim: "2315101002",
            full_name: "Putu Sari",
            study_program_code: "SI",
            faculty_code: "FTK",
            semester: NumberInt(5)
        },
        status: "late",
        check_in_at: new Date("2026-12-12T01:22:10Z"),
        check_out_at: null,
        gps: {
            point: { type: "Point", coordinates: [115.088300, -8.116600] },
            distance_m: 15.6
        },
        qr_verification: {
            qr_token_id: "seed_qr_1_5",
            device_hash: "seed-device-student-5",
            verified_at: new Date("2026-12-12T01:22:10Z")
        },
        manual_correction: null,
        created_at: new Date("2026-12-12T01:22:10Z"),
        updated_at: new Date("2026-12-12T01:22:10Z")
    },
    {
        session_id: NumberInt(2),
        event_id: NumberInt(2),
        student_id: NumberInt(4),
        student_snapshot: {
            nim: "2315101001",
            full_name: "Komang Adi",
            study_program_code: "TI",
            faculty_code: "FTK",
            semester: NumberInt(5)
        },
        status: "present",
        check_in_at: new Date("2026-12-11T05:04:00Z"),
        check_out_at: new Date("2026-12-11T07:58:00Z"),
        gps: {
            point: { type: "Point", coordinates: [115.087520, -8.117210] },
            distance_m: 2.5
        },
        qr_verification: {
            qr_token_id: "seed_qr_2_4",
            device_hash: "seed-device-student-4",
            verified_at: new Date("2026-12-11T05:04:00Z")
        },
        manual_correction: null,
        created_at: new Date("2026-12-11T05:04:00Z"),
        updated_at: new Date("2026-12-11T07:58:00Z")
    },
    {
        session_id: NumberInt(2),
        event_id: NumberInt(2),
        student_id: NumberInt(5),
        student_snapshot: {
            nim: "2315101002",
            full_name: "Putu Sari",
            study_program_code: "SI",
            faculty_code: "FTK",
            semester: NumberInt(5)
        },
        status: "absent",
        check_in_at: null,
        check_out_at: null,
        gps: null,
        qr_verification: null,
        manual_correction: null,
        created_at: new Date("2026-12-11T08:05:00Z"),
        updated_at: new Date("2026-12-11T08:05:00Z")
    }
]);

db.verification_logs.insertMany([
    {
        session_id: NumberInt(1),
        event_id: NumberInt(1),
        student_id: NumberInt(6),
        attempt_result: "rejected_out_of_radius",
        gps_distance_m: 184.5,
        device_hash: "seed-device-student-6",
        reason: "Jarak 184.5 m melebihi batas radius 100 m",
        created_at: now
    },
    {
        session_id: NumberInt(1),
        event_id: NumberInt(1),
        student_id: NumberInt(4),
        attempt_result: "accepted",
        gps_distance_m: 1.6,
        device_hash: "seed-device-student-4",
        reason: null,
        created_at: now
    }
]);

printjson({
    database: db.getName(),
    counts: {
        qr_tokens: db.qr_tokens.countDocuments(),
        attendances: db.attendances.countDocuments(),
        verification_logs: db.verification_logs.countDocuments()
    }
});
