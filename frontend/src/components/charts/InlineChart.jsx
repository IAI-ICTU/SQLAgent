import React from 'react';
import { useTranslation } from 'react-i18next';

const COLOR = {
  gold: { bar: 'var(--gold-300)', stroke: 'var(--gold-400)', text: 'var(--gold-200)' },
  teal: { bar: 'var(--teal-200)', stroke: 'var(--teal-300)', text: 'var(--teal-100)' },
  red: { bar: 'var(--color-error)', stroke: '#6B1A1A', text: 'var(--text-primary)' },
};

const HIGHLIGHT_COLOR = 'var(--color-error)';
const FONT = "'Nunito Sans',sans-serif";
const MONO_FONT = "'JetBrains Mono',monospace";

function formatValue(value, format = 'number', locale = 'vi-VN', t = (key) => key) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '';

  switch (format) {
    case 'percent':
      return new Intl.NumberFormat(locale, {
        minimumFractionDigits: 1,
        maximumFractionDigits: 1,
      }).format(n) + '%';
    case 'currency_vnd':
      return t('charts.currencyVnd', {
        value: Math.round(n).toLocaleString(locale),
      });
    case 'currency_vnd_b':
      return t('charts.currencyVndB', {
        value: new Intl.NumberFormat(locale, {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        }).format(n),
      });
    case 'rating':
      return new Intl.NumberFormat(locale, {
        minimumFractionDigits: 1,
        maximumFractionDigits: 1,
      }).format(n);
    default:
      return Number.isInteger(n)
        ? new Intl.NumberFormat(locale, { maximumFractionDigits: 0 }).format(n)
        : new Intl.NumberFormat(locale, {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        }).format(n);
  }
}

function shortLabel(value, max = 10) {
  const text = String(value ?? '').trim();
  if (text.length <= max) return text;
  return `${text.slice(0, Math.max(1, max - 1))}...`;
}

function getBarRange(data) {
  const values = data.map((point) => Number(point.value));
  const min = Math.min(0, ...values);
  const max = Math.max(0, ...values);
  const span = max - min || 1;
  return { min, max, span };
}

function getLineRange(data) {
  const values = data.map((point) => Number(point.value));
  let min = Math.min(...values);
  let max = Math.max(...values);

  if (min === max) {
    min -= 1;
    max += 1;
  } else {
    const pad = (max - min) * 0.08;
    min -= pad;
    max += pad;
  }

  return { min, max, span: max - min || 1 };
}

function pointStyle(point, palette, hasHighlight) {
  if (point.highlight) {
    return { fill: HIGHLIGHT_COLOR, stroke: '#6B1A1A', opacity: 1 };
  }
  return {
    fill: palette.bar,
    stroke: palette.stroke,
    opacity: hasHighlight ? 0.55 : 1,
  };
}

function AxisLabel({ x, y, children, anchor = 'middle', transform }) {
  return (
    <text
      x={x}
      y={y}
      textAnchor={anchor}
      transform={transform}
      fill="var(--text-disabled)"
      fontFamily={FONT}
      fontSize="10"
      fontWeight="700"
    >
      {children}
    </text>
  );
}

function ValueLabel({ x, y, children, anchor = 'middle', color = 'var(--text-secondary)' }) {
  return (
    <text
      x={x}
      y={y}
      textAnchor={anchor}
      fill={color}
      fontFamily={MONO_FONT}
      fontSize="9"
      fontWeight="700"
    >
      {children}
    </text>
  );
}

function UnitLabel({ x, y, children, anchor = 'start', color = 'var(--text-secondary)' }) {
  return (
    <text
      x={x}
      y={y}
      textAnchor={anchor}
      fill={color}
      fontFamily={FONT}
      fontSize="9"
      fontWeight="800"
    >
      {children}
    </text>
  );
}

function VerticalBars({ spec, palette, hasHighlight, locale, t }) {
  const data = spec.data;
  const width = Math.max(320, data.length * 44 + 52);
  const height = 178;
  const hasUnitLabel = Boolean(spec.y_label);
  const top = hasUnitLabel ? 36 : 24;
  const bottom = 40;
  const left = 26;
  const right = 14;
  const plotHeight = height - top - bottom;
  const plotWidth = width - left - right;
  const slot = plotWidth / data.length;
  const barWidth = Math.min(28, Math.max(10, slot * 0.56));
  const { min, max, span } = getBarRange(data);
  const zeroY = top + ((max - 0) / span) * plotHeight;
  const labelMax = data.length > 12 ? 5 : 9;

  return (
    <svg width="100%" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={spec.title}>
      <line x1={left} x2={width - right} y1={zeroY} y2={zeroY} stroke="rgba(120,90,40,0.42)" />
      {hasUnitLabel && (
        <UnitLabel x={left} y={14} anchor="start" color={palette.text}>
          {spec.y_label}
        </UnitLabel>
      )}
      {data.map((point, index) => {
        const value = Number(point.value);
        const barHeight = Math.max(1, Math.abs(value) / span * plotHeight);
        const x = left + slot * index + (slot - barWidth) / 2;
        const y = value >= 0 ? zeroY - barHeight : zeroY;
        const style = pointStyle(point, palette, hasHighlight);
        const minValueY = hasUnitLabel ? 27 : 14;
        const valueY = value >= 0 ? Math.max(minValueY, y - 7) : Math.min(height - 28, y + barHeight + 12);

        return (
          <g key={`${point.label}-${index}`}>
            <rect
              x={x}
              y={y}
              width={barWidth}
              height={barHeight}
              rx="2"
              fill={style.fill}
              stroke={style.stroke}
              opacity={style.opacity}
            >
              <title>{`${point.label}: ${formatValue(value, spec.value_format, locale, t)}`}</title>
            </rect>
            <ValueLabel x={x + barWidth / 2} y={valueY} color={point.highlight ? HIGHLIGHT_COLOR : 'var(--text-secondary)'}>
              {formatValue(value, spec.value_format, locale, t)}
            </ValueLabel>
            <AxisLabel x={x + barWidth / 2} y={height - 17}>
              {shortLabel(point.label, labelMax)}
            </AxisLabel>
          </g>
        );
      })}
    </svg>
  );
}

function HorizontalBars({ spec, palette, hasHighlight, locale, t }) {
  const data = spec.data;
  const width = 520;
  const rowHeight = 30;
  const top = 14;
  const height = Math.max(96, top * 2 + data.length * rowHeight);
  const labelWidth = 112;
  const valueWidth = 70;
  const left = labelWidth;
  const right = valueWidth;
  const plotWidth = width - left - right;
  const { min, max, span } = getBarRange(data);
  const zeroX = left + ((0 - min) / span) * plotWidth;
  const labelMax = data.length > 8 ? 13 : 16;

  return (
    <svg width="100%" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={spec.title}>
      <line x1={zeroX} x2={zeroX} y1={8} y2={height - 8} stroke="rgba(120,90,40,0.38)" />
      {data.map((point, index) => {
        const value = Number(point.value);
        const y = top + index * rowHeight;
        const barY = y + 7;
        const endX = left + ((value - min) / span) * plotWidth;
        const x = Math.min(zeroX, endX);
        const barWidth = Math.max(1, Math.abs(endX - zeroX));
        const style = pointStyle(point, palette, hasHighlight);

        return (
          <g key={`${point.label}-${index}`}>
            <AxisLabel x={labelWidth - 10} y={y + 18} anchor="end">
              {shortLabel(point.label, labelMax)}
            </AxisLabel>
            <rect
              x={x}
              y={barY}
              width={barWidth}
              height="12"
              rx="2"
              fill={style.fill}
              stroke={style.stroke}
              opacity={style.opacity}
            >
              <title>{`${point.label}: ${formatValue(value, spec.value_format, locale, t)}`}</title>
            </rect>
            <ValueLabel x={width - 4} y={y + 18} anchor="end" color={point.highlight ? HIGHLIGHT_COLOR : 'var(--text-secondary)'}>
              {formatValue(value, spec.value_format, locale, t)}
            </ValueLabel>
          </g>
        );
      })}
    </svg>
  );
}

function LineChart({ spec, palette, locale, t }) {
  const data = spec.data;
  const width = Math.max(320, data.length * 42 + 54);
  const height = 178;
  const hasUnitLabel = Boolean(spec.y_label);
  const top = hasUnitLabel ? 36 : 24;
  const bottom = 44;
  const left = 32;
  const right = 18;
  const plotHeight = height - top - bottom;
  const plotWidth = width - left - right;
  const { min, max, span } = getLineRange(data);
  const labelMax = data.length > 12 ? 5 : 8;
  const rotateLabels = data.some((point) => String(point.label).length > 5) || data.length > 8;

  const points = data.map((point, index) => {
    const x = left + (data.length === 1 ? 0 : (plotWidth / (data.length - 1)) * index);
    const y = top + ((max - Number(point.value)) / span) * plotHeight;
    return { ...point, x, y };
  });

  return (
    <svg width="100%" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={spec.title}>
      <line x1={left} x2={width - right} y1={top + plotHeight} y2={top + plotHeight} stroke="rgba(120,90,40,0.42)" />
      <line x1={left} x2={left} y1={top} y2={top + plotHeight} stroke="rgba(120,90,40,0.26)" />
      {hasUnitLabel && (
        <UnitLabel x={left} y={14} anchor="start" color={palette.text}>
          {spec.y_label}
        </UnitLabel>
      )}
      <polyline
        fill="none"
        stroke={palette.bar}
        strokeWidth="2"
        strokeLinejoin="round"
        strokeLinecap="round"
        points={points.map((point) => `${point.x},${point.y}`).join(' ')}
      />
      {points.map((point, index) => {
        const labelY = height - 18;
        const labelTransform = rotateLabels
          ? `rotate(-25 ${point.x} ${labelY})`
          : undefined;
        return (
          <g key={`${point.label}-${index}`}>
            <circle cx={point.x} cy={point.y} r="3.5" fill="var(--bg-deep)" stroke={palette.bar} strokeWidth="2">
              <title>{`${point.label}: ${formatValue(point.value, spec.value_format, locale, t)}`}</title>
            </circle>
            <ValueLabel x={point.x} y={Math.max(hasUnitLabel ? 27 : 14, point.y - 7)} color="var(--text-secondary)">
              {formatValue(point.value, spec.value_format, locale, t)}
            </ValueLabel>
            <AxisLabel
              x={point.x}
              y={labelY}
              anchor={rotateLabels ? 'end' : 'middle'}
              transform={labelTransform}
            >
              {shortLabel(point.label, labelMax)}
            </AxisLabel>
          </g>
        );
      })}
    </svg>
  );
}

export function InlineChart({ spec }) {
  const { t, i18n } = useTranslation();
  if (!spec || !Array.isArray(spec.data) || spec.data.length === 0) return null;

  const locale = i18n.language?.startsWith('vi') ? 'vi-VN' : 'en-US';
  const palette = COLOR[spec.color] || COLOR.gold;
  const hasHighlight = spec.data.some((point) => point.highlight);

  return (
    <figure style={{
      margin: '8px 0',
      background: 'var(--bg-deep)',
      border: '1px solid rgba(120,90,40,0.4)',
      borderRadius: 2,
      padding: '14px 18px',
      width: 'min(560px, 100%)',
      boxSizing: 'border-box',
    }}>
      <figcaption style={{
        fontFamily: FONT,
        fontSize: 10,
        fontWeight: 800,
        letterSpacing: 0,
        textTransform: 'uppercase',
        color: 'var(--gold-400)',
        marginBottom: 12,
      }}>
        {t('charts.caption')} - {spec.title}
      </figcaption>
      {spec.type === 'bar' && (
        <VerticalBars spec={spec} palette={palette} hasHighlight={hasHighlight} locale={locale} t={t} />
      )}
      {spec.type === 'hbar' && (
        <HorizontalBars spec={spec} palette={palette} hasHighlight={hasHighlight} locale={locale} t={t} />
      )}
      {spec.type === 'line' && (
        <LineChart spec={spec} palette={palette} locale={locale} t={t} />
      )}
    </figure>
  );
}
