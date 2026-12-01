from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade():
    op.execute("""
        ALTER TABLE admins ADD COLUMN role text NOT NULL DEFAULT 'admin'
            CHECK (role IN ('admin', 'viewer', 'creator', 'pending'));
        ALTER TABLE admins ADD COLUMN verified_at timestamptz;
        ALTER TABLE admins ADD COLUMN email_token_hash text UNIQUE;
        ALTER TABLE admins ADD COLUMN email_token_expires timestamptz;
        ALTER TABLE admins ADD COLUMN verification_sent_at timestamptz;
        ALTER TABLE workspace_branding ADD COLUMN alert_email text NOT NULL DEFAULT '';
        CREATE TABLE delivery_usage (
            bucket text NOT NULL,
            period date NOT NULL,
            used integer NOT NULL DEFAULT 0,
            PRIMARY KEY (bucket, period)
        );
        CREATE TABLE whatsapp_deliveries (
            message_id text PRIMARY KEY,
            received_at timestamptz NOT NULL DEFAULT now()
        );
        GRANT INSERT ON admins TO prat_runtime;
        GRANT UPDATE (role, verified_at, email_token_hash, email_token_expires, verification_sent_at)
            ON admins TO prat_runtime;
        GRANT USAGE ON SEQUENCE admins_id_seq, requester_accounts_id_seq, phone_links_id_seq TO prat_runtime;
        GRANT INSERT ON requester_accounts, phone_links TO prat_runtime;
        GRANT UPDATE (active) ON phone_links TO prat_runtime;
        GRANT SELECT, INSERT, UPDATE ON delivery_usage TO prat_runtime;
        GRANT SELECT, INSERT, DELETE ON whatsapp_deliveries TO prat_runtime;
    """)


def downgrade():
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM admins WHERE role <> 'admin') THEN
                RAISE EXCEPTION 'Remove registered accounts before downgrading authentication';
            END IF;
        END $$;
        REVOKE INSERT ON admins, requester_accounts, phone_links FROM prat_runtime;
        REVOKE UPDATE (active) ON phone_links FROM prat_runtime;
        REVOKE USAGE ON SEQUENCE admins_id_seq, requester_accounts_id_seq, phone_links_id_seq FROM prat_runtime;
        DROP TABLE whatsapp_deliveries, delivery_usage;
        ALTER TABLE workspace_branding DROP COLUMN alert_email;
        ALTER TABLE admins DROP COLUMN role, DROP COLUMN verified_at, DROP COLUMN email_token_hash,
            DROP COLUMN email_token_expires, DROP COLUMN verification_sent_at;
    """)
