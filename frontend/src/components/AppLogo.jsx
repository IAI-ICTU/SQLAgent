import { Link, useLocation } from 'react-router-dom';

/**
 * Global app logo — fixed top-left corner, links to home page.
 * Hidden on pages that already have their own header with logo.
 */
export function AppLogo() {
  const { pathname } = useLocation();

  // Pages that already have their own logo/header
  const hiddenOn = ['/', '/workspace', '/databases', '/settings', '/help', '/admin'];
  const shouldHide = hiddenOn.some(
    (p) => pathname === p || pathname.startsWith(p + '/')
  );

  if (shouldHide) return null;

  return (
    <Link
      to="/"
      style={{
        position: 'fixed',
        top: 16,
        left: 18,
        zIndex: 10,
        textDecoration: 'none',
        fontFamily: "'BeaufortforLOL','Cinzel',serif",
        fontSize: 16,
        color: 'var(--gold-200)',
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
        transition: 'filter 0.3s ease, transform 0.3s ease',
      }}
      onMouseEnter={(e) => {
        e.currentTarget.style.filter = 'drop-shadow(0 0 8px rgba(200,170,110,0.6))';
        e.currentTarget.style.transform = 'scale(1.05)';
      }}
      onMouseLeave={(e) => {
        e.currentTarget.style.filter = 'none';
        e.currentTarget.style.transform = 'scale(1)';
      }}
      aria-label="Back to Home"
    >
      SQL AGENTS
    </Link>
  );
}
