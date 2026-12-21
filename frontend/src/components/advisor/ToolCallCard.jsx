import { useState } from 'react';

const toolLabels = {
  github_read_file: 'GitHub · чтение файла или каталога',
  github_find_in_file: 'GitHub · поиск текста в файле',
  github_repository_tree: 'GitHub · просмотр дерева репозитория',
  github_list_branches: 'GitHub · список веток',
  github_list_tags: 'GitHub · список тегов',
  github_list_issues: 'GitHub · список issues',
  github_search_issues: 'GitHub · поиск issues',
  github_list_pull_requests: 'GitHub · список pull requests',
  github_search_pull_requests: 'GitHub · поиск pull requests',
  github_list_commits: 'GitHub · история коммитов',
  github_get_commit: 'GitHub · просмотр коммита',
  github_search_code: 'GitHub · поиск кода',
  github_read_issue: 'GitHub · чтение issue',
  github_read_pull_request: 'GitHub · чтение pull request',
};

const errorLabels = {
  github_api_unavailable: 'Не удалось связаться с GitHub MCP: соединение, инициализация сервера или транспорт завершились ошибкой.',
  github_token_invalid: 'GitHub отклонил токен.',
  github_access_forbidden_or_rate_limited: 'GitHub запретил доступ или ограничил частоту запросов.',
  github_repository_or_file_not_found: 'Репозиторий, файл или ветка не найдены либо недоступны токену.',
  github_mcp_url_invalid: 'Адрес GitHub MCP не прошёл проверку безопасности.',
  tool_not_allowed: 'Инструмент запрещён политикой доступа.',
  invalid_query: 'Поисковый запрос пуст или превышает допустимую длину.',
  invalid_path: 'Путь содержит недопустимые символы или выходит за пределы репозитория.',
  invalid_ref: 'Указана недопустимая ветка, тег или SHA.',
  invalid_arguments: 'Инструмент получил аргументы, которые не соответствуют его схеме.',
};

export default function ToolCallCard({ call }) {
  const [expanded, setExpanded] = useState(false);
  const title = toolLabels[call.name] || call.summary || call.name;
  const error = call.result?.error;
  return (
    <div className="card" style={{ marginTop: 8, border: '1px solid var(--border-color)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}>
        <strong>{title}</strong>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <span className={`badge ${call.status === 'error' ? 'badge-danger' : call.status === 'pending_confirmation' ? 'badge-info' : call.status === 'rejected' || call.status === 'expired' ? 'badge-neutral' : 'badge-success'}`}>{call.status}</span>
          <button type="button" className={`tool-call-toggle${expanded ? ' expanded' : ''}`} onClick={() => setExpanded((value) => !value)} aria-label={expanded ? 'Свернуть лог' : 'Развернуть лог'} aria-expanded={expanded} style={{ appearance: 'none', border: 0, background: 'transparent', color: '#fff', padding: 0, width: 28, height: 28, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer', fontSize: 28, lineHeight: 1 }}>
            <span style={{ display: 'block', transform: expanded ? 'rotate(90deg)' : 'rotate(0deg)', transition: 'transform 150ms ease' }}>›</span>
          </button>
        </div>
      </div>
      {call.status === 'error' && error && <div role="status" style={{ marginTop: 10, color: 'var(--danger-color, #f87171)', fontSize: 13 }}>{errorLabels[error] || error}</div>}
      {expanded && (call.args || call.result) && <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: 260, overflow: 'auto', fontSize: 12, marginBottom: 0, marginTop: 12 }}>{JSON.stringify({ arguments: call.args || {}, result: call.result }, null, 2)}</pre>}
    </div>
  );
}
