import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';

const NAV = [['Dashboard','🏠'],['Emails','✉️'],['Placements','💼'],['Academics','📚'],['Events','📅'],['Approvals','✅'],['Settings','⚙️']];
const na = v => v || 'Not specified';
const days = d => Math.round((new Date(d.slice(0,10)) - new Date(new Date().toLocaleDateString('en-CA'))) / 864e5);

async function call(path, body) {
  const r = await fetch(path, body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw Object.assign(Error(j.error), { status: r.status });
  return j;
}

function Auth({ act, busy }) {
  const [name, setName] = useState(''), [password, setPw] = useState('');
  return <div className="auth">
    <section><h1>Never miss a campus deadline.</h1><p>Placement drives, exams and assignments from your inbox, in one place.</p></section>
    <form onSubmit={e => { e.preventDefault(); act('/api/login', { name, password }); }}>
      <h2>Welcome</h2>
      <input placeholder="Username" value={name} onChange={e => setName(e.target.value)} />
      <input type="password" placeholder="Password (8+ characters)" value={password} onChange={e => setPw(e.target.value)} />
      <button disabled={busy}>Log in</button>
      <button type="button" className="ghost" disabled={busy} onClick={() => act('/api/register', { name, password })}>Create account</button>
    </form>
  </div>;
}

function Item({ i, act }) {
  const opts = i.category === 'placement' ? ['Pending','Interested','Applied','Assessment completed','Interview scheduled','Selected','Rejected'] : ['Pending','Completed'];
  const d = i.deadline && new Date(i.deadline), n = i.deadline && days(i.deadline);
  return <article className={'item ' + i.category}>
    <div className="date">{d ? <><b>{d.getDate()}</b>{d.toLocaleString('en', { month: 'short' })}</> : <b>?</b>}</div>
    <div className="body">
      <h3>{i.title}</h3>
      <span className="chip">{i.category}</span>
      {d && <span className="chip">{n < 0 ? 'Past' : n === 0 ? 'Today' : n + ' days left'}</span>}
      {i.state !== 'verified' && <span className="chip warn">Needs approval</span>}
      <p>Deadline: {na(i.deadline?.replace('T', ' '))}</p>
      {i.category === 'placement' && <p>Company: {na(i.company)}<br/>Eligibility: {na(i.eligibility)}<br/>Package: {na(i.package)}</p>}
      {/^https?:\/\//.test(i.link) && <a href={i.link} target="_blank" rel="noreferrer">Open link</a>}
      <div><select value={i.progress} onChange={e => act('/api/progress', { id: i.id, progress: e.target.value })}>{opts.map(o => <option key={o}>{o}</option>)}</select>
      <button className="ghost" onClick={() => window.confirm('Delete this item?') && act('/api/delete', { id: i.id })}>Delete</button></div>
    </div>
  </article>;
}

function Approval({ a, act }) {
  const d = JSON.parse(a.data), [when, setWhen] = useState(d.deadline || '');
  return <div className="panel">
    <h3>{d.title}</h3><p>{a.reason}</p>
    {a.decision === 'pending' ? <>
      <input type="datetime-local" value={when} onChange={e => setWhen(e.target.value)} />
      <button onClick={() => act('/api/approve', { id: a.id, ok: true, deadline: when })}>Approve</button>
      <button className="ghost" onClick={() => act('/api/approve', { id: a.id, ok: false })}>Reject</button>
    </> : <span className="chip">{a.decision}</span>}
  </div>;
}

function App() {
  const [data, setData] = useState(null), [tab, setTab] = useState('Dashboard'), [q, setQ] = useState('');
  const [msg, setMsg] = useState(''), [busy, setBusy] = useState(false), [ready, setReady] = useState(false);
  const [gmail, setGmail] = useState(''), [pw, setPw] = useState('');
  const load = () => call('/api/data').then(setData).catch(e => { setData(null); if (e.status !== 401) setMsg(e.message); }).finally(() => setReady(true));
  useEffect(() => { load(); }, []);
  const act = async (path, body) => {
    setBusy(true); setMsg('');
    try { await call(path, body); await load(); } catch (e) { setMsg(e.message); }
    setBusy(false);
  };
  if (!ready) return <p className="empty">Loading…</p>;
  const toast = (busy || msg) && <div className="toast" onClick={() => setMsg('')}>{busy ? 'Working…' : msg}</div>;
  if (!data) return <><Auth act={act} busy={busy} />{toast}</>;

  const { items, emails, approvals, user } = data;
  const pending = approvals.filter(a => a.decision === 'pending');
  const upcoming = items.filter(i => i.deadline && days(i.deadline) >= 0);
  const list = l => l.length ? <div className="grid">{l.map(i => <Item key={i.id} i={i} act={act} />)}</div>
    : <p className="empty">Nothing here yet. Sync your mail from Settings.</p>;
  const next = upcoming[0];

  return <div className="shell">
    <nav><strong>Campus Autopilot</strong>
      {NAV.map(([t, icon]) => <button key={t} className={tab === t ? 'on' : ''} onClick={() => setTab(t)}>{icon} {t}{t === 'Approvals' && pending.length > 0 && <em>{pending.length}</em>}</button>)}
      <button onClick={() => act('/api/logout', {})}>🚪 Log out</button>
    </nav>
    <main>
      <h2>{tab === 'Dashboard' ? `Hi ${user.name} 👋` : tab}</h2>
      {tab === 'Dashboard' && <>
        <div className="hero">{next ? <><b>{days(next.deadline)}</b><div>days until your next deadline<h3>{next.title}</h3></div></> : <div><h3>No upcoming deadlines</h3>Last sync: {user.synced || 'never'}</div>}</div>
        <div className="stats">{[['Emails', emails.length], ['Upcoming', upcoming.length], ['Approvals', pending.length], ['Completed', items.filter(i => i.progress === 'Completed').length], ['Quarantined', emails.filter(m => m.status === 'quarantined').length]].map(([k, v]) => <div key={k}><b>{v}</b>{k}</div>)}</div>
        <h2>{upcoming.length ? 'Coming up' : 'All items'}</h2>{list(upcoming.length ? upcoming : items)}
      </>}
      {tab === 'Placements' && list(items.filter(i => i.category === 'placement'))}
      {tab === 'Academics' && list(items.filter(i => ['exam', 'assignment'].includes(i.category)))}
      {tab === 'Events' && <><p><a href="/calendar.ics" download>Download calendar (.ics)</a></p>{list(items.filter(i => i.deadline))}</>}
      {tab === 'Emails' && <><input className="search" placeholder="Search emails" value={q} onChange={e => setQ(e.target.value)} />
        {emails.filter(m => `${m.subject} ${m.body} ${m.category} ${m.status}`.toLowerCase().includes(q.toLowerCase())).map(m =>
          <details className="panel" key={m.id}><summary>{m.subject} <span className="chip">{m.category || 'unsorted'}</span><span className="chip">{m.status}</span></summary><p>{m.sender}</p><pre>{m.body}</pre></details>)}</>}
      {tab === 'Approvals' && (approvals.length ? approvals.map(a => <Approval key={a.id} a={a} act={act} />) : <p className="empty">Nothing to approve.</p>)}
      {tab === 'Settings' && <>
        <div className="panel"><h3>Gmail</h3><p>{user.gmail || 'Not connected'}. Last sync: {user.synced || 'never'}</p>
          <input placeholder="Gmail address" value={gmail} onChange={e => setGmail(e.target.value)} />
          <input type="password" placeholder="Google App Password" value={pw} onChange={e => setPw(e.target.value)} />
          <button disabled={busy || !gmail || !pw} onClick={() => act('/api/gmail', { email: gmail, password: pw })}>Connect</button>
          {user.gmail && <><button onClick={() => act('/api/sync', {})}>Sync now</button><button className="ghost" onClick={() => act('/api/gmail', {})}>Disconnect</button></>}</div>
        <div className="panel"><h3>Try it with sample mail</h3><p>Adds demo emails to this account.</p><button disabled={busy} onClick={() => act('/api/sync', { samples: true })}>Load demo emails</button></div>
      </>}
    </main>{toast}
  </div>;
}
createRoot(document.getElementById('root')).render(<App />);
