import { Moon, Sun } from 'lucide-react';
import { useI18n } from '../../i18n/I18nContext';
import { useTheme } from '../../theme/ThemeContext';

export default function ThemeSwitcher() {
  const { theme, toggleTheme } = useTheme();
  const { tr } = useI18n();
  const label = theme === 'dark' ? tr('Chuyển sang giao diện sáng') : tr('Chuyển sang giao diện tối');
  const Icon = theme === 'dark' ? Sun : Moon;

  return (
    <button
      type="button"
      className={`theme-switcher theme-switcher-${theme}`}
      onClick={toggleTheme}
      aria-label={label}
      title={label}
    >
      <Icon size={17} aria-hidden="true" />
    </button>
  );
}
