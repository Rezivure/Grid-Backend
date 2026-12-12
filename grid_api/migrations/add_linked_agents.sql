-- Apply before deploying the linked-agents API. No location data lives here.
CREATE TABLE IF NOT EXISTS linked_agents (
    id TEXT PRIMARY KEY,
    name VARCHAR(80) NOT NULL,
    claim_hash TEXT NOT NULL,
    confirmation_code TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    owner TEXT,
    agent_user_id TEXT NOT NULL UNIQUE,
    room_id TEXT,
    state TEXT NOT NULL DEFAULT 'pending'
        CHECK (state IN ('pending', 'provisioning', 'approved', 'active', 'revoking', 'revoked')),
    sharing_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    encrypted_session TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS linked_agents_owner ON linked_agents(owner);
