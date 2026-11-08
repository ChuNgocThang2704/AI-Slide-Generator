import { ArrowDownRight, ArrowUpRight } from 'lucide-react';

// Percentage change against the previous period, green when it rose and red when it fell.
export default function GrowthBadge({ growth = 0 }) {
  const isPositive = growth >= 0;
  return (
    <span className={`growth-badge ${isPositive ? 'positive' : 'negative'}`}>
      {isPositive ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}
      {Math.abs(growth)}%
    </span>
  );
}
