export const AGENT_MODEL_RECOMMENDATIONS = {
  orchestrator: 'google_genai:gemini-2.5-flash-lite',
  sql: 'gpt-5.5',
  analysis: 'anthropic:claude-sonnet-4-6',
  schema: 'anthropic:claude-opus-4-7',
  brainstorm: 'google_genai:gemini-2.5-flash',
  planner: 'gpt-5.4',
};

export const RECOMMENDATIONS_BY_MODE = {
  direct: AGENT_MODEL_RECOMMENDATIONS,
  openrouter: {
    orchestrator: 'openrouter:openai/gpt-5.4-mini',
    sql: 'openrouter:openai/gpt-5.5',
    analysis: 'openrouter:anthropic/claude-sonnet-4.6',
    schema: 'openrouter:anthropic/claude-opus-4.7',
    brainstorm: 'openrouter:google/gemini-2.5-flash',
    planner: 'openrouter:anthropic/claude-sonnet-4.6',
  },
};

export const MODEL_OPTIONS = [
  { value: 'gpt-5.5', label: 'GPT-5.5', provider: 'openai', providerMode: 'direct', note: 'complex reasoning, best accuracy' },
  { value: 'gpt-5.4', label: 'GPT-5.4', provider: 'openai', providerMode: 'direct', note: 'balanced professional work' },
  { value: 'gpt-5.4-mini', label: 'GPT-5.4 Mini', provider: 'openai', providerMode: 'direct', note: 'fast, lower cost' },
  { value: 'gpt-5.4-nano', label: 'GPT-5.4 Nano', provider: 'openai', providerMode: 'direct', note: 'lowest latency/cost' },
  { value: 'gpt-5.1', label: 'GPT-5.1', provider: 'openai', providerMode: 'direct', note: 'agentic tasks, tool calling' },
  { value: 'gpt-5-mini', label: 'GPT-5 Mini', provider: 'openai', providerMode: 'direct', note: 'cost-efficient GPT-5' },
  { value: 'gpt-4.1', label: 'GPT-4.1', provider: 'openai', providerMode: 'direct', note: 'strong non-reasoning model' },
  { value: 'gpt-4o-mini', label: 'GPT-4o Mini', provider: 'openai', providerMode: 'direct', note: 'legacy project default' },
  { value: 'anthropic:claude-opus-4-7', label: 'Claude Opus 4.7', provider: 'anthropic', providerMode: 'direct', note: 'deep schema/reasoning' },
  { value: 'anthropic:claude-sonnet-4-6', label: 'Claude Sonnet 4.6', provider: 'anthropic', providerMode: 'direct', note: 'analysis and SQL reasoning' },
  { value: 'anthropic:claude-haiku-4-5-20251001', label: 'Claude Haiku 4.5', provider: 'anthropic', providerMode: 'direct', note: 'fast Claude option' },
  { value: 'google_genai:gemini-2.5-pro', label: 'Gemini 2.5 Pro', provider: 'google_genai', providerMode: 'direct', note: 'long-context analysis' },
  { value: 'google_genai:gemini-2.5-flash', label: 'Gemini 2.5 Flash', provider: 'google_genai', providerMode: 'direct', note: 'brainstorm and speed' },
  { value: 'google_genai:gemini-2.5-flash-lite', label: 'Gemini 2.5 Flash Lite', provider: 'google_genai', providerMode: 'direct', note: 'routing and low latency' },
  { value: 'openrouter:anthropic/claude-sonnet-4.6', label: 'OR Claude Sonnet 4.6', provider: 'openrouter', providerMode: 'openrouter', note: 'OpenRouter analysis' },
  { value: 'openrouter:anthropic/claude-opus-4.7', label: 'OR Claude Opus 4.7', provider: 'openrouter', providerMode: 'openrouter', note: 'OpenRouter deep reasoning' },
  { value: 'openrouter:google/gemini-2.5-pro', label: 'OR Gemini 2.5 Pro', provider: 'openrouter', providerMode: 'openrouter', note: 'OpenRouter Gemini Pro' },
  { value: 'openrouter:google/gemini-2.5-flash', label: 'OR Gemini 2.5 Flash', provider: 'openrouter', providerMode: 'openrouter', note: 'OpenRouter fast Gemini' },
  { value: 'openrouter:openai/gpt-5.5', label: 'OR GPT-5.5', provider: 'openrouter', providerMode: 'openrouter', note: 'OpenRouter GPT high accuracy' },
  { value: 'openrouter:openai/gpt-5.4-mini', label: 'OR GPT-5.4 Mini', provider: 'openrouter', providerMode: 'openrouter', note: 'OpenRouter fast GPT' },
  { value: 'openrouter:deepseek/deepseek-v3.2', label: 'OR DeepSeek V3.2', provider: 'openrouter', providerMode: 'openrouter', note: 'OpenRouter cost-efficient' },
];
