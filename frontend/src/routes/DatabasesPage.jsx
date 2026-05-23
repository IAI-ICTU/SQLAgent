import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { activateConnection, deleteConnection, listConnections } from '../api/connections';
import { BracketBox } from '../components/Components';
import { ConnectionCard } from '../components/databases/ConnectionCard';
import { ConnectionFormModal } from '../components/databases/ConnectionFormModal';
import { EmptyState } from '../components/databases/EmptyState';
import { UserMenu } from '../components/workspace/UserMenu';

export function DatabasesPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [modal, setModal] = React.useState(null);

  const list = useQuery({ queryKey: ['connections'], queryFn: listConnections });

  const activate = useMutation({
    mutationFn: activateConnection,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['connections'] });
      navigate('/workspace');
    },
  });

  const remove = useMutation({
    mutationFn: deleteConnection,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['connections'] }),
  });

  return (
    <div className="micro-checker-bg" style={{ minHeight: '100vh', backgroundColor: 'var(--bg-void)', color: 'var(--text-primary)', overflowY: 'auto' }}>
      <Header
        hasActive={(list.data || []).some((c) => c.is_active)}
        onLogoClick={() => navigate('/')}
        onWorkspace={() => navigate('/workspace')}
      />

      <main style={{ maxWidth: 1100, margin: '32px auto', padding: '0 24px 48px' }}>
        <BracketBox color="gold" style={{ padding: 24 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 16, marginBottom: 16 }}>
            <h2 style={{
              margin: 0,
              fontSize: 16,
              letterSpacing: '0.18em',
              color: 'var(--gold-200)',
              textTransform: 'uppercase',
              fontFamily: "'BeaufortforLOL','Cinzel',serif",
            }}>
              {t('databases.title')}
            </h2>
            <button onClick={() => setModal({ mode: 'create' })} style={btn('gold')}>{t('databases.addConnection')}</button>
          </div>

          {list.isLoading && <p style={{ color: 'var(--text-secondary)' }}>{t('databases.loading')}</p>}
          {list.error && <p style={{ color: 'var(--color-error)', overflowWrap: 'anywhere' }}>{String(list.error)}</p>}
          {activate.error && <p style={{ color: 'var(--color-error)', overflowWrap: 'anywhere' }}>{String(activate.error)}</p>}
          {remove.error && <p style={{ color: 'var(--color-error)', overflowWrap: 'anywhere' }}>{String(remove.error)}</p>}

          {!list.isLoading && (list.data?.length ?? 0) === 0 && (
            <EmptyState onAdd={() => setModal({ mode: 'create' })} />
          )}

          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))',
            gap: 16,
            marginTop: 16,
          }}>
            {(list.data || []).map((conn) => (
              <ConnectionCard
                key={conn.id}
                conn={conn}
                onUse={() => activate.mutate(conn.id)}
                onOpen={() => navigate('/workspace')}
                onEdit={() => setModal({ mode: 'edit', record: conn })}
                onDelete={() => {
                  if (window.confirm(t('databases.deleteConfirm', { name: conn.name }))) remove.mutate(conn.id);
                }}
              />
            ))}
          </div>
        </BracketBox>
      </main>

      {modal && (
        <ConnectionFormModal
          initial={modal.mode === 'edit' ? modal.record : null}
          onClose={() => setModal(null)}
          onSaved={() => {
            setModal(null);
            queryClient.invalidateQueries({ queryKey: ['connections'] });
          }}
        />
      )}
    </div>
  );
}

function Header({ hasActive, onLogoClick, onWorkspace }) {
  const { t } = useTranslation();
  return (
    <header style={{
      height: 52,
      padding: '0 20px',
      display: 'flex',
      alignItems: 'center',
      background: 'var(--bg-deep)',
      borderBottom: '1px solid rgba(120,90,40,0.45)',
      gap: 12,
    }}>
      <button onClick={onLogoClick} style={{
        background: 'transparent',
        border: 'none',
        padding: 0,
        cursor: 'pointer',
        fontFamily: "'BeaufortforLOL','Cinzel',serif",
        fontSize: 16,
        color: 'var(--gold-200)',
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
      }}>
        SQL AGENTS
      </button>
      <div style={{ flex: 1 }} />
      {hasActive && <button onClick={onWorkspace} style={btn('gold')}>{t('databases.openWorkspace')}</button>}
      <UserMenu />
    </header>
  );
}

function btn(variant) {
  const base = {
    background: 'transparent',
    border: '1px solid rgba(120,90,40,0.45)',
    borderRadius: 2,
    padding: '6px 14px',
    cursor: 'pointer',
    fontSize: 10,
    fontWeight: 700,
    letterSpacing: '0.14em',
    textTransform: 'uppercase',
    fontFamily: "'Nunito Sans',sans-serif",
    transition: 'all 150ms',
  };
  if (variant === 'gold') return { ...base, color: 'var(--gold-200)', borderColor: 'var(--gold-200)' };
  return { ...base, color: 'var(--gold-400)' };
}
