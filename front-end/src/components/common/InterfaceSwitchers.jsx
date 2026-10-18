import LanguageSwitcher from './LanguageSwitcher';
import ThemeSwitcher from './ThemeSwitcher';

export default function InterfaceSwitchers({ floating = false }) {
  return (
    <div className={`interface-switchers${floating ? ' interface-switchers-floating' : ''}`}>
      <LanguageSwitcher />
      <ThemeSwitcher />
    </div>
  );
}
