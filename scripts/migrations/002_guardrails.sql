CREATE TABLE IF NOT EXISTS guardrail_events (
    id TEXT PRIMARY KEY,
    thread_id TEXT,
    user_id TEXT,
    stage TEXT NOT NULL,
    action TEXT NOT NULL,
    severity TEXT NOT NULL,
    reason TEXT NOT NULL,
    original_text TEXT,
    sanitized_text TEXT,
    agent TEXT,
    tool_name TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_guardrail_events_user_thread_created
    ON guardrail_events(user_id, thread_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_guardrail_events_stage_action_created
    ON guardrail_events(stage, action, created_at DESC);
