// Shared Hextech UI atoms.
// Refactored from ui_kits/sql-agents/Components.jsx — same markup & styles,
// converted from window-globals to ES module exports.

import React from 'react';
import { useTranslation } from 'react-i18next';
import { useAgentStore } from '../store/useAgentStore';
import { colorForType } from '../utils/typeColor';
import { InlineChart } from './charts/InlineChart';

export const HEX_COLORS = {
  bgVoid:    'var(--bg-void)', bgDeep:    'var(--bg-deep)', bgRaised:  'var(--bg-raised)',
  bgCard:    'var(--bg-card)', bgElevated:'var(--bg-elevated)',
  gold100:   'var(--text-primary)', gold200:   'var(--gold-200)', gold300:   'var(--gold-300)',
  gold400:   'var(--gold-400)', gold500:   'var(--gold-500)',
  teal100:   'var(--teal-100)', teal200:   'var(--teal-200)', teal300:   'var(--teal-300)',
  teal400:   'var(--teal-400)', teal500:   'var(--teal-500)',
  success:   'var(--color-success)', error:     'var(--color-error)',
  warning:   'var(--gold-300)', info:      'var(--teal-200)',
  textPrimary:'var(--text-primary)', textSecondary:'var(--text-secondary)', textDisabled:'var(--text-disabled)',
};

export const DISPLAY_FONT = "'BeaufortforLOL', 'Cinzel', 'Georgia', serif";

export const BracketBox = ({ children, color = 'gold', style = {}, className = '' }) => {
  const c = color === 'teal' ? 'rgba(11,196,227,0.55)' : 'rgba(200,170,110,0.55)';
  return (
    <div className={className} style={{ position: 'relative', ...style }}>
      <span style={{position:'absolute',top:0,left:0,width:8,height:8,
        borderTop:`1px solid ${c}`,borderLeft:`1px solid ${c}`,pointerEvents:'none'}} />
      <span style={{position:'absolute',bottom:0,right:0,width:8,height:8,
        borderBottom:`1px solid ${c}`,borderRight:`1px solid ${c}`,pointerEvents:'none'}} />
      {children}
    </div>
  );
};

export const HexButton = ({ children, variant = 'primary', size = 'md', onClick, disabled, style = {}, type = 'button' }) => {
  const base = {
    display:'inline-flex', alignItems:'center', gap:6, border:'none', cursor: disabled ? 'not-allowed' : 'pointer',
    fontFamily:"'Nunito Sans', sans-serif", fontWeight:700, letterSpacing:'0.1em',
    textTransform:'uppercase', borderRadius:2, transition:'all 150ms cubic-bezier(0.4,0,0.2,1)',
    position:'relative', whiteSpace:'nowrap',
    height: size === 'sm' ? 28 : size === 'lg' ? 44 : 36,
    padding: size === 'sm' ? '0 14px' : size === 'lg' ? '0 28px' : '0 20px',
    fontSize: size === 'sm' ? 10 : 12,
  };
  const variants = {
    primary: { background:'linear-gradient(180deg,var(--gold-300) 0%,var(--gold-400) 100%)', color:'var(--text-inverse)',
      boxShadow:'0 0 8px rgba(200,155,60,0.3)' },
    secondary: { background:'transparent', color:'var(--gold-200)', border:'1px solid rgba(120,90,40,0.7)' },
    teal: { background:'rgba(3,151,171,0.15)', color:'var(--teal-200)', border:'1px solid rgba(11,196,227,0.4)' },
    ghost: { background:'transparent', color:'var(--text-secondary)', border:'1px solid rgba(240,230,211,0.08)' },
    danger: { background:'rgba(200,47,49,0.1)', color:'var(--color-error)', border:'1px solid rgba(200,47,49,0.4)' },
    disabled: { background:'var(--bg-raised)', color:'var(--text-disabled)', border:'1px solid rgba(240,230,211,0.06)' },
  };
  const v = disabled ? variants.disabled : (variants[variant] || variants.primary);
  return (
    <button type={type} onClick={!disabled ? onClick : undefined} style={{...base, ...v, ...style}}
      onMouseEnter={e => { if (!disabled) e.currentTarget.style.filter = 'brightness(1.15)'; }}
      onMouseLeave={e => { e.currentTarget.style.filter = ''; }}>
      {children}
    </button>
  );
};

export const StatusBadge = ({ status, label }) => {
  const map = {
    success: { bg:'rgba(10,206,132,0.12)', border:'rgba(10,206,132,0.35)', color:'var(--color-success)' },
    error:   { bg:'rgba(200,47,49,0.12)',  border:'rgba(200,47,49,0.35)',  color:'var(--color-error)' },
    warning: { bg:'rgba(200,155,60,0.12)', border:'rgba(200,155,60,0.35)', color:'var(--gold-300)' },
    info:    { bg:'rgba(11,196,227,0.12)', border:'rgba(11,196,227,0.35)', color:'var(--teal-200)' },
    gold:    { bg:'rgba(200,170,110,0.12)',border:'rgba(120,90,40,0.5)',   color:'var(--gold-200)' },
    muted:   { bg:'rgba(90,90,86,0.15)',   border:'rgba(90,90,86,0.3)',    color:'var(--text-disabled)' },
  };
  const s = map[status] || map.muted;
  return (
    <span style={{
      display:'inline-flex', alignItems:'center', gap:5, padding:'3px 10px',
      borderRadius:2, fontSize:10, fontWeight:700, letterSpacing:'0.12em',
      textTransform:'uppercase', fontFamily:"'Nunito Sans',sans-serif",
      background:s.bg, border:`1px solid ${s.border}`, color:s.color,
    }}>
      <span style={{width:5,height:5,borderRadius:'50%',background:s.color,flexShrink:0}} />
      {label}
    </span>
  );
};

export const AgentTag = ({ agent }) => {
  const map = {
    sql:        { bg:'var(--teal-500)', border:'rgba(11,196,227,0.4)',   color:'var(--teal-200)',  label:'SQL AGENT' },
    analysis:   { bg:'var(--bg-deep)', border:'rgba(200,170,110,0.4)', color:'var(--gold-200)',  label:'ANALYSIS' },
    schema:     { bg:'var(--bg-deep)', border:'rgba(200,47,49,0.3)',    color:'var(--color-error)',  label:'SCHEMA' },
    brainstorm: { bg:'var(--bg-deep)', border:'rgba(10,206,132,0.3)',   color:'var(--color-success)',  label:'BRAINSTORM' },
    planner:    { bg:'var(--bg-deep)', border:'rgba(11,196,227,0.3)',   color:'var(--teal-100)',  label:'PLANNER' },
    orchestrator:{ bg:'var(--bg-deep)', border:'rgba(200,155,60,0.3)',  color:'var(--gold-300)',  label:'ORCHESTRATOR' },
  };
  const s = map[agent] || map.sql;
  return (
    <span style={{
      display:'inline-flex', alignItems:'center', padding:'3px 8px',
      borderRadius:2, fontSize:9, fontWeight:700, letterSpacing:'0.15em',
      fontFamily:"'Nunito Sans',sans-serif",
      background:s.bg, border:`1px solid ${s.border}`, color:s.color,
    }}>
      {s.label}
    </span>
  );
};

export const ScanLine = ({ label }) => {
  const { t } = useTranslation();
  const displayLabel = label ?? t('common.processing');

  return (
    <div style={{
      position:'relative', overflow:'hidden', height:36,
      background:'var(--teal-500)', border:'1px solid rgba(11,196,227,0.3)',
      borderRadius:2, display:'flex', alignItems:'center', justifyContent:'center',
    }}>
      <style>{`
        @keyframes hx-scan { 0%{top:-2px;opacity:0.8} 100%{top:100%;opacity:0} }
        .hx-scan-line { position:absolute; left:0; right:0; height:2px;
          background:linear-gradient(90deg,transparent,var(--teal-200),transparent);
          animation:hx-scan 1.8s linear infinite; }
      `}</style>
      <div className="hx-scan-line" />
      <span style={{fontSize:10,fontWeight:700,letterSpacing:'0.18em',textTransform:'uppercase',
        color:'var(--teal-200)',fontFamily:"'Nunito Sans',sans-serif",position:'relative',zIndex:1}}>
        {displayLabel}
      </span>
    </div>
  );
};

export const HexDivider = () => (
  <div style={{position:'relative',margin:'8px 0',height:1}}>
    <div style={{height:1,background:'linear-gradient(90deg,transparent,rgba(200,170,110,0.4) 30%,rgba(200,170,110,0.4) 70%,transparent)'}} />
    <span style={{position:'absolute',left:'50%',top:'50%',transform:'translate(-50%,-50%)',
      color:'var(--gold-400)',fontSize:8,background:'inherit',padding:'0 4px',lineHeight:1}}>◆</span>
  </div>
);

export const LabelCaps = ({ children, style = {} }) => (
  <span style={{fontSize:9,fontWeight:700,letterSpacing:'0.18em',textTransform:'uppercase',
    color:'var(--text-disabled)',fontFamily:"'Nunito Sans',sans-serif",...style}}>
    {children}
  </span>
);

// Helpers used by multiple panels (chat-style transcripts)
export const BoldText = ({ text, inline = false }) => {
  const { t } = useTranslation();
  const schema = useAgentStore((s) => s.schema);
  const schemaGlossary = React.useMemo(() => buildSchemaGlossary(schema), [schema]);

  if (inline) {
    return <InlineText text={(text || '').replace(/\s*\n+\s*/g, ' ')} schemaGlossary={schemaGlossary} />;
  }

  const blocks = parseMarkdownBlocks(text || '');
  if (blocks.length === 0) return null;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      {blocks.map((block, index) => {
        if (block.type === 'code') {
          return <CodeBlock key={index} code={block.code} language={block.language} />;
        }
        if (block.type === 'table') {
          return <MarkdownTable key={index} headers={block.headers} rows={block.rows} schemaGlossary={schemaGlossary} />;
        }
        if (block.type === 'callout') {
          return <CalloutBlock key={index} block={block} schemaGlossary={schemaGlossary} />;
        }
        if (block.type === 'chart') {
          if (block.spec) {
            return <InlineChart key={index} spec={block.spec} />;
          }
          if (block.pending) {
            return <ScanLine key={index} label={t('charts.loading')} />;
          }
          return (
            <pre key={index} style={{
              margin: 0,
              color: 'var(--color-error)',
              fontFamily: "'JetBrains Mono',monospace",
              fontSize: 11,
              lineHeight: 1.6,
              whiteSpace: 'pre-wrap',
            }}>
              {`[${t('charts.invalidSpec')}]\n${block.raw || ''}`}
            </pre>
          );
        }
        if (block.type === 'insight') {
          return <InsightBlock key={index} block={block} schemaGlossary={schemaGlossary} />;
        }
        if (block.type === 'heading') {
          return (
            <div key={index} style={{
              marginTop: index === 0 ? 0 : 4,
              color: 'var(--gold-200)',
              fontWeight: 800,
              letterSpacing: '0.02em',
            }}>
              <InlineText text={block.text} schemaGlossary={schemaGlossary} />
            </div>
          );
        }
        return (
          <div key={index} style={{ whiteSpace: 'pre-wrap' }}>
            <InlineText text={block.text} schemaGlossary={schemaGlossary} />
          </div>
        );
      })}
    </div>
  );
};

const CalloutBlock = ({ block, schemaGlossary }) => {
  const meta = calloutMeta(block.kind);
  return (
    <div style={{
      display: 'flex',
      alignItems: 'flex-start',
      gap: 10,
      width: 'min(680px, 100%)',
      padding: '10px 12px',
      borderRadius: 2,
      background: meta.bg,
      border: `1px solid ${meta.border}`,
      boxShadow: `inset 2px 0 0 ${meta.color}`,
      whiteSpace: 'normal',
    }}>
      <span style={{
        width: 18,
        height: 18,
        flex: '0 0 18px',
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        borderRadius: '50%',
        color: meta.color,
        border: `1px solid ${meta.color}`,
        background: meta.iconBg,
        fontFamily: "'JetBrains Mono',monospace",
        fontSize: 10,
        fontWeight: 800,
        lineHeight: 1,
        marginTop: 2,
      }}>
        {meta.icon}
      </span>
      <span style={{ display: 'grid', gap: block.detail ? 3 : 0, minWidth: 0 }}>
        <span style={{ color: meta.color, fontSize: 12, fontWeight: 800, lineHeight: 1.45 }}>
          <InlineText text={block.title} schemaGlossary={schemaGlossary} />
        </span>
        {block.detail && (
          <span style={{ color: 'var(--text-secondary)', fontSize: 11, lineHeight: 1.5 }}>
            <InlineText text={block.detail} schemaGlossary={schemaGlossary} />
          </span>
        )}
      </span>
    </div>
  );
};

const InsightBlock = ({ block, schemaGlossary }) => (
  <div style={{
    display: 'flex',
    alignItems: 'baseline',
    gap: 8,
    width: 'min(680px, 100%)',
    fontSize: 12,
    color: 'var(--text-primary)',
    fontFamily: "'Nunito Sans',sans-serif",
    lineHeight: 1.55,
  }}>
    <span style={{
      flex: '0 0 16px',
      textAlign: 'center',
      color: block.color,
      fontSize: 13,
      fontWeight: 800,
      lineHeight: 1,
    }}>
      {block.glyph}
    </span>
    <span style={{ minWidth: 0 }}>
      <span style={{ color: block.color, fontWeight: 800 }}>
        <InlineText text={block.title} schemaGlossary={schemaGlossary} />
      </span>
      {block.detail && (
        <span style={{ color: 'var(--text-secondary)' }}>
          {' \u2014 '}
          <InlineText text={block.detail} schemaGlossary={schemaGlossary} />
        </span>
      )}
    </span>
  </div>
);

const InlineText = ({ text, schemaGlossary }) => {
  const parts = parseInlineParts(text || '');
  return (
    <span>
      {parts.map((part, i) => {
        if (!part.text) return null;
        if (part.type === 'bold') {
          return (
            <strong key={i} style={{ color: 'var(--gold-200)', fontWeight: 700 }}>
              <InlineText text={part.text} schemaGlossary={schemaGlossary} />
            </strong>
          );
        }
        if (part.type === 'code') {
          return <IdentifierChip key={i} text={part.text} meta={classifyIdentifier(part.text, schemaGlossary)} />;
        }
        return <span key={i}>{part.text}</span>;
      })}
    </span>
  );
};

const IdentifierChip = ({ text, meta }) => {
  const [hovered, setHovered] = React.useState(false);
  const style = getIdentifierStyle(meta.kind);
  const label = meta.kind === 'table' ? 'TABLE' : meta.kind === 'field' ? 'FIELD' : '';
  const ariaLabel = label ? `${label}: ${text}` : `Inline code: ${text}`;

  return (
    <span
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      style={{
        position: 'relative',
        display: 'inline-flex',
        verticalAlign: 'baseline',
        maxWidth: '100%',
        margin: '0 2px',
      }}
    >
      <code
        aria-label={ariaLabel}
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 5,
          maxWidth: '100%',
          padding: '1px 6px',
          borderRadius: 2,
          fontFamily: "'JetBrains Mono',monospace",
          fontSize: '0.92em',
          lineHeight: 1.55,
          color: style.color,
          background: style.background,
          border: `1px solid ${style.border}`,
          boxShadow: hovered ? `0 0 10px ${style.glow}` : 'none',
          overflowWrap: 'anywhere',
        }}
      >
        {label && (
          <span style={{
            fontSize: '0.68em',
            fontWeight: 800,
            letterSpacing: '0.08em',
            color: style.labelColor,
          }}>
            {label}
          </span>
        )}
        <span>{text}</span>
      </code>
      {hovered && <IdentifierTooltip meta={meta} text={text} styleConfig={style} />}
    </span>
  );
};

const IdentifierTooltip = ({ meta, text, styleConfig }) => {
  const lines = buildTooltipLines(meta);
  const titleLabel = meta.kind === 'table' ? 'TABLE' : meta.kind === 'field' ? 'FIELD' : '';
  return (
    <span style={{
      position: 'absolute',
      left: '50%',
      bottom: 'calc(100% + 8px)',
      transform: 'translateX(-50%)',
      zIndex: 60,
      minWidth: 220,
      maxWidth: 320,
      padding: '9px 10px',
      borderRadius: 2,
      background: 'var(--bg-void)',
      border: `1px solid ${styleConfig.border}`,
      boxShadow: `0 8px 24px rgba(0,0,0,0.45), 0 0 12px ${styleConfig.glow}`,
      color: 'var(--text-primary)',
      fontFamily: "'Nunito Sans',sans-serif",
      fontSize: 11,
      lineHeight: 1.45,
      whiteSpace: 'normal',
      pointerEvents: 'none',
    }}>
      <span style={{
        display: 'flex',
        alignItems: 'center',
        gap: 7,
        marginBottom: 6,
        color: styleConfig.color,
        fontFamily: "'JetBrains Mono',monospace",
        fontSize: 10,
        fontWeight: 800,
        letterSpacing: '0.08em',
      }}>
        {titleLabel && <span>{titleLabel}</span>}
        <span style={{ color: 'var(--text-primary)', overflowWrap: 'anywhere' }}>{text}</span>
      </span>
      {lines.map((line, index) => (
        <span key={index} style={{ display: 'flex', justifyContent: 'space-between', gap: 12, marginTop: 3 }}>
          <span style={{ color: 'var(--text-disabled)', textTransform: 'uppercase', letterSpacing: '0.08em', fontSize: 9 }}>
            {line.label}
          </span>
          <span style={{
            color: line.color || 'var(--text-secondary)',
            textAlign: 'right',
            fontFamily: line.mono ? "'JetBrains Mono',monospace" : "'Nunito Sans',sans-serif",
            overflowWrap: 'anywhere',
          }}>
            {line.value}
          </span>
        </span>
      ))}
      <span style={{
        position: 'absolute',
        left: '50%',
        bottom: -5,
        width: 8,
        height: 8,
        transform: 'translateX(-50%) rotate(45deg)',
        background: 'var(--bg-void)',
        borderRight: `1px solid ${styleConfig.border}`,
        borderBottom: `1px solid ${styleConfig.border}`,
      }} />
    </span>
  );
};

const CodeBlock = ({ code, language }) => (
  <div style={{
    background: 'var(--bg-void)',
    border: '1px solid rgba(11,196,227,0.26)',
    borderRadius: 2,
    padding: '10px 12px',
    overflowX: 'auto',
    boxShadow: 'inset 0 0 18px rgba(11,196,227,0.03)',
  }}>
    {language && (
      <div style={{
        marginBottom: 6,
        color: 'var(--teal-200)',
        fontSize: 9,
        fontWeight: 800,
        letterSpacing: '0.12em',
        textTransform: 'uppercase',
        fontFamily: "'Nunito Sans',sans-serif",
      }}>
        {language}
      </div>
    )}
    <pre style={{
      margin: 0,
      color: 'var(--teal-100)',
      fontFamily: "'JetBrains Mono',monospace",
      fontSize: 11,
      lineHeight: 1.75,
      whiteSpace: 'pre-wrap',
    }}>
      {code}
    </pre>
  </div>
);

function getIdentifierStyle(kind) {
  if (kind === 'table') {
    return {
      color: 'var(--teal-100)',
      labelColor: 'var(--teal-200)',
      background: 'rgba(11,196,227,0.11)',
      border: 'rgba(11,196,227,0.48)',
      glow: 'rgba(11,196,227,0.22)',
    };
  }
  if (kind === 'field') {
    return {
      color: 'var(--text-primary)',
      labelColor: 'var(--gold-200)',
      background: 'rgba(200,170,110,0.12)',
      border: 'rgba(200,170,110,0.5)',
      glow: 'rgba(200,170,110,0.2)',
    };
  }
  return {
    color: '#D1D5DB',
    labelColor: '#8A8F98',
    background: 'rgba(160,155,140,0.08)',
    border: 'rgba(160,155,140,0.34)',
    glow: 'rgba(160,155,140,0.12)',
  };
}

function parseInlineParts(text) {
  const parts = [];
  const tokenRegex = /(\*\*([^*\n]+?)\*\*|\\?(`+)([^`\n]+?)\\?\3)/g;
  let lastIndex = 0;
  let match;

  while ((match = tokenRegex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push({ type: 'text', text: text.slice(lastIndex, match.index) });
    }

    if (match[2] != null) {
      parts.push({ type: 'bold', text: match[2] });
    } else {
      parts.push({ type: 'code', text: match[4] });
    }

    lastIndex = tokenRegex.lastIndex;
  }

  if (lastIndex < text.length) {
    parts.push({ type: 'text', text: text.slice(lastIndex) });
  }

  return parts;
}

function buildTooltipLines(meta) {
  if (meta.kind === 'table') {
    return [
      { label: 'Schema', value: meta.schema || 'public', mono: true },
      { label: 'Columns', value: String(meta.columnCount ?? 0) },
      { label: 'Rows', value: meta.rowCount == null ? 'unknown' : Number(meta.rowCount).toLocaleString('vi-VN') },
    ];
  }

  if (meta.kind === 'field') {
    const tableText = meta.tables?.length > 1
      ? `${meta.tables.length} tables: ${meta.tables.slice(0, 3).map((t) => t.name).join(', ')}${meta.tables.length > 3 ? ', ...' : ''}`
      : meta.table || 'unknown';
    const type = meta.dataType || 'unknown';
    const flags = [
      meta.isPrimaryKey ? 'PK' : null,
      meta.foreignKey ? `FK -> ${meta.foreignKey.ref_table}.${meta.foreignKey.ref_column}` : null,
      meta.isNullable === false ? 'NOT NULL' : null,
    ].filter(Boolean).join(', ');

    return [
      { label: 'Table', value: tableText, mono: true },
      { label: 'Type', value: type, color: colorForType(type), mono: true },
      { label: 'Key', value: flags || 'none', mono: true },
    ];
  }

  return [
    { label: 'Type', value: 'inline code' },
    { label: 'Schema', value: 'not matched', mono: true },
  ];
}

function classifyIdentifier(text, schemaGlossary) {
  const value = normalizeIdentifier(text);
  if (!value || !schemaGlossary) return { kind: 'code' };

  const qualified = classifyQualifiedIdentifier(value, schemaGlossary);
  if (qualified) return qualified;

  const table = schemaGlossary.tablesByName.get(value) || schemaGlossary.tablesByLower.get(value.toLowerCase());
  if (table) {
    return {
      kind: 'table',
      name: table.name,
      schema: table.schema || schemaGlossary.schemaName,
      columnCount: table.columns?.length || 0,
      rowCount: table.row_count,
    };
  }

  const columns = schemaGlossary.columnsByName.get(value) || schemaGlossary.columnsByLower.get(value.toLowerCase());
  if (columns?.length) {
    const first = columns[0];
    return {
      kind: 'field',
      name: first.column.name,
      table: first.table.name,
      tables: columns.map((item) => item.table),
      dataType: first.column.data_type,
      isNullable: first.column.is_nullable,
      isPrimaryKey: first.column.is_primary_key,
      defaultValue: first.column.default,
      foreignKey: first.foreignKey,
    };
  }

  return { kind: 'code' };
}

function classifyQualifiedIdentifier(value, schemaGlossary) {
  const parts = value.split('.').map(normalizeIdentifier).filter(Boolean);
  if (parts.length < 2) return null;

  const tableColumn = parts.length >= 3
    ? { schemaName: parts[parts.length - 3], tableName: parts[parts.length - 2], columnName: parts[parts.length - 1] }
    : { schemaName: null, tableName: parts[0], columnName: parts[1] };

  const table = schemaGlossary.tablesByName.get(tableColumn.tableName)
    || schemaGlossary.tablesByLower.get(tableColumn.tableName.toLowerCase());
  const column = table?.columns?.find((col) =>
    col.name === tableColumn.columnName || col.name.toLowerCase() === tableColumn.columnName.toLowerCase()
  );

  if (table && column) {
    const foreignKey = table.foreign_keys?.find((fk) => fk.column === column.name);
    return {
      kind: 'field',
      name: column.name,
      table: table.name,
      tables: [table],
      dataType: column.data_type,
      isNullable: column.is_nullable,
      isPrimaryKey: column.is_primary_key,
      defaultValue: column.default,
      foreignKey,
    };
  }

  const schemaTableName = parts.length === 2 && parts[0].toLowerCase() === schemaGlossary.schemaName.toLowerCase()
    ? parts[1]
    : null;
  if (schemaTableName) {
    const schemaTable = schemaGlossary.tablesByName.get(schemaTableName)
      || schemaGlossary.tablesByLower.get(schemaTableName.toLowerCase());
    if (schemaTable) {
      return {
        kind: 'table',
        name: schemaTable.name,
        schema: schemaTable.schema || schemaGlossary.schemaName,
        columnCount: schemaTable.columns?.length || 0,
        rowCount: schemaTable.row_count,
      };
    }
  }

  return null;
}

function normalizeIdentifier(value = '') {
  return String(value)
    .trim()
    .replace(/^["'`]+|["'`]+$/g, '')
    .trim();
}

function buildSchemaGlossary(schema) {
  if (!schema?.tables?.length) return null;

  const schemaName = schema.schema || schema.schema_name || 'public';
  const tablesByName = new Map();
  const tablesByLower = new Map();
  const columnsByName = new Map();
  const columnsByLower = new Map();

  const addColumn = (map, key, entry) => {
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(entry);
  };

  schema.tables.forEach((table) => {
    tablesByName.set(table.name, table);
    tablesByLower.set(table.name.toLowerCase(), table);

    (table.columns || []).forEach((column) => {
      const foreignKey = table.foreign_keys?.find((fk) => fk.column === column.name);
      const entry = { table, column, foreignKey };
      addColumn(columnsByName, column.name, entry);
      addColumn(columnsByLower, column.name.toLowerCase(), entry);
    });
  });

  return { schemaName, tablesByName, tablesByLower, columnsByName, columnsByLower };
}

const MarkdownTable = ({ headers, rows, schemaGlossary }) => (
  <div style={{
    maxWidth: '100%',
    overflowX: 'auto',
    border: '1px solid rgba(120,90,40,0.45)',
    borderRadius: 2,
    background: 'var(--bg-deep)',
  }}>
    <table style={{
      width: '100%',
      minWidth: Math.max(360, headers.length * 140),
      borderCollapse: 'collapse',
      fontFamily: "'JetBrains Mono',monospace",
      fontSize: 11,
      lineHeight: 1.5,
      color: 'var(--text-primary)',
    }}>
      <thead>
        <tr>
          {headers.map((header, index) => (
            <th key={index} style={{
              padding: '7px 10px',
              textAlign: 'left',
              color: 'var(--gold-200)',
              background: 'rgba(200,170,110,0.08)',
              borderBottom: '1px solid rgba(120,90,40,0.55)',
              borderRight: index < headers.length - 1 ? '1px solid rgba(120,90,40,0.25)' : 'none',
              whiteSpace: 'nowrap',
            }}>
              <InlineText text={header} schemaGlossary={schemaGlossary} />
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, rowIndex) => (
          <tr key={rowIndex} style={{ background: rowIndex % 2 ? 'rgba(240,230,211,0.02)' : 'transparent' }}>
            {headers.map((_, cellIndex) => (
              <td key={cellIndex} style={{
                padding: '7px 10px',
                borderTop: rowIndex === 0 ? 'none' : '1px solid rgba(120,90,40,0.18)',
                borderRight: cellIndex < headers.length - 1 ? '1px solid rgba(120,90,40,0.16)' : 'none',
                verticalAlign: 'top',
                whiteSpace: 'nowrap',
              }}>
                <InlineText text={row[cellIndex] ?? ''} schemaGlossary={schemaGlossary} />
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

function parseMarkdownBlocks(text) {
  const lines = text.replace(/\r\n/g, '\n').split('\n');
  const blocks = [];
  let paragraph = [];

  const flushParagraph = () => {
    const value = paragraph.join('\n').trim();
    if (value) blocks.push({ type: 'text', text: value });
    paragraph = [];
  };

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    const next = lines[i + 1];
    const chartFence = line.match(/^\s*```chart(?:\s+([\s\S]*?))?\s*$/i);
    const fence = line.match(/^\s*```([A-Za-z0-9_-]+)?\s*$/);

    if (chartFence) {
      flushParagraph();
      const body = [];
      let closed = false;
      const inlineBody = (chartFence[1] || '').trim();

      if (inlineBody) {
        if (/```\s*$/.test(inlineBody)) {
          body.push(inlineBody.replace(/\s*```\s*$/, ''));
          closed = true;
        } else {
          body.push(inlineBody);
        }
      }

      if (!closed) {
        i += 1;
        while (i < lines.length) {
          if (/^\s*```\s*$/.test(lines[i])) {
            closed = true;
            break;
          }
          body.push(lines[i]);
          i += 1;
        }
      }

      const raw = body.join('\n').trim();
      const spec = safeParseChartSpec(raw);

      if (spec) {
        blocks.push({ type: 'chart', spec, raw, pending: false });
        continue;
      }

      if (!closed) {
        const loose = extractFirstJsonObject(raw);
        const looseSpec = loose ? safeParseChartSpec(loose.jsonText) : null;
        if (looseSpec) {
          blocks.push({ type: 'chart', spec: looseSpec, raw: loose.jsonText, pending: false });
          appendParsedBlocks(blocks, loose.tail);
          continue;
        }
      }

      blocks.push({ type: 'chart', spec: null, raw, pending: !closed });
      continue;
    }

    if (fence) {
      flushParagraph();
      const codeLines = [];
      i += 1;
      while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) {
        codeLines.push(lines[i]);
        i += 1;
      }
      blocks.push({ type: 'code', language: fence[1] || '', code: codeLines.join('\n') });
      continue;
    }

    const callout = parseCalloutLine(line);

    if (callout) {
      flushParagraph();
      const detailLines = callout.detail ? [callout.detail] : [];
      while (i + 1 < lines.length) {
        const candidate = lines[i + 1];
        if (!candidate.trim() || isBlockBoundary(candidate, lines[i + 2])) break;
        detailLines.push(candidate.trim());
        i += 1;
      }
      callout.detail = detailLines.join(' ').trim();
      blocks.push(callout);
      continue;
    }

    const insight = parseInsightLine(line);

    if (insight) {
      flushParagraph();
      blocks.push(insight);
      continue;
    }

    if (looksLikeTableHeader(line, next)) {
      flushParagraph();
      const headers = parseTableRow(line);
      i += 2; // skip header and separator
      const rows = [];
      while (i < lines.length && isTableRow(lines[i])) {
        const row = parseTableRow(lines[i]);
        rows.push(padRow(row, headers.length));
        i += 1;
      }
      i -= 1;
      blocks.push({ type: 'table', headers, rows });
      continue;
    }

    const heading = line.match(/^\s{0,3}#{1,6}\s+(.+?)\s*$/);
    if (heading) {
      flushParagraph();
      blocks.push({ type: 'heading', text: heading[1] });
      continue;
    }

    if (!line.trim()) {
      flushParagraph();
      continue;
    }

    paragraph.push(line);
  }

  flushParagraph();
  return blocks;
}

const VALID_CHART_TYPES = new Set(['bar', 'hbar', 'line']);
const VALID_CHART_FORMATS = new Set(['number', 'percent', 'currency_vnd', 'currency_vnd_b', 'rating']);
const VALID_CHART_COLORS = new Set(['gold', 'teal', 'red']);

function appendParsedBlocks(blocks, text) {
  const tail = String(text || '').trim();
  if (!tail) return;
  blocks.push(...parseMarkdownBlocks(tail));
}

function safeParseChartSpec(raw) {
  if (!raw) return null;
  try {
    const obj = JSON.parse(raw);
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return null;
    if (!VALID_CHART_TYPES.has(obj.type)) return null;
    if (!Array.isArray(obj.data) || obj.data.length < 2 || obj.data.length > 24) return null;

    const title = String(obj.title || '').trim().slice(0, 60);
    if (!title) return null;

    const data = obj.data.map((point) => {
      const label = String(point?.label ?? '').trim().slice(0, 24);
      const value = Number(point?.value);
      if (!label || !Number.isFinite(value)) return null;
      return {
        label,
        value,
        highlight: Boolean(point?.highlight),
      };
    });

    if (data.some((point) => point == null)) return null;

    const valueFormat = VALID_CHART_FORMATS.has(obj.value_format) ? obj.value_format : 'number';
    const color = VALID_CHART_COLORS.has(obj.color) ? obj.color : 'gold';
    const yLabel = obj.y_label == null ? null : String(obj.y_label).trim().slice(0, 16) || null;

    return {
      title,
      type: obj.type,
      data,
      value_format: valueFormat,
      color,
      y_label: yLabel,
    };
  } catch {
    return null;
  }
}

function extractFirstJsonObject(raw = '') {
  const start = raw.indexOf('{');
  if (start < 0) return null;

  let depth = 0;
  let inString = false;
  let escaped = false;

  for (let index = start; index < raw.length; index += 1) {
    const char = raw[index];

    if (inString) {
      if (escaped) {
        escaped = false;
      } else if (char === '\\') {
        escaped = true;
      } else if (char === '"') {
        inString = false;
      }
      continue;
    }

    if (char === '"') {
      inString = true;
      continue;
    }
    if (char === '{') {
      depth += 1;
      continue;
    }
    if (char === '}') {
      depth -= 1;
      if (depth === 0) {
        const jsonText = raw.slice(start, index + 1).trim();
        const tail = raw
          .slice(index + 1)
          .replace(/^\s*```\s*/, '')
          .trim();
        return { jsonText, tail };
      }
    }
  }

  return null;
}

const INSIGHT_ICON_KIND = [
  { glyph: '\u26A0\uFE0F', display: '\u26A0', kind: 'warning', color: 'var(--gold-300)' },
  { glyph: '\u26A0', display: '\u26A0', kind: 'warning', color: 'var(--gold-300)' },
  { glyph: '\uD83D\uDCC5', display: '\uD83D\uDCC5', kind: 'time', color: 'var(--teal-200)' },
  { glyph: '\u2191', display: '\u2191', kind: 'trend-up', color: 'var(--color-success)' },
  { glyph: '\u2193', display: '\u2193', kind: 'trend-down', color: 'var(--color-error)' },
  { glyph: '\u2198', display: '\u2198', kind: 'trend-down-mild', color: 'var(--gold-300)' },
  { glyph: '\u2192', display: '\u2192', kind: 'trend-flat', color: 'var(--gold-200)' },
];

function parseInsightLine(line = '') {
  const normalized = line
    .trim()
    .replace(/^>\s*/, '')
    .replace(/^(?:[-*â€¢\u2022\u2013\u2014]\s*)+/, '')
    .trim();

  for (const meta of INSIGHT_ICON_KIND) {
    if (normalized.startsWith(meta.glyph)) {
      const rest = normalized.slice(meta.glyph.length).trim();
      if (!rest) return null;
      const { title, detail } = splitCalloutTextV2(rest);
      return {
        type: 'insight',
        glyph: meta.display,
        kind: meta.kind,
        color: meta.color,
        title,
        detail,
      };
    }
  }

  return null;
}

function parseCalloutLine(line = '') {
  const normalized = line
    .trim()
    .replace(/^>\s*/, '')
    .replace(/^(?:[-*•\u2022\u2013\u2014]\s*)+/, '')
    .trim();
  const match = normalized.match(
    /^(?:\*\*|__)?`?\\?\[\s*(warning|warn|info|note|error|danger|success|ok)\s*\]\\?`?(?:\*\*|__)?\s*(?::|\u2014|\u2013|-)?\s*(.+?)\s*$/i
  ) || normalized.match(
    /^(?:\*\*|__)?`(warning|warn|info|note|error|danger|success|ok)`(?:\*\*|__)?\s*(?::|\u2014|\u2013|-)?\s*(.+?)\s*$/i
  ) || normalized.match(
    /^(?:\*\*|__)?`?severity`?(?:\*\*|__)?\s*:\s*`?(warning|warn|info|note|error|danger|success|ok)`?\s*(?::|\u2014|\u2013|-)?\s*(.+?)\s*$/i
  );
  if (!match) return null;

  const kind = normalizeCalloutKind(match[1]);
  const { title, detail } = splitCalloutTextV2(cleanCalloutText(match[2]));
  return { type: 'callout', kind, title, detail };
}

function normalizeCalloutKind(kind = '') {
  const value = kind.toLowerCase();
  if (value === 'warn') return 'warning';
  if (value === 'note') return 'info';
  if (value === 'danger') return 'error';
  if (value === 'ok') return 'success';
  return value;
}

function splitCalloutText(value = '') {
  const text = value.trim();
  const separators = [' — ', ' – ', ' -- ', ' - '];
  const separator = separators.find((s) => text.includes(s));
  if (!separator) return { title: text, detail: '' };
  const [title, ...rest] = text.split(separator);
  return {
    title: title.trim(),
    detail: rest.join(separator).trim(),
  };
}

function splitCalloutTextV2(value = '') {
  const text = value.trim();
  const match = text.match(/^([\s\S]*?)(?:\s+(?:\u2014|\u2013|--|-)\s+)([\s\S]+)$/)
    || text.match(/^([\s\S]*?)\s*:\s+([\s\S]+)$/);
  if (!match) return { title: stripOuterEmphasis(text), detail: '' };
  return {
    title: stripOuterEmphasis(match[1].trim()),
    detail: stripOuterEmphasis(match[2].trim()),
  };
}

function cleanCalloutText(value = '') {
  return value
    .trim()
    .replace(/^(\*\*|__)([\s\S]+?)\1(?=\s+(?:\u2014|\u2013|--|-)\s+)/, '$2')
    .replace(/(\*\*|__)(?=\s*:)/g, '')
    .replace(/(\*\*|__)(?=\s+(?:\u2014|\u2013|--|-)\s+)/g, '')
    .replace(/^(\*\*|__)([\s\S]+?)\1$/, '$2')
    .trim();
}

function stripOuterEmphasis(value = '') {
  return value
    .trim()
    .replace(/^(\*\*|__)([\s\S]+?)\1$/, '$2')
    .replace(/^(\*\*|__)+/, '')
    .replace(/(\*\*|__)+$/, '')
    .trim();
}

function isBlockBoundary(line = '', next = '') {
  return Boolean(
    parseCalloutLine(line)
    || parseInsightLine(line)
    || line.match(/^\s*```/)
    || looksLikeTableHeader(line, next)
    || line.match(/^\s{0,3}#{1,6}\s+(.+?)\s*$/)
  );
}

function calloutMeta(kind) {
  const map = {
    warning: {
      icon: '!',
      color: 'var(--gold-300)',
      bg: 'rgba(200,155,60,0.075)',
      border: 'rgba(200,155,60,0.42)',
      iconBg: 'rgba(200,155,60,0.12)',
    },
    info: {
      icon: 'i',
      color: 'var(--teal-200)',
      bg: 'rgba(11,196,227,0.075)',
      border: 'rgba(11,196,227,0.42)',
      iconBg: 'rgba(11,196,227,0.12)',
    },
    error: {
      icon: 'x',
      color: 'var(--color-error)',
      bg: 'rgba(200,47,49,0.075)',
      border: 'rgba(200,47,49,0.42)',
      iconBg: 'rgba(200,47,49,0.12)',
    },
    success: {
      icon: '+',
      color: 'var(--color-success)',
      bg: 'rgba(10,206,132,0.075)',
      border: 'rgba(10,206,132,0.42)',
      iconBg: 'rgba(10,206,132,0.12)',
    },
  };
  return map[kind] || map.info;
}

function looksLikeTableHeader(line, next) {
  return isTableRow(line) && isTableSeparator(next) && parseTableRow(line).length >= 2;
}

function isTableRow(line = '') {
  const trimmed = line.trim();
  return trimmed.includes('|') && trimmed.replace(/\|/g, '').trim().length > 0;
}

function isTableSeparator(line = '') {
  if (!isTableRow(line)) return false;
  const cells = parseTableRow(line);
  return cells.length >= 2 && cells.every((cell) => /^:?-{3,}:?$/.test(cell.replace(/\s+/g, '')));
}

function parseTableRow(line = '') {
  let trimmed = line.trim();
  if (trimmed.startsWith('|')) trimmed = trimmed.slice(1);
  if (trimmed.endsWith('|')) trimmed = trimmed.slice(0, -1);
  return trimmed.split('|').map((cell) => cell.trim());
}

function padRow(row, length) {
  const padded = row.slice(0, length);
  while (padded.length < length) padded.push('');
  return padded;
}

export const ToolStep = ({ step }) => (
  <div style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '3px 0' }}>
    <span style={{ color: step.status === 'done' ? 'var(--color-success)' : step.status === 'error' ? 'var(--color-error)' : 'var(--gold-300)', fontSize: 10 }}>
      {step.status === 'done' ? '✓' : step.status === 'error' ? '✕' : '○'}
    </span>
    <span style={{ fontFamily: "'JetBrains Mono',monospace", fontSize: 10, color: 'var(--teal-200)' }}>{step.name}()</span>
    {step.detail && <span style={{ fontSize: 10, color: 'var(--text-disabled)' }}>— {step.detail}</span>}
  </div>
);
