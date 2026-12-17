# API Sample Responses

All responses captured from live endpoints on **2026-02-17**.
School 1 = "The Focus Montessori and School - Branch 1" (real data).
School 37 = "SEED_TEST_School_Alpha" (seed/test data).

> **Pagination format** (all list endpoints):
> ```json
> { "count": N, "next": "url|null", "previous": "url|null", "results": [...] }
> ```

---

## Auth & Users

### POST /api/auth/login/
```json
{
  "refresh": "eyJhbGciOiJIUzI1NiIs...",
  "access": "eyJhbGciOiJIUzI1NiIs...",
  "user": {
    "id": 4,
    "username": "focus3899",
    "email": "shahmir3899@yahoo.com",
    "role": "SCHOOL_ADMIN",
    "role_display": "School Admin",
    "school_id": 2,
    "school_name": "The Focus Montessori and School - Branch 2",
    "is_super_admin": false,
    "organization_id": null,
    "organization_name": null,
    "schools": [
      {
        "id": 1,
        "name": "The Focus Montessori and School - Branch 1",
        "role": "SCHOOL_ADMIN",
        "is_default": true,
        "enabled_modules": {
          "attendance": true, "finance": true, "hr": true,
          "academics": true, "examinations": true, "students": true,
          "notifications": true, "parents": false, "admissions": true,
          "lms": false, "transport": false, "library": false,
          "hostel": false, "inventory": false
        }
      }
    ]
  }
}
```

### GET /api/auth/me/
```json
{
  "id": 4,
  "username": "focus3899",
  "email": "shahmir3899@yahoo.com",
  "first_name": "Syed Shah",
  "last_name": "Mir Ul Hassan",
  "role": "SCHOOL_ADMIN",
  "role_display": "School Admin",
  "school": 1,
  "school_id": 1,
  "school_details": {
    "id": 1,
    "name": "The Focus Montessori and School - Branch 1",
    "subdomain": "focus",
    "logo": null,
    "enabled_modules": { "hr": true, "finance": true, "students": true, "academics": true, "admissions": true, "attendance": true, "examinations": true, "notifications": true }
  },
  "phone": "03339658703",
  "profile_photo_url": null,
  "is_super_admin": false,
  "is_school_admin": true,
  "is_staff_member": false,
  "organization": null,
  "organization_name": null,
  "schools": [ "...same as login response..." ]
}
```

---

## Schools

### GET /api/schools/current/
```json
{
  "id": 1,
  "name": "The Focus Montessori and School - Branch 1",
  "subdomain": "focus",
  "logo": null,
  "letterhead_url": null,
  "address": "Usterzai Payan Kohat",
  "contact_email": "thefocus2018@gmail.com",
  "contact_phone": "03329831884",
  "whatsapp_sender_id": "",
  "enabled_modules": {
    "hr": true, "finance": true, "students": true, "academics": true,
    "admissions": true, "attendance": true, "examinations": true, "notifications": true
  },
  "mark_mappings": {
    "LATE": [],
    "LEAVE": ["Le", "LE", "le", "L"],
    "ABSENT": ["A", "a", "✗", "✘", "X", "AA"],
    "PRESENT": ["P", "p", "✓", "✔", "/", "1", "PP"],
    "default": "ABSENT"
  },
  "register_config": {
    "orientation": "rows_are_students",
    "data_start_col": 2, "data_start_row": 1,
    "date_header_row": 0, "roll_number_col": 1, "student_name_col": 0
  }
}
```

### GET /api/schools/mark_mappings/
```json
{
  "mark_mappings": {
    "LATE": [],
    "LEAVE": ["Le", "LE", "le", "L"],
    "ABSENT": ["A", "a", "✗", "✘", "X", "AA"],
    "PRESENT": ["P", "p", "✓", "✔", "/", "1", "PP"],
    "default": "ABSENT"
  },
  "school_name": "The Focus Montessori and School - Branch 1"
}
```

### POST /api/schools/upload_asset/
FormData: `file` (image) + `asset_type` ('logo' or 'letterhead'). Admin only.
```json
{
  "url": "https://<supabase-url>/storage/v1/object/public/atten-reg/school-assets/1/logo.png",
  "asset_type": "logo",
  "message": "logo uploaded successfully"
}
```

### DELETE /api/schools/delete_asset/?asset_type=logo
```json
{
  "message": "logo removed successfully"
}
```

### GET /api/schools/exam_config/
```json
{
  "exam_config": {
    "weighted_average_enabled": false
  },
  "school_name": "The Focus Montessori and School - Branch 1"
}
```

### PUT /api/schools/exam_config/
```json
// Request
{ "weighted_average_enabled": true }

// Response
{
  "success": true,
  "message": "Exam configuration updated successfully.",
  "exam_config": {
    "weighted_average_enabled": true
  }
}
```

### GET /api/schools/completion/
```json
{
  "overall_percentage": 62,
  "total_steps": 30,
  "completed_steps": 19,
  "modules": [
    {
      "key": "students",
      "label": "Students & Classes",
      "percentage": 100,
      "steps": [
        { "name": "Classes created", "completed": true, "count": 8, "link": "/classes" },
        { "name": "Students added", "completed": true, "count": 142, "link": "/students" }
      ]
    }
  ]
}
```

---

## Classes

### GET /api/classes/
```json
{
  "count": 17,
  "results": [
    {
      "id": 1,
      "school": 1,
      "school_name": "The Focus Montessori and School - Branch 1",
      "name": "Playgroup",
      "section": "",
      "grade_level": 0,
      "is_active": true,
      "student_count": 34,
      "created_at": "2026-02-03T09:35:53.701239+05:00",
      "updated_at": "2026-02-03T09:35:53.701252+05:00"
    }
  ]
}
```

---

## Students

### GET /api/students/
Query params: `class_obj`, `session_class_id`, `academic_year`, `search`, `status`, `is_active`, `page_size`

Notes:
- When `academic_year` is provided, class and roll fields are enrollment-scoped for that year.
- Repeat is treated as enrollment/history context (`StudentEnrollment.status` + promotion events), while `Student.status` remains operational snapshot state.
```json
{
  "count": 382,
  "results": [
    {
      "id": 182,
      "school": 1,
      "school_name": "The Focus Montessori and School - Branch 1",
      "class_obj": 1,
      "class_name": "Playgroup",
      "roll_number": "1",
      "name": "Eshaal Fatima",
      "admission_number": "",
      "admission_date": null,
      "date_of_birth": null,
      "gender": "",
      "blood_group": "",
      "address": "",
      "previous_school": "",
      "parent_phone": "",
      "parent_name": "",
      "guardian_name": "",
      "guardian_relation": "",
      "guardian_phone": "",
      "guardian_email": "",
      "guardian_occupation": "",
      "guardian_address": "",
      "emergency_contact": "",
      "is_active": true,
      "status": "ACTIVE",
      "status_date": null,
      "status_reason": "",
      "has_user_account": false,
      "user_username": null,
      "created_at": "2026-02-11T11:33:34.898282+05:00",
      "updated_at": "2026-02-11T11:33:34.898294+05:00"
    }
  ]
}
```

### GET /api/students/{id}/enrollment_history/
```json
[
  {
    "academic_year": "Academic Year 2026-27",
    "academic_year_name": "Academic Year 2026-27",
    "class_name": "Class 1",
    "section": "A",
    "roll_number": "54",
    "status": "ACTIVE",
    "is_active": true
  },
  {
    "academic_year": "Academic Year 2025-26",
    "academic_year_name": "Academic Year 2025-26",
    "class_name": "Class 1",
    "section": "A",
    "roll_number": "1",
    "status": "REPEAT",
    "is_active": true
  }
]
```

Notes:
- History rows come from `StudentEnrollment` and are ordered newest academic year first.
- `class_name` prefers session class display name, then falls back to master class name.
- This endpoint is the source for the Student Profile History tab.

---

## Attendance

### GET /api/attendance/uploads/
Query params: `class_obj`, `date`, `status`, `page_size`
```json
{
  "count": 6,
  "results": [
    {
      "id": 27,
      "school": 1,
      "school_name": "The Focus Montessori and School - Branch 1",
      "class_obj": 8,
      "class_name": "Class 5",
      "date": "2026-02-04",
      "academic_year": null,
      "academic_year_name": null,
      "image_url": "https://qwgslpkbytwitokaanvm.supabase.co/storage/v1/object/public/atten-reg/attendance/1/8/20260216_160923_6233c229.jpg",
      "status": "REVIEW_REQUIRED",
      "status_display": "Review Required",
      "confidence_score": "1.00",
      "error_message": "AI processing failed at google_vision: Parse error: 'y_min'",
      "created_by": 3,
      "created_by_name": "principalbr1",
      "confirmed_at": null,
      "created_at": "2026-02-16T16:09:41.521614+05:00",
      "updated_at": "2026-02-16T21:19:49.197608+05:00"
    }
  ]
}
```

### GET /api/attendance/uploads/{id}/ (detail)
Same fields as above plus:
```json
{
  "...all list fields...",
  "ai_output_json": { "...raw AI output..." },
  "ocr_raw_text": "...raw OCR text...",
  "structured_table_json": { "...table extraction..." },
  "matched_students": [
    { "student_id": 311, "name": "Anum Batool", "roll_number": "1", "status": "PRESENT", "confidence": 0.95 }
  ],
  "unmatched_entries": [
    { "raw_text": "unknown name", "possible_matches": [] }
  ]
}
```

### GET /api/attendance/records/
Query params: `class_obj`, `student`, `date`, `date_from`, `date_to`, `status`, `source`, `academic_year`, `page_size`
```json
{
  "count": 78,
  "results": [
    {
      "id": 79,
      "school": 1,
      "student": 311,
      "student_name": "Anum Batool",
      "student_roll": "1",
      "class_name": "Class 5",
      "date": "2026-02-13",
      "status": "PRESENT",
      "status_display": "Present",
      "source": "IMAGE_AI",
      "source_display": "Image AI",
      "upload": 18,
      "academic_year": null,
      "academic_year_name": null,
      "notification_sent": false,
      "notification_sent_at": null,
      "created_at": "2026-02-14T14:31:51.169018+05:00",
      "updated_at": "2026-02-14T14:31:51.169039+05:00"
    }
  ]
}
```

### GET /api/attendance/records/accuracy_stats/
```json
{
  "school_name": "The Focus Montessori and School - Branch 1",
  "period_stats": {
    "period_days": 30,
    "total_corrections": 5,
    "attendance_corrections": 3,
    "false_positives": 0,
    "false_negatives": 3,
    "name_mismatches": 1,
    "roll_mismatches": 1,
    "total_predictions": 0,
    "uploads_confirmed": 3,
    "accuracy": null,
    "accuracy_pct": "N/A"
  },
  "weekly_trend": [
    {
      "week_start": "2026-01-20",
      "week_end": "2026-01-27",
      "uploads_processed": 0,
      "total_predictions": 0,
      "corrections": 0,
      "accuracy": null,
      "accuracy_pct": "N/A"
    }
  ]
}
```

### GET /api/attendance/records/threshold_status/
```json
{
  "thresholds": {
    "fuzzy_name_match": 0.45,
    "rule_confidence": 0.7,
    "high_confidence": 0.8,
    "uncertain_threshold": 0.6,
    "student_match_score": 70,
    "row_tolerance": 15,
    "col_tolerance": 10
  },
  "auto_tune_enabled": false,
  "last_tuned_at": null,
  "tune_history": [],
  "pipeline": {
    "primary": "google",
    "fallback_chain": ["groq", "tesseract"],
    "voting_enabled": false
  }
}
```

### POST /api/attendance/records/tune_thresholds/
```json
// Request
{
  "auto_tune_enabled": true,
  "thresholds": {
    "fuzzy_name_match": 0.50
  }
}

// Response
{
  "message": "Thresholds updated successfully",
  "thresholds": { "...merged thresholds..." },
  "auto_tune_enabled": true
}
```

### GET /api/attendance/records/drift_history/
Query params: `days` (default 30)
```json
{
  "snapshots": [
    {
      "id": 1,
      "date": "2026-02-20",
      "total_predictions": 45,
      "total_corrections": 3,
      "false_positives": 1,
      "false_negatives": 2,
      "name_mismatches": 0,
      "accuracy": 93.3,
      "drift_detected": false,
      "drift_details": {}
    }
  ],
  "current_drift": false,
  "baseline_accuracy": 91.5
}
```

### GET /api/attendance/anomalies/
Query params: `is_resolved`, `anomaly_type`, `severity`, `page_size`
```json
{
  "count": 2,
  "results": [
    {
      "id": 1,
      "school": 37,
      "anomaly_type": "CLASS_BULK",
      "anomaly_type_display": "Bulk class absence",
      "severity": "HIGH",
      "date": "2026-02-19",
      "class_obj": 73,
      "class_name": "Class 1A",
      "student": null,
      "student_name": null,
      "description": "65% of students absent in Class 1A",
      "details": {"absent_count": 13, "total_enrolled": 20, "absent_rate": 65.0},
      "is_resolved": false,
      "resolved_by": null,
      "resolved_at": null,
      "resolution_notes": "",
      "created_at": "2026-02-19T21:30:00Z"
    }
  ]
}
```

### POST /api/attendance/anomalies/{id}/resolve/
```json
// Request
{ "resolution_notes": "School event - sports day" }

// Response
{
  "id": 1,
  "is_resolved": true,
  "resolved_at": "2026-02-20T10:00:00Z",
  "resolution_notes": "School event - sports day"
}
```

### GET /api/attendance/records/my_classes/
Returns classes available for manual attendance entry (role-aware: admin=all, teacher=assigned only).
```json
[
  {"id": 5, "name": "Class 5-A"},
  {"id": 6, "name": "Class 5-B"}
]
```

### POST /api/attendance/records/bulk_entry/
Manual attendance entry for a class on a date. Creates or updates records with `source=MANUAL`.
```json
// Request
{
  "class_id": 5,
  "date": "2026-02-18",
  "entries": [
    {"student_id": 101, "status": "PRESENT"},
    {"student_id": 102, "status": "ABSENT"},
    {"student_id": 103, "status": "PRESENT"}
  ]
}

// Response
{
  "created": 2,
  "updated": 1,
  "errors": [],
  "message": "3 attendance records saved."
}
```

---

## Academic Sessions

### GET /api/sessions/academic-years/
```json
{
  "count": 2,
  "results": [
    {
      "id": 31,
      "school": 37,
      "name": "P1SESS_2025-2026",
      "start_date": "2025-04-01",
      "end_date": "2026-03-31",
      "is_current": true,
      "is_active": true,
      "terms_count": 11,
      "enrollment_count": 22,
      "created_at": "2026-02-15T23:24:21.662965+05:00",
      "updated_at": "2026-02-15T23:24:28.212233+05:00"
    }
  ]
}
```

### GET /api/sessions/terms/
```json
{
  "count": 3,
  "results": [
    {
      "id": 37,
      "school": 37,
      "academic_year": 26,
      "academic_year_name": "SEED_TEST_2025-2026",
      "name": "SEED_TEST_Term 1",
      "term_type": "TERM",
      "order": 1,
      "start_date": "2025-04-01",
      "end_date": "2025-09-30",
      "is_current": true,
      "is_active": true,
      "created_at": "2026-02-15T23:04:05.515005+05:00",
      "updated_at": "2026-02-15T23:04:05.515016+05:00"
    }
  ]
}
```

### POST /api/sessions/terms/
Request:
```json
{
  "academic_year": 26,
  "name": "Term 1",
  "term_type": "TERM",
  "order": 1,
  "start_date": "2025-04-01",
  "end_date": "2025-09-30"
}
```

Response (201):
```json
{
  "id": 40,
  "school": 37,
  "academic_year": 26,
  "academic_year_name": "SEED_TEST_2025-2026",
  "name": "Term 1",
  "term_type": "TERM",
  "order": 1,
  "start_date": "2025-04-01",
  "end_date": "2025-09-30",
  "is_current": false,
  "is_active": true,
  "created_at": "2026-02-18T10:00:00.000000+05:00",
  "updated_at": "2026-02-18T10:00:00.000000+05:00"
}
```

Validation errors (400):
```json
{
  "academic_year": "Academic year does not belong to this school.",
  "name": "A term with this name already exists for this academic year.",
  "end_date": "End date must be after start date."
}
```

### POST /api/sessions/terms/import-preview/
Request:
```json
{
  "source_academic_year_id": 31,
  "target_academic_year_id": 32,
  "conflict_mode": "skip",
  "include_inactive": false
}
```

Response (200):
```json
{
  "source_year": {
    "id": 31,
    "name": "P1SESS_2025-2026",
    "start_date": "2025-04-01",
    "end_date": "2026-03-31"
  },
  "target_year": {
    "id": 32,
    "name": "P1SESS_2026-2027",
    "start_date": "2026-04-01",
    "end_date": "2027-03-31"
  },
  "conflict_mode": "skip",
  "include_inactive": false,
  "counts": {
    "create": 3,
    "update": 0,
    "skip": 0
  },
  "terms": [
    {
      "source_term_id": 85,
      "name": "Term 1",
      "term_type": "TERM",
      "order": 1,
      "source_start_date": "2025-04-01",
      "source_end_date": "2025-08-31",
      "start_date": "2026-04-01",
      "end_date": "2026-08-31",
      "is_active": true,
      "action": "create",
      "reason": ""
    }
  ],
  "total_source_terms": 3,
  "message": "Preview generated successfully."
}
```

### POST /api/sessions/terms/import-apply/
Request:
```json
{
  "source_academic_year_id": 31,
  "target_academic_year_id": 32,
  "conflict_mode": "update",
  "include_inactive": false
}
```

Response (200):
```json
{
  "source_year": {
    "id": 31,
    "name": "P1SESS_2025-2026",
    "start_date": "2025-04-01",
    "end_date": "2026-03-31"
  },
  "target_year": {
    "id": 32,
    "name": "P1SESS_2026-2027",
    "start_date": "2026-04-01",
    "end_date": "2027-03-31"
  },
  "conflict_mode": "update",
  "include_inactive": false,
  "counts": {
    "create": 2,
    "update": 1,
    "skip": 0
  },
  "terms": [
    {
      "source_term_id": 85,
      "name": "Term 1",
      "term_type": "TERM",
      "order": 1,
      "source_start_date": "2025-04-01",
      "source_end_date": "2025-08-31",
      "start_date": "2026-04-01",
      "end_date": "2026-08-31",
      "is_active": true,
      "action": "update",
      "reason": "",
      "existing_term_id": 120
    }
  ],
  "total_source_terms": 3,
  "applied": {
    "created": 2,
    "updated": 1,
    "skipped": 0
  },
  "message": "Terms import completed: 2 created, 1 updated, 0 skipped."
}
```

Validation errors (400):
```json
{
  "target_academic_year_id": "Source and target academic year must be different."
}
```

### GET /api/sessions/enrollments/
Query params: `academic_year`, `class_obj`, `student`, `status`, `page_size`
```json
{
  "count": 11,
  "results": [
    {
      "id": 247,
      "school": 37,
      "student": 611,
      "student_name": "SEED_TEST_Ali Hassan",
      "academic_year": 31,
      "academic_year_name": "P1SESS_2025-2026",
      "class_obj": 73,
      "class_name": "SEED_TEST_Class_1A",
      "roll_number": "1",
      "status": "ACTIVE",
      "is_active": true,
      "created_at": "2026-02-17T13:36:17.470801+05:00",
      "updated_at": "2026-02-17T13:36:17.470819+05:00"
    }
  ]
}
```

Allowed enrollment `status` values:
- `ACTIVE`
- `PROMOTED`
- `RETAINED`
- `TRANSFERRED`
- `GRADUATED`
- `REPEAT`

### POST /api/sessions/enrollments/bulk_promote/
Supports mixed promotion workflows using `action` per student row.

```json
// Request
{
  "source_academic_year": 31,
  "target_academic_year": 32,
  "promotions": [
    {
      "student_id": 611,
      "target_class_id": 74,
      "new_roll_number": "11",
      "action": "PROMOTE"
    },
    {
      "student_id": 612,
      "target_class_id": 73,
      "new_roll_number": "4",
      "action": "REPEAT"
    },
    {
      "student_id": 613,
      "action": "GRADUATE"
    }
  ]
}

// Response
{
  "task_id": "2db8f...",
  "operation_id": 14,
  "message": "Promotion complete.",
  "result": {
    "promoted": 3,
    "skipped": [],
    "errors": [],
    "operation_id": 14,
    "message": "3 students processed successfully. 0 skipped, 0 failed."
  }
}
```

### POST /api/sessions/enrollments/bulk_reverse_promote/
```json
// Request
{
  "source_academic_year": 31,
  "target_academic_year": 32,
  "student_ids": [611, 612]
}

// Response
{
  "reverted": 2,
  "skipped": [],
  "errors": [],
  "operation_id": 19,
  "message": "2 students reversed successfully. 0 skipped, 0 failed."
}
```

### GET /api/sessions/enrollments/promotion-history/
Query params: `academic_year`, `source_academic_year`, `target_academic_year`, `source_class`, `source_session_class`, `student_id`, `event_type`

```json
{
  "count": 2,
  "results": [
    {
      "id": 91,
      "operation": 19,
      "operation_type": "BULK_REVERSE",
      "operation_status": "SUCCESS",
      "event_type": "REVERSED",
      "student": 611,
      "student_name": "SEED_TEST_Ali Hassan",
      "source_academic_year": 31,
      "target_academic_year": 32,
      "source_class": 73,
      "target_class": 74,
      "old_status": "ACTIVE",
      "new_status": "ACTIVE",
      "old_roll_number": "11",
      "new_roll_number": "1",
      "reason": "Bulk reverse action",
      "details": {"source": "bulk_reverse_promote"},
      "created_at": "2026-04-10T12:03:11.915Z"
    }
  ]
}
```

### POST /api/sessions/enrollments/correct-single/
```json
// Request
{
  "source_academic_year": 31,
  "target_academic_year": 32,
  "student_id": 611,
  "action": "REPEAT",
  "target_class_id": 73,
  "new_roll_number": "6",
  "reason": "Should repeat in Class 1"
}

// Response
{
  "operation_id": 22,
  "result": {
    "ok": true,
    "student_id": 611,
    "action": "REPEAT",
    "target_class_id": 73,
    "new_roll_number": "6"
  }
}
```

### POST /api/sessions/enrollments/correct-bulk/
```json
// Request
{
  "source_academic_year": 31,
  "target_academic_year": 32,
  "dry_run": true,
  "corrections": [
    {
      "student_id": 611,
      "action": "PROMOTE",
      "target_class_id": 74,
      "new_roll_number": "13",
      "reason": "Move ahead"
    },
    {
      "student_id": 612,
      "action": "REPEAT",
      "target_class_id": 73,
      "new_roll_number": "5",
      "reason": "Repeat this year"
    }
  ]
}

// Response
{
  "operation_id": 23,
  "dry_run": true,
  "corrected": 0,
  "skipped": [],
  "errors": [],
  "previews": [
    {
      "ok": true,
      "student_id": 611,
      "preview": {
        "action": "PROMOTE",
        "target_class_id": 74,
        "new_roll_number": "13"
      }
    }
  ],
  "message": "2 corrections previewed. 0 skipped, 0 failed."
}
```

### GET /api/sessions/health/
```json
{
  "academic_year": {
    "id": 31, "name": "P1SESS_2025-2026",
    "start_date": "2025-04-01", "end_date": "2026-03-31"
  },
  "enrollment": {
    "total_enrolled": 11, "capacity": 11, "enrollment_rate": 100.0
  },
  "attendance": {
    "average_attendance_rate": 0, "current_term_rate": null,
    "previous_term_rate": null, "chronic_absentees": 0, "total_records": 0
  },
  "fee_collection": {
    "total_expected": 0.0, "total_collected": 0.0,
    "collection_rate": 0, "defaulting_students": 0
  },
  "exam_performance": {
    "average_pass_rate": 0, "average_score": 0, "total_exams": 0
  },
  "staff": {
    "total_staff": 3, "staff_attendance_rate": 0, "leaves_this_term": 0
  },
  "ai_summary": {
    "highlights": [
      "The enrollment rate is at 100%, indicating a strong start to the session.",
      "There are no chronic absentees, suggesting good student attendance habits."
    ],
    "concerns": [],
    "recommendations": []
  }
}
```

---

## Finance

### GET /api/finance/accounts/
```json
{
  "count": 5,
  "results": [
    {
      "id": 4,
      "school": null,
      "name": "Abdul Abbas",
      "account_type": "PERSON",
      "opening_balance": "-2223.00",
      "is_active": true,
      "staff_visible": false,
      "created_at": "2026-02-11T11:46:34.236379+05:00",
      "updated_at": "2026-02-11T11:46:34.236402+05:00"
    }
  ]
}
```

### GET /api/finance/voucher-settings/
Made-up values. A teacher gets only `due_day`, `strips_per_page`, `default_copies` and `default_only_unpaid`.
```json
{
  "due_day": 10,
  "voucher_bank_account_ids": [
    2
  ],
  "voucher_bank_account_id": 2,
  "transfer_proof_number": "0300 1234567",
  "voucher_note": "A late fee of Rs 200 applies after the due date.",
  "print_kuickpay": true,
  "print_office_line": false,
  "voucher_show": {
    "logo": true,
    "contact": false,
    "parent_name": true,
    "discount": true,
    "signature": true
  },
  "voucher_stamp": "line",
  "stamp_name": "",
  "stamp_name_default": "Demo School",
  "default_copies": "both",
  "default_only_unpaid": true,
  "bank_details_locked": false,
  "strips_per_page": 3,
  "contact_line": "03001234567 | House 12, Street 5, Rawalpindi",
  "bank_accounts": [
    {
      "id": 2,
      "name": "School Bank",
      "bank_name": "Demo Bank",
      "account_title": "Demo School",
      "account_number": "000123",
      "iban": "",
      "qr": null,
      "qr_outdated": false,
      "receives_kuickpay": false
    }
  ],
  "kuickpay_enabled": true,
  "last_change": {
    "at": "2026-12-17T10:15:00+05:00",
    "by": "School Admin"
  }
}
```

### GET /api/finance/fee-structures/
Query params: `class_obj`, `student`, `academic_year`, `fee_type`, `is_active`, `page_size`
```json
{
  "count": 234,
  "results": [
    {
      "id": 703,
      "school": 1,
      "school_name": "The Focus Montessori and School - Branch 1",
      "class_obj": null,
      "class_name": null,
      "student": 18,
      "student_name": "Ashal Abbas",
      "academic_year": null,
      "academic_year_name": null,
      "fee_type": "MONTHLY",
      "fee_type_display": "Monthly",
      "monthly_amount": "1750.00",
      "effective_from": "2026-02-01",
      "effective_to": null,
      "is_active": true,
      "created_at": "2026-02-11T15:28:56.656263+05:00",
      "updated_at": "2026-02-11T15:28:56.656289+05:00"
    }
  ]
}
```

### GET /api/finance/fee-payments/
Query params: `student`, `class_obj`, `month`, `year`, `status`, `academic_year`, `fee_type`, `account`, `page_size`
```json
{
  "count": 234,
  "results": [
    {
      "id": 888,
      "school": 1,
      "student": 182,
      "student_name": "Eshaal Fatima",
      "student_roll": "1",
      "class_name": "Playgroup - A",
      "class_obj_id": 5,
      "academic_year": null,
      "academic_year_name": null,
      "fee_type": "MONTHLY",
      "fee_type_display": "Monthly",
      "month": 2,
      "year": 2026,
      "previous_balance": "0.00",
      "amount_due": "900.00",
      "amount_paid": "900.00",
      "status": "PAID",
      "payment_date": "2026-02-11",
      "payment_method": "CASH",
      "receipt_number": "",
      "notes": "",
      "collected_by": null,
      "collected_by_name": null,
      "account": 1,
      "account_name": "Principal",
      "created_at": "2026-02-11T15:33:41.743408+05:00",
      "updated_at": "2026-02-11T15:33:41.743440+05:00"
    }
  ]
}
```

### PATCH /api/finance/fee-payments/{id}/
Direct record update used by inline editing on Fee Collect for Total Payable, Received, and Prev Bal.
```json
// Request
{
  "previous_balance": "700.00"
}

// Response
{
  "id": 888,
  "school": 1,
  "student": 182,
  "student_name": "Eshaal Fatima",
  "student_roll": "1",
  "class_name": "Playgroup - A",
  "class_obj_id": 5,
  "academic_year": null,
  "academic_year_name": null,
  "fee_type": "MONTHLY",
  "fee_type_display": "Monthly",
  "month": 2,
  "year": 2026,
  "previous_balance": "700.00",
  "amount_due": "1600.00",
  "amount_paid": "900.00",
  "status": "PARTIAL",
  "payment_date": "2026-02-11",
  "payment_method": "CASH",
  "receipt_number": "",
  "notes": "",
  "collected_by": 4,
  "collected_by_name": "focus3899",
  "account": 1,
  "account_name": "Principal",
  "created_at": "2026-02-11T15:33:41.743408+05:00",
  "updated_at": "2026-04-28T12:10:05.000000+05:00"
}
```

Updating a record only changes that record, but `status` and payment metadata may be recalculated automatically by model save rules.

### POST /api/finance/fee-payments/generate_single/
Request body supports optional `conflict_strategy` with values `skip`, `update`, or `delete_recreate`.
```json
// Request
{
  "student": 182,
  "fee_type": "MONTHLY",
  "monthly_category": 3,
  "month": 4,
  "year": 2026,
  "academic_year": 43,
  "conflict_strategy": "update"
}

// Response
{
  "created": 0,
  "updated": 1,
  "skipped": 0,
  "message": "Existing fee record updated.",
  "record": {
    "id": 1204,
    "student": 182,
    "student_name": "Eshaal Fatima",
    "fee_type": "MONTHLY",
    "month": 4,
    "year": 2026,
    "monthly_category": 3,
    "monthly_category_name": "Tuition Fee",
    "previous_balance": "700.00",
    "amount_due": "1200.00",
    "amount_paid": "0.00",
    "status": "UNPAID",
    "account": null,
    "account_name": null
  }
}
```

For MONTHLY records, `amount_due` includes resolved base fee amount plus prior carried-forward balance when applicable. For ANNUAL records, no monthly carry-forward is applied.

### POST /api/finance/fee-payments/generate_onetime_fees/
```json
// Request
{
  "student_ids": [182, 183],
  "fee_types": ["ADMISSION", "BOOKS"],
  "year": 2026,
  "month": 0
}

// Response (201)
{
  "created": 4,
  "message": "4 fee records created for 2 students."
}
```

### GET /api/finance/fee-payments/resolve_amount/
Query params: `student_id` (required), `fee_type` (default: MONTHLY)
```json
{
  "student_id": 182,
  "fee_type": "MONTHLY",
  "amount": "900.00",
  "source": "class_default"
}
```
`source` is `"student_override"` if student has a personal fee structure, `"class_default"` if using class-level fee, or `null` if no fee structure found.

### GET /api/finance/fee-payments/preview_generation/
Query params: `fee_type`, `class_id`, `year`, `month`
```json
{
  "will_create": 25,
  "already_exist": 3,
  "no_fee_structure": 2,
  "total_amount": "22500.00",
  "students": [
    {
      "student_id": 182,
      "student_name": "Eshaal Fatima",
      "class_name": "Playgroup - A",
      "amount": "900.00"
    }
  ],
  "has_more": false
}
```
`students` array is capped at 50 entries. `has_more` is true when there are more than 50.

### POST /api/finance/fee-payments/generate_monthly/
Request body supports optional `conflict_strategy` with values `skip`, `update`, or `delete_recreate`.
```json
{
  "task_id": "f3b4...",
  "message": "Fees generated.",
  "result": {
    "created": 25,
    "updated": 3,
    "deleted_recreated": 1,
    "skipped": 4,
    "no_fee_structure": 2,
    "unchanged_existing": 2,
    "protected_conflict": 1,
    "conflicts_detected": 4,
    "month": 4,
    "year": 2026,
    "message": "25 fee record(s) generated, 3 updated, 1 deleted and recreated, 4 skipped."
  }
}
```

### POST /api/finance/fee-payments/generate_annual_fees/
Request body supports optional `conflict_strategy` with values `skip`, `update`, or `delete_recreate`.
```json
{
  "task_id": "d7a1...",
  "message": "Annual fees generated.",
  "result": {
    "created": 18,
    "updated": 5,
    "deleted_recreated": 0,
    "skipped": 7,
    "no_fee_structure": 1,
    "unchanged_existing": 4,
    "protected_conflict": 1,
    "conflicts_detected": 6,
    "year": 2026,
    "message": "18 annual fee record(s) generated, 5 updated, 0 deleted and recreated, 7 skipped."
  }
}
```

### GET /api/finance/fee-payments/fee_summary/
Query params: `month`, `year`, `fee_type`, `class_id`, `session_class_id`, `academic_year`, `annual_category`, `monthly_category`, `status`

Canonical summary endpoint — single source of truth for stat cards on both Fee Overview and Fee Collect pages. Class ordering is deterministic: groups by session class (when `academic_year` provided) or master class, sorted by `grade_level → section → class_name`.

```json
{
  "month": 4,
  "year": 2026,
  "total_students": 240,
  "total_due": 408000.00,
  "total_collected": 229500.00,
  "total_pending": 178500.00,
  "paid_count": 95,
  "partial_count": 30,
  "unpaid_count": 115,
  "advance_count": 0,
  "by_class": [
    {
      "class_key": "session:10",
      "class_name": "Playgroup",
      "students": 32,
      "count": 32,
      "total_due": 48600.00,
      "total_collected": 48600.00
    },
    {
      "class_key": "session:15",
      "class_name": "Class 2 - A",
      "students": 21,
      "count": 21,
      "total_due": 39550.00,
      "total_collected": 0
    }
  ],
  "by_category": [
    {
      "category_id": 5,
      "category_name": "Tuition Fee",
      "total_due": 200000.00,
      "total_collected": 120000.00,
      "count": 240
    }
  ]
}
```

`class_key` format matches frontend `getPaymentClassKey()`: `session:<id>` (with academic_year) or `class:<name>` (without). Used by ClassBreakdown for student expansion drill-down.

### GET /api/finance/expenses/
Query params: `category`, `account`, `date_from`, `date_to`, `page_size`
```json
{
  "count": 18,
  "results": [
    {
      "id": 18,
      "school": 1,
      "category": "RENT",
      "category_display": "Rent",
      "amount": "31200.00",
      "date": "2026-02-10",
      "description": "Rent for Jan 26 and Feb 26",
      "recorded_by": null,
      "recorded_by_name": null,
      "account": 4,
      "account_name": "Abdul Abbas",
      "is_sensitive": false,
      "created_at": "2026-02-11T19:53:39.340113+05:00",
      "updated_at": "2026-02-11T19:53:39.340124+05:00"
    }
  ]
}
```

### GET /api/finance/discounts/
```json
{
  "results": [
    {
      "id": 1, "school": 1, "academic_year": 5, "academic_year_name": "2025-2026",
      "name": "Sibling Discount", "discount_type": "PERCENTAGE", "discount_type_display": "Percentage",
      "value": "10.00", "applies_to": "SIBLING", "applies_to_display": "Siblings (auto-detect)",
      "target_grade_level": null, "target_class": null, "target_class_name": null,
      "start_date": null, "end_date": null, "is_active": true,
      "max_uses": null, "stackable": false, "usage_count": 3,
      "created_at": "2026-02-01T10:00:00+05:00", "updated_at": "2026-02-01T10:00:00+05:00"
    }
  ]
}
```

### GET /api/finance/scholarships/
```json
{
  "results": [
    {
      "id": 1, "school": 1, "academic_year": 5, "academic_year_name": "2025-2026",
      "name": "Merit Scholarship", "description": "Top 3 students per class",
      "scholarship_type": "MERIT", "scholarship_type_display": "Merit-Based",
      "coverage": "PERCENTAGE", "coverage_display": "Percentage Off",
      "value": "50.00", "max_recipients": 10, "is_active": true,
      "recipient_count": 2,
      "created_at": "2026-02-01T10:00:00+05:00", "updated_at": "2026-02-01T10:00:00+05:00"
    }
  ]
}
```

### GET /api/finance/student-discounts/
Query params: `student_id`, `discount_id`, `scholarship_id`, `academic_year`, `is_active`
```json
{
  "results": [
    {
      "id": 1, "school": 1,
      "student": 182, "student_name": "Eshaal Fatima", "student_roll": "1", "class_name": "Playgroup - A",
      "discount": 1, "discount_name": "Sibling Discount",
      "scholarship": null, "scholarship_name": null,
      "academic_year": 5, "academic_year_name": "2025-2026",
      "approved_by": 2, "approved_by_name": "focus3899", "approved_at": "2026-02-15T10:30:00+05:00",
      "is_active": true, "notes": "", "created_at": "2026-02-15T10:30:00+05:00"
    }
  ]
}
```

### POST /api/finance/student-discounts/bulk_assign/
```json
// Request
{
  "discount_id": 1,
  "class_id": 5,
  "academic_year_id": 5
}

// Response (200)
{
  "created": 20,
  "skipped": 3,
  "total_students": 23
}
```

### GET /api/finance/gateway-config/
_(Empty paginated response — no gateway configured)_

### GET /api/finance/balances/
Returns empty body when no accounts with balance tracking exist.

### GET /api/finance/monthly_summary/
Returns empty body when no data for current period.

---

## HR

### GET /api/hr/staff/
```json
{
  "count": 1,
  "results": [
    {
      "id": 43,
      "school": 1,
      "user": null,
      "user_username": null,
      "first_name": "Anila",
      "last_name": "Riaz",
      "full_name": "Anila Riaz",
      "email": "",
      "phone": "",
      "gender": "",
      "date_of_birth": null,
      "photo_url": null,
      "employee_id": "EMP-001",
      "department": 30,
      "department_name": "Administration",
      "designation": 31,
      "designation_name": "Principal",
      "employment_type": "FULL_TIME",
      "employment_status": "ACTIVE",
      "date_of_joining": null,
      "date_of_leaving": null,
      "address": "",
      "emergency_contact_name": "",
      "emergency_contact_phone": "",
      "notes": "",
      "is_active": true,
      "created_at": "2026-02-15T15:26:53.087550+05:00",
      "updated_at": "2026-02-15T15:26:53.087575+05:00"
    }
  ]
}
```

### GET /api/hr/departments/
```json
{
  "count": 4,
  "results": [
    {
      "id": 31,
      "school": 1,
      "name": "IT / Lab",
      "description": "IT support and laboratory staff",
      "is_active": true,
      "staff_count": 0,
      "created_at": "2026-02-15T15:02:42.185897+05:00",
      "updated_at": "2026-02-15T15:02:42.185921+05:00"
    }
  ]
}
```

### GET /api/hr/designations/
```json
{
  "count": 5,
  "results": [
    {
      "id": 34,
      "school": 1,
      "name": "IT Administrator",
      "department": 31,
      "department_name": "IT / Lab",
      "is_active": true,
      "created_at": "2026-02-15T15:03:08.658408+05:00",
      "updated_at": "2026-02-15T15:08:51.144983+05:00"
    }
  ]
}
```

### GET /api/hr/leave-policies/
```json
{
  "count": 1,
  "results": [
    {
      "id": 6,
      "school": 1,
      "name": "Leave Policy",
      "leave_type": "ANNUAL",
      "leave_type_display": "Annual Leave",
      "days_allowed": 48,
      "carry_forward": false,
      "is_active": true,
      "applications_count": 0,
      "created_at": "2026-02-15T14:55:13.461730+05:00",
      "updated_at": "2026-02-15T14:55:13.461761+05:00"
    }
  ]
}
```

### GET /api/hr/salary-structures/
_(No data — expected fields from serializer)_
```json
{
  "results": [
    {
      "id": 0, "school": 0, "staff": 0, "staff_name": "",
      "basic_salary": "0.00", "allowances": {}, "deductions": {},
      "gross_salary": "0.00", "net_salary": "0.00",
      "effective_from": "2026-01-01", "is_current": true,
      "created_at": "", "updated_at": ""
    }
  ]
}
```

### GET /api/hr/payslips/
```json
{
  "results": [
    {
      "id": 1, "school": 37, "staff_member": 5, "staff_member_name": "Hina Meer",
      "staff_employee_id": "EMP-002", "department_name": "Teaching",
      "month": 2, "year": 2026,
      "basic_salary": "9900.00", "total_allowances": "0.00", "total_deductions": "0.00",
      "net_salary": "9900.00",
      "allowances_breakdown": {}, "deductions_breakdown": {},
      "working_days": null, "present_days": null,
      "status": "DRAFT", "status_display": "Draft",
      "payment_date": null, "notes": "",
      "generated_by": 1, "generated_by_name": "Admin",
      "created_at": "2026-02-18T12:59:17Z", "updated_at": "2026-02-18T12:59:17Z"
    }
  ]
}
```

### POST /api/hr/payslips/bulk_delete/
```json
{ "deleted": 3 }
```

### GET /api/hr/payslips/{id}/download-pdf/
Returns a PDF file (`Content-Type: application/pdf`).

### GET /api/hr/dashboard_stats/
Returns empty body when no substantial HR data exists.

### POST /api/hr/staff/{id}/create-user-account/
```json
{
  "message": "User account created successfully.",
  "user_id": 42,
  "username": "jane_doe"
}
```

### POST /api/hr/staff/{id}/link-user-account/
```json
{
  "message": "User account linked successfully.",
  "user_id": 42,
  "username": "jane_doe"
}
```

### POST /api/hr/staff/{id}/unlink-user-account/
```json
{
  "message": "User account \"jane_doe\" has been unlinked from this staff member.",
  "unlinked_user_id": 42,
  "unlinked_username": "jane_doe"
}
```

### POST /api/hr/staff/bulk-create-accounts/
```json
{
  "created_count": 3,
  "skipped_count": 1,
  "error_count": 0,
  "created": [
    {"staff_id": 1, "username": "ahmed_khan", "name": "Ahmed Khan"},
    {"staff_id": 2, "username": "sara_ali", "name": "Sara Ali"},
    {"staff_id": 5, "username": "emp_003", "name": "Usman Raza"}
  ],
  "skipped": [
    {"staff_id": 3, "name": "Fatima Noor", "reason": "Already has account"}
  ],
  "errors": []
}
```

---

## Examinations

_(No exam data in current schools — expected fields from serializers)_

### GET /api/examinations/exam-types/
```json
{
  "results": [
    {
      "id": 0, "school": 0, "name": "", "weight": 0, "is_final": false, "is_test": false,
      "is_active": true, "created_at": "", "updated_at": ""
    }
  ]
}
```
Exams and exam groups also carry a read-only `is_test`, taken from their type.

With `?with_usage=true` each type also has:
```json
"usage": {
  "exam_count": 14, "year_count": 2, "latest_date": "2026-10-05",
  "removed_count": 0, "question_count": 12, "can_delete": false
}
```

### GET /api/examinations/exam-types/{id}/exams/
```json
[
  {
    "name": "Mid-Term 2026", "academic_year_name": "2026-27",
    "start_date": "2026-10-05", "end_date": "2026-10-09",
    "class_count": 3, "is_group": true, "removed": false
  }
]
```

### GET /api/examinations/exams/
```json
{
  "results": [
    {
      "id": 0, "school": 0, "academic_year": 0, "academic_year_name": "",
      "term": null, "term_name": null, "exam_type": 0, "exam_type_name": "",
      "class_obj": 0, "class_name": "", "name": "",
      "start_date": "", "end_date": "", "status": "",
      "subjects_count": 0, "is_active": true,
      "created_at": "", "updated_at": ""
    }
  ]
}
```

### GET /api/examinations/exam-subjects/
```json
{
  "results": [
    {
      "id": 0, "school": 0, "exam": 0, "exam_name": "", "has_marking_scheme": false,
      "subject": 0, "subject_name": "", "subject_code": "",
      "total_marks": 0, "passing_marks": 0, "exam_date": null,
      "is_active": true, "created_at": "", "updated_at": ""
    }
  ]
}
```

### GET /api/examinations/exam-subjects/{id}/marking-scheme/
`highest` holds the highest mark given so far per question: that question cannot be removed or get a lower maximum.
```json
{
  "exam_subject": 0,
  "rows": [{ "key": "38531f76d1231", "label": "1", "title": "Fill in the blanks.", "max": 5 }],
  "paper": 56, "total_marks": 50, "ready": true,
  "highest": { "38531f76d1231": 4.5 }
}
```

### GET /api/examinations/exam-papers/{id}/marking/
```json
{
  "paper": 56, "exam": 497,
  "rows": [{ "key": "38531f76d1231", "label": "1", "title": "Fill in the blanks.", "max": 5 }],
  "targets": [
    { "exam_subject": 1239, "exam": 497, "exam_name": "2nd Term Exam", "section": "", "total_marks": 50,
      "paper": 56, "rows": [], "ready": false }
  ]
}
```

### GET /api/examinations/marks/
```json
{
  "results": [
    {
      "id": 0, "school": 0, "exam_subject": 0,
      "student": 0, "student_name": "", "student_roll_number": "",
      "subject_name": "", "total_marks": 0, "passing_marks": 0,
      "marks_obtained": "0.00", "question_marks": null, "is_absent": false, "remarks": "",
      "ai_comment": "",
      "percentage": 0.0, "is_pass": true,
      "created_at": "", "updated_at": ""
    }
  ]
}
```

### POST /api/examinations/exams/{id}/generate-comments/
```json
// Request
{ "force": false }

// Response
{
  "message": "Generated 25 AI comments for Mid-Term Exam",
  "generated": 25,
  "skipped": 3,
  "errors": 0,
  "total": 28
}
```

### GET /api/examinations/exams/{id}/results/ (updated)
Each mark in the results response now includes `ai_comment`:
```json
{
  "students": [
    {
      "student_id": 611,
      "student_name": "Ali Hassan",
      "roll_number": "1",
      "marks": [
        {
          "subject_name": "Mathematics",
          "total_marks": 100,
          "passing_marks": 33,
          "marks_obtained": "85.00",
          "is_absent": false,
          "percentage": 85.0,
          "is_pass": true,
          "grade": "A",
          "ai_comment": "Good performance in Mathematics with 85%. Shows solid understanding of key concepts. Continue building on this strong foundation."
        }
      ]
    }
  ]
}
```

### GET /api/examinations/grade-scales/
```json
{
  "results": [
    {
      "id": 0, "school": 0, "grade_label": "A+",
      "min_percentage": "90.00", "max_percentage": "100.00",
      "gpa_points": "4.00", "order": 1, "is_active": true,
      "created_at": "", "updated_at": ""
    }
  ]
}
```

### GET /api/examinations/report-card/?student_id=1&academic_year_id=1
```json
{
  "student_name": "Ahmed Hassan",
  "roll_number": "15",
  "class_name": "Junior 2",
  "school_name": "The Focus Montessori",
  "academic_year_name": "2025-2026",
  "term_name": "3rd Term",
  "enrollment_info": {
    "enrollment_id": 44,
    "class_at_report_session": "Junior 2",
    "current_class": "Junior 3",
    "academic_year_id": 1,
    "academic_year_name": "2025-2026"
  },
  "student": {
    "id": 1, "name": "Ahmed Hassan", "roll_number": "15",
    "class_name": "Junior 2", "school_name": "The Focus Montessori"
  },
  "subjects": [
    {
      "subject_name": "Mathematics", "total_marks": 100.0, "marks_obtained": 85.0,
      "percentage": 85.0, "grade": "A", "is_pass": true, "is_absent": false
    }
  ],
  "exams": [
    {
      "exam_id": 1, "exam_name": "Final Term", "exam_type": "Final",
      "term": "3rd Term",
      "marks": { "1": { "total_marks": 100.0, "marks_obtained": 85.0, "is_absent": false, "ai_comment": "" } }
    }
  ],
  "summary": {
    "total_marks": 500.0, "obtained_marks": 378.0,
    "total_obtained": 378.0, "total_possible": 500.0,
    "percentage": 75.6, "grade": "B+",
    "overall_pass": false, "calculation_mode": "simple"
  },
  "grade_scales": [
    { "grade_label": "A+", "min_percentage": 90.0, "max_percentage": 100.0, "gpa_points": 4.0 }
  ]
}
```

If neither `academic_year_id` nor `enrollment_id` is provided, the endpoint returns:

```json
{
  "detail": "academic_year_id or enrollment_id is required."
}
```

### GET /api/examinations/questions/ (NEW - Curriculum Integration)
```json
{
  "count": 1,
  "results": [
    {
      "id": 5,
      "school": 37,
      "subject": 15,
      "subject_name": "Mathematics",
      "exam_type": 3,
      "exam_type_name": "Mid-Term",
      "question_text": "If 2x + 3 = 7, find the value of x",
      "question_image_url": null,
      "question_type": "MCQ",
      "difficulty_level": "EASY",
      "marks": "2.00",
      "option_a": "2",
      "option_b": "2.5",
      "option_c": "3",
      "option_d": "1.5",
      "option_a_image_url": null,
      "option_b_image_url": null,
      "option_c_image_url": null,
      "option_d_image_url": null,
      "correct_answer": "A",
      "answer_text": "",
      "answer_image_url": null,
      "tested_topics": [42, 43],
      "tested_topics_details": [
        {
          "id": 42,
          "title": "Linear Equations",
          "chapter_number": 2,
          "topic_number": 3,
          "chapter_title": "Algebra Basics",
          "book_title": "Mathematics Fundamentals"
        }
      ],
      "created_by": 10,
      "created_by_name": "admin_user",
      "is_active": true,
      "created_at": "2026-03-04T10:30:00Z",
      "updated_at": "2026-03-04T10:30:00Z"
    }
  ]
}
```

### POST /api/examinations/questions/generate_from_lesson/ (NEW)
```json
{
  "message": "Generated 5 questions",
  "questions": [
    {
      "id": 234,
      "school": 37,
      "subject": 15,
      "subject_name": "Mathematics",
      "question_text": "What is the formula for calculating area of a circle?",
      "question_type": "MCQ",
      "difficulty_level": "MEDIUM",
      "marks": "2.00",
      "option_a": "πr²",
      "option_b": "2πr",
      "option_c": "πr²h",
      "option_d": "πd²",
      "correct_answer": "A",
      "tested_topics": [45],
      "tested_topics_details": [
        {
          "id": 45,
          "title": "Circle Geometry",
          "chapter_number": 3,
          "topic_number": 2,
          "chapter_title": "Geometry",
          "book_title": "Mathematics Fundamentals"
        }
      ],
      "created_by": 10,
      "created_by_name": "admin_user",
      "is_active": true,
      "created_at": "2026-03-04T11:00:00Z",
      "updated_at": "2026-03-04T11:00:00Z"
    }
  ]
}
```

### GET /api/examinations/exam-papers/ (NEW - with Curriculum Integration)
```json
{
  "count": 1,
  "results": [
    {
      "id": 1,
      "school": 37,
      "exam": 5,
      "exam_name": "Mid-Term 2026",
      "exam_subject": 12,
      "class_obj": 8,
      "class_name": "Class 9-A",
      "subject": 15,
      "subject_name": "Mathematics",
      "paper_title": "Mathematics Mid-Term Exam",
      "instructions": "Attempt all questions. Show working for calculations.",
      "total_marks": "50.00",
      "duration_minutes": 60,
      "paper_questions": [
        {
          "id": 1,
          "question": 234,
          "question_order": 1,
          "marks_override": "2.00",
          "marks": "2.00",
          "question_text": "What is the formula for area of circle?",
          "question_type": "MCQ",
          "option_a": "πr²",
          "option_b": "2πr",
          "option_c": "πr²h",
          "option_d": "πd²",
          "question_image_url": null,
          "created_at": "2026-03-04T11:05:00Z"
        }
      ],
      "question_count": 25,
      "calculated_total_marks": "50.00",
      "lesson_plans": [102, 105],
      "lesson_plans_details": [
        {
          "id": 102,
          "title": "Introduction to Circles",
          "lesson_date": "2026-02-28",
          "class": "Class 9-A",
          "subject": "Mathematics"
        }
      ],
      "covered_topics": [
        {
          "id": 42,
          "chapter_number": 2,
          "topic_number": 3,
          "title": "Linear Equations"
        },
        {
          "id": 45,
          "chapter_number": 3,
          "topic_number": 2,
          "title": "Circle Geometry"
        }
      ],
      "question_topics_summary": {
        "42": {
          "title": "2.3: Linear Equations",
          "question_count": 8
        },
        "45": {
          "title": "3.2: Circle Geometry",
          "question_count": 12
        }
      },
      "status": "PUBLISHED",
      "generated_by": 10,
      "generated_by_name": "admin_user",
      "is_active": true,
      "created_at": "2026-03-04T10:00:00Z",
      "updated_at": "2026-03-04T12:00:00Z"
    }
  ]
}
```

### POST /api/examinations/exam-papers/{id}/link_lesson_plans/ (NEW)
```json
{
  "message": "Linked 2 lesson plans",
  "exam_paper": {
    "id": 1,
    "paper_title": "Mathematics Mid-Term Exam",
    "lesson_plans": [102, 105],
    "lesson_plans_details": [
      {
        "id": 102,
        "title": "Introduction to Circles",
        "lesson_date": "2026-02-28",
        "class": "Class 9-A",
        "subject": "Mathematics"
      }
    ]
  }
}
```

### GET /api/examinations/exam-papers/{id}/coverage_stats/ (NEW)
```json
{
  "exam_paper_id": 1,
  "paper_title": "Mathematics Mid-Term Exam",
  "total_questions": 25,
  "total_marks": "50.00",
  "covered_topics": [
    {
      "id": 42,
      "chapter": "2: Algebra Basics",
      "topic": "3: Linear Equations",
      "questions_count": 8
    },
    {
      "id": 45,
      "chapter": "3: Geometry",
      "topic": "2: Circle Geometry",
      "questions_count": 12
    }
  ],
  "linked_lesson_plans": [
    {
      "id": 102,
      "title": "Introduction to Circles",
      "lesson_date": "2026-02-28"
    }
  ],
  "topic_count": 2
}
```

### GET /api/examinations/worksheets/ (NEW — 2026-09)
No `exam`/`total_marks`/`duration_minutes` fields — worksheets carry no exam-lifecycle or grading semantics. `subject` may be null (cross-subject/general worksheets).
```json
{
  "count": 1,
  "results": [
    {
      "id": 3,
      "school": 37,
      "class_obj": 8,
      "class_name": "Class 4-A",
      "subject": 15,
      "subject_name": "Mathematics",
      "title": "Fractions Practice Sheet",
      "tested_topics": [42],
      "tested_topics_details": [
        { "id": 42, "chapter_number": 2, "topic_number": 3, "title": "Fractions" }
      ],
      "instructions": "Show your working.",
      "structure": [
        {
          "key": "sec_1",
          "type": "question_group",
          "title": "Section A",
          "instruction": "Simplify each fraction.",
          "question_type": "SHORT",
          "slots_shown": 5,
          "slots_counted": 5,
          "marks_per_question": "0"
        }
      ],
      "render_options": { "answer_lines": true },
      "items": [
        {
          "id": 11,
          "question": 501,
          "item_order": 1,
          "section_key": "sec_1",
          "marks_override": null,
          "marks": "0.00",
          "question_text": "Simplify 4/8.",
          "question_type": "SHORT",
          "option_a": "", "option_b": "", "option_c": "", "option_d": "",
          "question_image_url": null,
          "answer_text": "1/2",
          "correct_answer": "",
          "difficulty_level": "EASY",
          "type_data": {},
          "item_snapshot": { "question_text": "Simplify 4/8.", "effective_marks": "0.00" },
          "created_at": "2026-09-12T11:00:00Z"
        }
      ],
      "item_count": 1,
      "status": "DRAFT",
      "source": "MANUAL",
      "created_by": 10,
      "created_by_name": "admin_user",
      "is_active": true,
      "created_at": "2026-09-12T10:55:00Z",
      "updated_at": "2026-09-12T11:00:00Z"
    }
  ]
}
```

### POST /api/examinations/worksheets/{id}/duplicate/ (NEW — 2026-09)
Same shape as GET one worksheet above, with a new `id`, `status` forced back to `"DRAFT"`, and `title` suffixed `" (Copy)"`.

### POST /api/examinations/worksheet-uploads/upload-image/ (NEW — 2026-09)
Same shape as `POST /api/examinations/paper-uploads/upload-image/`, with `worksheet` in place of `exam_paper`:
```json
{
  "id": 7,
  "school": 37,
  "worksheet": null,
  "worksheet_title": null,
  "uploaded_by": 10,
  "uploaded_by_name": "teacher_jane",
  "image_url": "https://<supabase>/storage/v1/object/public/atten-reg/worksheets/37/worksheet_20260912_...jpg",
  "group_id": "b3f1...uuid",
  "page_number": 1,
  "context_class": 8,
  "context_class_name": "Class 4-A",
  "context_subject": 15,
  "context_subject_name": "Mathematics",
  "ai_extracted_json": null,
  "extraction_confidence": null,
  "extraction_notes": "",
  "status": "PENDING",
  "error_message": "",
  "created_at": "2026-09-12T11:10:00Z",
  "processed_at": null
}
```

---

## Admissions

### GET /api/admissions/enquiries/
Query params: `status`, `source`, `applying_for_grade_level`, `search`, `page_size`
```json
{
  "count": 2,
  "results": [
    {
      "id": 11,
      "name": "Mahnoor Fatima",
      "father_name": "Mahlib Hussain",
      "mobile": "03329633098",
      "applying_for_grade_level": 0,
      "status": "CONVERTED",
      "status_display": "Converted",
      "source": "WALK_IN",
      "source_display": "Walk-in",
      "next_followup_date": null,
      "created_at": "2026-02-16T22:46:11.205754+05:00",
      "updated_at": "2026-02-17T13:52:57.580213+05:00"
    }
  ]
}
```

### POST /api/admissions/enquiries/batch-convert/
```json
// Request
{
  "enquiry_ids": [11, 12],
  "generate_fees": true,
  "fee_types": ["MONTHLY", "ADMISSION"]
}

// Response (200)
{
  "converted": 2,
  "students": [
    {"id": 615, "name": "Mahnoor Fatima", "class_name": "Playgroup"}
  ],
  "fees_generated_count": 4,
  "fees_generated": [
    {"student_id": 615, "fee_type": "MONTHLY", "amount": "900.00"},
    {"student_id": 615, "fee_type": "ADMISSION", "amount": "5000.00"}
  ]
}
```

---

## Notifications

### GET /api/notifications/config/
```json
{
  "id": 2,
  "school": 1,
  "school_name": "The Focus Montessori and School - Branch 1",
  "whatsapp_enabled": true,
  "in_app_enabled": true,
  "email_enabled": false,
  "quiet_hours_start": null,
  "quiet_hours_end": null,
  "fee_reminder_day": 5,
  "daily_absence_summary_time": null,
  "smart_scheduling_enabled": false,
  "absence_notification_enabled": true,
  "fee_reminder_enabled": true,
  "fee_overdue_enabled": true,
  "exam_result_enabled": true,
  "daily_absence_summary_enabled": false,
  "transport_notification_enabled": true,
  "created_at": "2026-02-13T13:01:53.878412+05:00",
  "updated_at": "2026-02-13T13:01:53.878432+05:00"
}
```

### GET /api/notifications/unread-count/
```json
{ "unread_count": 0 }
```

### GET /api/notifications/templates/
_(No data — expected fields from serializer)_
```json
{
  "results": [
    {
      "id": 0, "school": 0, "name": "",
      "event_type": "FEE_DUE|ABSENCE|EXAM|GENERAL",
      "channel": "IN_APP|EMAIL|WHATSAPP|PUSH",
      "subject_template": "", "body_template": "",
      "is_active": true, "created_at": "", "updated_at": ""
    }
  ]
}
```

### GET /api/notifications/logs/
_(No data — expected fields from serializer)_
```json
{
  "results": [
    {
      "id": 0, "school": 0, "template": null,
      "channel": "IN_APP", "event_type": "GENERAL",
      "recipient_type": "", "recipient_identifier": "",
      "title": "", "body": "",
      "status": "PENDING|SCHEDULED|SENT|DELIVERED|FAILED|READ",
      "scheduled_for": null,
      "metadata": {}, "sent_at": null,
      "created_at": "", "updated_at": ""
    }
  ]
}
```

### POST /api/notifications/broadcast/
```json
{
  "sent": 1,
  "failed": 0,
  "skipped": 0,
  "total_recipients": 1
}
```

### GET /api/notifications/my/
```json
{
  "count": 5,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1, "school": 37, "template": null,
      "channel": "IN_APP", "channel_display": "In-App",
      "event_type": "GENERAL", "event_type_display": "General",
      "recipient_type": "ADMIN", "recipient_identifier": "42",
      "recipient_user": 42, "student": null, "student_name": null,
      "title": "Test Broadcast", "body": "Hello all principals",
      "status": "SENT", "status_display": "Sent",
      "metadata": {}, "sent_at": "2026-02-25T10:00:00+05:00",
      "delivered_at": null, "read_at": null,
      "created_at": "2026-02-25T10:00:00+05:00"
    }
  ]
}
```

---

## Academics

_(No academic data configured in test schools — expected fields from serializers)_

### GET /api/academics/subjects/
```json
{
  "results": [
    {
      "id": 0, "school": 0, "name": "", "code": "",
      "description": "", "is_elective": false, "is_active": true,
      "created_at": "", "updated_at": ""
    }
  ]
}
```

### GET /api/academics/class-subjects/
```json
{
  "results": [
    {
      "id": 0, "school": 0, "class_obj": 0, "class_name": "",
      "subject": 0, "subject_name": "", "subject_code": "",
      "teacher": null, "teacher_name": null,
      "academic_year": null, "academic_year_name": null,
      "periods_per_week": 0, "is_active": true,
      "created_at": "", "updated_at": ""
    }
  ]
}
```

### GET /api/academics/timetable-slots/
```json
{
  "results": [
    {
      "id": 0, "school": 0, "name": "", "slot_type": "PERIOD|BREAK|ASSEMBLY",
      "slot_type_display": "", "start_time": "08:00:00", "end_time": "08:40:00",
      "order": 1, "is_active": true, "created_at": "", "updated_at": ""
    }
  ]
}
```

### GET /api/academics/timetable-entries/
```json
{
  "results": [
    {
      "id": 0, "school": 0, "class_obj": 0, "class_name": "",
      "day": 0, "day_display": "Monday",
      "slot": 0, "slot_name": "", "slot_order": 0, "slot_type": "",
      "slot_start_time": "", "slot_end_time": "",
      "subject": null, "subject_name": null, "subject_code": null,
      "teacher": null, "teacher_name": null,
      "academic_year": null, "academic_year_name": null,
      "room": null, "created_at": "", "updated_at": ""
    }
  ]
}
```

---

## Hostel

### GET /api/hostel/dashboard/
```json
{
  "total_hostels": 0,
  "total_rooms": 0,
  "total_capacity": 0,
  "current_occupancy": 0,
  "available_beds": 0,
  "pending_gate_passes": 0,
  "boys_hostels": 0,
  "girls_hostels": 0,
  "students_on_leave": 0
}
```

### Expected fields — hostels, rooms, allocations, gate-passes
```json
// GET /api/hostel/hostels/
{
  "id": 0, "school": 0, "school_name": "", "name": "",
  "hostel_type": "BOYS|GIRLS|MIXED", "hostel_type_display": "",
  "warden": null, "warden_name": null,
  "capacity": 0, "current_occupancy": 0, "rooms_count": 0,
  "address": "", "contact_number": "", "is_active": true,
  "created_at": "", "updated_at": ""
}

// GET /api/hostel/rooms/
{
  "id": 0, "hostel": 0, "hostel_name": "",
  "room_number": "", "floor": 0,
  "room_type": "", "room_type_display": "",
  "capacity": 0, "current_occupancy": 0,
  "is_full": false, "is_available": true, "created_at": ""
}

// GET /api/hostel/allocations/
{
  "id": 0, "school": 0, "student": 0, "student_name": "",
  "student_roll_number": "", "student_class_name": "",
  "room": 0, "room_number": "", "hostel_name": "",
  "academic_year": 0, "academic_year_name": "",
  "allocated_date": "", "vacated_date": null,
  "is_active": true, "created_at": ""
}

// GET /api/hostel/gate-passes/
{
  "id": 0, "school": 0, "student": 0, "student_name": "",
  "student_roll_number": "", "allocation": 0,
  "hostel_name": "", "room_number": "",
  "pass_type": "", "pass_type_display": "",
  "reason": "", "going_to": "", "contact_at_destination": "",
  "departure_date": "", "expected_return": "", "actual_return": null,
  "status": "PENDING|APPROVED|REJECTED|OUT|RETURNED",
  "status_display": "", "approved_by": null, "approved_by_name": null,
  "approved_at": null, "remarks": "",
  "created_at": "", "updated_at": ""
}
```

---

## Transport

### GET /api/transport/dashboard/
```json
{
  "total_routes": 0,
  "total_vehicles": 0,
  "students_assigned": 0,
  "today_attendance": 0
}
```

_(Expected fields from serializers)_

```json
// GET /api/transport/routes/
{
  "id": 0, "school": 0, "school_name": "", "name": "",
  "description": "", "start_location": "", "end_location": "",
  "distance_km": null, "estimated_duration_minutes": null,
  "is_active": true, "stops_count": 0, "vehicles_count": 0, "students_count": 0,
  "created_at": "", "updated_at": ""
}

// GET /api/transport/vehicles/
{
  "id": 0, "school": 0, "school_name": "",
  "vehicle_number": "", "vehicle_type": "", "vehicle_type_display": "",
  "capacity": 0, "make_model": "",
  "driver_name": "", "driver_phone": "", "driver_license": "",
  "assigned_route": null, "route_name": null,
  "is_active": true, "created_at": "", "updated_at": ""
}

// GET /api/transport/stops/
{
  "id": 0, "route": 0, "route_name": "", "name": "",
  "address": "", "latitude": null, "longitude": null,
  "stop_order": 1, "pickup_time": null, "drop_time": null
}

// GET /api/transport/assignments/
{
  "id": 0, "school": 0, "academic_year": 0, "academic_year_name": "",
  "student": 0, "student_name": "", "student_roll_number": "", "student_class_name": "",
  "route": 0, "route_name": "",
  "stop": 0, "stop_name": "",
  "vehicle": null, "vehicle_number": null,
  "transport_type": "", "transport_type_display": "",
  "is_active": true, "created_at": ""
}
```

---

## Library

### GET /api/library/stats/
```json
{
  "total_books": 0,
  "total_issued": 0,
  "total_overdue": 0,
  "total_categories": 0,
  "total_fine_collected": 0.0
}
```

### Expected fields — categories, books, issues
```json
// GET /api/library/categories/
{ "id": 0, "school": 0, "name": "", "description": "" }

// GET /api/library/books/
{
  "id": 0, "school": 0, "title": "", "author": "", "isbn": "",
  "publisher": "", "category": 0, "category_name": "",
  "total_copies": 0, "available_copies": 0,
  "available_count": 0, "issued_count": 0,
  "shelf_location": "", "is_active": true,
  "created_at": "", "updated_at": ""
}

// GET /api/library/issues/
{
  "id": 0, "school": 0, "book": 0, "book_title": "",
  "borrower_type": "STUDENT|STAFF",
  "student": null, "staff": null, "borrower_name": "",
  "issue_date": "", "due_date": "", "return_date": null,
  "status": "ISSUED|RETURNED|OVERDUE|LOST",
  "fine_amount": "0.00",
  "issued_by": null, "issued_by_name": null
}
```

---

## Inventory

### GET /api/inventory/categories/
```json
{
  "count": 1,
  "results": [
    {
      "id": 1,
      "school": 37,
      "name": "P17INV_Electronics",
      "description": "Updated description",
      "items_count": 1,
      "is_active": true,
      "created_at": "2026-02-15T23:39:53.734019+05:00"
    }
  ]
}
```

### GET /api/inventory/items/
```json
{
  "count": 1,
  "results": [
    {
      "id": 1,
      "school": 37,
      "category": 1,
      "category_name": "P17INV_Electronics",
      "name": "P17INV_Projector",
      "sku": "P17INV_PROJ-001",
      "unit": "PCS",
      "unit_display": "Pieces",
      "current_stock": 3,
      "minimum_stock": 5,
      "unit_price": "25000.00",
      "stock_value": "75000.00",
      "is_low_stock": true,
      "location": "Room 102",
      "is_active": true,
      "active_assignments_count": 0,
      "created_at": "2026-02-15T23:40:01.214290+05:00",
      "updated_at": "2026-02-15T23:48:31.654804+05:00"
    }
  ]
}
```

### GET /api/inventory/transactions/
```json
{
  "count": 2,
  "results": [
    {
      "id": 4,
      "school": 37,
      "item": 1,
      "item_name": "P17INV_Projector",
      "item_unit": "Pieces",
      "transaction_type": "ISSUE",
      "transaction_type_display": "Issue",
      "quantity": -2,
      "unit_price": "0.00",
      "total_amount": "0.00",
      "vendor": null,
      "vendor_name": null,
      "assignment": null,
      "reference_number": "P17INV_ISS-001",
      "remarks": "P17INV_Issued to lab",
      "date": "2026-02-15",
      "recorded_by": 134,
      "recorded_by_name": "SEED_TEST_admin",
      "created_at": "2026-02-15T23:40:13.144917+05:00"
    }
  ]
}
```

### GET /api/inventory/dashboard/
```json
{
  "total_items": 1,
  "total_value": 75000.0,
  "low_stock_count": 1,
  "active_assignments": 0,
  "total_categories": 1,
  "total_vendors": 0,
  "recent_transactions": [ "...same as transactions list..." ]
}
```

---

## LMS

### GET /api/lms/books/?class_id=5&subject_id=3
```json
{
  "results": [
    {
      "id": 1, "school": 37, "class_obj": 5, "class_name": "Grade 5",
      "subject": 3, "subject_name": "Mathematics",
      "title": "Mathematics Grade 5", "author": "Punjab Textbook Board",
      "publisher": "PTB", "edition": "2024",
      "language": "en", "language_display": "English", "is_rtl": false,
      "description": "", "is_active": true,
      "chapter_count": 12,
      "chapters": [
        {
          "id": 1, "title": "Whole Numbers", "chapter_number": 1,
          "description": "", "topic_count": 4,
          "topics": [
            {"id": 1, "title": "Place Value", "topic_number": 1, "estimated_periods": 2, "is_covered": true},
            {"id": 2, "title": "Rounding Numbers", "topic_number": 2, "estimated_periods": 1, "is_covered": false}
          ]
        }
      ],
      "created_at": "", "updated_at": ""
    }
  ]
}
```

### GET /api/lms/books/{id}/tree/
```json
{
  "id": 1, "title": "Mathematics Grade 5", "author": "PTB",
  "publisher": "PTB", "edition": "2024", "language": "en", "is_rtl": false,
  "description": "",
  "chapters": [
    {
      "id": 1, "title": "Whole Numbers", "chapter_number": 1,
      "description": "",
      "topics": [
        {"id": 1, "title": "Place Value", "topic_number": 1, "estimated_periods": 2, "is_covered": true},
        {"id": 2, "title": "Rounding Numbers", "topic_number": 2, "estimated_periods": 1, "is_covered": false}
      ]
    }
  ]
}
```

### POST /api/lms/books/{id}/bulk_toc/
```json
{"chapters_created": 5, "topics_created": 18, "errors": []}
```

### POST /api/lms/books/{id}/ocr_toc/
```json
{"text": "Chapter 1: Introduction\n  1.1 Overview\n  1.2 Background\nChapter 2: Fundamentals", "language": "en"}
```

### POST /api/lms/books/{id}/ocr_toc/?async=1
```json
{
  "job_id": "9f3f39b8-58f9-44d6-8a85-a297f50ca84b",
  "status": "QUEUED",
  "poll_url": "/api/lms/toc-jobs/9f3f39b8-58f9-44d6-8a85-a297f50ca84b/",
  "request_id": "f31d58af-5aef-4eb4-9228-f96fdc7ec413"
}
```

### GET /api/lms/toc-jobs/{job_id}/
```json
{
  "id": "9f3f39b8-58f9-44d6-8a85-a297f50ca84b",
  "book": 1,
  "requested_by": 4,
  "status": "SUCCEEDED",
  "error_message": "",
  "result": {
    "text": "Chapter 1: Introduction\n1.1 Overview",
    "lines": [
      {"id": "line-1", "line_number": 1, "text": "Chapter 1: Introduction", "confidence": 0.92}
    ],
    "language": "en"
  },
  "attempt_count": 1,
  "started_at": "2026-05-05T08:11:10.761Z",
  "completed_at": "2026-05-05T08:11:14.402Z",
  "created_at": "2026-05-05T08:11:10.541Z",
  "updated_at": "2026-05-05T08:11:14.402Z"
}
```

### GET /api/lms/books/syllabus_progress/?class_id=5&subject_id=3
```json
{"total_topics": 48, "covered_topics": 12}
```

### GET /api/lms/lesson-plans/
```json
{
  "results": [
    {
      "id": 0, "school": 0, "school_name": "",
      "academic_year": 0, "academic_year_name": "",
      "class_obj": 0, "class_name": "",
      "subject": 0, "subject_name": "",
      "teacher": 0, "teacher_name": "",
      "title": "", "description": "", "objectives": "",
      "lesson_date": "", "duration_minutes": 40,
      "materials_needed": "", "teaching_methods": "",
      "status": "DRAFT|PUBLISHED", "status_display": "",
      "is_active": true, "attachments": [],
      "created_at": "", "updated_at": ""
    }
  ]
}
```

### POST /api/lms/lesson-plans/bulk_create/
```json
{
  "created": [],
  "created_count": 0,
  "skipped_dates": [],
  "skipped_off_days": [
    { "date": "2026-06-03", "reason": "off_day" },
    { "date": "2026-06-06", "reason": "saturday" }
  ]
}
```

### GET /api/lms/assignments/
```json
{
  "results": [
    {
      "id": 0, "school": 0, "school_name": "",
      "academic_year": 0, "academic_year_name": "",
      "class_obj": 0, "class_name": "",
      "subject": 0, "subject_name": "",
      "teacher": 0, "teacher_name": "",
      "title": "", "description": "", "instructions": "",
      "assignment_type": "", "assignment_type_display": "",
      "due_date": "", "total_marks": 0,
      "attachments_allowed": true,
      "status": "DRAFT|PUBLISHED|CLOSED", "status_display": "",
      "is_active": true, "attachments": [], "submission_count": 0,
      "created_at": "", "updated_at": ""
    }
  ]
}
```

---

## AI Insights

### GET /api/tasks/ai-insights/
```json
{
  "insights": [
    {
      "type": "alert",
      "module": "attendance",
      "priority": 9,
      "title": "Accuracy drift detected",
      "detail": "AI accuracy dropped from 92% to 78% over the last 7 days",
      "action": "Review recent uploads and consider adjusting thresholds",
      "link": "/attendance"
    },
    {
      "type": "warning",
      "module": "finance",
      "priority": 7,
      "title": "Low fee collection rate",
      "detail": "Only 35% of fees collected and it's past the 15th",
      "action": "Send fee reminders to parents with pending balances",
      "link": "/finance/fees"
    },
    {
      "type": "info",
      "module": "academics",
      "priority": 3,
      "title": "3 classes missing subject assignments",
      "detail": "Classes 5A, 6B, 7C have no subjects assigned yet",
      "action": "Assign subjects to these classes",
      "link": "/academics/subjects"
    }
  ],
  "generated_at": "2026-02-21T10:00:00Z"
}
```

---

## AI Chatbot Agents

All 4 AI chat endpoints accept `POST {message: "..."}` and return `{response: "..."}`. The backend uses multi-round tool calling (up to 3 rounds) with Groq LLM.

### POST /api/finance/ai-chat/
```json
// Request
{ "message": "What's the fee collection for January 2026?" }

// Response
{
  "response": "Here's the fee collection summary for January 2026:\n\n- **Total Expected:** ₨450,000\n- **Total Collected:** ₨312,500 (69.4%)\n- **Total Pending:** ₨137,500\n- **Students Paid:** 125/180\n\nThe collection rate is below 70%. You may want to send fee reminders to parents with pending balances."
}
```

### POST /api/academics/ai-chat/
```json
// Request
{ "message": "Show me the quality score for Class 5A" }

// Response
{
  "response": "Timetable quality score for **Class 5A**: **78/100**\n\n| Metric | Score |\n|--------|-------|\n| Subject coverage | 90% |\n| Teacher conflicts | 0 |\n| Gap distribution | 75% |\n| Back-to-back subjects | 2 (minor) |\n| Break placement | Good |\n\nSuggestion: Consider redistributing gaps more evenly across the week."
}
```

### POST /api/notifications/ai-chat/
```json
// Request
{ "message": "Show me Rahul's attendance and pending assignments" }

// Response
{
  "response": "Here's an overview for **Rahul Kumar** (Class 5A):\n\n**Attendance (Last 30 days):**\n- Present: 22 days (88%)\n- Absent: 3 days (Feb 5, Feb 12, Feb 19)\n\n**Pending Assignments:**\n1. Math - Chapter 5 Worksheet (due Feb 27)\n2. Science - Lab Report (due Mar 1)\n\nRahul has 2 pending assignments. Would you like me to draft a message to his parents?"
}
```

### POST /api/students/portal/study-helper/
```json
// Request
{ "message": "How did I do in my last Math exam?" }

// Response
{
  "response": "Here are your Math results from the **Mid-Term Exam**:\n\n- **Marks:** 72/100\n- **Grade:** B+\n- **Class Average:** 65/100\n\nYou scored above the class average! To reach an A grade, you'd need 80+ marks. Focus on the topics where you lost marks. Would you like me to help you study any specific chapter?"
}
```

---

## Reports & Tasks

### GET /api/reports/list/
```json
[]
```
_(Empty array when no reports generated)_

### GET /api/tasks/tasks/
```json
{ "count": 0, "next": null, "previous": null, "results": [] }
```

---

## Faulty / Non-Responsive Endpoints

| Endpoint | Issue |
|----------|-------|
| GET /api/finance/balances/ | Returns empty body (no response) |
| GET /api/finance/monthly_summary/ | Returns empty body (no response) |
| GET /api/hr/dashboard_stats/ | Returns empty body (no response) |
| GET /api/attendance/records/mapping_suggestions/ | Not tested (may require correction data) |
| GET /api/students/{id}/profile_summary/ | Requires valid student ID with data |
| POST /api/attendance/upload-image/ | Requires multipart file upload |
| POST /api/attendance/uploads/{id}/confirm/ | Requires upload in REVIEW_REQUIRED status |

---

## Incomplete CRUD Report

The following endpoints were found to **return 404** or have **missing operations**:

### Missing Endpoints (404)
| Expected URL | Status | Notes |
|-------------|--------|-------|
| /api/student-documents/ | 404 | Not implemented — no such URL registered |
| /api/student-profiles/ | 404 | Not implemented — profile data is in /api/students/ |
| /api/student-invites/ | 404 | Not implemented |
| /api/finance/monthly-closings/ | 404 | Not implemented |
| /api/finance/account-snapshots/ | 404 | Not implemented |
| /api/finance/payment-gateways/ | 404 | Actual path is /api/finance/gateway-config/ |
| /api/admissions/analytics/pipeline/ | 404 | Not implemented |
| /api/reports/ | 404 | Actual paths: /api/reports/list/ and /api/reports/generate/ |
| /api/parents/messages/ (GET) | 405 | GET not allowed — only POST; threads at /api/parents/messages/threads/ |

### URL Gotchas (hyphens vs underscores)
- Attendance custom actions use **underscores**: `pending_review`, `daily_report`, `accuracy_stats`, `mapping_suggestions`, `profile_summary`, `dashboard_stats`, `monthly_summary`
- Router-generated CRUD endpoints use **hyphens**: `fee-structures`, `fee-payments`, `leave-policies`, etc.

---

## Face Attendance

### GET /api/face-attendance/status/
```json
{
  "face_recognition_available": true,
  "thresholds": { "high": 0.40, "medium": 0.55 },
  "enrolled_faces": 4,
  "model": "dlib_v1"
}
```

### GET /api/face-attendance/sessions/
```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": "a1b2c3d4-e5f6-...",
      "status": "NEEDS_REVIEW",
      "class_obj": { "id": 1, "name": "Class 1A" },
      "date": "2026-02-18",
      "image_url": "https://storage.example.com/photo.jpg",
      "total_faces_detected": 3,
      "faces_matched": 2,
      "faces_flagged": 1,
      "faces_ignored": 0,
      "created_at": "2026-02-18T10:30:00Z"
    }
  ]
}
```

### GET /api/face-attendance/sessions/{id}/ (detail)
```json
{
  "id": "a1b2c3d4-e5f6-...",
  "status": "NEEDS_REVIEW",
  "class_obj": { "id": 1, "name": "Class 1A" },
  "date": "2026-02-18",
  "image_url": "https://storage.example.com/photo.jpg",
  "total_faces_detected": 3,
  "faces_matched": 2,
  "faces_flagged": 1,
  "faces_ignored": 0,
  "thresholds_used": { "high": 0.40, "medium": 0.55 },
  "detections": [
    {
      "id": 10,
      "face_index": 0,
      "face_crop_url": "https://storage.example.com/crop_0.jpg",
      "match_status": "AUTO_MATCHED",
      "matched_student": { "id": 1, "name": "Ali Hassan", "roll_number": "1" },
      "confidence": 92.5,
      "quality_score": 0.88,
      "alternative_matches": []
    },
    {
      "id": 11,
      "face_index": 1,
      "face_crop_url": "https://storage.example.com/crop_1.jpg",
      "match_status": "FLAGGED",
      "matched_student": { "id": 2, "name": "Sara Khan", "roll_number": "2" },
      "confidence": 71.3,
      "quality_score": 0.75,
      "alternative_matches": [
        { "student_id": 3, "name": "Fatima Noor", "confidence": 68.1 }
      ]
    },
    {
      "id": 12,
      "face_index": 2,
      "face_crop_url": "",
      "match_status": "IGNORED",
      "matched_student": null,
      "confidence": 0,
      "quality_score": 0.30,
      "alternative_matches": []
    }
  ],
  "class_students": [
    { "id": 1, "name": "Ali Hassan", "roll_number": "1", "has_embedding": true, "matched": true },
    { "id": 2, "name": "Sara Khan", "roll_number": "2", "has_embedding": true, "matched": true },
    { "id": 3, "name": "Usman Ahmed", "roll_number": "3", "has_embedding": true, "matched": false },
    { "id": 4, "name": "Fatima Noor", "roll_number": "4", "has_embedding": false, "matched": false }
  ]
}
```

### POST /api/face-attendance/sessions/{id}/confirm/
```json
{
  "success": true,
  "message": "Attendance confirmed for 4 students",
  "total_students": 4,
  "present_count": 2,
  "absent_count": 2
}
```

### GET /api/face-attendance/enrollments/
```json
{
  "count": 2,
  "results": [
    {
      "id": 1,
      "student": 1,
      "student_name": "Ali Hassan",
      "student_roll": "1",
      "class_name": "Class 1A",
      "quality_score": 0.85,
      "source_image_url": "https://storage.example.com/face1.jpg",
      "created_at": "2026-02-18T10:00:00Z"
    }
  ]
}
```

### POST /api/face-attendance/enroll/
```json
{
  "task_id": "bg-task-uuid",
  "message": "Enrollment processing started"
}
```

---

### Modules with No DELETE endpoint
Most ViewSets use `ModelViewSet` which includes DELETE. However, verify these if cleanup is needed:
- `AttendanceRecord` — no explicit destroy action seen
- `FeePayment` — payments generally shouldn't be deleted
- `NotificationLog` — logs are append-only
- `StudentEnrollment` — managed via promotion flow, not direct delete
