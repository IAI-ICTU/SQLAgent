import React from 'react';
import { useTranslation } from 'react-i18next';

const DB_TYPES = [
  { value: 'postgresql', labelKey: 'connectionForm.dbTypes.postgresql', defaultPort: 5432 },
  { value: 'mysql', labelKey: 'connectionForm.dbTypes.mysql', defaultPort: 3306 },
  { value: 'sqlite', labelKey: 'connectionForm.dbTypes.sqlite', defaultPort: '' },
];

export { DB_TYPES };

export function DbTypeSelector({ value, disabled, onChange }) {
  const { t } = useTranslation();

  return (
    <select value={value} onChange={onChange} disabled={disabled} style={inputStyle}>
      {DB_TYPES.map((type) => (
        <option key={type.value} value={type.value}>{t(type.labelKey)}</option>
      ))}
    </select>
  );
}

const inputStyle = {
  width: '100%',
  boxSizing: 'border-box',
  height: 32,
  background: 'var(--bg-card)',
  border: '1px solid rgba(120,90,40,0.45)',
  borderRadius: 2,
  color: 'var(--text-primary)',
  padding: '0 8px',
  fontSize: 11,
  fontFamily: "'JetBrains Mono',monospace",
  outline: 'none',
};
