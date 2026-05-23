import React from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { HexButton, LabelCaps } from '../components/Components';
import { useAuthStore } from '../store/useAuthStore';
import { Database, Shield, Users } from 'lucide-react';

const ADMIN_CARDS = [
  {
    id: 'schema',
    path: '/admin/schema',
    icon: Database,
    color: 'var(--teal-200)',
    titleKey: 'admin.schema.title',
    descKey: 'admin.landing.schemaDesc',
  },
  {
    id: 'users',
    path: '/admin/users',
    icon: Users,
    color: 'var(--gold-300)',
    titleKey: 'admin.users.title',
    descKey: 'admin.landing.usersDesc',
  },
];

export function AdminPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);

  return (
    <div className="micro-checker-bg" style={pageStyle}>
      <div style={innerStyle}>
        {/* Header */}
        <div style={headerStyle}>
          <HexButton variant="ghost" size="sm" onClick={() => navigate('/workspace')}>
            {t('common.back')}
          </HexButton>
          <div style={titleGroupStyle}>
            <Shield size={22} color="var(--gold-200)" strokeWidth={1.6} />
            <h1 style={titleStyle}>{t('admin.landing.title')}</h1>
          </div>
          <div style={{ flex: 1 }} />
          {user && (
            <div style={userChipStyle}>
              {user.avatar_url ? (
                <img src={user.avatar_url} alt="" style={avatarStyle} />
              ) : (
                <div style={avatarFallbackStyle} />
              )}
              <span style={userNameStyle}>{user.name || user.email}</span>
              <span style={roleBadgeStyle}>ADMIN</span>
            </div>
          )}
        </div>

        {/* Divider */}
        <div style={dividerStyle} />

        {/* Cards Grid */}
        <div style={gridStyle}>
          {ADMIN_CARDS.map((card) => {
            const Icon = card.icon;
            return (
              <button
                key={card.id}
                type="button"
                onClick={() => navigate(card.path)}
                style={cardStyle}
                onMouseEnter={(e) => {
                  e.currentTarget.style.borderColor = card.color;
                  e.currentTarget.style.boxShadow = `0 0 24px ${card.color}18, 0 12px 40px rgba(0,0,0,0.5)`;
                  e.currentTarget.style.transform = 'translateY(-2px)';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.borderColor = 'rgba(120,90,40,0.35)';
                  e.currentTarget.style.boxShadow = 'var(--shadow-card)';
                  e.currentTarget.style.transform = 'translateY(0)';
                }}
              >
                <div style={{ ...cardIconWrapStyle, borderColor: `${card.color}55`, background: `${card.color}12` }}>
                  <Icon size={28} color={card.color} strokeWidth={1.4} />
                </div>
                <div style={cardTitleStyle}>{t(card.titleKey)}</div>
                <div style={cardDescStyle}>{t(card.descKey)}</div>
                <div style={{ ...cardArrowStyle, color: card.color }}>→</div>
              </button>
            );
          })}
        </div>

        {/* Footer info */}
        <div style={footerStyle}>
          <LabelCaps style={{ color: 'var(--text-disabled)' }}>{t('admin.landing.footerNote')}</LabelCaps>
        </div>
      </div>
    </div>
  );
}

/* ─── styles ─── */

const pageStyle = {
  minHeight: '100vh',
  backgroundColor: 'var(--bg-void)',
  color: 'var(--text-primary)',
};

const innerStyle = {
  maxWidth: 900,
  margin: '0 auto',
  padding: '36px 28px 48px',
};

const headerStyle = {
  display: 'flex',
  alignItems: 'center',
  gap: 14,
  flexWrap: 'wrap',
};

const titleGroupStyle = {
  display: 'flex',
  alignItems: 'center',
  gap: 10,
};

const titleStyle = {
  margin: 0,
  fontFamily: "'BeaufortforLOL','Cinzel',serif",
  fontSize: 26,
  letterSpacing: '0.16em',
  textTransform: 'uppercase',
  color: 'var(--gold-200)',
};

const userChipStyle = {
  display: 'flex',
  alignItems: 'center',
  gap: 8,
  padding: '5px 12px',
  background: 'var(--surface-muted)',
  border: '1px solid rgba(120,90,40,0.35)',
  borderRadius: 2,
};

const avatarStyle = {
  width: 22,
  height: 22,
  borderRadius: '50%',
};

const avatarFallbackStyle = {
  width: 22,
  height: 22,
  borderRadius: '50%',
  background: 'linear-gradient(180deg, var(--gold-300), var(--gold-400))',
};

const userNameStyle = {
  fontSize: 11,
  color: 'var(--text-secondary)',
  maxWidth: 180,
  overflow: 'hidden',
  textOverflow: 'ellipsis',
  whiteSpace: 'nowrap',
};

const roleBadgeStyle = {
  padding: '2px 7px',
  fontSize: 8,
  fontWeight: 800,
  letterSpacing: '0.14em',
  color: 'var(--text-inverse)',
  background: 'linear-gradient(180deg, var(--gold-300), var(--gold-400))',
  borderRadius: 2,
};

const dividerStyle = {
  height: 1,
  background: 'linear-gradient(90deg, transparent, rgba(200,170,110,0.35) 25%, rgba(200,170,110,0.35) 75%, transparent)',
  margin: '24px 0 32px',
};

const gridStyle = {
  display: 'grid',
  gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))',
  gap: 20,
};

const cardStyle = {
  display: 'flex',
  flexDirection: 'column',
  alignItems: 'flex-start',
  gap: 14,
  padding: '28px 24px',
  background: 'var(--surface-soft)',
  border: '1px solid rgba(120,90,40,0.35)',
  borderRadius: 4,
  cursor: 'pointer',
  textAlign: 'left',
  color: 'var(--text-primary)',
  boxShadow: 'var(--shadow-card)',
  transition: 'border-color 200ms, box-shadow 200ms, transform 200ms',
  fontFamily: "'Nunito Sans',sans-serif",
};

const cardIconWrapStyle = {
  width: 52,
  height: 52,
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  borderRadius: 4,
  border: '1px solid',
};

const cardTitleStyle = {
  fontFamily: "'BeaufortforLOL','Cinzel',serif",
  fontSize: 18,
  fontWeight: 700,
  letterSpacing: '0.08em',
  textTransform: 'uppercase',
  color: 'var(--text-primary)',
};

const cardDescStyle = {
  fontSize: 12,
  lineHeight: 1.6,
  color: 'var(--text-secondary)',
};

const cardArrowStyle = {
  fontSize: 18,
  fontWeight: 700,
  marginTop: 4,
  transition: 'transform 200ms',
};

const footerStyle = {
  marginTop: 48,
  textAlign: 'center',
};
