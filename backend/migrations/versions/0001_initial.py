import os
from urllib.parse import unquote, urlparse

from alembic import op
from sqlalchemy import text

revision = "0001"
down_revision = None


def upgrade():
    connection = op.get_bind()
    password = unquote(urlparse(os.environ["DATABASE_URL"]).password or "")
    if not password:
        raise ValueError("Configure a runtime database password")
    quoted_password = connection.execute(
        text("SELECT quote_literal(:password)"), {"password": password}
    ).scalar_one()
    existing = connection.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = 'prat_runtime'")
    ).scalar()
    verb = "ALTER" if existing else "CREATE"
    op.execute(f"{verb} ROLE prat_runtime LOGIN PASSWORD {quoted_password}")
    op.execute(r"""
        CREATE TYPE request_status AS ENUM (
            'open', 'in_progress', 'waiting_for_info', 'resolved', 'cancelled'
        );
        CREATE TABLE admins (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            username text NOT NULL UNIQUE,
            password_hash text NOT NULL
        );
        CREATE TABLE people (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            name text NOT NULL
        );
        CREATE TABLE requester_accounts (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            person_id bigint NOT NULL REFERENCES people
        );
        CREATE TABLE phone_links (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            account_id bigint NOT NULL REFERENCES requester_accounts,
            phone text NOT NULL CHECK (phone ~ '^\+[1-9][0-9]{7,14}$'),
            active boolean NOT NULL,
            approved boolean NOT NULL,
            test_only boolean NOT NULL DEFAULT false
        );
        CREATE UNIQUE INDEX active_phone_link ON phone_links (phone) WHERE active;
        CREATE TABLE sessions (
            token_hash text PRIMARY KEY,
            csrf text NOT NULL,
            admin_id bigint REFERENCES admins,
            link_id bigint REFERENCES phone_links,
            expires_at timestamptz NOT NULL,
            CHECK ((admin_id IS NULL) <> (link_id IS NULL))
        );
        CREATE TABLE event_types (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            name text NOT NULL UNIQUE,
            live_version_id bigint,
            archived boolean NOT NULL DEFAULT false
        );
        CREATE TABLE form_versions (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            event_type_id bigint NOT NULL REFERENCES event_types,
            version integer NOT NULL CHECK (version > 0),
            definition jsonb NOT NULL CHECK (jsonb_typeof(definition) = 'array'),
            UNIQUE (event_type_id, version),
            UNIQUE (event_type_id, id)
        );
        ALTER TABLE event_types ADD FOREIGN KEY (id, live_version_id)
            REFERENCES form_versions (event_type_id, id);
        CREATE TABLE conversations (
            account_id bigint PRIMARY KEY REFERENCES requester_accounts,
            step text NOT NULL DEFAULT 'menu' CHECK (
                step IN ('menu', 'events', 'answer', 'summary', 'done', 'lookup')
            ),
            event_type_id bigint,
            form_version_id bigint,
            answers jsonb NOT NULL DEFAULT '{}',
            attempt_id uuid,
            revision integer NOT NULL DEFAULT 0,
            FOREIGN KEY (event_type_id, form_version_id) REFERENCES form_versions (event_type_id, id)
        );
        CREATE SEQUENCE request_reference;
        CREATE TABLE requests (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            reference text NOT NULL UNIQUE DEFAULT ('REQ-' || nextval('request_reference')),
            person_id bigint NOT NULL REFERENCES people,
            requester_id bigint REFERENCES requester_accounts,
            event_type_id bigint NOT NULL,
            form_version_id bigint NOT NULL,
            attempt_id uuid UNIQUE,
            answers jsonb NOT NULL,
            status request_status NOT NULL DEFAULT 'open',
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (event_type_id, form_version_id) REFERENCES form_versions (event_type_id, id)
        );
        CREATE UNIQUE INDEX active_request_per_type ON requests (person_id, event_type_id)
            WHERE status IN ('open', 'in_progress', 'waiting_for_info');
        CREATE TABLE audit_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            actor_type text NOT NULL,
            actor_id bigint,
            action text NOT NULL,
            target_id bigint NOT NULL,
            occurred_at timestamptz NOT NULL DEFAULT now(),
            old_status request_status,
            new_status request_status
        );
        GRANT USAGE ON SCHEMA public TO prat_runtime;
        GRANT SELECT ON admins, people, requester_accounts, phone_links,
            event_types, form_versions TO prat_runtime;
        GRANT SELECT, INSERT ON requests, audit_events TO prat_runtime;
        GRANT UPDATE (status, updated_at) ON requests TO prat_runtime;
        GRANT SELECT, INSERT, UPDATE ON conversations TO prat_runtime;
        GRANT SELECT, INSERT, DELETE ON sessions TO prat_runtime;
        GRANT USAGE ON SEQUENCE requests_id_seq, request_reference, audit_events_id_seq TO prat_runtime;
    """)


def downgrade():
    op.execute("""
        DROP TABLE audit_events, requests, conversations, sessions, phone_links, requester_accounts,
            people, admins, event_types, form_versions;
        DROP SEQUENCE request_reference;
        DROP TYPE request_status;
    """)
