import React from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import {
  deleteUser,
  forceLogoutUser,
  listUsers,
  resetUserPassword,
  setUserActive,
  updateUserRole,
} from '../api/admin';
import { UserDetailDrawer } from '../components/admin/UserDetailDrawer';
import { HexButton, LabelCaps, StatusBadge } from '../components/Components';
import { useAuthStore } from '../store/useAuthStore';
import { useSettingsStore } from '../store/useSettingsStore';

const PAGE_SIZE = 20;

export function AdminUsersPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const currentUser = useAuthStore((s) => s.user);
  const setLanguage = useSettingsStore((s) => s.setLanguage);
  const [search, setSearch] = React.useState('');
  const [roleFilter, setRoleFilter] = React.useState('');
  const [statusFilter, setStatusFilter] = React.useState('');
  const [page, setPage] = React.useState(1);
  const [data, setData] = React.useState({ items: [], total: 0, page: 1, page_size: PAGE_SIZE });
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState('');
  const [selectedUserId, setSelectedUserId] = React.useState(null);
  const [promoteTarget, setPromoteTarget] = React.useState(null);

  const fetchPage = React.useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const result = await listUsers({
        search: search.trim() || undefined,
        role: roleFilter || undefined,
        status: statusFilter || undefined,
        page,
        pageSize: PAGE_SIZE,
      });
      setData(result);
    } catch (err) {
      setError(String(err.message || err));
    } finally {
      setLoading(false);
    }
  }, [search, roleFilter, statusFilter, page]);

  React.useEffect(() => {
    fetchPage();
  }, [fetchPage]);

  const runAction = async (operation, confirmText) => {
    if (confirmText && !window.confirm(confirmText)) return;
    setError('');
    try {
      await operation();
      await fetchPage();
    } catch (err) {
      setError(String(err.message || err));
    }
  };

  const handleResetPassword = async (user) => {
    const password = window.prompt(t('admin.users.confirm.resetPassword', { email: user.email }));
    if (!password) return;
    await runAction(() => resetUserPassword(user.id, password));
  };

  const totalPages = Math.max(1, Math.ceil((data.total || 0) / PAGE_SIZE));

  return (
    <div className="micro-checker-bg" style={{
      height: '100vh',
      backgroundColor: 'var(--bg-void)',
      color: 'var(--text-primary)',
      overflowY: 'auto',
      overflowX: 'hidden',
    }}>
      <div style={{ maxWidth: 1180, margin: '0 auto', padding: '28px 24px 44px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 22, flexWrap: 'wrap' }}>
          <HexButton variant="ghost" size="sm" onClick={() => navigate('/admin')}>
            {t('common.back')}
          </HexButton>
          <h1 style={{
            margin: 0,
            fontFamily: "'BeaufortforLOL','Cinzel',serif",
            fontSize: 24,
            letterSpacing: '0.16em',
            textTransform: 'uppercase',
            color: 'var(--gold-200)',
          }}>
            {t('admin.users.title')}
          </h1>
          <div style={{ flex: 1 }} />
          <LanguageToggle
            currentLanguage={i18n.language === 'vi' ? 'vi' : 'en'}
            onChange={setLanguage}
            label={t('settings.display.language')}
          />
        </div>

        <form onSubmit={(event) => { event.preventDefault(); setPage(1); fetchPage(); }} style={{
          display: 'flex',
          alignItems: 'end',
          gap: 12,
          flexWrap: 'wrap',
          padding: '14px 0 18px',
          borderTop: '1px solid rgba(120,90,40,0.25)',
          borderBottom: '1px solid rgba(120,90,40,0.25)',
          marginBottom: 16,
        }}>
          <Field label={t('admin.users.search')}>
            <input value={search} onChange={(event) => setSearch(event.target.value)} style={inputStyle} />
          </Field>
          <Field label={t('admin.users.role')}>
            <select value={roleFilter} onChange={(event) => { setRoleFilter(event.target.value); setPage(1); }} style={selectStyle}>
              <option value="">{t('admin.users.any')}</option>
              <option value="user">user</option>
              <option value="admin">admin</option>
            </select>
          </Field>
          <Field label={t('admin.users.status')}>
            <select value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value); setPage(1); }} style={selectStyle}>
              <option value="">{t('admin.users.any')}</option>
              <option value="active">{t('admin.users.statusActive')}</option>
              <option value="inactive">{t('admin.users.statusInactive')}</option>
            </select>
          </Field>
          <HexButton type="submit" size="sm">{t('admin.users.apply')}</HexButton>
        </form>

        {error && (
          <div style={{
            marginBottom: 12,
            color: 'var(--color-error)',
            border: '1px solid rgba(200,47,49,0.35)',
            background: 'rgba(200,47,49,0.08)',
            padding: '9px 12px',
            fontSize: 12,
          }}>
            {error}
          </div>
        )}

        <div style={{ overflowX: 'auto', border: '1px solid rgba(120,90,40,0.35)' }}>
          <table style={tableStyle}>
            <thead>
              <tr>
                <Th>{t('admin.users.col.email')}</Th>
                <Th>{t('admin.users.col.name')}</Th>
                <Th>{t('admin.users.col.role')}</Th>
                <Th>{t('admin.users.col.status')}</Th>
                <Th>{t('admin.users.col.lastSeen')}</Th>
                <Th>{t('admin.users.col.actions')}</Th>
              </tr>
            </thead>
            <tbody>
              {loading && (
                <tr>
                  <td colSpan={6} style={emptyCellStyle}>{t('common.loading')}</td>
                </tr>
              )}
              {!loading && data.items.length === 0 && (
                <tr>
                  <td colSpan={6} style={emptyCellStyle}>{t('admin.users.empty')}</td>
                </tr>
              )}
              {!loading && data.items.map((user) => {
                const isMe = user.id === currentUser?.id;
                return (
                  <tr key={user.id} style={{ borderTop: '1px solid rgba(120,90,40,0.2)' }}>
                    <Td mono>
                      {user.email}
                      {isMe && <span style={selfTagStyle}>{t('admin.users.you')}</span>}
                    </Td>
                    <Td>{user.name || t('common.none')}</Td>
                    <Td><RoleBadge role={user.role} /></Td>
                    <Td>
                      <StatusBadge
                        status={user.is_active ? 'success' : 'error'}
                        label={user.is_active ? t('admin.users.statusActive') : t('admin.users.statusInactive')}
                      />
                    </Td>
                    <Td mono>{formatDate(user.last_seen_at, t)}</Td>
                    <Td>
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        <HexButton variant="ghost" size="sm" onClick={() => setSelectedUserId(user.id)}>
                          {t('admin.users.action.view')}
                        </HexButton>
                        <HexButton
                          variant="secondary"
                          size="sm"
                          disabled={isMe}
                          onClick={() => {
                            if (user.role === 'admin') {
                              runAction(
                                () => updateUserRole(user.id, 'user'),
                                t('admin.users.confirm.demote', { email: user.email }),
                              );
                            } else {
                              setPromoteTarget(user);
                            }
                          }}
                        >
                          {user.role === 'admin' ? t('admin.users.action.demote') : t('admin.users.action.promote')}
                        </HexButton>
                        <HexButton
                          variant={user.is_active ? 'danger' : 'teal'}
                          size="sm"
                          disabled={isMe}
                          onClick={() => runAction(
                            () => setUserActive(user.id, !user.is_active),
                            user.is_active ? t('admin.users.confirm.deactivate', { email: user.email }) : null
                          )}
                        >
                          {user.is_active ? t('admin.users.action.deactivate') : t('admin.users.action.reactivate')}
                        </HexButton>
                        <HexButton
                          variant="ghost"
                          size="sm"
                          onClick={() => runAction(
                            () => forceLogoutUser(user.id),
                            t('admin.users.confirm.forceLogout', { email: user.email })
                          )}
                        >
                          {t('admin.users.action.forceLogout')}
                        </HexButton>
                        <HexButton
                          variant="ghost"
                          size="sm"
                          onClick={() => handleResetPassword(user)}
                        >
                          {t('admin.users.action.resetPassword')}
                        </HexButton>
                        <HexButton
                          variant="danger"
                          size="sm"
                          disabled={isMe}
                          onClick={() => runAction(
                            () => deleteUser(user.id),
                            t('admin.users.confirm.delete', { email: user.email })
                          )}
                        >
                          {t('admin.users.action.delete')}
                        </HexButton>
                      </div>
                    </Td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <Pagination page={page} totalPages={totalPages} total={data.total || 0} onChange={setPage} />
      </div>

      {selectedUserId && (
        <UserDetailDrawer userId={selectedUserId} onClose={() => setSelectedUserId(null)} />
      )}

      {promoteTarget && (
        <PromoteAdminModal
          user={promoteTarget}
          onClose={() => setPromoteTarget(null)}
          onConfirm={async () => {
            const target = promoteTarget;
            setPromoteTarget(null);
            await runAction(() => updateUserRole(target.id, 'admin'));
          }}
        />
      )}
    </div>
  );
}

function PromoteAdminModal({ user, onClose, onConfirm }) {
  const { t } = useTranslation();
  const [value, setValue] = React.useState('');
  const [submitting, setSubmitting] = React.useState(false);
  const inputRef = React.useRef(null);
  const matches = value.trim().toLowerCase() === user.email.toLowerCase();

  React.useEffect(() => {
    inputRef.current?.focus();
  }, []);

  React.useEffect(() => {
    const onKey = (event) => { if (event.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (!matches || submitting) return;
    setSubmitting(true);
    try {
      await onConfirm();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}
      style={modalBackdropStyle}
    >
      <form onSubmit={handleSubmit} style={modalCardStyle}>
        <div style={modalHeaderStyle}>
          <h2 style={modalTitleStyle}>{t('admin.users.confirm.promoteTitle')}</h2>
        </div>
        <div style={modalBodyStyle}>
          <p style={modalWarningStyle}>{t('admin.users.confirm.promoteWarning')}</p>
          <div style={modalEmailChipStyle}>{user.email}</div>
          <label style={{ display: 'grid', gap: 6 }}>
            <LabelCaps>{t('admin.users.confirm.promotePrompt')}</LabelCaps>
            <input
              ref={inputRef}
              value={value}
              onChange={(event) => setValue(event.target.value)}
              autoComplete="off"
              spellCheck={false}
              style={inputStyle}
            />
          </label>
          {value.length > 0 && !matches && (
            <div style={modalErrorStyle}>{t('admin.users.confirm.promoteMismatch')}</div>
          )}
        </div>
        <div style={modalFooterStyle}>
          <HexButton variant="ghost" size="sm" type="button" onClick={onClose}>
            {t('common.close')}
          </HexButton>
          <HexButton variant="danger" size="sm" type="submit" disabled={!matches || submitting}>
            {t('admin.users.confirm.promoteAction')}
          </HexButton>
        </div>
      </form>
    </div>
  );
}

function LanguageToggle({ currentLanguage, onChange, label }) {
  const nextLanguage = currentLanguage === 'vi' ? 'en' : 'vi';
  return (
    <button
      type="button"
      onClick={() => onChange(nextLanguage)}
      title={label}
      aria-label={label}
      style={languageToggleStyle}
    >
      {currentLanguage.toUpperCase()}
      <span style={{ color: 'var(--text-disabled)' }}>/</span>
      <span style={{ color: 'var(--text-disabled)' }}>{nextLanguage.toUpperCase()}</span>
    </button>
  );
}

function Field({ label, children }) {
  return (
    <label style={{ display: 'grid', gap: 6 }}>
      <LabelCaps>{label}</LabelCaps>
      {children}
    </label>
  );
}

function Th({ children }) {
  return (
    <th style={{
      textAlign: 'left',
      padding: '10px 14px',
      fontSize: 10,
      color: 'var(--gold-200)',
      letterSpacing: '0.12em',
      textTransform: 'uppercase',
      borderBottom: '1px solid rgba(120,90,40,0.45)',
      fontFamily: "'Nunito Sans',sans-serif",
    }}>
      {children}
    </th>
  );
}

function Td({ children, mono }) {
  return (
    <td style={{
      padding: '10px 14px',
      fontSize: 12,
      color: 'var(--text-primary)',
      fontFamily: mono ? "'JetBrains Mono',monospace" : "'Nunito Sans',sans-serif",
      verticalAlign: 'middle',
      whiteSpace: 'nowrap',
    }}>
      {children}
    </td>
  );
}

function RoleBadge({ role }) {
  const isAdmin = role === 'admin';
  return (
    <span style={{
      display: 'inline-flex',
      alignItems: 'center',
      padding: '3px 9px',
      fontSize: 10,
      fontWeight: 800,
      letterSpacing: '0.14em',
      textTransform: 'uppercase',
      color: isAdmin ? 'var(--text-inverse)' : 'var(--gold-200)',
      background: isAdmin ? 'linear-gradient(180deg,var(--gold-300),var(--gold-400))' : 'rgba(200,170,110,0.08)',
      border: `1px solid ${isAdmin ? 'var(--gold-300)' : 'rgba(200,170,110,0.45)'}`,
      borderRadius: 2,
    }}>
      {role}
    </span>
  );
}

function Pagination({ page, totalPages, total, onChange }) {
  const { t } = useTranslation();
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginTop: 16 }}>
      <span style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
        {t('admin.users.pagination', { page, totalPages, total })}
      </span>
      <div style={{ flex: 1 }} />
      <HexButton variant="ghost" size="sm" disabled={page <= 1} onClick={() => onChange(page - 1)}>
        {t('admin.users.prev')}
      </HexButton>
      <HexButton variant="ghost" size="sm" disabled={page >= totalPages} onClick={() => onChange(page + 1)}>
        {t('admin.users.next')}
      </HexButton>
    </div>
  );
}

function formatDate(value, t) {
  if (!value) return t('common.notAvailable');
  return new Date(value).toLocaleString();
}

const inputStyle = {
  height: 32,
  padding: '0 12px',
  fontSize: 12,
  fontFamily: "'JetBrains Mono',monospace",
  background: 'var(--bg-card)',
  border: '1px solid rgba(120,90,40,0.5)',
  borderRadius: 2,
  color: 'var(--text-primary)',
  outline: 'none',
  minWidth: 220,
};

const selectStyle = { ...inputStyle, minWidth: 140 };
const tableStyle = { width: '100%', borderCollapse: 'collapse', background: 'var(--surface-muted)' };
const emptyCellStyle = { padding: 24, textAlign: 'center', color: 'var(--text-disabled)', fontSize: 12 };
const selfTagStyle = {
  marginLeft: 6,
  padding: '1px 6px',
  fontSize: 9,
  color: 'var(--gold-400)',
  border: '1px solid rgba(120,90,40,0.5)',
  borderRadius: 2,
  fontFamily: "'Nunito Sans',sans-serif",
};

const modalBackdropStyle = {
  position: 'fixed',
  inset: 0,
  background: 'var(--bg-overlay)',
  backdropFilter: 'blur(2px)',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  zIndex: 200,
  padding: 24,
};

const modalCardStyle = {
  width: '100%',
  maxWidth: 520,
  background: 'var(--bg-deep)',
  border: '1px solid rgba(200,170,110,0.45)',
  borderRadius: 2,
  boxShadow: '0 16px 56px rgba(0,0,0,0.6)',
  display: 'flex',
  flexDirection: 'column',
  fontFamily: "'Nunito Sans',sans-serif",
};

const modalHeaderStyle = {
  padding: '16px 20px',
  borderBottom: '1px solid rgba(120,90,40,0.35)',
};

const modalTitleStyle = {
  margin: 0,
  fontFamily: "'BeaufortforLOL','Cinzel',serif",
  fontSize: 16,
  letterSpacing: '0.16em',
  textTransform: 'uppercase',
  color: 'var(--gold-200)',
};

const modalBodyStyle = {
  padding: '18px 20px',
  display: 'grid',
  gap: 14,
};

const modalWarningStyle = {
  margin: 0,
  fontSize: 12,
  lineHeight: 1.6,
  color: 'var(--text-primary)',
  padding: '10px 12px',
  border: '1px solid rgba(200,47,49,0.45)',
  background: 'rgba(200,47,49,0.08)',
  borderRadius: 2,
};

const modalEmailChipStyle = {
  fontFamily: "'JetBrains Mono',monospace",
  fontSize: 12,
  color: 'var(--gold-200)',
  padding: '8px 10px',
  background: 'rgba(200,170,110,0.08)',
  border: '1px solid rgba(200,170,110,0.35)',
  borderRadius: 2,
  overflowWrap: 'anywhere',
};

const modalErrorStyle = {
  fontSize: 11,
  color: 'var(--color-error)',
};

const modalFooterStyle = {
  padding: '12px 20px',
  borderTop: '1px solid rgba(120,90,40,0.35)',
  display: 'flex',
  gap: 10,
  justifyContent: 'flex-end',
};

const languageToggleStyle = {
  height: 28,
  display: 'inline-flex',
  alignItems: 'center',
  gap: 4,
  padding: '0 10px',
  background: 'var(--surface-strong)',
  border: '1px solid rgba(120,90,40,0.45)',
  borderRadius: 2,
  color: 'var(--gold-200)',
  cursor: 'pointer',
  fontSize: 10,
  fontWeight: 800,
  letterSpacing: '0.14em',
  textTransform: 'uppercase',
  fontFamily: "'JetBrains Mono',monospace",
};
