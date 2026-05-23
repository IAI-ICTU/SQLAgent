import React from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Check,
  KeyRound,
  Monitor,
  Moon,
  RotateCcw,
  Save,
  Search,
  ShieldAlert,
  SlidersHorizontal,
  Sun,
  Trash2,
  UserRound,
  Zap,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';
import { logoutAll } from '../api/auth';
import {
  deleteProviderKey,
  getModelProviderSettings,
  saveModelPreferences,
  saveProviderKey,
  setProviderMode,
  testProviderKey,
} from '../api/modelProviders';
import { HexButton, LabelCaps, StatusBadge } from '../components/Components';
import { SUPPORTED_LANGUAGES } from '../i18n';
import { useAuthStore } from '../store/useAuthStore';
import { THEME_OPTIONS, useSettingsStore } from '../store/useSettingsStore';

const DISPLAY_FONT = "'BeaufortforLOL','Cinzel',serif";
const THEME_ICONS = {
  default: Monitor,
  light: Sun,
  dark: Moon,
};

const SETTINGS_TABS = [
  { id: 'models', icon: SlidersHorizontal, sectionKey: 'models', fallback: 'Model Providers' },
  { id: 'display', icon: Monitor, sectionKey: 'display', fallback: 'Display' },
  { id: 'account', icon: UserRound, sectionKey: 'account', fallback: 'Account' },
];

export function SettingsPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = React.useState('models');

  return (
    <div className="micro-checker-bg" style={pageStyle}>
      <style>{settingsPageCss}</style>
      <Header onBack={() => navigate(-1)} backLabel={t('settings.back')} />

      <main style={mainStyle}>
        <div style={titleRowStyle}>
          <div style={{ minWidth: 0 }}>
            <h1 style={titleStyle}>{t('settings.title')}</h1>
            <p style={{ ...mutedText, maxWidth: 680 }}>
              {t('settings.subtitle', 'Personal preferences, model provider access, and account controls in one place.')}
            </p>
          </div>
        </div>

        <SettingsTabs activeTab={activeTab} onChange={setActiveTab} />

        {activeTab === 'models' && <ModelProviderSection />}
        {activeTab === 'display' && <DisplaySection />}
        {activeTab === 'account' && <AccountSection />}
      </main>
    </div>
  );
}

function Header({ onBack, backLabel }) {
  return (
    <header style={headerStyle}>
      <span style={brandStyle}>SQL AGENTS</span>
      <div style={{ flex: 1 }} />
      <HexButton variant="ghost" size="sm" onClick={onBack}>{backLabel}</HexButton>
    </header>
  );
}

function SettingsTabs({ activeTab, onChange }) {
  const { t } = useTranslation();
  return (
    <div className="settings-tabs" role="tablist" aria-label={t('settings.title')} style={tabsStyle}>
      {SETTINGS_TABS.map((tab) => {
        const active = activeTab === tab.id;
        const Icon = tab.icon;
        return (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(tab.id)}
            style={tabButtonStyle(active)}
          >
            <Icon size={15} strokeWidth={2.2} />
            <span>{t(`settings.sections.${tab.sectionKey}`, tab.fallback)}</span>
          </button>
        );
      })}
    </div>
  );
}

function DisplaySection() {
  const { t } = useTranslation();
  const language = useSettingsStore((s) => s.language);
  const setLanguage = useSettingsStore((s) => s.setLanguage);
  const hexGrid = useSettingsStore((s) => s.hexGrid);
  const setHexGrid = useSettingsStore((s) => s.setHexGrid);
  const theme = useSettingsStore((s) => s.theme);
  const setTheme = useSettingsStore((s) => s.setTheme);

  return (
    <Panel
      title={t('settings.sections.display')}
      description={t('settings.display.sectionDesc', 'Keep the interface readable for your working environment.')}
      icon={Monitor}
    >
      <SettingRow label={t('settings.display.language')} desc={t('settings.display.languageDesc')}>
        <select value={language} onChange={(event) => setLanguage(event.target.value)} style={selectStyle}>
          {SUPPORTED_LANGUAGES.map((lang) => (
            <option key={lang.code} value={lang.code}>{lang.label}</option>
          ))}
        </select>
      </SettingRow>

      <SettingRow label={t('settings.display.theme')} desc={t('settings.display.themeDesc')}>
        <ThemeSegmentedControl value={theme} onChange={setTheme} />
      </SettingRow>

      <SettingRow label={t('settings.display.hexGrid')} desc={t('settings.display.hexGridDesc')} last>
        <Toggle
          active={hexGrid}
          onClick={() => setHexGrid(!hexGrid)}
          onLabel={t('settings.display.on')}
          offLabel={t('settings.display.off')}
        />
      </SettingRow>
    </Panel>
  );
}

function ThemeSegmentedControl({ value, onChange }) {
  const { t } = useTranslation();
  return (
    <div className="theme-segmented" role="radiogroup" aria-label={t('settings.display.theme')} style={segmentedStyle}>
      {THEME_OPTIONS.map((option) => {
        const active = value === option;
        const Icon = THEME_ICONS[option] || Monitor;
        return (
          <button
            key={option}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(option)}
            style={segmentedButtonStyle(active)}
          >
            <Icon size={13} strokeWidth={2.2} />
            <span>{t(`settings.display.themes.${option}`)}</span>
          </button>
        );
      })}
    </div>
  );
}

function ModelProviderSection() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const settings = useQuery({
    queryKey: ['modelProviderSettings'],
    queryFn: getModelProviderSettings,
    staleTime: 30_000,
  });
  const [draftKeys, setDraftKeys] = React.useState({});
  const [message, setMessage] = React.useState('');
  const [catalogSearch, setCatalogSearch] = React.useState('');

  const refreshSettings = (data) => {
    queryClient.setQueryData(['modelProviderSettings'], data);
    queryClient.invalidateQueries({ queryKey: ['modelProviderSettings'] });
  };

  const modeMutation = useMutation({
    mutationFn: setProviderMode,
    onSuccess: (data) => {
      setMessage(t('settings.models.modeSaved', 'Provider mode updated.'));
      refreshSettings(data);
    },
    onError: (err) => setMessage(String(err)),
  });

  const keyMutation = useMutation({
    mutationFn: ({ provider, apiKey }) => saveProviderKey(provider, apiKey),
    onSuccess: (data, vars) => {
      setDraftKeys((prev) => ({ ...prev, [vars.provider]: '' }));
      setMessage(t('settings.models.keySaved', 'Provider key saved.'));
      refreshSettings(data);
    },
    onError: (err) => setMessage(String(err)),
  });

  const deleteMutation = useMutation({
    mutationFn: deleteProviderKey,
    onSuccess: (data) => {
      setMessage(t('settings.models.keyDeleted', 'Provider key deleted.'));
      refreshSettings(data);
    },
    onError: (err) => setMessage(String(err)),
  });

  const testMutation = useMutation({
    mutationFn: testProviderKey,
    onSuccess: (result) => {
      setMessage(result.ok
        ? t('settings.models.testOk', 'Provider test succeeded.')
        : t('settings.models.testFailed', { defaultValue: 'Provider test failed: {{error}}', error: result.error || 'unknown error' }));
      queryClient.invalidateQueries({ queryKey: ['modelProviderSettings'] });
    },
    onError: (err) => setMessage(String(err)),
  });

  const prefsMutation = useMutation({
    mutationFn: saveModelPreferences,
    onSuccess: (data) => {
      setMessage(t('settings.models.catalogSaved', 'Model catalog updated.'));
      refreshSettings(data);
    },
    onError: (err) => setMessage(String(err)),
  });

  const data = settings.data;
  const providerMode = data?.providerMode || 'direct';
  const providers = data?.providers || [];
  const registry = data?.modelRegistry || [];
  const enabled = new Set(data?.enabledModelValues || []);
  const recommendations = data?.recommendations || {};
  const recommendedValues = new Set(Object.values(recommendations));
  const defaultValues = registry.filter((model) => model.enabledByDefault).map((model) => model.value);
  const enabledCount = registry.filter((model) => enabled.has(model.value)).length;
  const allowedProviders = providers.filter((provider) => provider.allowedInMode);
  const disabledProviders = providers.filter((provider) => !provider.allowedInMode);
  const filteredRegistry = filterModels(registry, catalogSearch);
  const groupedModels = groupModelsByProvider(filteredRegistry);
  const busy = modeMutation.isPending || keyMutation.isPending || deleteMutation.isPending || testMutation.isPending || prefsMutation.isPending;
  const messageIsError = message.toLowerCase().includes('failed') || message.toLowerCase().includes('error');

  const toggleModel = (value) => {
    const next = new Set(enabled);
    if (next.has(value)) next.delete(value);
    else next.add(value);
    prefsMutation.mutate(Array.from(next));
  };

  return (
    <Panel
      title={t('settings.sections.models', 'Model Providers')}
      description={t('settings.models.sectionDesc', 'Choose one provider mode, then expose only the models you want in Workspace Tweaks.')}
      icon={SlidersHorizontal}
      action={data ? <StatusBadge status={providerMode === 'openrouter' ? 'info' : 'gold'} label={providerMode} /> : null}
    >
      {settings.isLoading && <p style={mutedText}>{t('common.loading', 'Loading...')}</p>}
      {settings.error && <Notice tone="error">{String(settings.error)}</Notice>}
      {message && <Notice tone={messageIsError ? 'error' : 'success'}>{message}</Notice>}

      {data && (
        <div style={{ display: 'grid', gap: 22 }}>
          <PlainGroup
            title={t('settings.models.providerMode', 'Provider mode')}
            rightText={providerMode === 'openrouter'
              ? t('settings.models.openrouterActive', 'OpenRouter exclusive')
              : t('settings.models.directActive', 'Direct providers active')}
          >
            <div className="settings-mode-switch" style={modeSwitchStyle}>
              <ModeButton
                active={providerMode === 'direct'}
                disabled={busy}
                title={t('settings.models.directMode', 'Direct Providers')}
                detail={t('settings.models.directModeDesc', 'Use OpenAI, Anthropic Claude, and Google Gemini keys directly.')}
                onClick={() => modeMutation.mutate('direct')}
              />
              <ModeButton
                active={providerMode === 'openrouter'}
                disabled={busy}
                title="OpenRouter"
                detail={t('settings.models.openrouterModeDesc', 'Use one OpenRouter key and only OpenRouter model IDs.')}
                onClick={() => modeMutation.mutate('openrouter')}
              />
            </div>
            <Notice tone={providerMode === 'openrouter' ? 'warning' : 'info'}>
              {providerMode === 'openrouter'
                ? t('settings.models.openrouterExclusive', 'OpenRouter mode is exclusive: direct OpenAI, Claude, and Gemini keys are disabled at runtime.')
                : t('settings.models.directExclusive', 'Direct mode uses OpenAI, Claude, and Gemini keys; OpenRouter models are disabled.')}
            </Notice>
          </PlainGroup>

          <PlainGroup
            title={t('settings.models.providerKeys', 'Provider API Keys')}
            rightText={`${allowedProviders.filter((provider) => provider.configured).length}/${allowedProviders.length} ${t('settings.models.configured', 'configured')}`}
          >
            <div style={{ display: 'grid', gap: 8 }}>
              {allowedProviders.map((provider) => (
                <ProviderKeyRow
                  key={provider.provider}
                  provider={provider}
                  value={draftKeys[provider.provider] || ''}
                  disabled={busy}
                  onChange={(value) => setDraftKeys((prev) => ({ ...prev, [provider.provider]: value }))}
                  onSave={() => keyMutation.mutate({ provider: provider.provider, apiKey: draftKeys[provider.provider] || '' })}
                  onTest={() => testMutation.mutate(provider.provider)}
                  onDelete={() => deleteMutation.mutate(provider.provider)}
                />
              ))}
            </div>
            {disabledProviders.length > 0 && (
              <p style={mutedText}>
                {t('settings.models.disabledProvidersNote', 'Disabled in this mode:')} {disabledProviders.map((provider) => provider.label).join(', ')}
              </p>
            )}
          </PlainGroup>

          <PlainGroup
            title={t('settings.models.catalog', 'Model Catalog')}
            rightText={`${enabledCount}/${registry.length} ${t('settings.models.enabled', 'enabled')}`}
          >
            <div style={catalogToolbarStyle}>
              <div style={{ position: 'relative', minWidth: 0, flex: '1 1 260px' }}>
                <Search size={14} style={{ position: 'absolute', left: 10, top: 9, color: 'var(--text-disabled)' }} />
                <input
                  value={catalogSearch}
                  onChange={(event) => setCatalogSearch(event.target.value)}
                  placeholder={t('settings.models.searchModels', 'Search models or providers...')}
                  style={{ ...inputStyle, paddingLeft: 32 }}
                />
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                <HexButton
                  size="sm"
                  variant="ghost"
                  disabled={busy || defaultValues.length === 0}
                  onClick={() => prefsMutation.mutate(defaultValues)}
                >
                  <RotateCcw size={13} />
                  {t('settings.models.defaults', 'Defaults')}
                </HexButton>
                <HexButton
                  size="sm"
                  variant="secondary"
                  disabled={busy || registry.length === 0}
                  onClick={() => prefsMutation.mutate(registry.map((model) => model.value))}
                >
                  <Check size={13} />
                  {t('settings.models.enableAll', 'Enable all')}
                </HexButton>
              </div>
            </div>

            <div style={catalogListStyle}>
              {Object.entries(groupedModels).map(([provider, models]) => (
                <CatalogGroup
                  key={provider}
                  provider={provider}
                  models={models}
                  enabled={enabled}
                  recommendedValues={recommendedValues}
                  disabled={busy}
                  onToggle={toggleModel}
                />
              ))}
              {filteredRegistry.length === 0 && (
                <Notice tone="info">{t('settings.models.noMatches', 'No models match the current search.')}</Notice>
              )}
            </div>
          </PlainGroup>
        </div>
      )}
    </Panel>
  );
}

function ModeButton({ active, disabled, title, detail, onClick }) {
  const { t } = useTranslation();
  return (
    <button type="button" disabled={disabled} onClick={onClick} style={modeButtonStyle(active, disabled)}>
      <span style={{ display: 'flex', justifyContent: 'space-between', gap: 10, alignItems: 'center' }}>
        <span style={{ color: 'var(--text-primary)', fontSize: 12, fontWeight: 900 }}>{title}</span>
        {active && <StatusBadge status="success" label={t('settings.models.active', 'Active')} />}
      </span>
      <span style={{ color: 'var(--text-secondary)', fontSize: 11, lineHeight: 1.45 }}>{detail}</span>
    </button>
  );
}

function ProviderKeyRow({ provider, value, disabled, onChange, onSave, onTest, onDelete }) {
  const { t } = useTranslation();
  const status = providerStatus(provider);
  return (
    <div className="provider-key-row" style={providerRowStyle}>
      <div style={{ display: 'grid', gap: 4, minWidth: 0 }}>
        <span style={{ display: 'inline-flex', gap: 8, alignItems: 'center', minWidth: 0 }}>
          <KeyRound size={14} color="var(--gold-200)" />
          <span style={{ color: 'var(--text-primary)', fontSize: 12, fontWeight: 800 }}>{provider.label}</span>
        </span>
        <span style={{ color: status.color, fontSize: 10, fontFamily: "'JetBrains Mono',monospace", textTransform: 'uppercase' }}>
          {status.label}
        </span>
      </div>
      <input
        type="password"
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
        placeholder={keyPlaceholder(provider.provider)}
        style={inputStyle}
      />
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
        <HexButton size="sm" variant="secondary" disabled={disabled || !value} onClick={onSave}>
          <Save size={13} />
          {t('common.save', 'Save')}
        </HexButton>
        <HexButton size="sm" variant="ghost" disabled={disabled || !provider.configured} onClick={onTest}>
          <Zap size={13} />
          {t('settings.models.test', 'Test')}
        </HexButton>
        <HexButton size="sm" variant="danger" disabled={!provider.configured} onClick={onDelete}>
          <Trash2 size={13} />
          {t('common.delete', 'Delete')}
        </HexButton>
      </div>
    </div>
  );
}

function CatalogGroup({ provider, models, enabled, recommendedValues, disabled, onToggle }) {
  return (
    <div>
      <div style={catalogGroupHeaderStyle}>
        <LabelCaps style={{ color: 'var(--gold-200)' }}>{providerLabel(provider)}</LabelCaps>
        <span style={{ color: 'var(--text-disabled)', fontFamily: "'JetBrains Mono',monospace", fontSize: 10 }}>
          {models.filter((model) => enabled.has(model.value)).length}/{models.length}
        </span>
      </div>
      <div style={{ display: 'grid' }}>
        {models.map((model) => (
          <ModelRow
            key={model.value}
            model={model}
            checked={enabled.has(model.value)}
            recommended={recommendedValues.has(model.value)}
            disabled={disabled}
            onToggle={() => onToggle(model.value)}
          />
        ))}
      </div>
    </div>
  );
}

function ModelRow({ model, checked, recommended, disabled, onToggle }) {
  return (
    <label className="model-row" style={modelRowStyle}>
      <input type="checkbox" checked={checked} disabled={disabled} onChange={onToggle} />
      <span style={{ display: 'grid', gap: 3, minWidth: 0 }}>
        <span style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <span style={{ color: 'var(--text-primary)', fontWeight: 800, fontSize: 12 }}>{model.label}</span>
          {recommended && <span style={miniBadgeStyle('info')}>Recommended</span>}
          {checked && <span style={miniBadgeStyle('success')}>Enabled</span>}
        </span>
        <span style={{ color: 'var(--text-disabled)', fontFamily: "'JetBrains Mono',monospace", fontSize: 10, overflowWrap: 'anywhere' }}>
          {model.value}
        </span>
      </span>
      <span className="model-row-meta" style={{ color: 'var(--text-secondary)', fontSize: 10, textAlign: 'right' }}>
        {(model.taskStrengths || []).slice(0, 2).join(', ')}
      </span>
    </label>
  );
}

function AccountSection() {
  const { t, i18n } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const logoutLocal = useAuthStore((s) => s.logout);
  const navigate = useNavigate();
  const [working, setWorking] = React.useState(false);

  const onLogoutAll = async () => {
    if (!window.confirm(t('auth.logoutAllConfirm'))) return;
    setWorking(true);
    try {
      await logoutAll();
      await logoutLocal();
      navigate('/login');
    } catch (err) {
      window.alert(String(err));
    } finally {
      setWorking(false);
    }
  };

  const dateFmt = new Intl.DateTimeFormat(i18n.language === 'vi' ? 'vi-VN' : 'en-US', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  });

  return (
    <Panel
      title={t('settings.sections.account')}
      description={t('settings.account.sectionDesc', 'Review your identity and session controls.')}
      icon={UserRound}
    >
      <PlainGroup title={t('settings.account.profile')} rightText={user?.role ? String(user.role).toUpperCase() : null}>
        <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
          {user?.avatar_url && (
            <img src={user.avatar_url} alt="" style={avatarStyle} />
          )}
          <div style={{ display: 'grid', gap: 5 }}>
            <FieldLine label={t('settings.account.name')} value={user?.name || '-'} />
            <FieldLine label={t('settings.account.email')} value={user?.email || '-'} mono />
            {user?.created_at && (
              <FieldLine label={t('settings.account.memberSince')} value={dateFmt.format(new Date(user.created_at))} />
            )}
          </div>
        </div>
      </PlainGroup>

      <PlainGroup title={t('settings.account.linkedAccounts')}>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {(user?.oauth_accounts?.length ?? 0) === 0 ? (
            <span style={{ color: 'var(--text-disabled)', fontSize: 12 }}>{t('settings.account.noLinked')}</span>
          ) : (
            user.oauth_accounts.map((acc) => (
              <ProviderBadge key={acc.provider} provider={acc.provider} linkedAt={acc.linked_at} dateFmt={dateFmt} />
            ))
          )}
        </div>
      </PlainGroup>

      <PlainGroup title={t('settings.account.dangerZone')} tone="danger">
        <div style={dangerRowStyle}>
          <div>
            <div style={{ color: 'var(--text-primary)', fontSize: 13, fontWeight: 800 }}>{t('auth.logoutAll')}</div>
            <p style={{ ...mutedText, marginTop: 4 }}>{t('settings.account.logoutAllDesc')}</p>
          </div>
          <HexButton variant="danger" onClick={onLogoutAll} disabled={working}>
            <ShieldAlert size={13} />
            {working ? '...' : t('auth.logoutAll')}
          </HexButton>
        </div>
      </PlainGroup>
    </Panel>
  );
}

function Panel({ title, description, icon: Icon, action, children }) {
  return (
    <section style={panelStyle}>
      <div style={panelHeaderStyle}>
        <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start', minWidth: 0 }}>
          <span style={panelIconStyle}>{Icon && <Icon size={16} strokeWidth={2.2} />}</span>
          <div style={{ minWidth: 0 }}>
            <h2 style={panelTitleStyle}>{title}</h2>
            {description && <p style={{ ...mutedText, marginTop: 4 }}>{description}</p>}
          </div>
        </div>
        {action}
      </div>
      <div style={{ display: 'grid', gap: 18 }}>{children}</div>
    </section>
  );
}

function PlainGroup({ title, rightText, tone = 'default', children }) {
  return (
    <div style={{ display: 'grid', gap: 10 }}>
      <div style={plainGroupHeaderStyle}>
        <LabelCaps style={{ color: tone === 'danger' ? 'var(--color-error)' : 'var(--gold-400)' }}>{title}</LabelCaps>
        {rightText && (
          <span style={{ color: 'var(--text-disabled)', fontFamily: "'JetBrains Mono',monospace", fontSize: 10 }}>
            {rightText}
          </span>
        )}
      </div>
      {children}
    </div>
  );
}

function SettingRow({ label, desc, children, last = false }) {
  return (
    <div style={{ ...settingRowStyle, borderBottom: last ? 'none' : settingRowStyle.borderBottom }}>
      <div style={{ minWidth: 0 }}>
        <LabelCaps style={{ color: 'var(--text-primary)', fontSize: 11 }}>{label}</LabelCaps>
        {desc && <p style={{ ...mutedText, marginTop: 3 }}>{desc}</p>}
      </div>
      <div style={{ justifySelf: 'end' }}>{children}</div>
    </div>
  );
}

function FieldLine({ label, value, mono }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '110px minmax(0, 1fr)', gap: 12, alignItems: 'baseline' }}>
      <span style={{ color: 'var(--text-disabled)', fontSize: 10, textTransform: 'uppercase', letterSpacing: '0.1em' }}>{label}</span>
      <span style={{
        color: 'var(--text-primary)',
        fontSize: 12,
        fontFamily: mono ? "'JetBrains Mono',monospace" : "'Nunito Sans',sans-serif",
        overflowWrap: 'anywhere',
      }}>
        {value}
      </span>
    </div>
  );
}

function Toggle({ active, onClick, onLabel, offLabel }) {
  return (
    <button type="button" onClick={onClick} style={toggleStyle(active)}>
      {active ? onLabel : offLabel}
    </button>
  );
}

function Notice({ tone = 'info', children }) {
  const palette = {
    info: { color: 'var(--teal-200)', border: 'rgba(11,196,227,0.28)', bg: 'rgba(11,196,227,0.06)' },
    warning: { color: 'var(--gold-300)', border: 'rgba(200,155,60,0.30)', bg: 'rgba(200,155,60,0.06)' },
    success: { color: 'var(--color-success)', border: 'rgba(10,206,132,0.28)', bg: 'rgba(10,206,132,0.06)' },
    error: { color: 'var(--color-error)', border: 'rgba(200,47,49,0.32)', bg: 'rgba(200,47,49,0.06)' },
  }[tone];
  return (
    <div style={{
      color: palette.color,
      border: `1px solid ${palette.border}`,
      background: palette.bg,
      padding: '9px 11px',
      fontSize: 11,
      lineHeight: 1.5,
      overflowWrap: 'anywhere',
    }}>
      {children}
    </div>
  );
}

function ProviderBadge({ provider, linkedAt, dateFmt }) {
  return (
    <span style={providerBadgeStyle}>
      <span style={{ color: 'var(--text-primary)', fontWeight: 800, textTransform: 'uppercase' }}>{provider}</span>
      {linkedAt && <span style={{ color: 'var(--text-disabled)' }}>{dateFmt.format(new Date(linkedAt))}</span>}
    </span>
  );
}

function filterModels(models, query) {
  const needle = String(query || '').trim().toLowerCase();
  if (!needle) return models;
  return models.filter((model) => [
    model.value,
    model.label,
    model.provider,
    ...(model.taskStrengths || []),
  ].some((part) => String(part || '').toLowerCase().includes(needle)));
}

function groupModelsByProvider(models) {
  return models.reduce((acc, model) => {
    const key = model.provider || 'openai';
    if (!acc[key]) acc[key] = [];
    acc[key].push(model);
    return acc;
  }, {});
}

function providerLabel(provider) {
  const labels = {
    openai: 'OpenAI',
    anthropic: 'Anthropic Claude',
    google_genai: 'Google Gemini',
    openrouter: 'OpenRouter',
  };
  return labels[provider] || provider;
}

function providerStatus(provider) {
  if (!provider.configured) return { color: 'var(--text-disabled)', label: 'missing' };
  if (provider.status === 'ready') return { color: 'var(--color-success)', label: `${provider.source} ready` };
  if (provider.status === 'error') return { color: 'var(--color-error)', label: `${provider.source} error` };
  if (provider.source === 'env') return { color: 'var(--teal-200)', label: 'env configured' };
  return { color: 'var(--gold-200)', label: `${provider.source} saved` };
}

function keyPlaceholder(provider) {
  if (provider === 'openrouter') return 'sk-or-v1-...';
  if (provider === 'anthropic') return 'sk-ant-...';
  if (provider === 'google_genai') return 'AIza...';
  return 'sk-...';
}

function miniBadgeStyle(tone) {
  const map = {
    info: { color: 'var(--teal-200)', border: 'rgba(11,196,227,0.28)', bg: 'rgba(11,196,227,0.07)' },
    success: { color: 'var(--color-success)', border: 'rgba(10,206,132,0.28)', bg: 'rgba(10,206,132,0.07)' },
  }[tone];
  return {
    color: map.color,
    border: `1px solid ${map.border}`,
    background: map.bg,
    padding: '2px 7px',
    fontSize: 9,
    fontWeight: 800,
    textTransform: 'uppercase',
  };
}

const pageStyle = {
  height: '100vh',
  overflowY: 'auto',
  backgroundColor: 'var(--bg-void)',
  color: 'var(--text-primary)',
};

const headerStyle = {
  height: 52,
  padding: '0 20px',
  display: 'flex',
  alignItems: 'center',
  gap: 12,
  background: 'var(--bg-deep)',
  borderBottom: '1px solid rgba(120,90,40,0.45)',
  position: 'sticky',
  top: 0,
  zIndex: 5,
};

const brandStyle = {
  fontFamily: DISPLAY_FONT,
  fontSize: 16,
  color: 'var(--gold-200)',
  letterSpacing: '0.14em',
  textTransform: 'uppercase',
};

const mainStyle = {
  maxWidth: 980,
  margin: '28px auto 64px',
  padding: '0 24px',
  display: 'grid',
  gap: 16,
};

const titleRowStyle = {
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'flex-end',
  gap: 16,
  flexWrap: 'wrap',
};

const titleStyle = {
  margin: 0,
  fontFamily: DISPLAY_FONT,
  fontSize: 24,
  letterSpacing: '0.14em',
  textTransform: 'uppercase',
  color: 'var(--gold-200)',
};

const tabsStyle = {
  display: 'grid',
  gridTemplateColumns: 'repeat(3, minmax(0, 1fr))',
  gap: 4,
  padding: 4,
  border: '1px solid var(--border-gold)',
  background: 'var(--surface-glass)',
};

function tabButtonStyle(active) {
  return {
    height: 38,
    display: 'inline-flex',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 7,
    border: active ? '1px solid var(--border-gold-bright)' : '1px solid transparent',
    background: active ? 'rgba(200,170,110,0.12)' : 'transparent',
    color: active ? 'var(--gold-200)' : 'var(--text-secondary)',
    cursor: 'pointer',
    fontFamily: "'Nunito Sans',sans-serif",
    fontSize: 11,
    fontWeight: 800,
    textTransform: 'uppercase',
    letterSpacing: '0.1em',
  };
}

const panelStyle = {
  padding: 22,
  border: '1px solid var(--border-gold)',
  background: 'var(--surface-glass)',
  boxShadow: 'var(--shadow-card)',
};

const panelHeaderStyle = {
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'flex-start',
  gap: 16,
  marginBottom: 20,
};

const panelIconStyle = {
  width: 30,
  height: 30,
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  color: 'var(--gold-200)',
  border: '1px solid rgba(200,170,110,0.30)',
  background: 'rgba(200,170,110,0.06)',
  flex: '0 0 30px',
};

const panelTitleStyle = {
  margin: 0,
  fontFamily: DISPLAY_FONT,
  color: 'var(--gold-200)',
  fontSize: 14,
  letterSpacing: '0.14em',
  textTransform: 'uppercase',
};

const plainGroupHeaderStyle = {
  display: 'flex',
  justifyContent: 'space-between',
  gap: 12,
  alignItems: 'center',
  borderBottom: '1px solid rgba(120,90,40,0.22)',
  paddingBottom: 7,
};

const settingRowStyle = {
  display: 'grid',
  gridTemplateColumns: 'minmax(220px, 1fr) minmax(220px, auto)',
  gap: 16,
  alignItems: 'center',
  padding: '13px 0',
  borderBottom: '1px solid rgba(120,90,40,0.18)',
};

const segmentedStyle = {
  display: 'grid',
  gridTemplateColumns: 'repeat(3, minmax(82px, 1fr))',
  gap: 4,
  padding: 4,
  border: '1px solid rgba(120,90,40,0.44)',
  background: 'var(--bg-raised)',
  minWidth: 282,
};

function segmentedButtonStyle(active) {
  return {
    height: 30,
    display: 'inline-flex',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    border: active ? '1px solid var(--border-gold-bright)' : '1px solid transparent',
    background: active ? 'linear-gradient(180deg,var(--gold-300),var(--gold-400))' : 'transparent',
    color: active ? 'var(--text-inverse)' : 'var(--text-secondary)',
    cursor: 'pointer',
    fontSize: 10,
    fontWeight: 800,
    letterSpacing: '0.1em',
    textTransform: 'uppercase',
    fontFamily: "'Nunito Sans',sans-serif",
    whiteSpace: 'nowrap',
  };
}

function toggleStyle(active) {
  return {
    width: 72,
    height: 28,
    border: '1px solid rgba(120,90,40,0.45)',
    background: active ? 'linear-gradient(180deg,var(--gold-300),var(--gold-400))' : 'var(--bg-elevated)',
    color: active ? 'var(--text-inverse)' : 'var(--text-disabled)',
    cursor: 'pointer',
    fontSize: 10,
    fontWeight: 800,
    letterSpacing: '0.12em',
    textTransform: 'uppercase',
    fontFamily: "'Nunito Sans',sans-serif",
  };
}

const selectStyle = {
  height: 32,
  background: 'var(--bg-card)',
  border: '1px solid rgba(120,90,40,0.5)',
  color: 'var(--text-primary)',
  padding: '0 12px',
  fontSize: 12,
  fontFamily: "'Nunito Sans',sans-serif",
  outline: 'none',
  minWidth: 180,
};

const inputStyle = {
  ...selectStyle,
  minWidth: 0,
  width: '100%',
  fontFamily: "'JetBrains Mono',monospace",
};

const mutedText = {
  margin: '8px 0 0',
  color: 'var(--text-secondary)',
  fontSize: 11,
  lineHeight: 1.5,
};

const modeSwitchStyle = {
  display: 'grid',
  gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
  gap: 8,
};

function modeButtonStyle(active, disabled) {
  return {
    display: 'grid',
    gap: 7,
    minHeight: 86,
    padding: 12,
    textAlign: 'left',
    border: active ? '1px solid var(--border-gold-bright)' : '1px solid rgba(120,90,40,0.30)',
    background: active ? 'rgba(200,170,110,0.10)' : 'rgba(240,230,211,0.02)',
    boxShadow: active ? 'inset 2px 0 0 var(--gold-200)' : 'none',
    color: 'var(--text-primary)',
    cursor: disabled ? 'not-allowed' : 'pointer',
    fontFamily: "'Nunito Sans',sans-serif",
  };
}

const providerRowStyle = {
  display: 'grid',
  gridTemplateColumns: 'minmax(150px, 0.8fr) minmax(220px, 1fr) auto',
  gap: 10,
  alignItems: 'center',
  padding: '10px 0',
  borderBottom: '1px solid rgba(120,90,40,0.16)',
};

const catalogToolbarStyle = {
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  gap: 10,
  flexWrap: 'wrap',
};

const catalogListStyle = {
  display: 'grid',
  gap: 12,
  marginTop: 6,
};

const catalogGroupHeaderStyle = {
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'center',
  padding: '7px 0',
  borderBottom: '1px solid rgba(120,90,40,0.22)',
};

const modelRowStyle = {
  display: 'grid',
  gridTemplateColumns: '20px minmax(0, 1fr) 150px',
  gap: 10,
  alignItems: 'center',
  padding: '10px 0',
  borderBottom: '1px solid rgba(120,90,40,0.12)',
  cursor: 'pointer',
};

const avatarStyle = {
  width: 56,
  height: 56,
  borderRadius: '50%',
  border: '1px solid rgba(120,90,40,0.5)',
};

const dangerRowStyle = {
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'center',
  gap: 14,
  padding: 12,
  border: '1px solid rgba(200,47,49,0.28)',
  background: 'rgba(200,47,49,0.05)',
  flexWrap: 'wrap',
};

const providerBadgeStyle = {
  display: 'inline-grid',
  gap: 2,
  padding: '7px 10px',
  border: '1px solid rgba(120,90,40,0.35)',
  background: 'rgba(240,230,211,0.03)',
  fontSize: 10,
  fontFamily: "'Nunito Sans',sans-serif",
};

const settingsPageCss = `
  @media (max-width: 760px) {
    .provider-key-row,
    .model-row-meta {
      text-align: left !important;
    }
    .provider-key-row {
      grid-template-columns: 1fr !important;
    }
    .model-row {
      grid-template-columns: 20px minmax(0, 1fr) !important;
    }
    .model-row .model-row-meta {
      grid-column: 2;
    }
  }
  @media (max-width: 640px) {
    main {
      padding-left: 14px !important;
      padding-right: 14px !important;
    }
    .settings-tabs {
      grid-template-columns: 1fr !important;
    }
    .theme-segmented,
    .settings-mode-switch {
      grid-template-columns: 1fr !important;
      min-width: 0 !important;
    }
  }
`;
