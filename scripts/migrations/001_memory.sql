 CREATE TABLE IF NOT EXISTS conversation_threads (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    title TEXT,
    short_summary TEXT,
    long_summary TEXT,
    token_estimate INTEGER DEFAULT 0,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS conversation_turns (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL REFERENCES conversation_threads(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system', 'tool')),
    agent TEXT,
    content TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS memory_items (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    thread_id TEXT REFERENCES conversation_threads(id) ON DELETE SET NULL,
    namespace TEXT NOT NULL DEFAULT 'default',
    memory_type TEXT NOT NULL CHECK (memory_type IN ('long_term', 'episodic', 'semantic')),
    content TEXT NOT NULL,
    source_turn_id TEXT REFERENCES conversation_turns(id) ON DELETE SET NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    importance DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_accessed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS agent_episodes (
    id TEXT PRIMARY KEY,
    thread_id TEXT REFERENCES conversation_threads(id) ON DELETE SET NULL,
    user_id TEXT NOT NULL,
    agent TEXT NOT NULL,
    intent TEXT NOT NULL,
    question TEXT NOT NULL,
    final_answer TEXT,
    route_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    tool_calls JSONB NOT NULL DEFAULT '[]'::jsonb,
    sql_text TEXT,
    result_preview JSONB,
    status TEXT NOT NULL DEFAULT 'success',
    latency_ms INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_conversation_turns_thread_created
    ON conversation_turns(thread_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_conversation_threads_user_updated
    ON conversation_threads(user_id, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_memory_items_user_namespace_type
    ON memory_items(user_id, namespace, memory_type, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_agent_episodes_user_agent_created
    ON agent_episodes(user_id, agent, created_at DESC);
