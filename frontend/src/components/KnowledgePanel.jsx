// KnowledgePanel — manages user-defined Instructions and Question/SQL pairs
// that augment the agent prompt context. Inspired by Wren AI's "Knowledge"
// feature but simplified (no vector retrieval; substring matching only).

import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Plus, Pencil, Trash2, X, Check } from 'lucide-react';
import {
  createInstruction,
  createSqlPair,
  deleteInstruction,
  deleteSqlPair,
  listInstructions,
  listSqlPairs,
  updateInstruction,
  updateSqlPair,
} from '../api/knowledge';
import { HexButton, LabelCaps, HexDivider, ScanLine, StatusBadge } from './Components';

const TABS = [
  { id: 'instructions', labelKey: 'knowledge.tabs.instructions' },
  { id: 'sqlPairs', labelKey: 'knowledge.tabs.sqlPairs' },
];

export function KnowledgePanel() {
  const { t } = useTranslation();
  const [tab, setTab] = React.useState('instructions');

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0, background: 'var(--bg-deep)', overflow: 'hidden' }}>
      <div style={{
        padding: '14px 24px 0',
        borderBottom: '1px solid rgba(120,90,40,0.3)',
        background: 'var(--bg-deep)',
      }}>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 16, marginBottom: 12 }}>
          <span style={{
            fontFamily: "'BeaufortforLOL','Cinzel',serif",
            fontSize: 16,
            fontWeight: 700,
            color: 'var(--gold-200)',
            letterSpacing: '0.14em',
            textTransform: 'uppercase',
          }}>
            {t('knowledge.title')}
          </span>
          <span style={{ fontSize: 11, color: 'var(--text-disabled)', letterSpacing: '0.05em' }}>
            {t('knowledge.subtitle')}
          </span>
        </div>
        <nav style={{ display: 'flex', gap: 0 }}>
          {TABS.map((item) => {
            const active = tab === item.id;
            return (
              <button key={item.id} onClick={() => setTab(item.id)} style={{
                padding: '8px 18px',
                background: active ? 'rgba(11,196,227,0.06)' : 'transparent',
                border: 'none',
                borderBottom: active ? '2px solid var(--teal-200)' : '2px solid transparent',
                color: active ? 'var(--teal-200)' : 'var(--gold-400)',
                cursor: 'pointer',
                fontSize: 11,
                fontWeight: 700,
                letterSpacing: '0.14em',
                textTransform: 'uppercase',
                fontFamily: "'Nunito Sans',sans-serif",
              }}>
                {t(item.labelKey)}
              </button>
            );
          })}
        </nav>
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: '20px 24px' }}>
        {tab === 'instructions' ? <InstructionsTab /> : <SqlPairsTab />}
      </div>
    </div>
  );
}

// ===================================================================== //
// Instructions tab
// ===================================================================== //

function InstructionsTab() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [editing, setEditing] = React.useState(null); // null | 'new' | id
  const query = useQuery({ queryKey: ['knowledge.instructions'], queryFn: listInstructions });

  const createMut = useMutation({
    mutationFn: createInstruction,
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['knowledge.instructions'] }); setEditing(null); },
  });
  const updateMut = useMutation({
    mutationFn: ({ id, payload }) => updateInstruction(id, payload),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['knowledge.instructions'] }); setEditing(null); },
  });
  const deleteMut = useMutation({
    mutationFn: deleteInstruction,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['knowledge.instructions'] }),
  });

  return (
    <div>
      <div style={headerRow}>
        <div>
          <LabelCaps>{t('knowledge.instructions.heading')}</LabelCaps>
          <div style={hintText}>{t('knowledge.instructions.help')}</div>
        </div>
        <HexButton variant="teal" size="sm" onClick={() => setEditing('new')}>
          <Plus size={12} /> {t('knowledge.actions.add')}
        </HexButton>
      </div>

      {editing === 'new' && (
        <InstructionForm
          onCancel={() => setEditing(null)}
          onSubmit={(payload) => createMut.mutate(payload)}
          submitting={createMut.isPending}
          error={createMut.error}
        />
      )}

      {query.isLoading && <ScanLine label={t('common.loading')} />}
      {query.error && <ErrorText message={query.error.message} />}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 12 }}>
        {query.data?.length === 0 && !editing && (
          <EmptyState text={t('knowledge.instructions.empty')} />
        )}
        {query.data?.map((item) => (
          <InstructionRow
            key={item.id}
            item={item}
            isEditing={editing === item.id}
            onEdit={() => setEditing(item.id)}
            onCancel={() => setEditing(null)}
            onSubmit={(payload) => updateMut.mutate({ id: item.id, payload })}
            onDelete={() => {
              if (window.confirm(t('knowledge.confirmDelete'))) deleteMut.mutate(item.id);
            }}
            submitting={updateMut.isPending}
            error={updateMut.error}
          />
        ))}
      </div>
    </div>
  );
}

function InstructionRow({ item, isEditing, onEdit, onCancel, onSubmit, onDelete, submitting, error }) {
  const { t } = useTranslation();
  if (isEditing) {
    return (
      <InstructionForm
        initial={item}
        onCancel={onCancel}
        onSubmit={onSubmit}
        submitting={submitting}
        error={error}
      />
    );
  }
  return (
    <div style={cardStyle}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
            {item.is_default && <StatusBadge status="gold" label={t('knowledge.instructions.default')} />}
            {!item.is_default && item.questions?.length > 0 && (
              <StatusBadge status="info" label={t('knowledge.instructions.scoped', { count: item.questions.length })} />
            )}
            <span style={{ fontSize: 9, color: 'var(--text-disabled)' }}>
              {new Date(item.updated_at).toLocaleString()}
            </span>
          </div>
          <div style={{ fontSize: 13, color: 'var(--text-primary)', lineHeight: 1.6, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
            {item.instruction}
          </div>
          {item.questions?.length > 0 && (
            <div style={{ marginTop: 8, display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {item.questions.map((q, i) => (
                <span key={i} style={chipStyle}>{q}</span>
              ))}
            </div>
          )}
        </div>
        <div style={{ display: 'flex', gap: 6, flexShrink: 0 }}>
          <IconButton title={t('common.edit')} onClick={onEdit}><Pencil size={12} /></IconButton>
          <IconButton title={t('common.delete')} onClick={onDelete} variant="danger"><Trash2 size={12} /></IconButton>
        </div>
      </div>
    </div>
  );
}

function InstructionForm({ initial, onCancel, onSubmit, submitting, error }) {
  const { t } = useTranslation();
  const [text, setText] = React.useState(initial?.instruction || '');
  const [isDefault, setIsDefault] = React.useState(initial?.is_default || false);
  const [questionsRaw, setQuestionsRaw] = React.useState((initial?.questions || []).join('\n'));

  const handleSubmit = () => {
    const trimmed = text.trim();
    if (!trimmed) return;
    const questions = questionsRaw
      .split('\n')
      .map((q) => q.trim())
      .filter(Boolean);
    onSubmit({
      instruction: trimmed,
      questions,
      is_default: isDefault,
    });
  };

  return (
    <div style={{ ...cardStyle, borderColor: 'rgba(11,196,227,0.45)' }}>
      <div style={{ marginBottom: 10 }}>
        <LabelCaps>{t('knowledge.instructions.fieldText')}</LabelCaps>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={t('knowledge.instructions.textPlaceholder')}
          rows={4}
          style={textareaStyle}
        />
      </div>
      <div style={{ marginBottom: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
          <input
            type="checkbox"
            id="kb-instr-default"
            checked={isDefault}
            onChange={(e) => setIsDefault(e.target.checked)}
            style={{ accentColor: 'var(--gold-200)' }}
          />
          <label htmlFor="kb-instr-default" style={{ fontSize: 11, color: 'var(--gold-200)', cursor: 'pointer' }}>
            {t('knowledge.instructions.applyAlways')}
          </label>
        </div>
        <div style={hintText}>{t('knowledge.instructions.applyAlwaysHelp')}</div>
      </div>
      {!isDefault && (
        <div style={{ marginBottom: 10 }}>
          <LabelCaps>{t('knowledge.instructions.fieldKeywords')}</LabelCaps>
          <textarea
            value={questionsRaw}
            onChange={(e) => setQuestionsRaw(e.target.value)}
            placeholder={t('knowledge.instructions.keywordsPlaceholder')}
            rows={3}
            style={textareaStyle}
          />
          <div style={hintText}>{t('knowledge.instructions.keywordsHelp')}</div>
        </div>
      )}
      {error && <ErrorText message={error.message} />}
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 8 }}>
        <HexButton variant="ghost" size="sm" onClick={onCancel}>
          <X size={12} /> {t('common.cancel')}
        </HexButton>
        <HexButton variant="primary" size="sm" onClick={handleSubmit} disabled={submitting || !text.trim()}>
          <Check size={12} /> {submitting ? t('common.processing') : t('common.save')}
        </HexButton>
      </div>
    </div>
  );
}

// ===================================================================== //
// SQL pairs tab
// ===================================================================== //

const getCreatedSince = (filter) => {
  const now = new Date();
  if (filter === 'today') {
    const start = new Date(now);
    start.setHours(0, 0, 0, 0);
    return start.getTime();
  }
  if (filter === '7d') return now.getTime() - 7 * 24 * 60 * 60 * 1000;
  if (filter === '30d') return now.getTime() - 30 * 24 * 60 * 60 * 1000;
  return null;
};

const toTime = (value) => {
  const time = new Date(value || 0).getTime();
  return Number.isFinite(time) ? time : 0;
};

function SqlPairsTab() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [editing, setEditing] = React.useState(null);
  const [selectedIds, setSelectedIds] = React.useState(() => new Set());
  const [searchText, setSearchText] = React.useState('');
  const [statusFilter, setStatusFilter] = React.useState('all');
  const [createdFilter, setCreatedFilter] = React.useState('all');
  const [sortMode, setSortMode] = React.useState('updated_desc');
  const query = useQuery({ queryKey: ['knowledge.sqlPairs'], queryFn: listSqlPairs });
  const items = React.useMemo(() => query.data || [], [query.data]);
  const filteredItems = React.useMemo(() => {
    const needle = searchText.trim().toLowerCase();
    const createdSince = getCreatedSince(createdFilter);
    const visible = items.filter((item) => {
      const hasSql = !!(item.sql && item.sql.trim());
      if (statusFilter === 'draft' && hasSql) return false;
      if (statusFilter === 'complete' && !hasSql) return false;
      if (createdSince && toTime(item.created_at) < createdSince) return false;
      if (!needle) return true;
      return `${item.question || ''}\n${item.sql || ''}`.toLowerCase().includes(needle);
    });
    return [...visible].sort((a, b) => {
      if (sortMode === 'created_desc') return toTime(b.created_at) - toTime(a.created_at);
      if (sortMode === 'question_asc') return (a.question || '').localeCompare(b.question || '');
      return toTime(b.updated_at) - toTime(a.updated_at);
    });
  }, [items, searchText, statusFilter, createdFilter, sortMode]);

  const createMut = useMutation({
    mutationFn: createSqlPair,
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['knowledge.sqlPairs'] }); setEditing(null); },
  });
  const updateMut = useMutation({
    mutationFn: ({ id, payload }) => updateSqlPair(id, payload),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['knowledge.sqlPairs'] }); setEditing(null); },
  });
  const deleteMut = useMutation({
    mutationFn: deleteSqlPair,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['knowledge.sqlPairs'] }),
  });
  const deleteManyMut = useMutation({
    mutationFn: async (ids) => {
      await Promise.all(ids.map((id) => deleteSqlPair(id)));
      return ids;
    },
    onSuccess: (ids) => {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        ids.forEach((id) => next.delete(id));
        return next;
      });
      qc.invalidateQueries({ queryKey: ['knowledge.sqlPairs'] });
    },
  });

  React.useEffect(() => {
    setSelectedIds((prev) => {
      if (prev.size === 0) return prev;
      const available = new Set(filteredItems.map((item) => item.id));
      const next = new Set([...prev].filter((id) => available.has(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [filteredItems]);

  const selectedCount = selectedIds.size;
  const allVisibleSelected = filteredItems.length > 0 && filteredItems.every((item) => selectedIds.has(item.id));
  const hasActiveFilters = !!searchText.trim() || statusFilter !== 'all' || createdFilter !== 'all' || sortMode !== 'updated_desc';
  const batchBusy = deleteManyMut.isPending;

  const toggleSelected = (id) => {
    if (batchBusy) return;
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleAllLoaded = () => {
    if (batchBusy || filteredItems.length === 0) return;
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allVisibleSelected) {
        filteredItems.forEach((item) => next.delete(item.id));
      } else {
        filteredItems.forEach((item) => next.add(item.id));
      }
      return next;
    });
  };

  const clearSelection = () => {
    if (!batchBusy) setSelectedIds(new Set());
  };

  const deleteSelected = () => {
    const ids = [...selectedIds];
    if (ids.length === 0 || batchBusy) return;
    if (window.confirm(t('knowledge.sqlPairs.confirmDeleteSelected', { count: ids.length }))) {
      deleteManyMut.mutate(ids);
    }
  };

  const clearFilters = () => {
    setSearchText('');
    setStatusFilter('all');
    setCreatedFilter('all');
    setSortMode('updated_desc');
  };

  return (
    <div>
      <div style={headerRow}>
        <div>
          <LabelCaps>{t('knowledge.sqlPairs.heading')}</LabelCaps>
          <div style={hintText}>{t('knowledge.sqlPairs.help')}</div>
        </div>
        <HexButton variant="teal" size="sm" onClick={() => setEditing('new')}>
          <Plus size={12} /> {t('knowledge.actions.add')}
        </HexButton>
      </div>

      {items.length > 0 && (
        <div style={filterBarStyle}>
          <input
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder={t('knowledge.sqlPairs.filters.searchPlaceholder')}
            style={filterSearchStyle}
          />
          <label style={filterFieldStyle}>
            <span style={filterLabelStyle}>{t('knowledge.sqlPairs.filters.status')}</span>
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} style={filterSelectStyle}>
              <option value="all">{t('knowledge.sqlPairs.filters.allStatuses')}</option>
              <option value="draft">{t('knowledge.sqlPairs.filters.draftOnly')}</option>
              <option value="complete">{t('knowledge.sqlPairs.filters.completeOnly')}</option>
            </select>
          </label>
          <label style={filterFieldStyle}>
            <span style={filterLabelStyle}>{t('knowledge.sqlPairs.filters.created')}</span>
            <select value={createdFilter} onChange={(e) => setCreatedFilter(e.target.value)} style={filterSelectStyle}>
              <option value="all">{t('knowledge.sqlPairs.filters.allTime')}</option>
              <option value="today">{t('knowledge.sqlPairs.filters.today')}</option>
              <option value="7d">{t('knowledge.sqlPairs.filters.last7Days')}</option>
              <option value="30d">{t('knowledge.sqlPairs.filters.last30Days')}</option>
            </select>
          </label>
          <label style={filterFieldStyle}>
            <span style={filterLabelStyle}>{t('knowledge.sqlPairs.filters.sort')}</span>
            <select value={sortMode} onChange={(e) => setSortMode(e.target.value)} style={filterSelectStyle}>
              <option value="updated_desc">{t('knowledge.sqlPairs.filters.updatedNewest')}</option>
              <option value="created_desc">{t('knowledge.sqlPairs.filters.createdNewest')}</option>
              <option value="question_asc">{t('knowledge.sqlPairs.filters.questionAsc')}</option>
            </select>
          </label>
          <div style={filterResultStyle}>
            {t('knowledge.sqlPairs.filters.resultCount', { count: filteredItems.length, total: items.length })}
          </div>
          <button
            type="button"
            onClick={clearFilters}
            disabled={!hasActiveFilters}
            style={batchButtonStyle(!hasActiveFilters)}
          >
            {t('knowledge.actions.clearFilters')}
          </button>
        </div>
      )}

      {items.length > 0 && (
        <div style={batchToolbarStyle}>
          <label style={checkboxLabelStyle}>
            <input
              type="checkbox"
              checked={allVisibleSelected}
              onChange={toggleAllLoaded}
              disabled={batchBusy || filteredItems.length === 0}
              style={checkboxStyle}
            />
            {t('knowledge.sqlPairs.selectAll')}
          </label>
          <div style={batchCountStyle}>
            {t('knowledge.sqlPairs.selectedCount', { count: selectedCount })}
          </div>
          <div style={{ flex: 1 }} />
          <button
            type="button"
            onClick={clearSelection}
            disabled={selectedCount === 0 || batchBusy}
            style={batchButtonStyle(selectedCount === 0 || batchBusy)}
          >
            {t('knowledge.actions.clearSelection')}
          </button>
          <button
            type="button"
            onClick={deleteSelected}
            disabled={selectedCount === 0 || batchBusy}
            style={batchButtonStyle(selectedCount === 0 || batchBusy, 'danger')}
          >
            <Trash2 size={12} /> {batchBusy ? t('common.processing') : t('knowledge.actions.deleteSelected')}
          </button>
        </div>
      )}

      {editing === 'new' && (
        <SqlPairForm
          onCancel={() => setEditing(null)}
          onSubmit={(payload) => createMut.mutate(payload)}
          submitting={createMut.isPending}
          error={createMut.error}
        />
      )}

      {query.isLoading && <ScanLine label={t('common.loading')} />}
      {query.error && <ErrorText message={query.error.message} />}
      {deleteManyMut.error && <ErrorText message={deleteManyMut.error.message} />}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 12 }}>
        {items.length === 0 && !editing && (
          <EmptyState text={t('knowledge.sqlPairs.empty')} />
        )}
        {items.length > 0 && filteredItems.length === 0 && (
          <EmptyState text={t('knowledge.sqlPairs.filters.empty')} />
        )}
        {filteredItems.map((item) => (
          <SqlPairRow
            key={item.id}
            item={item}
            selected={selectedIds.has(item.id)}
            isEditing={editing === item.id}
            onToggleSelected={() => toggleSelected(item.id)}
            onEdit={() => setEditing(item.id)}
            onCancel={() => setEditing(null)}
            onSubmit={(payload) => updateMut.mutate({ id: item.id, payload })}
            onDelete={() => {
              if (window.confirm(t('knowledge.confirmDelete'))) deleteMut.mutate(item.id);
            }}
            submitting={updateMut.isPending}
            error={updateMut.error}
            selectionDisabled={batchBusy}
          />
        ))}
      </div>
    </div>
  );
}

function SqlPairRow({
  item,
  selected,
  isEditing,
  onToggleSelected,
  onEdit,
  onCancel,
  onSubmit,
  onDelete,
  submitting,
  error,
  selectionDisabled,
}) {
  const { t } = useTranslation();
  if (isEditing) {
    return (
      <SqlPairForm
        initial={item}
        onCancel={onCancel}
        onSubmit={onSubmit}
        submitting={submitting}
        error={error}
      />
    );
  }
  const hasSql = !!(item.sql && item.sql.trim());
  return (
    <div style={{ ...cardStyle, border: selected ? '1px solid rgba(11,196,227,0.65)' : cardStyle.border }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
        <label style={{ paddingTop: 2, cursor: selectionDisabled ? 'default' : 'pointer' }}>
          <input
            type="checkbox"
            checked={!!selected}
            onChange={onToggleSelected}
            disabled={selectionDisabled}
            aria-label={t('knowledge.sqlPairs.selectOne')}
            style={checkboxStyle}
          />
        </label>
        <div style={{ flex: 1, minWidth: 0, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
              <div style={{ fontSize: 9, color: 'var(--gold-400)', letterSpacing: '0.14em', textTransform: 'uppercase' }}>
                {t('knowledge.sqlPairs.questionLabel')}
              </div>
              {!hasSql && <StatusBadge status="warning" label={t('knowledge.sqlPairs.draftLabel')} />}
            </div>
            <div style={{ fontSize: 13, color: 'var(--text-primary)', marginBottom: 10, fontFamily: "'Nunito Sans',sans-serif" }}>
              {item.question}
            </div>
            <div style={{ fontSize: 9, color: 'var(--gold-400)', letterSpacing: '0.14em', textTransform: 'uppercase', marginBottom: 4 }}>
              {t('knowledge.sqlPairs.sqlLabel')}
            </div>
            {hasSql ? (
              <pre style={sqlBlockStyle}>{item.sql}</pre>
            ) : (
              <div style={{
                ...sqlBlockStyle,
                color: 'var(--text-disabled)',
                fontStyle: 'italic',
              }}>
                {t('knowledge.sqlPairs.noSqlYet')}
              </div>
            )}
            <div style={{ fontSize: 9, color: 'var(--text-disabled)', marginTop: 6 }}>
              {new Date(item.updated_at).toLocaleString()}
            </div>
          </div>
          <div style={{ display: 'flex', gap: 6, flexShrink: 0 }}>
            <IconButton title={t('common.edit')} onClick={onEdit}><Pencil size={12} /></IconButton>
            <IconButton title={t('common.delete')} onClick={onDelete} variant="danger"><Trash2 size={12} /></IconButton>
          </div>
        </div>
      </div>
    </div>
  );
}

function SqlPairForm({ initial, onCancel, onSubmit, submitting, error }) {
  const { t } = useTranslation();
  const [question, setQuestion] = React.useState(initial?.question || '');
  const [sql, setSql] = React.useState(initial?.sql || '');

  const handleSubmit = () => {
    if (!question.trim()) return;
    onSubmit({ question: question.trim(), sql: sql.trim() || null });
  };

  return (
    <div style={{ ...cardStyle, borderColor: 'rgba(11,196,227,0.45)' }}>
      <div style={{ marginBottom: 10 }}>
        <LabelCaps>{t('knowledge.sqlPairs.questionLabel')}</LabelCaps>
        <textarea
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={t('knowledge.sqlPairs.questionPlaceholder')}
          rows={2}
          style={textareaStyle}
        />
      </div>
      <div style={{ marginBottom: 10 }}>
        <LabelCaps>{t('knowledge.sqlPairs.sqlLabel')}</LabelCaps>
        <textarea
          value={sql}
          onChange={(e) => setSql(e.target.value)}
          placeholder={t('knowledge.sqlPairs.sqlPlaceholder')}
          rows={6}
          style={{ ...textareaStyle, fontFamily: "'JetBrains Mono',monospace", fontSize: 12 }}
        />
        <div style={hintText}>{t('knowledge.sqlPairs.sqlOptionalHelp')}</div>
      </div>
      {error && <ErrorText message={error.message} />}
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 8 }}>
        <HexButton variant="ghost" size="sm" onClick={onCancel}>
          <X size={12} /> {t('common.cancel')}
        </HexButton>
        <HexButton
          variant="primary"
          size="sm"
          onClick={handleSubmit}
          disabled={submitting || !question.trim()}
        >
          <Check size={12} /> {submitting ? t('common.processing') : t('common.save')}
        </HexButton>
      </div>
    </div>
  );
}

// ===================================================================== //
// Atoms
// ===================================================================== //

function IconButton({ children, onClick, title, variant }) {
  const isDanger = variant === 'danger';
  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      style={{
        width: 26,
        height: 26,
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'transparent',
        border: `1px solid ${isDanger ? 'rgba(200,47,49,0.4)' : 'rgba(120,90,40,0.4)'}`,
        borderRadius: 2,
        color: isDanger ? 'var(--color-error)' : 'var(--gold-200)',
        cursor: 'pointer',
      }}
    >
      {children}
    </button>
  );
}

function EmptyState({ text }) {
  return (
    <div style={{
      padding: '32px 16px',
      textAlign: 'center',
      fontSize: 11,
      color: 'var(--text-disabled)',
      border: '1px dashed rgba(120,90,40,0.3)',
      borderRadius: 2,
      background: 'var(--surface-glass)',
    }}>
      {text}
    </div>
  );
}

function ErrorText({ message }) {
  return (
    <div style={{
      padding: '8px 12px',
      fontSize: 11,
      color: 'var(--color-error)',
      border: '1px solid rgba(200,47,49,0.35)',
      background: 'rgba(200,47,49,0.08)',
      borderRadius: 2,
      marginTop: 8,
    }}>
      {message}
    </div>
  );
}

const headerRow = {
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'flex-start',
  gap: 12,
  marginBottom: 12,
};

const hintText = {
  marginTop: 4,
  fontSize: 11,
  color: 'var(--text-disabled)',
  letterSpacing: '0.02em',
};

const filterBarStyle = {
  display: 'flex',
  alignItems: 'flex-end',
  flexWrap: 'wrap',
  gap: 10,
  padding: '10px',
  border: '1px solid rgba(11,196,227,0.22)',
  borderRadius: 2,
  background: 'var(--surface-glass)',
  marginBottom: 10,
};

const filterSearchStyle = {
  flex: '1 1 240px',
  minWidth: 180,
  height: 30,
  background: 'var(--bg-card)',
  border: '1px solid rgba(11,196,227,0.28)',
  borderRadius: 2,
  color: 'var(--text-primary)',
  padding: '0 10px',
  fontSize: 11,
  fontFamily: "'Nunito Sans',sans-serif",
  outline: 'none',
};

const filterFieldStyle = {
  flex: '1 1 150px',
  minWidth: 140,
  display: 'flex',
  flexDirection: 'column',
  gap: 4,
};

const filterLabelStyle = {
  fontSize: 9,
  color: 'var(--gold-400)',
  letterSpacing: '0.12em',
  textTransform: 'uppercase',
  fontWeight: 700,
  fontFamily: "'Nunito Sans',sans-serif",
};

const filterSelectStyle = {
  minWidth: 0,
  height: 30,
  background: 'var(--bg-raised)',
  border: '1px solid rgba(120,90,40,0.45)',
  borderRadius: 2,
  color: 'var(--text-primary)',
  padding: '0 8px',
  fontSize: 11,
  fontFamily: "'Nunito Sans',sans-serif",
  outline: 'none',
};

const filterResultStyle = {
  marginLeft: 'auto',
  whiteSpace: 'nowrap',
  fontSize: 10,
  color: 'var(--text-disabled)',
  fontFamily: "'Nunito Sans',sans-serif",
  paddingBottom: 7,
};

const batchToolbarStyle = {
  display: 'flex',
  alignItems: 'center',
  gap: 10,
  padding: '8px 10px',
  border: '1px solid rgba(120,90,40,0.35)',
  borderRadius: 2,
  background: 'var(--surface-muted)',
  marginBottom: 12,
};

const checkboxLabelStyle = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 7,
  fontSize: 11,
  color: 'var(--gold-200)',
  fontWeight: 700,
  letterSpacing: '0.08em',
  textTransform: 'uppercase',
  cursor: 'pointer',
  fontFamily: "'Nunito Sans',sans-serif",
};

const checkboxStyle = {
  width: 14,
  height: 14,
  margin: 0,
  accentColor: 'var(--teal-200)',
  cursor: 'pointer',
};

const batchCountStyle = {
  fontSize: 10,
  color: 'var(--text-disabled)',
  fontFamily: "'Nunito Sans',sans-serif",
};

const batchButtonStyle = (disabled, variant = 'default') => ({
  display: 'inline-flex',
  alignItems: 'center',
  gap: 5,
  background: variant === 'danger' ? 'rgba(200,47,49,0.08)' : 'transparent',
  border: `1px solid ${variant === 'danger' ? 'rgba(200,47,49,0.45)' : 'rgba(120,90,40,0.4)'}`,
  borderRadius: 2,
  color: variant === 'danger' ? 'var(--color-error)' : 'var(--gold-200)',
  cursor: disabled ? 'default' : 'pointer',
  opacity: disabled ? 0.5 : 1,
  padding: '4px 9px',
  fontSize: 10,
  fontWeight: 700,
  letterSpacing: '0.1em',
  textTransform: 'uppercase',
  fontFamily: "'Nunito Sans',sans-serif",
});

const cardStyle = {
  background: 'var(--bg-raised)',
  border: '1px solid rgba(120,90,40,0.35)',
  borderRadius: 2,
  padding: 14,
};

const textareaStyle = {
  width: '100%',
  marginTop: 6,
  background: 'var(--bg-card)',
  border: '1px solid rgba(120,90,40,0.45)',
  borderRadius: 2,
  color: 'var(--text-primary)',
  padding: '8px 10px',
  fontSize: 12,
  fontFamily: "'Nunito Sans',sans-serif",
  outline: 'none',
  resize: 'vertical',
  boxSizing: 'border-box',
};

const sqlBlockStyle = {
  background: 'var(--bg-void)',
  border: '1px solid rgba(120,90,40,0.25)',
  borderRadius: 2,
  padding: '8px 10px',
  fontSize: 11.5,
  color: 'var(--teal-100)',
  fontFamily: "'JetBrains Mono',monospace",
  whiteSpace: 'pre-wrap',
  wordBreak: 'break-word',
  margin: 0,
  lineHeight: 1.5,
  maxHeight: 240,
  overflow: 'auto',
};

const chipStyle = {
  fontSize: 10,
  padding: '2px 8px',
  background: 'rgba(11,196,227,0.08)',
  border: '1px solid rgba(11,196,227,0.3)',
  borderRadius: 10,
  color: 'var(--teal-200)',
  fontFamily: "'JetBrains Mono',monospace",
};

// keep HexDivider import "used" for future composition
void HexDivider;
