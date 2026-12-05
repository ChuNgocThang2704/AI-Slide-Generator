import { useEffect, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import {
  ArrowDownRight, ArrowUpRight, CalendarCheck, CheckCircle2, Clock3, Flame, Hourglass, Layers, Loader2,
  Presentation, RefreshCw, Sparkles, XCircle,
} from 'lucide-react';
import { statisticService } from '../../services/statisticService';
import { useI18n } from '../../i18n/I18nContext';
import { useTheme } from '../../theme/themeContext';

// Các khoảng xem nhanh (số ngày gần nhất).
const RANGES = [7, 30, 90];

// Kiểu bài là danh tính (màu phân loại cố định theo thứ tự), "chưa phân loại" luôn là xám trung tính.
const MODES = [
  { key: 'lecture', label: 'Bài giảng', light: '#2a78d6', dark: '#3987e5' },
  { key: 'presentation', label: 'Thuyết trình', light: '#eb6834', dark: '#d95926' },
  { key: 'unknown', label: 'Chưa phân loại', light: '#9aa1b1', dark: '#6b7183' },
];
// Trạng thái dùng bảng màu trạng thái riêng, luôn đi kèm icon và nhãn.
const STATUSES = [
  { key: 'done', label: 'Hoàn thành', color: '#0ca30c', Icon: CheckCircle2 },
  { key: 'processing', label: 'Đang xử lý', color: '#fab219', Icon: Hourglass },
  { key: 'failed', label: 'Lỗi', color: '#d03b3b', Icon: XCircle },
];

// Ngày theo giờ máy người dùng, dạng yyyy-MM-dd (toISOString thuần sẽ lệch ngày theo múi giờ UTC).
const isoDay = (date) => {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
};
// yyyy-MM-dd → dd/MM để ghi trên trục biểu đồ.
const dayLabel = (iso) => iso.slice(5).split('-').reverse().join('/');
// Phần trăm làm tròn của value trong total; total bằng 0 thì trả 0.
const percent = (value, total) => (total > 0 ? Math.round((value / total) * 100) : 0);

// Một thẻ số liệu: biểu tượng, nhãn, giá trị lớn và phần chú thích bên dưới (children).
function Kpi({ tone, icon: Icon, label, value, children }) {
  return (
    <div className={`mystats-kpi tone-${tone}`}>
      <div className="mystats-kpi-head">
        <span className="mystats-kpi-icon"><Icon size={17}/></span>
        <span>{label}</span>
      </div>
      <strong>{value}</strong>
      <div className="mystats-kpi-foot">{children}</div>
    </div>
  );
}

// Biểu đồ vòng chia các bài theo loại (bài giảng, thuyết trình, chưa phân loại).
function ModeDonut({ counts, theme }) {
  const { tr } = useI18n();
  const rows = MODES.map((m) => ({ ...m, value: counts?.[m.key] || 0, fill: theme === 'light' ? m.light : m.dark }))
    .filter((m) => m.value > 0);
  const total = rows.reduce((sum, m) => sum + m.value, 0);
  return (
    <div className="mystats-card">
      <h3>{tr('Loại bài')}</h3>
      {total === 0 ? <p className="mystats-muted">{tr('Chưa có dữ liệu')}</p> : (
        <div className="mystats-donut-wrap">
          <div className="mystats-donut">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={rows} dataKey="value" nameKey="label" innerRadius="68%" outerRadius="100%"
                  paddingAngle={rows.length > 1 ? 3 : 0} cornerRadius={4} stroke="none" startAngle={90} endAngle={-270}
                  isAnimationActive={false}>
                  {rows.map((m) => <Cell key={m.key} fill={m.fill}/>)}
                </Pie>
                <Tooltip
                  contentStyle={{ background: 'var(--app-surface-raised)', border: '1px solid var(--app-border)', borderRadius: 6 }}
                  itemStyle={{ color: 'var(--app-text)' }}
                  formatter={(value, name) => [`${value} ${tr('bài')} (${percent(value, total)}%)`, tr(name)]}
                />
              </PieChart>
            </ResponsiveContainer>
            <div className="mystats-donut-center"><b>{total}</b><span>{tr('bài')}</span></div>
          </div>
          <ul className="mystats-legend">
            {rows.map((m) => (
              <li key={m.key}>
                <i style={{ background: m.fill }}/>
                <span>{tr(m.label)}</span>
                <b>{m.value}</b>
                <em>{percent(m.value, total)}%</em>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

// Thẻ đếm bài theo trạng thái xử lý: hoàn thành, đang xử lý, lỗi.
function StatusCard({ counts }) {
  const { tr } = useI18n();
  const rows = STATUSES.map((s) => ({ ...s, value: counts?.[s.key] || 0 }));
  const total = rows.reduce((sum, s) => sum + s.value, 0);
  const done = rows[0].value;
  return (
    <div className="mystats-card">
      <h3>{tr('Trạng thái')}</h3>
      {total === 0 ? <p className="mystats-muted">{tr('Chưa có dữ liệu')}</p> : (
        <>
          <div className="mystats-status-hero">
            <b>{percent(done, total)}%</b>
            <span>{tr('bài đã hoàn thành')} · {done}/{total}</span>
          </div>
          <div className="mystats-stack" role="img" aria-label={rows.map((s) => `${tr(s.label)} ${s.value}`).join(', ')}>
            {rows.filter((s) => s.value > 0).map((s) => (
              <i key={s.key} style={{ flexGrow: s.value, background: s.color }} title={`${tr(s.label)}: ${s.value}`}/>
            ))}
          </div>
          <ul className="mystats-status-list">
            {rows.map(({ key, label, value, color, Icon }) => (
              <li key={key} className={value === 0 ? 'zero' : ''}>
                <Icon size={16} style={{ color }}/>
                <span>{tr(label)}</span>
                <b>{value}</b>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

// Thống kê cá nhân trong Cài đặt: số bài tạo (so với kỳ trước), tổng slide, tỉ lệ AI thành công, thời gian
// trung bình, biểu đồ theo ngày, loại bài và trạng thái. Chọn 7, 30 hoặc 90 ngày gần nhất.
export default function MyStatistics() {
  const { tr } = useI18n();
  const { theme } = useTheme();
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let cancelled = false;
    const end = new Date();
    const start = new Date();
    start.setDate(end.getDate() - (days - 1));
    statisticService.getMyDashboard(isoDay(start), isoDay(end))
      .then((result) => { if (!cancelled) { setData(result); setError(''); } })
      .catch((err) => { if (!cancelled) setError(err.message || tr('Không tải được thống kê')); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [days, reload, tr]);

  // Tải số liệu cho khoảng nextDays ngày gần nhất.
  const load = (nextDays) => {
    setLoading(true);
    setDays(nextDays);
    setReload((n) => n + 1);
  };

  const ink = theme === 'light'
    ? { grid: 'rgba(47,58,78,0.08)', axis: '#69758c', bar: ['#8b84ff', '#5b52f0'] }
    : { grid: 'rgba(255,255,255,0.06)', axis: 'rgba(255,255,255,0.5)', bar: ['#9c96ff', '#5b52f0'] };

  const created = data?.summary?.projects_created || {};
  const ai = data?.ai_runs || {};
  const chart = (data?.daily_projects_chart || []).map((item) => ({ ...item, label: dayLabel(item.date) }));
  const activeDays = chart.filter((d) => d.projects > 0).length;
  const peak = chart.reduce((best, d) => (d.projects > (best?.projects || 0) ? d : best), null);
  const growthUp = created.growth > 0;

  return (
    <div className="mystats">
      <div className="mystats-toolbar">
        <div className="mystats-ranges">
          {RANGES.map((value) => (
            <button key={value} type="button" className={value === days ? 'active' : ''} onClick={() => load(value)}>
              {value} {tr('ngày')}
            </button>
          ))}
        </div>
        {loading && <Loader2 size={16} className="spin"/>}
      </div>

      {error ? (
        <div className="mystats-card mystats-error">
          <p>{error}</p>
          <button type="button" className="btn btn-secondary" onClick={() => { setError(''); load(days); }}><RefreshCw size={15}/> {tr('Thử lại')}</button>
        </div>
      ) : data && (
        <>
          <div className="mystats-kpis">
            <Kpi tone="violet" icon={Presentation} label={tr('Bài đã tạo')} value={created.current_value ?? 0}>
              {created.previous_value > 0 ? (
                <span className={`mystats-pill ${growthUp ? 'up' : created.growth < 0 ? 'down' : ''}`}>
                  {growthUp ? <ArrowUpRight size={13}/> : created.growth < 0 ? <ArrowDownRight size={13}/> : null}
                  {growthUp ? '+' : ''}{created.growth}%
                </span>
              ) : created.current_value > 0 ? <span className="mystats-pill up"><Sparkles size={12}/> {tr('Mới')}</span> : null}
              <small>{tr('Kỳ trước')}: {created.previous_value ?? 0}</small>
            </Kpi>
            <Kpi tone="blue" icon={Layers} label={tr('Tổng số slide')} value={data.summary?.total_slides ?? 0}>
              <small>{tr('Trong')} {data.summary?.total_projects ?? 0} {tr('bài hiện có')}</small>
            </Kpi>
            <Kpi tone="green" icon={CheckCircle2} label={tr('Sinh AI thành công')} value={ai.success_rate == null ? '—' : `${ai.success_rate}%`}>
              <div className="mystats-meter" aria-hidden="true"><i style={{ width: `${ai.success_rate ?? 0}%` }}/></div>
              <small>{ai.succeeded ?? 0} {tr('thành công')} · {ai.failed ?? 0} {tr('lỗi')}</small>
            </Kpi>
            <Kpi tone="amber" icon={Clock3} label={tr('Thời gian sinh TB')}
              value={ai.average_seconds ? `${Math.floor(ai.average_seconds / 60)}:${String(ai.average_seconds % 60).padStart(2, '0')}` : '—'}>
              <small>{tr('phút:giây mỗi lượt')}</small>
            </Kpi>
          </div>

          <div className="mystats-card">
            <div className="mystats-card-head">
              <h3>{tr('Số bài tạo theo ngày')}</h3>
              <div className="mystats-insights">
                <span><CalendarCheck size={14}/> {activeDays}/{chart.length} {tr('ngày hoạt động')}</span>
                {peak && <span><Flame size={14}/> {tr('Nhiều nhất')}: {peak.projects} {tr('bài')} ({peak.label})</span>}
              </div>
            </div>
            <div className="mystats-chart">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chart} margin={{ top: 8, right: 4, left: -24, bottom: 0 }}>
                  <defs>
                    <linearGradient id="mystatsBar" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor={ink.bar[0]}/>
                      <stop offset="100%" stopColor={ink.bar[1]}/>
                    </linearGradient>
                  </defs>
                  <CartesianGrid vertical={false} stroke={ink.grid}/>
                  <XAxis dataKey="label" axisLine={false} tickLine={false} tick={{ fill: ink.axis, fontSize: 11 }} minTickGap={14}/>
                  <YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fill: ink.axis, fontSize: 11 }}/>
                  <Tooltip
                    cursor={{ fill: 'rgba(108,99,255,0.08)' }}
                    contentStyle={{ background: 'var(--app-surface-raised)', border: '1px solid var(--app-border)', borderRadius: 6 }}
                    labelStyle={{ color: 'var(--app-text-secondary)' }}
                    itemStyle={{ color: 'var(--app-text)' }}
                    formatter={(value) => [value, tr('Bài')]}
                  />
                  <Bar dataKey="projects" fill="url(#mystatsBar)" radius={[4, 4, 0, 0]} maxBarSize={24}/>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="mystats-split">
            <ModeDonut counts={data.mode_counts} theme={theme}/>
            <StatusCard counts={data.status_counts}/>
          </div>
        </>
      )}
    </div>
  );
}
