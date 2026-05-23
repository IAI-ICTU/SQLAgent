import React from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, MessageSquare, Pencil, Plus, Search, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { deleteThread, getThreadTurns, listThreads, renameThread } from '../../api/threads';
import { HexButton, LabelCaps } from '../Components';
import { useAgentStore } from '../../store/useAgentStore';

const THREADS_QUERY_KEY = ['threads', 'all'];

export function ConversationSidebar() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  const queryClient = useQueryClient();

  const threadId = useAgentStore((s) => s.threadId);
  const messages = useAgentStore((s) => s.messages);
  const startNewThread = useAgentStore((s) => s.startNewThread);
  const switchToThread = useAgentStore((s) => s.switchToThread);

  const [search, setSearch] = React.useState('');
  const [collapsed, setCollapsed] = React.useState(false);
  const [loadingThreadId, setLoadingThreadId] = React.useState(null);
  const autoLoadAttemptRef = React.useRef(new Set());

  const { data, isLoading, error } = useQuery({
    queryKey: THREADS_QUERY_KEY,
    queryFn: () => listThreads({ limit: 50 }),
    staleTime: 30_000,
  });

  const items = React.useMemo(() => {
    const rawItems = data?.items || [];
    const term = search.trim().toLowerCase();
    if (!term) return rawItems;
    return rawItems.filter((item) => (item.title || '').toLowerCase().includes(term));
  }, [data?.items, search]);

  const loadThread = React.useCallback(async (id) => {
    if (!id || id === loadingThreadId) return;
    setLoadingThreadId(id);
    try {
      const payload = await getThreadTurns(id);
      switchToThread(id, payload.items || []);
    } catch (err) {
      window.alert(err.message || t('history.loadError'));
    } finally {
      setLoadingThreadId(null);
    }
  }, [loadingThreadId, switchToThread, t]);

  React.useEffect(() => {
    if (!threadId || messages.length > 0 || isLoading) return;
    if (autoLoadAttemptRef.current.has(threadId)) return;
    const exists = (data?.items || []).some((item) => item.id === threadId);
    if (!exists) return;
    autoLoadAttemptRef.current.add(threadId);
    loadThread(threadId);
  }, [data?.items, isLoading, loadThread, messages.length, threadId]);

  const handleNewThread = () => {
    startNewThread();
  };

  const handleRename = async (event, item) => {
    event.stopPropagation();
    const next = window.prompt(t('history.renamePrompt'), item.title || '');
    if (next == null) return;
    const title = next.trim();
    if (!title || title === item.title) return;
    try {
      await renameThread(item.id, title);
      queryClient.invalidateQueries({ queryKey: THREADS_QUERY_KEY });
    } catch (err) {
      window.alert(err.message || t('history.renameError'));
    }
  };

  const handleDelete = async (event, item) => {
    event.stopPropagation();
    if (!window.confirm(t('history.deleteConfirm', { title: item.title }))) return;
    try {
      await deleteThread(item.id);
      queryClient.invalidateQueries({ queryKey: THREADS_QUERY_KEY });
      if (item.id === threadId) {
        startNewThread();
      }
    } catch (err) {
      window.alert(err.message || t('history.deleteError'));
    }
  };

  return (
    <aside style={{
      width: collapsed ? 44 : 292,
      flexBasis: collapsed ? 44 : 292,
      flexShrink: 0,
      minHeight: 0,
      position: 'relative',
      background: 'var(--bg-deep)',
      borderRight: '1px solid rgba(120,90,40,0.38)',
      overflow: 'hidden',
      transition: 'width 240ms cubic-bezier(0.22,1,0.36,1), flex-basis 240ms cubic-bezier(0.22,1,0.36,1)',
    }}>
      <div
        aria-hidden={!collapsed}
        style={{
          position: 'absolute',
          inset: 0,
          width: 44,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 10,
          paddingTop: 12,
          opacity: collapsed ? 1 : 0,
          transform: collapsed ? 'translateX(0)' : 'translateX(-8px)',
          pointerEvents: collapsed ? 'auto' : 'none',
          transition: 'opacity 150ms ease 90ms, transform 220ms cubic-bezier(0.22,1,0.36,1)',
        }}
      >
        <button
          type="button"
          title={t('history.expand')}
          aria-label={t('history.expand')}
          onClick={() => setCollapsed(false)}
          style={railButtonStyle}
        >
          <ChevronRight size={16} />
        </button>
        <MessageSquare size={16} strokeWidth={2} style={{ color: 'var(--gold-400)' }} />
        <span style={{
          color: 'var(--text-disabled)',
          fontFamily: "'JetBrains Mono',monospace",
          fontSize: 10,
          writingMode: 'vertical-rl',
          textTransform: 'uppercase',
          letterSpacing: '0.12em',
        }}>
          {t('history.rail')}
        </span>
      </div>

      <div
        aria-hidden={collapsed}
        style={{
          width: 292,
          height: '100%',
          display: 'flex',
          flexDirection: 'column',
          opacity: collapsed ? 0 : 1,
          transform: collapsed ? 'translateX(-12px)' : 'translateX(0)',
          pointerEvents: collapsed ? 'none' : 'auto',
          transition: 'opacity 160ms ease, transform 220ms cubic-bezier(0.22,1,0.36,1)',
        }}
      >
      <div style={{
        padding: '12px 14px',
        borderBottom: '1px solid rgba(120,90,40,0.24)',
        flexShrink: 0,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
          <LabelCaps style={{ color: 'var(--gold-200)' }}>{t('history.title')}</LabelCaps>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <span style={{ color: 'var(--text-disabled)', fontFamily: "'JetBrains Mono',monospace", fontSize: 10 }}>
              {data?.items?.length || 0}
            </span>
            <button
              type="button"
              title={t('history.collapse')}
              aria-label={t('history.collapse')}
              onClick={() => setCollapsed(true)}
              style={headerIconButtonStyle}
            >
              <ChevronLeft size={14} />
            </button>
          </span>
        </div>

        <HexButton
          size="sm"
          variant="teal"
          onClick={handleNewThread}
          style={{ width: '100%', justifyContent: 'center', marginTop: 10 }}
        >
          <Plus size={13} />
          {t('history.newConversation')}
        </HexButton>

        <div style={{ position: 'relative', marginTop: 10 }}>
          <Search
            size={13}
            aria-hidden="true"
            style={{ position: 'absolute', left: 9, top: 8, color: 'var(--gold-400)' }}
          />
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder={t('history.searchPlaceholder')}
            style={{
              width: '100%',
              height: 30,
              padding: '0 10px 0 28px',
              background: 'var(--bg-card)',
              border: '1px solid rgba(120,90,40,0.45)',
              borderRadius: 2,
              color: 'var(--text-primary)',
              fontSize: 11,
              fontFamily: "'Nunito Sans',sans-serif",
              outline: 'none',
            }}
          />
        </div>
      </div>

      <div style={{ flex: 1, minHeight: 0, overflowY: 'auto', padding: '6px 0' }}>
        {isLoading && <SidebarMessage>{t('common.loading')}</SidebarMessage>}
        {error && <SidebarMessage tone="error">{error.message || String(error)}</SidebarMessage>}
        {!isLoading && !error && items.length === 0 && (
          <SidebarMessage>{t('history.empty')}</SidebarMessage>
        )}

        {items.map((item) => {
          const active = item.id === threadId;
          const loading = loadingThreadId === item.id;
          return (
            <div
              key={item.id}
              role="button"
              tabIndex={0}
              onClick={() => loadThread(item.id)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault();
                  loadThread(item.id);
                }
              }}
              aria-disabled={loading}
              style={{
                width: '100%',
                display: 'block',
                textAlign: 'left',
                cursor: loading ? 'wait' : 'pointer',
                background: active ? 'rgba(200,170,110,0.10)' : 'transparent',
                border: 'none',
                borderLeft: `2px solid ${active ? 'var(--gold-200)' : 'transparent'}`,
                borderBottom: '1px solid rgba(120,90,40,0.11)',
                padding: '10px 12px',
                color: 'var(--text-primary)',
              }}
              onMouseEnter={(event) => {
                if (!active) event.currentTarget.style.background = 'rgba(240,230,211,0.025)';
              }}
              onMouseLeave={(event) => {
                if (!active) event.currentTarget.style.background = 'transparent';
              }}
            >
              <span style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
                <MessageSquare
                  size={14}
                  strokeWidth={2}
                  style={{ color: active ? 'var(--gold-200)' : 'var(--gold-400)', marginTop: 2, flexShrink: 0 }}
                />
                <span style={{ minWidth: 0, flex: 1 }}>
                  <span style={{
                    display: '-webkit-box',
                    WebkitLineClamp: 2,
                    WebkitBoxOrient: 'vertical',
                    overflow: 'hidden',
                    color: active ? 'var(--text-primary)' : 'var(--gold-200)',
                    fontSize: 12,
                    fontWeight: 700,
                    lineHeight: 1.45,
                    fontFamily: "'Nunito Sans',sans-serif",
                  }}>
                    {item.title}
                  </span>
                  <span style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    marginTop: 5,
                    color: 'var(--text-disabled)',
                    fontSize: 10,
                    fontFamily: "'Nunito Sans',sans-serif",
                  }}>
                    <span>{formatRelative(item.updated_at, locale, t)}</span>
                    {item.turn_count ? <span>{t('history.turnCount', { count: item.turn_count })}</span> : null}
                  </span>
                </span>
                <span style={{ display: 'inline-flex', gap: 3, flexShrink: 0 }}>
                  <IconButton
                    title={t('history.rename')}
                    onClick={(event) => handleRename(event, item)}
                  >
                    <Pencil size={12} />
                  </IconButton>
                  <IconButton
                    title={t('history.delete')}
                    onClick={(event) => handleDelete(event, item)}
                  >
                    <Trash2 size={12} />
                  </IconButton>
                </span>
              </span>
            </div>
          );
        })}
      </div>
      </div>
    </aside>
  );
}

const railButtonStyle = {
  width: 28,
  height: 28,
  borderRadius: 2,
  border: '1px solid rgba(120,90,40,0.42)',
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  color: 'var(--gold-200)',
  background: 'var(--surface-glass)',
  padding: 0,
  cursor: 'pointer',
};

const headerIconButtonStyle = {
  width: 22,
  height: 22,
  borderRadius: 2,
  border: '1px solid rgba(120,90,40,0.28)',
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  color: 'var(--gold-400)',
  background: 'var(--surface-glass)',
  padding: 0,
  cursor: 'pointer',
};

function SidebarMessage({ children, tone = 'muted' }) {
  return (
    <div style={{
      padding: 16,
      color: tone === 'error' ? 'var(--color-error)' : 'var(--text-disabled)',
      fontSize: 11,
      lineHeight: 1.5,
      textAlign: 'center',
      fontFamily: "'Nunito Sans',sans-serif",
    }}>
      {children}
    </div>
  );
}

function IconButton({ children, title, onClick }) {
  return (
    <button
      type="button"
      title={title}
      aria-label={title}
      onClick={onClick}
      style={{
        width: 22,
        height: 22,
        borderRadius: 2,
        border: '1px solid rgba(120,90,40,0.28)',
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        color: 'var(--gold-400)',
        background: 'var(--surface-glass)',
        padding: 0,
        cursor: 'pointer',
      }}
      onMouseEnter={(event) => {
        event.currentTarget.style.color = 'var(--gold-200)';
        event.currentTarget.style.borderColor = 'rgba(200,170,110,0.5)';
      }}
      onMouseLeave={(event) => {
        event.currentTarget.style.color = 'var(--gold-400)';
        event.currentTarget.style.borderColor = 'rgba(120,90,40,0.28)';
      }}
    >
      {children}
    </button>
  );
}

function formatRelative(iso, locale, t) {
  if (!iso) return '';
  const value = new Date(iso).getTime();
  if (Number.isNaN(value)) return '';
  const diffSec = Math.max(0, Math.floor((Date.now() - value) / 1000));
  if (diffSec < 60) return t('history.justNow');
  if (diffSec < 3600) return t('history.minutesAgo', { count: Math.floor(diffSec / 60) });
  if (diffSec < 86400) return t('history.hoursAgo', { count: Math.floor(diffSec / 3600) });
  if (diffSec < 7 * 86400) return t('history.daysAgo', { count: Math.floor(diffSec / 86400) });
  return new Intl.DateTimeFormat(locale, { year: 'numeric', month: 'short', day: 'numeric' }).format(new Date(iso));
}

export { THREADS_QUERY_KEY };
