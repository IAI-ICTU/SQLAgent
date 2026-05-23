// BrainstormPanel.jsx - Brainstorm Agent workspace surface.
// Requests follow-up questions grouped by topic and lets users run or save them.

import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Bookmark,
  BookmarkCheck,
  CircleAlert,
  Lightbulb,
  MessageSquarePlus,
  Play,
  RefreshCw,
  Sparkles,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import {
  AgentTag, BoldText, BracketBox, HexButton, LabelCaps, ScanLine,
} from './Components';
import { streamAgent } from '../api/agents';
import { createSqlPair, listSqlPairs } from '../api/knowledge';
import { useAgentStore } from '../store/useAgentStore';
import { useWorkspaceStore } from '../store/useWorkspaceStore';

const CATEGORY_ORDER = ['trend', 'compare', 'anomaly', 'opportunity'];

const CATEGORY_COLORS = {
  trend: { color: 'var(--teal-200)', bracket: 'teal' },
  compare: { color: 'var(--gold-200)', bracket: 'gold' },
  anomaly: { color: 'var(--color-error)', bracket: 'gold' },
  opportunity: { color: 'var(--color-success)', bracket: 'gold' },
};

const getDefaultLabels = (t) => ({
  trend: t('brainstorm.categories.trend'),
  compare: t('brainstorm.categories.compare'),
  anomaly: t('brainstorm.categories.anomaly'),
  opportunity: t('brainstorm.categories.opportunity'),
  fallback: t('brainstorm.categories.fallback'),
});

const normalizeQuestion = (value) => (value || '').trim();
const actionLabel = (value) => String(value || '').replace(/^\+\s*/, '');

function tryParseCategories(text, defaultLabels) {
  if (!text) return null;
  const cleaned = text.replace(/```(?:json)?\s*([\s\S]*?)```/i, '$1').trim();
  const start = cleaned.indexOf('{');
  const end = cleaned.lastIndexOf('}');
  if (start === -1 || end === -1 || end <= start) return null;

  try {
    const obj = JSON.parse(cleaned.slice(start, end + 1));
    if (!obj || !Array.isArray(obj.categories)) return null;

    const categories = obj.categories
      .filter((c) => c && Array.isArray(c.questions))
      .map((c) => {
        const id = c.id || 'trend';
        return {
          id,
          label: c.label || defaultLabels[id] || defaultLabels.fallback,
          questions: c.questions
            .filter((q) => typeof q === 'string' && q.trim())
            .map((q) => q.trim()),
        };
      })
      .filter((c) => c.questions.length > 0);

    return categories.length ? categories : null;
  } catch {
    return null;
  }
}

export const BrainstormPanel = ({ onAskQuestion }) => {
  const { t } = useTranslation();
  const defaultLabels = React.useMemo(() => getDefaultLabels(t), [t]);

  const buf = useAgentStore((s) => s.agentStreams.brainstorm);
  const applyEvent = useAgentStore((s) => s.applyEvent);
  const resetBuffer = useAgentStore((s) => s.resetAgentBuffer);
  const threadId = useAgentStore((s) => s.threadId);
  const userId = useAgentStore((s) => s.userId);
  const model = useWorkspaceStore((s) => s.agentModels.brainstorm);
  const memoryEnabled = useWorkspaceStore((s) => s.memoryEnabled);

  const [hint, setHint] = React.useState('');
  const [generated, setGenerated] = React.useState(null);
  const [selectedCat, setSelectedCat] = React.useState('trend');

  const qc = useQueryClient();
  const savedPairsQuery = useQuery({
    queryKey: ['knowledge.sqlPairs'],
    queryFn: listSqlPairs,
    staleTime: 30 * 1000,
  });
  const savedQuestions = React.useMemo(() => {
    const seen = new Set();
    const items = [];
    for (const pair of savedPairsQuery.data || []) {
      const question = normalizeQuestion(pair.question);
      if (!question || seen.has(question)) continue;
      seen.add(question);
      items.push(question);
    }
    return items;
  }, [savedPairsQuery.data]);
  const savedQuestionSet = React.useMemo(
    () => new Set(savedQuestions),
    [savedQuestions],
  );
  const upsertSavedPair = React.useCallback(
    (record, fallbackQuestion) => {
      const question = normalizeQuestion(record?.question || fallbackQuestion);
      if (!question) return;
      qc.setQueryData(['knowledge.sqlPairs'], (old = []) => {
        const items = Array.isArray(old) ? old : [];
        if (items.some((pair) => normalizeQuestion(pair.question) === question)) return items;
        return record ? [record, ...items] : items;
      });
    },
    [qc],
  );
  const saveMut = useMutation({
    mutationFn: (question) => createSqlPair({ question: normalizeQuestion(question), sql: null }),
    onSuccess: (record, question) => {
      upsertSavedPair(record, question);
      qc.invalidateQueries({ queryKey: ['knowledge.sqlPairs'] });
    },
  });

  React.useEffect(() => {
    if (buf.status !== 'done') return;
    const parsed = tryParseCategories(buf.tokens || buf.message, defaultLabels);
    if (parsed) {
      setGenerated(parsed);
      setSelectedCat(parsed[0]?.id || 'trend');
    }
  }, [buf.status, buf.tokens, buf.message, defaultLabels]);

  const generate = async () => {
    if (buf.status === 'streaming') return;
    resetBuffer('brainstorm');
    setGenerated(null);
    const question = hint.trim() || t('brainstorm.defaultPrompt');
    try {
      await streamAgent({ agent: 'brainstorm', question, model, threadId, userId, memoryEnabled, onEvent: applyEvent });
    } catch (err) {
      console.error('brainstorm stream error', err);
    }
  };

  const handleSaveQuestion = (q) => {
    const question = normalizeQuestion(q);
    if (!question || savedQuestionSet.has(question) || saveMut.isPending) return;
    saveMut.reset();
    saveMut.mutate(question);
  };

  const categoryCards = React.useMemo(() => {
    if (generated?.length) return generated;
    return CATEGORY_ORDER.map((id) => ({
      id,
      label: defaultLabels[id],
      questions: [],
    }));
  }, [defaultLabels, generated]);

  const activeCategory = (generated || []).find((c) => c.id === selectedCat) || generated?.[0] || null;
  const activeMeta = CATEGORY_COLORS[activeCategory?.id] || CATEGORY_COLORS.opportunity;
  const totalQuestions = (generated || []).reduce((sum, c) => sum + c.questions.length, 0);
  const isStreaming = buf.status === 'streaming';
  const generateLabel = actionLabel(
    isStreaming
      ? t('brainstorm.generating')
      : generated
        ? t('brainstorm.regenerate')
        : t('brainstorm.generate'),
  );

  return (
    <div className="brainstorm-shell">
      <style>{brainstormStyles}</style>

      <div className="brainstorm-topbar">
        <div className="brainstorm-identity">
          <AgentTag agent="brainstorm" />
          <div className="brainstorm-titleblock">
            <div className="brainstorm-title">
              <Sparkles size={15} />
              <span>{activeCategory?.label || t('brainstorm.title')}</span>
            </div>
            <div className="brainstorm-subtitle">{t('brainstorm.goal')}</div>
          </div>
        </div>

        <div className="brainstorm-controls">
          <div className="brainstorm-stat">
            <LabelCaps>{t('brainstorm.sidebarTitle')}</LabelCaps>
            <span>
              {generated
                ? t('brainstorm.questionCount', { count: totalQuestions })
                : t('brainstorm.notGenerated')}
            </span>
          </div>
          {savedQuestions.length > 0 && (
            <div className="brainstorm-stat">
              <LabelCaps>{t('brainstorm.savedCount', { count: savedQuestions.length })}</LabelCaps>
            </div>
          )}
          <form
            className="brainstorm-form"
            onSubmit={(event) => {
              event.preventDefault();
              generate();
            }}
          >
            <input
              value={hint}
              onChange={(e) => setHint(e.target.value)}
              placeholder={t('brainstorm.hintPlaceholder')}
              className="brainstorm-input"
            />
            <HexButton variant="teal" size="sm" type="submit" disabled={isStreaming}>
              {generated ? <RefreshCw size={12} /> : <Play size={12} />}
              {generateLabel}
            </HexButton>
          </form>
        </div>
      </div>

      {isStreaming && <ScanLine label={t('brainstorm.processing')} />}

      {buf.status === 'error' && (
        <div className="brainstorm-error">
          <CircleAlert size={14} />
          <span>{buf.error}</span>
        </div>
      )}

      <div className={`brainstorm-content ${savedQuestions.length ? 'with-saved' : ''}`}>
        <main className="brainstorm-main">
          <div className="brainstorm-category-grid">
            {categoryCards.map((category) => {
              const meta = CATEGORY_COLORS[category.id] || CATEGORY_COLORS.trend;
              const selected = activeCategory?.id === category.id;
              return (
                <button
                  key={category.id}
                  type="button"
                  disabled={!generated}
                  aria-pressed={selected}
                  onClick={() => setSelectedCat(category.id)}
                  className={`brainstorm-category-card ${selected ? 'selected' : ''}`}
                  style={{ '--accent': meta.color }}
                >
                  <div className="brainstorm-category-top">
                    <LabelCaps style={{ color: selected ? meta.color : 'var(--text-secondary)' }}>
                      {category.label}
                    </LabelCaps>
                    <span>{category.questions.length || '-'}</span>
                  </div>
                  <div className="brainstorm-category-bottom">
                    {category.questions.length
                      ? t('brainstorm.questionCount', { count: category.questions.length })
                      : t('brainstorm.notGenerated')}
                  </div>
                </button>
              );
            })}
          </div>

          {!generated && buf.status === 'idle' && (
            <EmptyBrainstormPanel t={t} onGenerate={generate} />
          )}

          {!generated && buf.status === 'done' && (
            <BracketBox color="gold" className="brainstorm-invalid">
              <div className="brainstorm-invalid-title">
                <CircleAlert size={14} />
                <span>{t('brainstorm.invalidJson')}</span>
              </div>
              <pre>{(buf.tokens || buf.message || '').slice(0, 1200)}</pre>
            </BracketBox>
          )}

          {activeCategory && (
            <section className="brainstorm-question-section">
              <div className="brainstorm-section-head" style={{ '--accent': activeMeta.color }}>
                <div>
                  <LabelCaps style={{ color: activeMeta.color }}>{activeCategory.label}</LabelCaps>
                  <div>{t('brainstorm.questionCount', { count: activeCategory.questions.length })}</div>
                </div>
              </div>

              <div className="brainstorm-question-grid">
                {activeCategory.questions.map((q, i) => (
                  <QuestionCard
                    key={`${activeCategory.id}-${i}-${q}`}
                    question={q}
                    index={i}
                    meta={activeMeta}
                    t={t}
                    saveMut={saveMut}
                    isSaved={savedQuestionSet.has(normalizeQuestion(q))}
                    onSave={() => handleSaveQuestion(q)}
                    onAsk={() => onAskQuestion && onAskQuestion(q)}
                  />
                ))}
              </div>
            </section>
          )}
        </main>

        {savedQuestions.length > 0 && (
          <aside className="brainstorm-saved-rail">
            <div className="brainstorm-saved-head">
              <BookmarkCheck size={14} />
              <LabelCaps>{t('brainstorm.savedCount', { count: savedQuestions.length })}</LabelCaps>
            </div>
            <div className="brainstorm-saved-list">
              {savedQuestions.map((q, i) => (
                <button
                  key={`${i}-${q}`}
                  type="button"
                  title={q}
                  className="brainstorm-saved-item"
                  onClick={() => onAskQuestion && onAskQuestion(q)}
                >
                  <span>{String(i + 1).padStart(2, '0')}</span>
                  <span>{q}</span>
                </button>
              ))}
            </div>
          </aside>
        )}
      </div>
    </div>
  );
};

const EmptyBrainstormPanel = ({ t, onGenerate }) => (
  <BracketBox color="teal" className="brainstorm-empty">
    <div className="brainstorm-empty-icon">
      <Lightbulb size={18} />
    </div>
    <LabelCaps style={{ color: 'var(--color-success)' }}>{t('brainstorm.empty.title')}</LabelCaps>
    <div className="brainstorm-empty-text">
      {t('brainstorm.empty.prefix')}{' '}
      <button type="button" onClick={onGenerate}>
        {actionLabel(t('brainstorm.generate'))}
      </button>{' '}
      {t('brainstorm.empty.suffix')}
    </div>
  </BracketBox>
);

const QuestionCard = ({
  question,
  index,
  meta,
  t,
  saveMut,
  isSaved,
  onSave,
  onAsk,
}) => {
  const normalized = normalizeQuestion(question);
  const isPending = saveMut.isPending && normalizeQuestion(saveMut.variables) === normalized;
  const isError = saveMut.isError && normalizeQuestion(saveMut.variables) === normalized;
  const disabled = isSaved || isPending;

  return (
    <BracketBox
      color={meta.bracket}
      className="brainstorm-question-card"
      style={{ '--accent': meta.color }}
    >
      <div className="brainstorm-question-index">
        {String(index + 1).padStart(2, '0')}
      </div>
      <div className="brainstorm-question-text">
        <BoldText text={question} inline />
      </div>
      <div className="brainstorm-question-actions">
        <button
          type="button"
          onClick={onSave}
          disabled={disabled}
          title={isError ? (saveMut.error?.message || t('chat.saveQAError')) : (isSaved ? t('brainstorm.savedToKnowledge') : t('brainstorm.saveToKnowledge'))}
          className={`brainstorm-action ${isSaved ? 'saved' : ''} ${isError ? 'error' : ''}`}
        >
          {isSaved ? <BookmarkCheck size={12} /> : <Bookmark size={12} />}
          <span>
            {isSaved
              ? t('brainstorm.saved')
              : isPending
                ? t('common.processing')
                : isError
                  ? t('chat.saveQAError')
                  : t('common.save')}
          </span>
        </button>
        <button
          type="button"
          onClick={onAsk}
          className="brainstorm-action primary"
        >
          <MessageSquarePlus size={12} />
          <span>{t('brainstorm.askNow')}</span>
        </button>
      </div>
    </BracketBox>
  );
};

const brainstormStyles = `
  .brainstorm-shell {
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
    background: var(--bg-deep);
    overflow: hidden;
  }

  .brainstorm-topbar {
    flex-shrink: 0;
    display: grid;
    grid-template-columns: minmax(240px, 1fr) auto;
    align-items: center;
    gap: 16px;
    padding: 14px 20px;
    background: var(--bg-raised);
    border-bottom: 1px solid rgba(120,90,40,0.35);
  }

  .brainstorm-identity,
  .brainstorm-controls,
  .brainstorm-form {
    display: flex;
    align-items: center;
    min-width: 0;
  }

  .brainstorm-identity {
    gap: 12px;
  }

  .brainstorm-titleblock {
    min-width: 0;
  }

  .brainstorm-title {
    display: flex;
    align-items: center;
    gap: 7px;
    color: var(--color-success);
    font-family: 'BeaufortforLOL', 'Cinzel', serif;
    font-size: 14px;
    font-weight: 700;
    letter-spacing: 0;
    text-transform: uppercase;
    min-width: 0;
  }

  .brainstorm-title span {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .brainstorm-subtitle {
    margin-top: 2px;
    color: var(--text-disabled);
    font-family: 'Nunito Sans', sans-serif;
    font-size: 10px;
    line-height: 1.4;
  }

  .brainstorm-controls {
    justify-content: flex-end;
    gap: 10px;
    flex-wrap: wrap;
  }

  .brainstorm-stat {
    min-height: 32px;
    display: inline-flex;
    flex-direction: column;
    justify-content: center;
    gap: 2px;
    padding: 0 10px;
    background: var(--surface-glass);
    border: 1px solid var(--border-gold);
    border-radius: 2px;
    color: var(--text-secondary);
    font-family: 'JetBrains Mono', monospace;
    font-size: 10px;
    white-space: nowrap;
  }

  .brainstorm-form {
    gap: 8px;
  }

  .brainstorm-input {
    width: 280px;
    max-width: 30vw;
    min-width: 220px;
    height: 32px;
    background: var(--bg-card);
    border: 1px solid rgba(10,206,132,0.28);
    border-radius: 2px;
    color: var(--text-primary);
    outline: none;
    padding: 0 10px;
    font-family: 'Nunito Sans', sans-serif;
    font-size: 12px;
  }

  .brainstorm-input:focus {
    border-color: rgba(10,206,132,0.58);
    box-shadow: 0 0 0 1px rgba(10,206,132,0.14);
  }

  .brainstorm-error {
    flex-shrink: 0;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 10px 20px;
    color: var(--color-error);
    background: rgba(200,47,49,0.08);
    border-bottom: 1px solid rgba(200,47,49,0.25);
    font-family: 'Nunito Sans', sans-serif;
    font-size: 12px;
  }

  .brainstorm-content {
    flex: 1;
    min-height: 0;
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    overflow: hidden;
  }

  .brainstorm-content.with-saved {
    grid-template-columns: minmax(0, 1fr) 300px;
  }

  .brainstorm-main {
    min-width: 0;
    min-height: 0;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 14px;
    padding: 16px 20px 20px;
  }

  .brainstorm-category-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 10px;
  }

  .brainstorm-category-card {
    min-height: 74px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 10px;
    text-align: left;
    cursor: pointer;
    padding: 11px 12px;
    background: var(--surface-muted);
    border: 1px solid var(--border-gold);
    border-left: 2px solid transparent;
    border-radius: 2px;
    transition: border-color 140ms ease, background 140ms ease;
  }

  .brainstorm-category-card.selected {
    background: color-mix(in srgb, var(--accent) 10%, var(--bg-card));
    border-color: color-mix(in srgb, var(--accent) 48%, var(--border-gold));
    border-left-color: var(--accent);
  }

  .brainstorm-category-card:not(:disabled):hover {
    border-color: color-mix(in srgb, var(--accent) 58%, var(--border-gold));
  }

  .brainstorm-category-card:disabled {
    cursor: default;
  }

  .brainstorm-category-top {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
  }

  .brainstorm-category-top > span {
    color: var(--text-disabled);
    font-family: 'JetBrains Mono', monospace;
    font-size: 10px;
  }

  .brainstorm-category-bottom {
    color: var(--gold-400);
    font-family: 'Nunito Sans', sans-serif;
    font-size: 10px;
    line-height: 1.4;
  }

  .brainstorm-empty {
    margin: auto;
    width: min(520px, 100%);
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 9px;
    padding: 24px 22px;
    background: var(--surface-soft);
    border: 1px solid rgba(11,196,227,0.22);
    border-radius: 2px;
    text-align: center;
  }

  .brainstorm-empty-icon {
    width: 36px;
    height: 36px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: var(--color-success);
    background: rgba(10,206,132,0.12);
    border: 1px solid rgba(10,206,132,0.35);
    border-radius: 2px;
  }

  .brainstorm-empty-text {
    color: var(--text-secondary);
    font-family: 'Nunito Sans', sans-serif;
    font-size: 12px;
    line-height: 1.7;
  }

  .brainstorm-empty-text button {
    background: transparent;
    border: none;
    color: var(--color-success);
    cursor: pointer;
    font-weight: 800;
  }

  .brainstorm-invalid {
    padding: 14px;
    background: rgba(200,155,60,0.08);
    border: 1px solid rgba(200,155,60,0.35);
    border-radius: 2px;
  }

  .brainstorm-invalid-title {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--gold-300);
    font-family: 'Nunito Sans', sans-serif;
    font-size: 12px;
    font-weight: 700;
  }

  .brainstorm-invalid pre {
    margin-top: 10px;
    max-height: 260px;
    overflow: auto;
    color: var(--text-secondary);
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px;
    line-height: 1.6;
    white-space: pre-wrap;
  }

  .brainstorm-question-section {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .brainstorm-section-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    min-height: 34px;
    padding: 0 2px;
  }

  .brainstorm-section-head div div {
    margin-top: 2px;
    color: var(--text-disabled);
    font-family: 'JetBrains Mono', monospace;
    font-size: 10px;
  }

  .brainstorm-question-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 10px;
  }

  .brainstorm-question-card {
    min-height: 138px;
    display: grid;
    grid-template-columns: 26px minmax(0, 1fr);
    grid-template-rows: 1fr auto;
    gap: 10px 12px;
    padding: 13px 14px;
    background: var(--bg-card);
    border: 1px solid var(--border-gold);
    border-radius: 2px;
  }

  .brainstorm-question-index {
    width: 24px;
    height: 24px;
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--accent);
    background: color-mix(in srgb, var(--accent) 12%, transparent);
    border: 1px solid color-mix(in srgb, var(--accent) 42%, transparent);
    border-radius: 2px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 9px;
    font-weight: 800;
  }

  .brainstorm-question-text {
    min-width: 0;
    color: var(--text-primary);
    font-family: 'Nunito Sans', sans-serif;
    font-size: 13px;
    line-height: 1.58;
    overflow-wrap: anywhere;
  }

  .brainstorm-question-actions {
    grid-column: 1 / -1;
    display: flex;
    justify-content: flex-end;
    align-items: center;
    gap: 7px;
    flex-wrap: wrap;
  }

  .brainstorm-action {
    min-height: 28px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    padding: 0 10px;
    color: var(--gold-400);
    background: transparent;
    border: 1px solid var(--border-gold);
    border-radius: 2px;
    cursor: pointer;
    font-family: 'Nunito Sans', sans-serif;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0;
    text-transform: uppercase;
    white-space: nowrap;
  }

  .brainstorm-action.primary {
    color: var(--accent);
    background: color-mix(in srgb, var(--accent) 9%, transparent);
    border-color: color-mix(in srgb, var(--accent) 40%, var(--border-gold));
  }

  .brainstorm-action.saved {
    color: var(--color-success);
    background: rgba(10,206,132,0.10);
    border-color: rgba(10,206,132,0.42);
  }

  .brainstorm-action.error {
    color: var(--color-error);
    background: rgba(200,47,49,0.10);
    border-color: rgba(200,47,49,0.5);
  }

  .brainstorm-action:disabled {
    cursor: default;
    opacity: 0.72;
  }

  .brainstorm-saved-rail {
    min-width: 0;
    min-height: 0;
    height: 100%;
    overflow: hidden;
    display: flex;
    flex-direction: column;
    border-left: 1px solid var(--border-gold);
    background: var(--bg-raised);
  }

  .brainstorm-saved-head {
    flex-shrink: 0;
    min-height: 48px;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 0 14px;
    color: var(--color-success);
    border-bottom: 1px solid var(--border-gold);
  }

  .brainstorm-saved-list {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 7px;
    padding: 12px;
  }

  .brainstorm-saved-item {
    flex: 0 0 auto;
    width: 100%;
    height: auto;
    display: grid;
    grid-template-columns: 22px minmax(0, 1fr);
    gap: 8px;
    align-items: flex-start;
    text-align: left;
    min-height: 46px;
    padding: 8px 9px;
    color: var(--text-secondary);
    background: var(--surface-soft);
    border: 1px solid var(--border-gold);
    border-radius: 2px;
    cursor: pointer;
    font-family: 'Nunito Sans', sans-serif;
    font-size: 11px;
    line-height: 1.45;
  }

  .brainstorm-saved-item:hover {
    border-color: rgba(10,206,132,0.38);
    color: var(--text-primary);
  }

  .brainstorm-saved-item span:first-child {
    color: var(--color-success);
    font-family: 'JetBrains Mono', monospace;
    font-size: 9px;
    font-weight: 800;
  }

  .brainstorm-saved-item span:last-child {
    min-width: 0;
    overflow-wrap: anywhere;
    word-break: break-word;
    white-space: normal;
  }

  @supports not (background: color-mix(in srgb, #000 10%, #fff)) {
    .brainstorm-category-card.selected,
    .brainstorm-question-index,
    .brainstorm-action.primary {
      background: rgba(10,206,132,0.10);
    }
  }

  @media (max-width: 1100px) {
    .brainstorm-topbar {
      grid-template-columns: 1fr;
      align-items: stretch;
    }

    .brainstorm-controls {
      justify-content: flex-start;
    }

    .brainstorm-input {
      max-width: none;
      flex: 1;
    }

    .brainstorm-form {
      flex: 1 1 100%;
    }

    .brainstorm-content.with-saved {
      grid-template-columns: minmax(0, 1fr);
    }

    .brainstorm-saved-rail {
      display: none;
    }
  }
`;
