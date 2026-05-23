CREATE INDEX IF NOT EXISTS idx_conversation_threads_user_updated
    ON conversation_threads(user_id, updated_at DESC);
