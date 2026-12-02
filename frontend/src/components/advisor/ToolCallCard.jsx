import { useState } from 'react';

export default function ToolCallCard({ call }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <div className="card" style={{ marginTop: 8, border: '1px solid var(--border-color)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}>
        <strong>{call.summary || call.name}</strong>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <span className={`badge ${call.status === 'error' ? 'badge-danger' : call.status === 'pending_confirmation' ? 'badge-info' : call.status === 'rejected' || call.status === 'expired' ? 'badge-neutral' : 'badge-success'}`}>{call.status}</span>
          <button type="button" className={`tool-call-toggle${expanded ? ' expanded' : ''}`} onClick={() => setExpanded((value) => !value)} aria-label={expanded ? 'Свернуть лог' : 'Развернуть лог'} aria-expanded={expanded} style={{ appearance: 'none', border: 0, background: 'transparent', color: '#fff', padding: 0, width: 28, height: 28, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer', fontSize: 28, lineHeight: 1 }}>
            <span style={{ display: 'block', transform: expanded ? 'rotate(90deg)' : 'rotate(0deg)', transition: 'transform 150ms ease' }}>›</span>
          </button>
        </div>
      </div>
      {expanded && call.result && <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 260, overflow: 'auto', fontSize: 12, marginBottom: 0, marginTop: 12 }}>{JSON.stringify(call.result, null, 2)}</pre>}
    </div>
  );
}
