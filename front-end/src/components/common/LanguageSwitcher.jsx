import { Languages } from 'lucide-react';
import { useI18n } from '../../i18n/I18nContext';
import './LanguageSwitcher.css';

export default function LanguageSwitcher({ floating = false }) {
  const { language, toggleLanguage, tr } = useI18n();
  const label = language === 'vi' ? tr('Chuyển sang tiếng Anh') : tr('Chuyển sang tiếng Việt');

  return (
    <button
      type="button"
      className={`language-switcher${floating ? ' language-switcher-floating' : ''}`}
      onClick={toggleLanguage}
      aria-label={label}
      title={label}
    >
      <Languages size={17} aria-hidden="true" />
      <span>{language.toUpperCase()}</span>
    </button>
  );
}
