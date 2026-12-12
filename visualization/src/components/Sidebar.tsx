import { BookOpen, FolderSearch, GitBranch, History, LineChart, Radar, Table2, TrendingUp } from 'lucide-react';
import type { EventItem, Health, Overview, ViewKey } from '../types';
import { LogoMark } from './Logo';
import { StatusDot } from './Ui';
const NAV = [
  { key: 'forecast' as const, label: '五日预测', icon: TrendingUp },
  { key: 'peers' as const, label: '历史同业', icon: History },
  { key: 'desk' as const, label: '股票研究', icon: Table2 },
  { key: 'quant' as const, label: '量化研究', icon: LineChart },
  { key: 'research' as const, label: '事件研究', icon: Radar },
  { key: 'cases' as const, label: '事件目录', icon: FolderSearch },
  { key: 'update' as const, label: '资料导入', icon: GitBranch },
  { key: 'sources' as const, label: '资料与方法', icon: BookOpen },
];
export function Sidebar({ view, onNavigate, events, overview, health }: {
  view: ViewKey; onNavigate: (view: ViewKey) => void; events: EventItem[];
  eventId: string | null; overview?: Overview; health?: Health;
}) {
  return (
    <aside className="sidebar">
      <div className="brand"><LogoMark size={32} /><div><strong>FinGragh Agent</strong><span>金融知识图谱智能体</span></div></div>
      <nav className="side-nav" aria-label="主导航">
        {NAV.map((item) => { const Icon = item.icon; return <button key={item.key} type="button"
          className={view === item.key ? 'active' : ''} aria-label={item.label} title={item.label}
          aria-current={view === item.key ? 'page' : undefined} onClick={() => onNavigate(item.key)}>
          <Icon size={18} /><span>{item.label}</span></button>; })}
      </nav>
      <div className="side-dataset"><span>研究范围</span><p>AI 产业与公司业务<br />{overview?.stats.entities ?? '—'} 实体 · {overview?.stats.relations ?? '—'} 关系<br />{events.length} 个产业事件</p></div>
      <div className="side-spacer" />
      <div className="side-system"><div><StatusDot online={health?.status === 'ok'} /> {health?.status === 'ok' ? '本地数据已连接' : '服务未连接'}</div><span>知识图谱课程项目</span></div>
      <a className="side-showcase" href="/">← 课程展示页</a>
    </aside>
  );
}
