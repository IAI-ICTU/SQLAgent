import React from 'react';
import { useTranslation } from 'react-i18next';
import { LabelCaps } from '../Components';
import { HelpTopicLink } from './HelpTopicLink';

export function HelpSidebar({ sections, activeId, onPick }) {
  const { t } = useTranslation();
  return (
    <nav style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <LabelCaps style={{ padding: '4px 10px', color: 'var(--gold-400)', fontSize: 10 }}>
        {t('help.topicsLabel')}
      </LabelCaps>
      {sections.map((section) => (
        <HelpTopicLink
          key={section.id}
          section={section}
          active={section.id === activeId}
          onPick={onPick}
        />
      ))}
    </nav>
  );
}
