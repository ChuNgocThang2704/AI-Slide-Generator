import LanguageSwitcher from './LanguageSwitcher';
import ThemeSwitcher from './ThemeSwitcher';

export default function InterfaceSwitchers({ floating = false, children }) {
  return (
    <div className={`interface-switchers${floating ? ' interface-switchers-floating' : ''}`}>
      <LanguageSwitcher />
      <ThemeSwitcher />
      {children}
    </div>
  );
}
