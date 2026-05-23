import React from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { useAuthStore } from '../../store/useAuthStore';

export function UserMenu({ onOpen }) {
  const { t } = useTranslation();
  const user = useAuthStore((state) => state.user);
  const logout = useAuthStore((state) => state.logout);
  const [open, setOpen] = React.useState(false);
  const navigate = useNavigate();
  const ref = React.useRef(null);
  const isAdmin = user?.role === 'admin';

  React.useEffect(() => {
    const onClick = (event) => {
      if (ref.current && !ref.current.contains(event.target)) setOpen(false);
    };
    document.addEventListener('mousedown', onClick);
    return () => document.removeEventListener('mousedown', onClick);
  }, []);

  return (
    <div ref={ref} style={{ position: 'relative' }}>
      <button onClick={() => {
        setOpen((prev) => {
          const next = !prev;
          if (next) onOpen?.();
          return next;
        });
      }} style={{
        display: 'flex',
        alignItems: 'center',
        gap: 8,
        background: 'transparent',
        border: '1px solid rgba(120,90,40,0.45)',
        borderRadius: 2,
        padding: '4px 8px',
        cursor: 'pointer',
      }}>
        {user?.avatar_url ? (
          <img src={user.avatar_url} alt="" style={{ width: 20, height: 20, borderRadius: '50%' }} />
        ) : (
          <div style={{ width: 20, height: 20, borderRadius: '50%', background: 'var(--gold-400)' }} />
        )}
        <span style={{ fontSize: 10, color: 'var(--text-secondary)', maxWidth: 160, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {user?.name || user?.email}
        </span>
      </button>

      {open && (
        <div style={{
          position: 'absolute',
          right: 0,
          top: '110%',
          zIndex: 1300,
          background: 'var(--bg-raised)',
          border: '1px solid rgba(200,170,110,0.45)',
          borderRadius: 2,
          minWidth: 220,
          padding: 6,
        }}>
          <div style={{ padding: '8px 10px', borderBottom: '1px solid rgba(120,90,40,0.2)' }}>
            <div style={{ fontSize: 10, color: 'var(--text-primary)', fontWeight: 700 }}>{user?.name}</div>
            <div style={{ fontSize: 9, color: 'var(--text-disabled)', fontFamily: "'JetBrains Mono',monospace", overflowWrap: 'anywhere' }}>
              {user?.email}
            </div>
          </div>
          <Item onClick={() => navigate('/databases')}>{t('userMenu.switchDatabase')}</Item>
          {isAdmin && <Item onClick={() => navigate('/admin')}>{t('admin.landing.title')}</Item>}
          <Item onClick={() => navigate('/help')}>{t('userMenu.help')}</Item>
          <Item onClick={() => navigate('/settings')}>{t('userMenu.settings')}</Item>
          <Item onClick={async () => {
            await logout();
            navigate('/login');
          }}>
            {t('userMenu.logout')}
          </Item>
        </div>
      )}
    </div>
  );
}

function Item({ children, onClick }) {
  return (
    <button onClick={onClick} style={{
      display: 'block',
      width: '100%',
      textAlign: 'left',
      background: 'transparent',
      border: 'none',
      cursor: 'pointer',
      padding: '7px 10px',
      fontSize: 10,
      color: 'var(--text-secondary)',
      letterSpacing: '0.12em',
      textTransform: 'uppercase',
      fontFamily: "'Nunito Sans',sans-serif",
    }}>
      {children}
    </button>
  );
}
