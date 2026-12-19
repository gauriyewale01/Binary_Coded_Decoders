-- AEGIS Medical AI: additive schema (safe to run repeatedly; nothing existing is altered).
-- Tables start EMPTY. No hospital, ambulance or stock record is ever pre-populated.

CREATE TABLE IF NOT EXISTS medical_hospitals (
  hospital_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  hospital_type TEXT NOT NULL DEFAULT 'Other'
    CHECK (hospital_type IN ('Government','Private','Other')),
  district TEXT,
  address TEXT,
  latitude DOUBLE PRECISION CHECK (latitude BETWEEN -90 AND 90),
  longitude DOUBLE PRECISION CHECK (longitude BETWEEN -180 AND 180),
  contact_phone TEXT,
  coordinator_name TEXT,
  services JSONB NOT NULL DEFAULT '[]'::jsonb,
  total_beds INTEGER CHECK (total_beds >= 0),
  icu_beds INTEGER CHECK (icu_beds >= 0),
  verified BOOLEAN NOT NULL DEFAULT FALSE,
  created_by TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Append-only reports; the latest row per hospital is the "current" availability.
CREATE TABLE IF NOT EXISTS medical_hospital_availability (
  availability_id BIGSERIAL PRIMARY KEY,
  hospital_id TEXT NOT NULL REFERENCES medical_hospitals(hospital_id) ON DELETE CASCADE,
  status TEXT NOT NULL CHECK (status IN ('Available','Limited','Full','Unavailable')),
  beds_available INTEGER CHECK (beds_available >= 0),
  icu_available INTEGER CHECK (icu_available >= 0),
  ventilators_available INTEGER CHECK (ventilators_available >= 0),
  oxygen_available BOOLEAN,
  services_available JSONB NOT NULL DEFAULT '[]'::jsonb,
  verified BOOLEAN NOT NULL DEFAULT FALSE,
  note TEXT,
  reported_by TEXT,
  reported_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_med_avail_hospital_time
  ON medical_hospital_availability (hospital_id, reported_at DESC);

CREATE TABLE IF NOT EXISTS medical_ambulances (
  ambulance_id TEXT PRIMARY KEY,
  callsign TEXT NOT NULL,
  vehicle_type TEXT NOT NULL DEFAULT 'Other'
    CHECK (vehicle_type IN ('BLS','ALS','Neonatal','Patient Transport','Mobile Medical Unit','Other')),
  base_hospital_id TEXT REFERENCES medical_hospitals(hospital_id) ON DELETE SET NULL,
  capabilities JSONB NOT NULL DEFAULT '[]'::jsonb,
  status TEXT NOT NULL DEFAULT 'Unavailable'
    CHECK (status IN ('Available','Assigned','On Duty','Returning','Under Maintenance','Unavailable')),
  latitude DOUBLE PRECISION CHECK (latitude BETWEEN -90 AND 90),
  longitude DOUBLE PRECISION CHECK (longitude BETWEEN -180 AND 180),
  assigned_request_ref TEXT,
  status_reported_by TEXT,
  status_reported_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  created_by TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS medical_resources (
  resource_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT 'Other'
    CHECK (category IN ('Medicine','First aid','Consumable','PPE','Oxygen','Equipment','Stretcher','Transport gear','Other')),
  unit TEXT NOT NULL DEFAULT 'units',
  quantity_available NUMERIC NOT NULL CHECK (quantity_available >= 0),
  minimum_required NUMERIC CHECK (minimum_required >= 0),
  location_type TEXT NOT NULL DEFAULT 'field' CHECK (location_type IN ('hospital','warehouse','field')),
  location_ref TEXT,
  location_label TEXT,
  verified BOOLEAN NOT NULL DEFAULT FALSE,
  reported_by TEXT,
  reported_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Patient identity is NEVER stored here: patient_ref is an opaque reference chosen by the officer.
CREATE TABLE IF NOT EXISTS medical_transfers (
  transfer_id TEXT PRIMARY KEY,
  request_ref TEXT,
  patient_ref TEXT NOT NULL,
  from_label TEXT,
  from_hospital_id TEXT REFERENCES medical_hospitals(hospital_id) ON DELETE SET NULL,
  to_label TEXT,
  to_hospital_id TEXT REFERENCES medical_hospitals(hospital_id) ON DELETE SET NULL,
  status TEXT NOT NULL DEFAULT 'Requested'
    CHECK (status IN ('Requested','Accepted','Ambulance Assigned','In Transit','Arrived','Completed','Cancelled')),
  ambulance_id TEXT REFERENCES medical_ambulances(ambulance_id) ON DELETE SET NULL,
  note TEXT,
  requested_by TEXT,
  requested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_med_transfers_status ON medical_transfers (status);

CREATE TABLE IF NOT EXISTS medical_field_updates (
  update_id TEXT PRIMARY KEY,
  request_ref TEXT,
  update_type TEXT NOT NULL CHECK (update_type IN
    ('acknowledged','operation_started','care_provided','ambulance_dispatched',
     'transfer_requested','camp_established','blocked','completed','other')),
  note TEXT,
  team_label TEXT,
  created_by TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_med_updates_ref ON medical_field_updates (request_ref);

CREATE TABLE IF NOT EXISTS medical_coordination_requests (
  request_id TEXT PRIMARY KEY,
  to_department TEXT NOT NULL CHECK (to_department IN ('Rescue','Food & Resources','Security')),
  related_request_ref TEXT,
  need_type TEXT NOT NULL,
  details TEXT,
  priority TEXT NOT NULL DEFAULT 'Normal' CHECK (priority IN ('Normal','Urgent')),
  status TEXT NOT NULL DEFAULT 'Open'
    CHECK (status IN ('Open','Acknowledged','In Progress','Completed','Declined','Cancelled')),
  origin TEXT NOT NULL DEFAULT 'officer' CHECK (origin IN ('officer','ai_suggestion_confirmed_by_officer')),
  created_by TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  response_note TEXT,
  responded_by TEXT,
  responded_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_med_coord_status ON medical_coordination_requests (status);

-- Human review of AI flags. "clinically_verified" is asserted by the reviewing officer only.
CREATE TABLE IF NOT EXISTS medical_ai_reviews (
  review_id BIGSERIAL PRIMARY KEY,
  request_ref TEXT NOT NULL,
  decision TEXT NOT NULL CHECK (decision IN ('confirm_flag','dismiss_flag','needs_more_information')),
  clinically_verified BOOLEAN NOT NULL DEFAULT FALSE,
  note TEXT,
  reviewer_id TEXT NOT NULL,
  reviewer_role TEXT,
  reviewed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_med_reviews_ref ON medical_ai_reviews (request_ref, reviewed_at DESC);

CREATE TABLE IF NOT EXISTS medical_ai_snapshots (
  snapshot_id BIGSERIAL PRIMARY KEY,
  generated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  trigger TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  summary JSONB NOT NULL,
  report_text TEXT NOT NULL,
  narrative_source TEXT NOT NULL DEFAULT 'deterministic',
  generated_by TEXT
);
CREATE INDEX IF NOT EXISTS idx_med_snap_time ON medical_ai_snapshots (generated_at DESC);

CREATE TABLE IF NOT EXISTS medical_audit_log (
  audit_id BIGSERIAL PRIMARY KEY,
  user_id TEXT,
  user_role TEXT,
  action TEXT NOT NULL,
  resource TEXT,
  detail JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_med_audit_time ON medical_audit_log (created_at DESC);
