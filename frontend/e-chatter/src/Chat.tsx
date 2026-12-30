import { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowUp, ChevronDown, Paperclip, UserRound, Sparkles, Wrench, FileText, Stethoscope, Square, X, MoreVertical, ChevronRight } from 'lucide-react';
import Markdown from 'react-markdown';
import {Models} from './Models';
import {usePopover} from './popover';
import type { Account, Agent, ModelChoice, Character, Material, Message, Proposal, Session, Snapshot } from './types';

const AGENT_NAMES: Record<Agent, string> = {codex: 'Codex', deepseek: 'DeepSeek Harness', agy: 'Antigravity CLI'};
const title = (kind: string) => kind.replace(/^./, x => x.toUpperCase());

interface Props {snapshot: Snapshot; session?: Session; account: Account; drafts: Record<string, string>; setDraft(value: string): void; streams: Record<string, {session_id: string; text: string}>; send(): void; engineer(role: string): void; doctor(message?: Message): void; configureDoctor(message: Message): void; load(character: Character, version?: number): void; attach(asSkill?: boolean): void; materials: Material[]; removeMaterial(id: string): void; review(proposal: Proposal): void; cancel(task: string): void; changeModel(value: ModelChoice): void; editSession(): void}
export function Chat(p: Props) {
  const [menu, setMenu] = useState(false);
  const tail = useRef<HTMLDivElement>(null);
  const anchor = useRef<HTMLDivElement>(null);
  const closeMenu = useCallback(() => setMenu(false), []);
  usePopover('characters', menu, closeMenu, anchor);
  const messages = p.snapshot.messages.filter(m => m.session_id === p.session?.id);
  const current = p.snapshot.characters.find(c => c.id === p.session?.character_id);
  const tasks = p.snapshot.tasks.filter(t => t.session_id === p.session?.id);
  const running = tasks.find(t => t.status === 'running');
  const pending = tasks.find(t => t.status === 'needs_input' && t.kind !== 'chat');
  const streams = Object.entries(p.streams).filter(([,s]) => s.session_id === p.session?.id);
  useEffect(() => { tail.current?.scrollIntoView({block: 'end'}); }, [messages.length, streams.map(([, s]) => s.text).join('')]);
  const speaker = (message: Message) => {
    const character = p.snapshot.characters.find(c => c.id === message.metadata.character_id);
    const task = message.task_id ? p.snapshot.tasks.find(t => t.id === message.task_id) : undefined;
    return [character ? character.name + (message.metadata.version ? ` · v${message.metadata.version}` : '') : 'e-Chatter', task && title(task.kind)].filter(Boolean).join(' · ');
  };
  const openRegistry = () => {setMenu(false); document.dispatchEvent(new CustomEvent('chatter:navigate', {detail: 'registry'}));};
  const characterMenu = <div className="character-menu popover" role="menu" aria-label="选择角色">{(['developing', 'runtime'] as const).map(category => <section key={category}><div className="menu-heading">{category}</div>{p.snapshot.characters.filter(c => c.category === category).map(c => <button role="menuitem" key={c.id} className={current?.id === c.id ? 'selected' : ''} onClick={() => {setMenu(false); p.load(c);}}><UserRound size={16}/>{c.name}</button>)}{!p.snapshot.characters.some(c => c.category === category) && <span className="menu-empty">暂无角色</span>}</section>)}<button className="menu-footer" onClick={openRegistry}>导入本地角色…</button></div>;
  return <main className="chat-main">
    <header className="chat-header"><h1>{p.session?.title || '新会话'}</h1><div className="header-right"><button className="current-character ghost" aria-label={current ? `角色：${current.name} · v${p.session?.version}` : '选择角色'} aria-haspopup="menu" onPointerDown={e => e.stopPropagation()} onClick={() => setMenu(!menu)}>{current ? <>角色：{current.name}<span className="version-tag">v{p.session?.version}</span></> : '选择角色'}<ChevronDown size={14}/></button><button className="icon ghost" aria-label="管理当前会话" onClick={p.editSession}><MoreVertical size={18}/></button></div></header>
    <div className="conversation"><div className="conversation-inner">
      {!messages.length && <div className="empty-chat"><Sparkles size={24}/><h2>从这里开始一段对话</h2><p>交流、写作，或选择一个你导入的角色。</p>{p.snapshot.demo && <small>当前是内存演示，不访问本机文件或账号。</small>}</div>}
      {messages.map(message => message.role === 'event' ? <div key={message.id} className="load-event"><span>{message.text}</span></div> : <article key={message.id} className={`message ${message.role}`}>
        {message.role !== 'user' && <div className="message-meta">{speaker(message)}</div>}
        <div className={message.role === 'user' ? 'user-bubble' : 'prose'}>{message.role === 'user' ? message.text : <><Markdown>{message.text}</Markdown>{message.metadata.execution?.agent && <small className="execution-meta">{AGENT_NAMES[message.metadata.execution.agent] || message.metadata.execution.agent} · {message.metadata.execution.actual_model || message.metadata.execution.model || '提供方默认'} · {message.metadata.execution.actual_effort || message.metadata.execution.effort || '默认'}</small>}</>}</div>
        {message.role === 'assistant' && message.metadata.character_id && !message.task_id && <div className="message-tools"><button className="message-tool" onClick={() => p.doctor(message)}><Stethoscope size={14}/>诊断这条回复</button><button className="message-tool" onClick={() => p.configureDoctor(message)}>诊断设置…</button></div>}
      </article>)}
      {streams.map(([id, value]) => <article className="message assistant" key={id}><div className="message-meta">{current ? current.name : 'e-Chatter'}</div><div className="prose"><Markdown>{value.text || '正在思考…'}</Markdown><span className="stream-cursor" aria-hidden/></div></article>)}
      {running && !streams.length && <p className="working" role="status">正在处理{running.kind === 'chat' ? '消息' : ` ${running.kind}`}…</p>}
      {tasks.filter(t => t.error).slice(-2).map(t => <div key={t.id} className="task-error" role="alert">{t.error}</div>)}
      {p.snapshot.records.filter(r => r.session_id === p.session?.id).map(r => <details className="record" key={r.id}><summary><Stethoscope size={16}/>{r.kind === 'diagnosis' ? '诊断记录' : '维护交接'}<ChevronRight size={14} className="chevron"/></summary><div className="prose"><Markdown>{r.body}</Markdown></div></details>)}
      {p.snapshot.proposals.filter(item => item.session_id === p.session?.id).map(item => <button className="proposal-notice" key={item.id} onClick={() => p.review(item)}><FileText size={18}/><span><strong>{item.status === 'accepted' ? '已保存为应用内新版本' : '角色或文稿修改待审阅'}</strong><small>{Object.keys(item.changes).length} 个文件 · 原始文件保持不变</small></span><ChevronRight size={16}/></button>)}
      <div ref={tail}/>
    </div></div>
    <div className="composer-dock"><div className="composer-column">
      {pending && <div className="pending-task"><span>{title(pending.kind)} · 等待你的补充</span><button className="ghost" onClick={() => p.cancel(pending.id)}>结束任务，返回角色</button></div>}
      {!!p.materials.length && <div className="attachments">{p.materials.map(m => <span key={m.id}><Paperclip size={13}/>{m.name}<button className="icon ghost" aria-label={`移除 ${m.name}`} onClick={() => p.removeMaterial(m.id)}><X size={13}/></button></span>)}</div>}
      <div className="composer"><textarea aria-label="消息" placeholder="写下想说的话，也可以用 @ 引用 skill 或本机路径" value={p.drafts[p.session?.id || ''] || ''} onChange={e => p.setDraft(e.target.value)} onKeyDown={e => {if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {e.preventDefault(); if (!running) p.send();}}}/>
        <div className="composer-controls">
          <div className="composer-left">
            <button className="icon ghost" aria-label="附加写作材料" title="附加写作材料" onClick={() => p.attach(false)}><Paperclip size={17}/></button>
            <button className="ghost text-control" onClick={() => p.attach(true)}>引用 Skill</button>
            <span className="divider" aria-hidden/>
            <button className="ghost tool" aria-label="Generator" onClick={() => p.engineer('generator')}><Wrench size={16}/><span>Generator</span></button>
            <button className="ghost tool" aria-label="Maintainer" onClick={() => p.engineer('maintainer')}><FileText size={16}/><span>Maintainer</span></button>
            <div className="character-anchor" ref={anchor}><button className={`ghost tool ${menu ? 'active' : ''}`} aria-label="Characters" onClick={() => setMenu(!menu)} aria-expanded={menu} aria-haspopup="menu"><UserRound size={16}/><span>Characters</span><ChevronDown size={14}/></button>{menu && characterMenu}</div>
          </div>
          <div className="composer-right">
            <button className="ghost tool doctor" aria-label="doctor" onClick={() => p.doctor()}><Stethoscope size={16}/><span>doctor</span></button>
            <Models account={p.account} value={p.session?.model_preferences?.[p.snapshot.settings.agent || 'codex'] || {model: null, effort: null}} disabled={!p.session || Boolean(running)} change={p.changeModel}/>
            {running ? <button className="send" aria-label="停止生成" onClick={() => p.cancel(running.id)}><Square size={14} fill="currentColor"/></button> : <button className="send" aria-label="发送消息" disabled={!p.session || !p.drafts[p.session.id]?.trim()} onClick={p.send}><ArrowUp size={18}/></button>}
          </div>
        </div>
      </div>
    </div></div>
  </main>;
}
