import { useState, useEffect, useRef } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { api } from '../api.js';
import ConfirmActionCard from '../components/advisor/ConfirmActionCard.jsx';
import ToolCallCard from '../components/advisor/ToolCallCard.jsx';
import MarkdownMessage from '../components/advisor/MarkdownMessage.jsx';

const QUICK_PROMPTS = [
  'Как пресечь нецелевые расходы и усилить финансовый контроль в организации?',
  'Регламент действий при систематическом срыве дедлайнов сотрудниками.',
  'Стратегический план реструктуризации отделов для повышения производительности.',
  'Как разрешить конфликт между ключевыми руководителями без потери авторитета руководства?',
  'Инструкция по оценке благонадёжности новых кандидатов перед приёмом в синдикат.',
];

export default function AIAdvisorPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [prompt, setPrompt] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [showKeyInput, setShowKeyInput] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [conversations, setConversations] = useState([]);
  const [activeConversationId, setActiveConversationId] = useState(null);
  const [history, setHistory] = useState([]);
  const [pendingActions, setPendingActions] = useState([]);
  const [toolCalls, setToolCalls] = useState([]);
  const [organizations, setOrganizations] = useState([]);
  const [projects, setProjects] = useState([]);
  const [organizationId, setOrganizationId] = useState('');
  const [projectId, setProjectId] = useState('');
  const [branches, setBranches] = useState({});
  const [editing, setEditing] = useState(null);
  const [editText, setEditText] = useState('');
  const pendingRequestRef = useRef(null);
  const requestContextRef = useRef(location.state || (searchParams.get('prompt') ? { prompt: searchParams.get('prompt'), organizationId: searchParams.get('organizationId'), projectId: searchParams.get('projectId') } : null));
  const initializationStartedRef = useRef(false);
  const organizationsLoadedRef = useRef(false);
  const projectsLoadedRef = useRef(false);

  const chatEndRef = useRef(null);
  const preserveChatScrollRef = useRef(false);
  const reloadConversation = async (conversationId = activeConversationId) => {
    if (!conversationId) return;
    const conversation = await api.getAIConversation(conversationId);
    setHistory(conversation.messages.map((message) => ({ id: message.id, role: message.role === 'assistant' ? 'advisor' : 'user', text: message.content, timestamp: message.created_at, turnId: message.turn_id })));
    setToolCalls(conversation.tool_calls || []);
    setPendingActions(conversation.actions || []);
    setBranches(conversation.branches || {});
  };

  useEffect(() => {
    if (preserveChatScrollRef.current) {
      preserveChatScrollRef.current = false;
      return;
    }
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [history]);

  useEffect(() => {
    if (initializationStartedRef.current) return;
    initializationStartedRef.current = true;
    api.getOrganizations().then((items) => {
      setOrganizations(items);
      organizationsLoadedRef.current = true;
      if (items.length) setOrganizationId(requestContextRef.current?.organizationId || items[0].id);
    }).catch(() => {});
    api.getAIConversations().then(async (items) => {
      if (items.length) {
        setConversations(items);
        if (requestContextRef.current?.prompt) {
          const created = await api.createAIConversation();
          setConversations([created, ...items]);
          setActiveConversationId(created.id);
          pendingRequestRef.current = requestContextRef.current;
        } else setActiveConversationId(items[0].id);
      } else {
        const created = await api.createAIConversation();
        setConversations([created]);
        setActiveConversationId(created.id);
        if (requestContextRef.current?.prompt) pendingRequestRef.current = requestContextRef.current;
      }
    }).catch((err) => setError(err.message || 'Не удалось загрузить диалоги'));
  }, []);

  useEffect(() => {
    const requestContext = location.state;
    if (!requestContext) return;
    if (requestContext.prompt) setPrompt(requestContext.prompt);
    if (requestContext.organizationId) setOrganizationId(requestContext.organizationId);
    if (requestContext.projectId) setProjectId(requestContext.projectId);
    navigate(location.pathname, { replace: true, state: null });
  }, [location.key]);

  useEffect(() => {
    if (!organizationId) {
      projectsLoadedRef.current = true;
      setProjects([]);
      setProjectId('');
      return;
    }
    projectsLoadedRef.current = false;
    api.getProjects(organizationId).then((items) => {
      setProjects(items);
      projectsLoadedRef.current = true;
      const desiredProjectId = requestContextRef.current?.organizationId === organizationId ? requestContextRef.current.projectId : null;
      setProjectId((current) => {
        const preferred = desiredProjectId || current;
        return items.some((item) => item.id === preferred) ? preferred : '';
      });
    }).catch((err) => setError(err.message || 'Не удалось загрузить проекты'));
  }, [organizationId]);

  useEffect(() => {
    if (!activeConversationId) return;
    reloadConversation(activeConversationId)
      .catch((err) => setError(err.message || 'Не удалось загрузить переписку'));
  }, [activeConversationId]);

  const handleNewConversation = async () => {
    try {
      const conversation = await api.createAIConversation();
      setConversations((items) => [conversation, ...items]);
      setActiveConversationId(conversation.id);
      setHistory([]);
      setError('');
    } catch (err) {
      setError(err.message || 'Не удалось создать диалог');
    }
  };

  const handleRenameConversation = async (conversation) => {
    const title = window.prompt('Название диалога', conversation.title)?.trim();
    if (!title || title === conversation.title) return;
    try {
      const updated = await api.renameAIConversation(conversation.id, title);
      setConversations((items) => items.map((item) => item.id === updated.id ? updated : item));
    } catch (err) {
      setError(err.message || 'Не удалось переименовать диалог');
    }
  };

  const handleDeleteConversation = async (conversation) => {
    if (!window.confirm(`Удалить диалог «${conversation.title}»?`)) return;
    try {
      await api.deleteAIConversation(conversation.id);
      const remaining = conversations.filter((item) => item.id !== conversation.id);
      if (remaining.length) {
        setConversations(remaining);
        if (activeConversationId === conversation.id) setActiveConversationId(remaining[0].id);
      } else {
        const created = await api.createAIConversation();
        setConversations([created]);
        setActiveConversationId(created.id);
      }
    } catch (err) {
      setError(err.message || 'Не удалось удалить диалог');
    }
  };

  const handleSaveApiKey = (e) => {
    e.preventDefault();
    setShowKeyInput(false);
    setError('');
  };

  const handleAsk = async (questionText = prompt, editTurnId = undefined, requestContext = null) => {
    const q = questionText.trim();
    if (!q || loading || !activeConversationId) return;

    setError('');
    setLoading(true);
    const pendingId = `pending-${Date.now()}`;
    setHistory((items) => [...(editTurnId ? items.slice(0, items.findIndex((item) => item.turnId === editTurnId)) : items), { id: pendingId, role: 'user', text: q, timestamp: new Date().toISOString() }, { id: `${pendingId}-answer`, role: 'advisor', text: '', timestamp: new Date().toISOString(), streaming: true }]);

    setPrompt('');

    try {
      const requestData = {
        prompt: q,
        conversation_id: activeConversationId,
        organization_id: (requestContext?.organizationId || organizationId) || undefined,
        project_id: (requestContext?.projectId || projectId) || undefined,
        api_key: apiKey.trim() || undefined,
        edit_turn_id: editTurnId,
      };
      const res = await api.askAIStream(requestData, (chunk) => {
        setHistory((items) => items.map((item) => item.id === `${pendingId}-answer` ? { ...item, text: item.text + chunk } : item));
      });
      setEditing(null);
      await reloadConversation(activeConversationId);
      setConversations((items) => items.map((item) => item.id === activeConversationId ? { ...item, title: item.title.startsWith('Диалог ') ? q.split(/\s+/).slice(0, 3).join(' ') : item.title, updated_at: new Date().toISOString() } : item));
    } catch (err) {
      setError(err.message || 'Ошибка соединения с советником');
      if (err.message?.includes('API') || err.message?.includes('ключ')) {
        setShowKeyInput(true);
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const requestContext = pendingRequestRef.current;
    if (!activeConversationId || !requestContext || !organizationsLoadedRef.current) return;
    if (requestContext.organizationId && organizationId !== requestContext.organizationId) return;
    if (requestContext.projectId && (!projectsLoadedRef.current || projectId !== requestContext.projectId)) return;
    pendingRequestRef.current = null;
    handleAsk(requestContext.prompt, undefined, requestContext);
  }, [activeConversationId, organizations.length, organizationId, projectId, projects.length]);

  const handleResolveAction = async (id, confirm) => {
    setLoading(true);
    try {
      if (confirm) {
        const result = await api.confirmAIAction(id);
        setPendingActions((items) => items.filter((item) => item.id !== id));
        setToolCalls((items) => items.map((item) => item.id === id ? { ...item, status: result.status, result: result.result || item.result } : item));
        const message = result.status === 'confirmed' ? `Действие выполнено: ${result.result?.title || 'изменения сохранены'}.` : 'Срок подтверждения истёк. Действие не выполнено.';
        if (result.status === 'confirmed') {
          const continuation = await api.askAI({
            prompt: `Предыдущее действие подтверждено и выполнено: ${message} Результат: ${JSON.stringify(result.result || {})}. Продолжи выполнять исходный запрос пользователя, используя доступные инструменты, если для этого остались необходимые шаги. Не повторяй уже выполненное действие.`,
            conversation_id: activeConversationId,
            organization_id: organizationId || undefined,
            project_id: projectId || undefined,
            api_key: apiKey.trim() || undefined,
            internal_continuation: true,
          });
          setPendingActions((items) => [...items, ...(continuation.actions || [])]);
          setToolCalls((items) => [...items, ...(continuation.tool_calls || []).map((call) => ({ ...call, turn_id: continuation.turn_id }))]);
          await reloadConversation(activeConversationId);
        } else {
          setHistory((items) => [...items, { id: `action-${id}`, role: 'advisor', text: message, timestamp: new Date().toISOString() }]);
        }
      } else {
        const result = await api.rejectAIAction(id);
        setPendingActions((items) => items.filter((item) => item.id !== id));
        setToolCalls((items) => items.map((item) => item.id === id ? { ...item, status: result.status } : item));
      }
    } catch (err) {
      setError(err.message || 'Не удалось обработать подтверждение');
    } finally {
      setLoading(false);
    }
  };

  const handleCopyText = (text) => {
    navigator.clipboard.writeText(text);
    alert('Директива скопирована в буфер обмена.');
  };

  return (
    <>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h1 style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span>Советник Soprano</span>
            <span className="badge badge-info" style={{ background: 'var(--accent)', color: '#fff', fontSize: 11 }}>
              Gemini AI
            </span>
          </h1>
          <p>Интеллектуальный штабной советник. Предоставляет строгие директивы и стратегические ответы на вопросы руководства.</p>
        </div>
        <div style={{ display: 'flex', gap: 10 }}>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => setShowKeyInput(!showKeyInput)}
          >
            {apiKey ? 'Ключ Gemini настроен ✓' : 'Указать ключ Gemini API'}
          </button>
          <button className="btn btn-primary btn-sm" onClick={handleNewConversation}>Новый диалог</button>
        </div>
      </div>

      <div style={{ display: 'flex', gap: 12, margin: '0 0 12px', maxWidth: 760 }}>
        <select className="form-select" value={organizationId} onChange={(e) => setOrganizationId(e.target.value)}>
          <option value="">Без контекста организации</option>
          {organizations.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
        <select className="form-select" value={projectId} onChange={(e) => setProjectId(e.target.value)} disabled={!projects.length}>
          <option value="">Вся организация</option>
          {projects.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </div>

      <div className="page-body" style={{ display: 'flex', gap: 14, height: 'calc(100vh - 160px)', paddingBottom: 16 }}>
        <aside className="card" style={{ width: 250, flexShrink: 0, overflowY: 'auto', padding: 10 }}>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', padding: '8px 10px' }}>Ваши диалоги</div>
          {conversations.map((conversation) => (
            <div key={conversation.id} style={{ display: 'flex', gap: 4, alignItems: 'center', marginBottom: 4 }}>
              <button className={`btn ${activeConversationId === conversation.id ? 'btn-primary' : 'btn-secondary'}`} style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', textAlign: 'left' }} onClick={() => setActiveConversationId(conversation.id)} title={conversation.title}>{conversation.title}</button>
              <button className="btn btn-secondary btn-sm" title="Переименовать" onClick={() => handleRenameConversation(conversation)}>✎</button>
              <button className="btn btn-secondary btn-sm" title="Удалить" onClick={() => handleDeleteConversation(conversation)}>×</button>
            </div>
          ))}
        </aside>
        <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
        {/* API KEY CONFIGURATION MODAL / BAR */}
        {showKeyInput && (
          <div className="card" style={{ marginBottom: 16, border: '1px solid var(--accent)', background: 'var(--bg-secondary)' }}>
            <h3 style={{ fontSize: 14, color: 'var(--accent)', marginBottom: 8 }}>Конфигурация Gemini API</h3>
            <p style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 12 }}>
              Ключ используется только для этого сеанса страницы. Для постоянной настройки задайте переменную <code>GEMINI_API_KEY</code> на сервере.
            </p>
            <form onSubmit={handleSaveApiKey} style={{ display: 'flex', gap: 10 }}>
              <input
                type="password"
                className="form-input"
                placeholder="Вставьте ваш Google Gemini API Key (AIzaSy...)"
                value={apiKey}
                onChange={e => setApiKey(e.target.value)}
                style={{ flex: 1 }}
              />
              <button type="submit" className="btn btn-primary">Сохранить</button>
              <button type="button" className="btn btn-secondary" onClick={() => setShowKeyInput(false)}>Закрыть</button>
            </form>
          </div>
        )}

        {error && (
          <div className="alert alert-error" style={{ marginBottom: 12 }}>
            <span>{error}</span>
            {!apiKey && (
              <button
                className="btn btn-link btn-sm"
                style={{ marginLeft: 10, color: '#fff', textDecoration: 'underline' }}
                onClick={() => setShowKeyInput(true)}
              >
                Ввести ключ
              </button>
            )}
          </div>
        )}

        {/* CHAT / ADVICE MESSAGES STREAM */}
        <div
          className="card"
          style={{
            flex: 1,
            overflowY: 'auto',
            padding: 20,
            display: 'flex',
            flexDirection: 'column',
            gap: 16,
            background: 'var(--bg-card)',
            border: '1px solid var(--border-color)',
            borderRadius: 'var(--radius)'
          }}
        >
          {history.map((item) => {
            const isAdvisor = item.role === 'advisor';
            return (
              <div
                key={item.id}
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  alignSelf: isAdvisor ? 'flex-start' : 'flex-end',
                  maxWidth: '85%',
                  background: isAdvisor ? 'var(--bg-secondary)' : 'var(--accent)',
                  border: isAdvisor ? '1px solid var(--border-color)' : 'none',
                  borderRadius: 'var(--radius)',
                  padding: '14px 18px',
                  color: isAdvisor ? 'var(--text-primary)' : '#ffffff',
                  boxShadow: 'var(--shadow)'
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6, gap: 16 }}>
                  <span
                    style={{
                      fontSize: 12,
                      fontWeight: 700,
                      textTransform: 'uppercase',
                      letterSpacing: '0.6px',
                      color: isAdvisor ? 'var(--accent)' : 'rgba(255,255,255,0.85)'
                    }}
                  >
                    {isAdvisor ? 'Советник Soprano' : 'Руководство'}
                  </span>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <span style={{ fontSize: 11, color: isAdvisor ? 'var(--text-muted)' : 'rgba(255,255,255,0.7)' }}>
                      {new Date(item.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                    </span>
                    {!isAdvisor && !loading && <button className="advisor-edit-icon" title="Редактировать" onClick={() => { setEditing(item.id); setEditText(item.text); }}><span>✎</span></button>}
                    {isAdvisor && (
                      <button
                        className="advisor-copy-icon"
                        onClick={() => handleCopyText(item.text)}
                        title="Копировать"
                      >
                        <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/></svg>
                      </button>
                    )}
                  </div>
                </div>

                <div
                  style={{
                    fontSize: 14,
                    lineHeight: '1.6',
                    wordBreak: 'break-word',
                    fontFamily: isAdvisor ? 'var(--font)' : 'inherit'
                  }}
                >
                  {!isAdvisor && editing === item.id ? <div className="advisor-edit-form"><textarea className="form-input advisor-edit-textarea" value={editText} onChange={(event) => setEditText(event.target.value)} /><div className="advisor-edit-actions"><button className="advisor-edit-submit" disabled={loading || !editText.trim()} onClick={() => handleAsk(editText, item.turnId)}>Отправить</button><button className="btn btn-secondary" onClick={() => setEditing(null)}>Отмена</button></div>{toolCalls.some((call) => call.turn_id === item.turnId && call.status === 'confirmed') && <p>Действия, уже выполненные в этой ветке, не будут отменены</p>}</div> : isAdvisor && item.streaming ? <div className="advisor-streaming-text">{item.text}</div> : isAdvisor ? <MarkdownMessage content={item.text} /> : item.text}
                </div>
                {!isAdvisor && branches[item.turnId] && <div className="advisor-branch-switch"><button aria-label="Предыдущая версия" disabled={branches[item.turnId].index === 0} onClick={async () => { preserveChatScrollRef.current = true; await api.switchAITurn(activeConversationId, branches[item.turnId].ids[branches[item.turnId].index - 1]); await reloadConversation(); }}>‹</button><span>{branches[item.turnId].index + 1}/{branches[item.turnId].ids.length}</span><button aria-label="Следующая версия" disabled={branches[item.turnId].index === branches[item.turnId].ids.length - 1} onClick={async () => { preserveChatScrollRef.current = true; await api.switchAITurn(activeConversationId, branches[item.turnId].ids[branches[item.turnId].index + 1]); await reloadConversation(); }}>›</button></div>}
                {isAdvisor && toolCalls.filter((call) => call.turn_id && call.turn_id === item.turnId && call.status !== 'pending_confirmation').map((call) => <ToolCallCard key={call.id || `${call.name}-${item.id}`} call={call} />)}
              </div>
            );
          })}
          {pendingActions.map((action) => <ConfirmActionCard key={action.id} action={action} onResolve={handleResolveAction} />)}
          {loading && (
            <div
              style={{
                alignSelf: 'flex-start',
                background: 'var(--bg-secondary)',
                border: '1px solid var(--border-color)',
                borderRadius: 'var(--radius)',
                padding: '12px 18px',
                display: 'flex',
                alignItems: 'center',
                gap: 12
              }}
            >
              <div className="spinner" style={{ width: 18, height: 18, borderWidth: 2 }} />
              <span style={{ fontSize: 13, color: 'var(--text-secondary)' }}>Советник формулирует директиву...</span>
            </div>
          )}

          <div ref={chatEndRef} />
        </div>

        {/* QUICK SUGGESTIONS */}
        <div style={{ margin: '10px 0 6px', display: 'flex', gap: 8, overflowX: 'auto', paddingBottom: 4 }}>
          {QUICK_PROMPTS.map((q, idx) => (
            <button
              key={idx}
              type="button"
              className="btn btn-secondary btn-sm"
              style={{
                whiteSpace: 'nowrap',
                fontSize: 11,
                padding: '5px 12px',
                borderRadius: 16,
                borderColor: 'var(--border-color)',
                background: 'var(--bg-secondary)',
                color: 'var(--text-secondary)'
              }}
              onClick={() => handleAsk(q)}
              disabled={loading}
            >
              {q}
            </button>
          ))}
        </div>

        {/* INPUT FORM */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleAsk();
          }}
          style={{ display: 'flex', gap: 10, marginTop: 4 }}
        >
          <input
            type="text"
            className="form-input"
            placeholder="Введите вопрос или опишите ситуацию для получения строгой директивы советника..."
            value={prompt}
            onChange={e => setPrompt(e.target.value)}
            disabled={loading}
            style={{ fontSize: 14, padding: '12px 16px' }}
            autoFocus
          />
          <button
            type="submit"
            className="btn btn-primary"
            style={{ padding: '0 24px', fontSize: 14, fontWeight: 700, whiteSpace: 'nowrap' }}
            disabled={loading || !prompt.trim()}
          >
            {loading ? 'Обработка...' : 'Запросить совет'}
          </button>
        </form>
        </div>
      </div>
    </>
  );
}
