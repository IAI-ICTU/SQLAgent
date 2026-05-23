import React from 'react';

export function HelpTopicLink({ section, active, onPick }) {
  return (
    <button
      type="button"
      onClick={() => onPick(section.id)}
      style={{
        width: '100%',
        textAlign: 'left',
        background: active ? 'rgba(200,170,110,0.12)' : 'transparent',
        border: `1px solid ${active ? 'rgba(200,170,110,0.45)' : 'transparent'}`,
        color: active ? 'var(--text-primary)' : 'var(--text-secondary)',
        padding: '8px 10px',
        fontSize: 12,
        fontFamily: "'Nunito Sans',sans-serif",
        cursor: 'pointer',
        borderRadius: 2,
        lineHeight: 1.4,
      }}
    >
      {section.title}
    </button>
  );
}
