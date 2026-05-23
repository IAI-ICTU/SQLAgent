import React from 'react';
import { BoldText } from '../Components';

export function HelpContent({ markdown }) {
  return (
    <div style={{
      fontFamily: "'Nunito Sans',sans-serif",
      fontSize: 13,
      lineHeight: 1.7,
      color: 'var(--text-primary)',
    }}>
      <BoldText text={markdown || ''} />
    </div>
  );
}
