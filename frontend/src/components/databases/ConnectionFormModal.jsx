import React from 'react';
import { useTranslation } from 'react-i18next';
import { createConnection, testConnection, updateConnection } from '../../api/connections';
import { DB_TYPES, DbTypeSelector } from './DbTypeSelector';

const EMPTY = {
  name: '',
  db_type: 'postgresql',
  host: 'localhost',
  port: 5432,
  username: '',
  password: '',
  database: '',
  ssl_mode: '',
};

export function ConnectionFormModal({ initial, onClose, onSaved }) {
  const { t } = useTranslation();
  const isEdit = Boolean(initial);
  const [form, setForm] = React.useState(() => (initial ? { ...EMPTY, ...initial, password: '' } : EMPTY));
  const [busy, setBusy] = React.useState(false);
  const [test, setTest] = React.useState(null);
  const [error, setError] = React.useState(null);

  const set = (key) => (event) => setForm((prev) => ({ ...prev, [key]: event.target.value }));
  const setType = (event) => {
    const selected = DB_TYPES.find((type) => type.value === event.target.value);
    setForm((prev) => ({
      ...prev,
      db_type: selected.value,
      port: selected.defaultPort,
      host: selected.value === 'sqlite' ? '' : (prev.host || 'localhost'),
    }));
    setTest(null);
  };

  const buildPayload = () => {
    const payload = { ...form };
    if (payload.db_type === 'sqlite') {
      delete payload.host;
      delete payload.port;
      delete payload.username;
      delete payload.password;
      delete payload.ssl_mode;
    }
    if (payload.port === '' || payload.port == null) delete payload.port;
    else payload.port = Number(payload.port);
    if (!payload.password) delete payload.password;
    if (!payload.ssl_mode) delete payload.ssl_mode;
    return payload;
  };

  const onTest = async () => {
    setBusy(true);
    setTest(null);
    setError(null);
    try {
      setTest(await testConnection(buildPayload()));
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  };

  const onSave = async () => {
    setBusy(true);
    setError(null);
    try {
      if (isEdit) await updateConnection(initial.id, buildPayload());
      else await createConnection(buildPayload());
      onSaved();
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  };

  const isSqlite = form.db_type === 'sqlite';

  return (
    <div onClick={onClose} style={{
      position: 'fixed',
      inset: 0,
      background: 'var(--bg-overlay)',
      zIndex: 1000,
      display: 'grid',
      placeItems: 'center',
      padding: 20,
    }}>
      <div onClick={(event) => event.stopPropagation()} style={{
        background: 'var(--bg-raised)',
        border: '1px solid rgba(200,170,110,0.45)',
        width: 'min(480px, 100%)',
        maxHeight: '90vh',
        overflowY: 'auto',
        padding: 24,
        color: 'var(--text-primary)',
      }}>
        <h3 style={{ margin: 0, marginBottom: 16, fontSize: 14, color: 'var(--gold-200)', letterSpacing: '0.14em', textTransform: 'uppercase' }}>
          {isEdit ? t('connectionForm.editTitle') : t('connectionForm.newTitle')}
        </h3>

        <Field label={t('connectionForm.fields.name')}>
          <input value={form.name} onChange={set('name')} style={input} placeholder={t('connectionForm.placeholders.name')} />
        </Field>

        <Field label={t('connectionForm.fields.type')}>
          <DbTypeSelector value={form.db_type} onChange={setType} disabled={isEdit} />
        </Field>

        {!isSqlite && (
          <>
            <Row>
              <Field label={t('connectionForm.fields.host')}>
                <input value={form.host || ''} onChange={set('host')} style={input} />
              </Field>
              <Field label={t('connectionForm.fields.port')} width={100}>
                <input value={form.port || ''} onChange={set('port')} style={input} type="number" />
              </Field>
            </Row>
            <Field label={t('connectionForm.fields.username')}>
              <input value={form.username || ''} onChange={set('username')} style={input} />
            </Field>
            <Field label={isEdit ? t('connectionForm.fields.passwordEdit') : t('connectionForm.fields.password')}>
              <input value={form.password || ''} onChange={set('password')} style={input} type="password" />
            </Field>
            <Field label={t('connectionForm.fields.database')}>
              <input value={form.database || ''} onChange={set('database')} style={input} />
            </Field>
            {form.db_type === 'postgresql' && (
              <Field label={t('connectionForm.fields.sslMode')}>
                <input value={form.ssl_mode || ''} onChange={set('ssl_mode')} style={input} placeholder="disable / require / prefer" />
              </Field>
            )}
          </>
        )}

        {isSqlite && (
          <Field label={t('connectionForm.fields.databaseFilePath')}>
            <input value={form.database || ''} onChange={set('database')} style={input} placeholder="C:\\temp\\test.sqlite" />
          </Field>
        )}

        {test && (
          <p style={{
            marginTop: 8,
            fontSize: 11,
            color: test.ok ? 'var(--color-success)' : 'var(--color-error)',
            fontFamily: "'JetBrains Mono',monospace",
            overflowWrap: 'anywhere',
          }}>
            {test.ok
              ? t('connectionForm.test.success')
              : t('connectionForm.test.failed', { error: test.error || t('common.unknownError') })}
          </p>
        )}
        {error && <p style={{ color: 'var(--color-error)', fontSize: 11, overflowWrap: 'anywhere' }}>{error}</p>}

        <div style={{ display: 'flex', gap: 8, marginTop: 16, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
          <button onClick={onClose} style={btn()} disabled={busy}>{t('common.cancel')}</button>
          <button onClick={onTest} style={btn()} disabled={busy}>{t('common.test')}</button>
          <button onClick={onSave} style={btn('gold')} disabled={busy || !form.name}>
            {isEdit ? t('common.save') : t('common.create')}
          </button>
        </div>
      </div>
    </div>
  );
}

const input = {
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

function Field({ label, children, width }) {
  return (
    <label style={{ marginBottom: 10, flex: width ? `0 0 ${width}px` : 1, display: 'block' }}>
      <div style={{ fontSize: 9, color: 'var(--gold-400)', letterSpacing: '0.14em', textTransform: 'uppercase', marginBottom: 4 }}>
        {label}
      </div>
      {children}
    </label>
  );
}

function Row({ children }) {
  return <div style={{ display: 'flex', gap: 8 }}>{children}</div>;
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
    color: 'var(--gold-400)',
  };
  if (variant === 'gold') return { ...base, color: 'var(--gold-200)', borderColor: 'var(--gold-200)' };
  return base;
}
