import React from 'react';
import { CircleHelp } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { StatusBadge } from '../Components';
import { UserMenu } from './UserMenu';

export function WorkspaceHeader({ screen, setScreen, navItems, connection, onTweaks, tweaksOpen, onCloseTweaks }) {
  const { t } = useTranslation();
  const navigate = useNavigate();

  return (
    <header style={{
      height: 52,
      display: 'flex',
      alignItems: 'center',
      padding: '0 20px',
      background: 'var(--bg-deep)',
      borderBottom: '1px solid rgba(120,90,40,0.45)',
      flexShrink: 0,
      gap: 0,
      position: 'relative',
    }}>
      <div style={{
        position: 'absolute',
        bottom: 0,
        left: 0,
        right: 0,
        height: 1,
        background: 'linear-gradient(90deg,transparent,rgba(200,170,110,0.5) 20%,rgba(200,170,110,0.5) 80%,transparent)',
      }} />

      <button
        onClick={() => navigate('/workspace')}
        title={t('workspace.header.goToWorkspace')}
        style={{
          background: 'transparent',
          border: 'none',
          padding: 0,
          marginRight: 16,
          cursor: 'pointer',
        }}
      >
        <span style={{
          fontFamily: "'BeaufortforLOL','Cinzel',serif",
          fontSize: 16,
          fontWeight: 700,
          color: 'var(--gold-200)',
          letterSpacing: '0.14em',
          textTransform: 'uppercase',
        }}>
          SQL AGENTS
        </span>
      </button>

      <nav style={{ display: 'flex', height: '100%', minWidth: 0 }}>
        {navItems.map((item) => {
          const active = screen === item.id;
          return (
            <button key={item.id} onClick={() => setScreen(item.id)} style={{
              height: '100%',
              padding: '0 14px',
              background: active ? `${item.color}08` : 'transparent',
              border: 'none',
              borderBottom: active ? `2px solid ${item.color}` : '2px solid transparent',
              color: active ? item.color : 'var(--text-disabled)',
              cursor: 'pointer',
              fontSize: 10,
              fontWeight: 700,
              letterSpacing: '0.14em',
              textTransform: 'uppercase',
              fontFamily: "'Nunito Sans',sans-serif",
              whiteSpace: 'nowrap',
            }}>
              {t(item.labelKey || `workspace.nav.${item.id}`)}
            </button>
          );
        })}
      </nav>

      <div style={{ flex: 1 }} />

      <button onClick={() => navigate('/databases')} title={t('userMenu.switchDatabase')} style={{
        background: 'transparent',
        border: '1px solid rgba(120,90,40,0.45)',
        borderRadius: 2,
        padding: '4px 10px',
        marginRight: 12,
        cursor: 'pointer',
        display: 'flex',
        alignItems: 'center',
        gap: 8,
        minWidth: 0,
      }}>
        <span style={{ fontSize: 9, color: 'var(--gold-400)', letterSpacing: '0.14em', textTransform: 'uppercase' }}>
          {connection.db_type}
        </span>
        <span style={{
          fontSize: 11,
          color: 'var(--gold-200)',
          fontFamily: "'JetBrains Mono',monospace",
          maxWidth: 180,
          overflow: 'hidden',
          textOverflow: 'ellipsis',
          whiteSpace: 'nowrap',
        }}>
          {connection.name}
        </span>
        <StatusBadge status="success" label={t('databases.active')} />
      </button>

      <button onClick={onTweaks} style={{
        background: 'transparent',
        border: '1px solid rgba(120,90,40,0.4)',
        borderRadius: 2,
        padding: '4px 10px',
        marginRight: 10,
        cursor: 'pointer',
        color: tweaksOpen ? 'var(--gold-200)' : 'var(--gold-400)',
        fontSize: 9,
        fontWeight: 700,
        letterSpacing: '0.15em',
        textTransform: 'uppercase',
        fontFamily: "'Nunito Sans',sans-serif",
        borderColor: tweaksOpen ? 'var(--gold-200)' : 'rgba(120,90,40,0.4)',
      }}>
        {t('workspace.tweaks')}
      </button>

      <button
        type="button"
        onClick={() => navigate('/help')}
        title={t('help.title')}
        aria-label={t('help.title')}
        style={{
          width: 30,
          height: 30,
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: 'transparent',
          border: '1px solid rgba(120,90,40,0.4)',
          borderRadius: 2,
          color: 'var(--gold-200)',
          cursor: 'pointer',
          marginRight: 10,
          flexShrink: 0,
        }}
      >
        <CircleHelp size={15} strokeWidth={2} />
      </button>

      <UserMenu onOpen={onCloseTweaks} />
    </header>
  );
}
