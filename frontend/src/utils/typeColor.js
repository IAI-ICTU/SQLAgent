export const TYPE_COLOR = {
  integer: 'var(--teal-200)',
  bigint: 'var(--teal-200)',
  smallint: 'var(--teal-200)',
  text: 'var(--gold-200)',
  'character varying': 'var(--gold-200)',
  varchar: 'var(--gold-200)',
  boolean: 'var(--color-success)',
  numeric: 'var(--gold-300)',
  'double precision': 'var(--gold-300)',
  real: 'var(--gold-300)',
  date: 'var(--text-secondary)',
  timestamp: 'var(--text-secondary)',
  'timestamp with time zone': 'var(--text-secondary)',
  default: 'var(--text-secondary)',
};

export const colorForType = (typeName) => {
  const normalized = (typeName || '').toLowerCase();
  return TYPE_COLOR[normalized]
    || TYPE_COLOR[normalized.split('(')[0].trim()]
    || TYPE_COLOR.default;
};
