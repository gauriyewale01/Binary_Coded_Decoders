-- AEGIS starter schema for Neon PostgreSQL.
-- Safe to run more than once: all objects use IF NOT EXISTS.
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL,
  phone TEXT, role TEXT NOT NULL DEFAULT 'citizen', department TEXT,
  approval_status TEXT NOT NULL DEFAULT 'pending', password_hash TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS incidents (
  incident_id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL,
  category TEXT NOT NULL, hazard_type TEXT, severity TEXT NOT NULL DEFAULT 'Medium',
  latitude DOUBLE PRECISION NOT NULL, longitude DOUBLE PRECISION NOT NULL,
  reporter_id TEXT, address TEXT, status TEXT NOT NULL DEFAULT 'New',
  assigned_department TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_incidents_created_at ON incidents (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_incidents_reporter_id ON incidents (reporter_id);
CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents (status);
CREATE TABLE IF NOT EXISTS sos_requests (
  request_id TEXT PRIMARY KEY, latitude DOUBLE PRECISION NOT NULL,
  longitude DOUBLE PRECISION NOT NULL, description TEXT, emergency_type TEXT,
  reporter_id TEXT, status TEXT NOT NULL DEFAULT 'Received',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_sos_reporter_created ON sos_requests (reporter_id, created_at DESC);
CREATE TABLE IF NOT EXISTS family_assistance (
  request_id TEXT PRIMARY KEY, requester_id TEXT, full_name TEXT, contact TEXT,
  person_name TEXT NOT NULL, last_seen_location TEXT NOT NULL, contact_phone TEXT,
  details TEXT, status TEXT NOT NULL DEFAULT 'Received',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS verification_requests (
  request_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  requested_role TEXT NOT NULL, department TEXT, status TEXT NOT NULL DEFAULT 'pending',
  reviewed_by TEXT REFERENCES users(id), reviewed_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS notifications (
  notification_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL, message TEXT NOT NULL, is_read BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS incident_status_history (
  history_id BIGSERIAL PRIMARY KEY,
  incident_id TEXT NOT NULL REFERENCES incidents(incident_id) ON DELETE CASCADE,
  old_status TEXT, new_status TEXT NOT NULL, changed_by TEXT, note TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);


-- Department operational records. JSONB stores module-specific fields while common
-- searchable/auditable fields remain relational. Additive migration; existing rows untouched.
CREATE TABLE IF NOT EXISTS department_records (
  record_id TEXT PRIMARY KEY, department TEXT NOT NULL, resource_type TEXT NOT NULL,
  title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Open',
  priority TEXT NOT NULL DEFAULT 'Normal', incident_id TEXT, location TEXT,
  data JSONB NOT NULL DEFAULT '{}'::jsonb, created_by TEXT, updated_by TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_department_records_scope ON department_records (department, resource_type, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_department_records_status ON department_records (department, status);


-- Persistent event notifications. read_by supports the current local-development
-- identity adapter; production must replace it with verified server-side identities.
CREATE TABLE IF NOT EXISTS aegis_notifications (
  notification_id TEXT PRIMARY KEY, target_department TEXT NOT NULL DEFAULT 'all',
  target_user_id TEXT, event_type TEXT NOT NULL DEFAULT 'general',
  title TEXT NOT NULL, message TEXT NOT NULL, metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  read_by TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[], created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_aegis_notifications_department_created ON aegis_notifications (target_department, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_aegis_notifications_user_created ON aegis_notifications (target_user_id, created_at DESC);

-- Append-only operational audit history. No DELETE endpoint is exposed.
CREATE TABLE IF NOT EXISTS audit_logs (
    audit_id BIGSERIAL PRIMARY KEY,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    actor_id TEXT,
    department TEXT,
    old_value JSONB,
    new_value JSONB,
    note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs (created_at DESC);

CREATE OR REPLACE FUNCTION aegis_reject_audit_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is append-only; UPDATE and DELETE are prohibited';
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;
CREATE TRIGGER trg_audit_logs_immutable BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION aegis_reject_audit_mutation();
