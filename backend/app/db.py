import os
import psycopg
from psycopg.rows import dict_row
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

def get_connection():
    if not DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL is missing. Copy backend/.env.example to backend/.env "
            "and add your Neon PostgreSQL connection string."
        )
    return psycopg.connect(
        DATABASE_URL,
        sslmode=os.getenv("DB_SSLMODE", "require"),
        connect_timeout=10,
        row_factory=dict_row,
    )

def ensure_schema():
    """Create the AEGIS starter tables if they do not already exist."""
    statements = [
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            phone TEXT,
            role TEXT NOT NULL DEFAULT 'citizen',
            department TEXT,
            approval_status TEXT NOT NULL DEFAULT 'pending',
            password_hash TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS incidents (
            incident_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            hazard_type TEXT,
            severity TEXT NOT NULL DEFAULT 'Medium',
            latitude DOUBLE PRECISION NOT NULL,
            longitude DOUBLE PRECISION NOT NULL,
            reporter_id TEXT,
            address TEXT,
            status TEXT NOT NULL DEFAULT 'New',
            assigned_department TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_incidents_created_at ON incidents (created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_incidents_reporter_id ON incidents (reporter_id)",
        "CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents (status)",
        """
        CREATE TABLE IF NOT EXISTS sos_requests (
            request_id TEXT PRIMARY KEY,
            latitude DOUBLE PRECISION NOT NULL,
            longitude DOUBLE PRECISION NOT NULL,
            description TEXT,
            emergency_type TEXT,
            reporter_id TEXT,
            status TEXT NOT NULL DEFAULT 'Received',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_sos_reporter_created ON sos_requests (reporter_id, created_at DESC)",
        """
        CREATE TABLE IF NOT EXISTS family_assistance (
            request_id TEXT PRIMARY KEY,
            requester_id TEXT,
            full_name TEXT,
            contact TEXT,
            person_name TEXT NOT NULL,
            last_seen_location TEXT NOT NULL,
            contact_phone TEXT,
            details TEXT,
            status TEXT NOT NULL DEFAULT 'Received',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS verification_requests (
            request_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            requested_role TEXT NOT NULL,
            department TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            reviewed_by TEXT REFERENCES users(id),
            reviewed_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS notifications (
            notification_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            is_read BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS department_records (
            record_id TEXT PRIMARY KEY,
            department TEXT NOT NULL,
            resource_type TEXT NOT NULL,
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Open',
            priority TEXT NOT NULL DEFAULT 'Normal',
            incident_id TEXT,
            location TEXT,
            data JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_by TEXT,
            updated_by TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_department_records_scope ON department_records (department, resource_type, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_department_records_status ON department_records (department, status)",
        """
        CREATE TABLE IF NOT EXISTS satellite_analysis_jobs (
            job_id TEXT PRIMARY KEY,
            mode TEXT NOT NULL DEFAULT 'auto',
            status TEXT NOT NULL DEFAULT 'queued',
            requested_by TEXT,
            region_name TEXT,
            disaster_type TEXT NOT NULL DEFAULT 'flood',
            aoi_json JSONB,
            dates_json JSONB,
            rolling BOOLEAN NOT NULL DEFAULT FALSE,
            request_json JSONB,
            log_text TEXT NOT NULL DEFAULT '',
            error_message TEXT,
            result_json JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            started_at TIMESTAMPTZ,
            completed_at TIMESTAMPTZ
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_satellite_jobs_created ON satellite_analysis_jobs (created_at DESC)",
        # --- Satellite job generalization (additive, idempotent) ---
        "ALTER TABLE satellite_analysis_jobs ALTER COLUMN region_name DROP NOT NULL",
        "ALTER TABLE satellite_analysis_jobs ALTER COLUMN region_name DROP DEFAULT",
        "ALTER TABLE satellite_analysis_jobs ADD COLUMN IF NOT EXISTS disaster_type TEXT NOT NULL DEFAULT 'flood'",
        "ALTER TABLE satellite_analysis_jobs ADD COLUMN IF NOT EXISTS aoi_json JSONB",
        "ALTER TABLE satellite_analysis_jobs ADD COLUMN IF NOT EXISTS dates_json JSONB",
        "ALTER TABLE satellite_analysis_jobs ADD COLUMN IF NOT EXISTS rolling BOOLEAN NOT NULL DEFAULT FALSE",
        "ALTER TABLE satellite_analysis_jobs ADD COLUMN IF NOT EXISTS request_json JSONB",
        """
        CREATE TABLE IF NOT EXISTS aegis_notifications (
            notification_id TEXT PRIMARY KEY,
            target_department TEXT NOT NULL DEFAULT 'all',
            target_user_id TEXT,
            event_type TEXT NOT NULL DEFAULT 'general',
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            read_by TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_aegis_notifications_department_created ON aegis_notifications (target_department, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_aegis_notifications_user_created ON aegis_notifications (target_user_id, created_at DESC)",
        """
        CREATE TABLE IF NOT EXISTS aegis_help_requests (
            request_id TEXT PRIMARY KEY,
            incident_id TEXT,
            from_department TEXT NOT NULL,
            to_department TEXT NOT NULL,
            requested_by TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            resource_type TEXT NOT NULL DEFAULT 'General assistance',
            priority TEXT NOT NULL DEFAULT 'Normal',
            location TEXT,
            status TEXT NOT NULL DEFAULT 'Pending',
            response_note TEXT,
            assigned_team TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_aegis_help_requests_to_status ON aegis_help_requests (to_department, status, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_aegis_help_requests_from ON aegis_help_requests (from_department, created_at DESC)",
        """
        CREATE TABLE IF NOT EXISTS aegis_department_messages (
            message_id TEXT PRIMARY KEY,
            channel_id TEXT NOT NULL,
            channel_name TEXT NOT NULL,
            channel_scope TEXT NOT NULL DEFAULT 'all',
            sender_id TEXT NOT NULL,
            sender_name TEXT NOT NULL,
            sender_department TEXT NOT NULL,
            message TEXT NOT NULL,
            attachment_name TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_aegis_messages_channel_created ON aegis_department_messages (channel_id, created_at DESC)",
        """
        CREATE TABLE IF NOT EXISTS aegis_joint_operations (
            operation_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            incident_id TEXT,
            lead_department TEXT NOT NULL,
            participating_departments TEXT[] NOT NULL,
            location TEXT,
            priority TEXT NOT NULL DEFAULT 'Normal',
            status TEXT NOT NULL DEFAULT 'Planning',
            progress_note TEXT,
            created_by TEXT NOT NULL,
            updated_by TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_aegis_joint_ops_status ON aegis_joint_operations (status, updated_at DESC)",
        """
        CREATE TABLE IF NOT EXISTS aegis_shared_resources (
            resource_id TEXT PRIMARY KEY,
            owner_department TEXT NOT NULL,
            owner_id TEXT NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            quantity DOUBLE PRECISION NOT NULL DEFAULT 0,
            unit TEXT NOT NULL DEFAULT 'units',
            location TEXT,
            status TEXT NOT NULL DEFAULT 'Available',
            incident_id TEXT,
            notes TEXT,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_aegis_shared_resources_category ON aegis_shared_resources (category, status, updated_at DESC)",
        """
        CREATE TABLE IF NOT EXISTS incident_status_history (
            history_id BIGSERIAL PRIMARY KEY,
            incident_id TEXT NOT NULL REFERENCES incidents(incident_id) ON DELETE CASCADE,
            old_status TEXT,
            new_status TEXT NOT NULL,
            changed_by TEXT,
            note TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_incident_status_history_created ON incident_status_history (created_at DESC)",
        """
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
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs (created_at DESC)",
        """
        CREATE OR REPLACE FUNCTION aegis_reject_audit_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only; UPDATE and DELETE are prohibited';
        END;
        $$ LANGUAGE plpgsql
        """,
        "DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs",
        "CREATE TRIGGER trg_audit_logs_immutable BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION aegis_reject_audit_mutation()",
        # --- Incident photo storage (optional upload, additive/idempotent) ---
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS image_mime TEXT",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS image_data BYTEA",
        # --- Integrated auth / verification columns (additive, idempotent) ---
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS department_role TEXT",
        "ALTER TABLE verification_requests ADD COLUMN IF NOT EXISTS approver TEXT",
        "ALTER TABLE verification_requests ADD COLUMN IF NOT EXISTS organization TEXT",
        "ALTER TABLE verification_requests ADD COLUMN IF NOT EXISTS location TEXT",
        "ALTER TABLE verification_requests ADD COLUMN IF NOT EXISTS supporting_document TEXT",
        # --- Victim Proactive AI Assistant persistence ---
        """
        CREATE TABLE IF NOT EXISTS victim_ai_suggestions (
            suggestion_id TEXT PRIMARY KEY,
            victim_id TEXT NOT NULL,
            trigger_event_id TEXT NOT NULL,
            event_type TEXT,
            category TEXT,
            priority TEXT,
            payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            read_status BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (victim_id, trigger_event_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_victim_ai_suggestions_victim ON victim_ai_suggestions (victim_id, created_at DESC)",
        """
        CREATE TABLE IF NOT EXISTS victim_ai_chat (
            chat_id BIGSERIAL PRIMARY KEY,
            victim_id TEXT NOT NULL,
            role TEXT NOT NULL,
            message TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'en',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_victim_ai_chat_victim ON victim_ai_chat (victim_id, chat_id)",
    ]
    with get_connection() as conn:
        for statement in statements:
            conn.execute(statement)
