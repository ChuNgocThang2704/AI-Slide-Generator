import { Lock } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useI18n } from '../../i18n/I18nContext';

/**
 * A control the user's plan does not include: drawn with the same look (`className`), dimmed, with a lock
 * icon; resting the pointer on it (or focusing it) shows `reason`, and a click opens the plans page.
 * `block` keeps a full-width control full width; `below` puts the reason under it (for controls at the top of a page).
 */
export default function PlanLocked({ className = '', reason, block = false, below = false, iconSize = 15, children }) {
  const navigate = useNavigate();
  const { tr } = useI18n();
  const text = tr(reason);
  const open = () => navigate('/pricing');
  return (
    <span
      className={`plan-locked${block ? ' plan-locked--block' : ''}${below ? ' plan-locked--below' : ''}`}
      data-lock-reason={text}
      role="button"
      tabIndex={0}
      aria-label={text}
      onClick={open}
      onKeyDown={(event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          open();
        }
      }}
    >
      <span className={`${className} plan-locked-body`} aria-hidden="true">
        <Lock size={iconSize} />
        {children}
      </span>
    </span>
  );
}
