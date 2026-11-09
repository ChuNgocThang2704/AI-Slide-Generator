import { ArrowDownRight, ArrowUpRight, Sparkles } from 'lucide-react';
import { useI18n } from '../../i18n/I18nContext';

// Percentage change against the previous period, green when it rose and red when it fell.
// The service sends no growth when the previous period was zero: then the figure is new
// if there is something this period, and there is nothing to compare otherwise.
export default function GrowthBadge({ growth, current }) {
  const { tr } = useI18n();
  if (growth == null) {
    return Number(current) > 0
      ? <span className="growth-badge positive"><Sparkles size={12} /> {tr('Mới')}</span>
      : <span className="growth-badge flat">—</span>;
  }
  const isPositive = growth >= 0;
  return (
    <span className={`growth-badge ${isPositive ? 'positive' : 'negative'}`}>
      {isPositive ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}
      {Math.abs(growth)}%
    </span>
  );
}
