# Soprano — AI Project Manager

Soprano — веб-приложение для управления организациями, командами и проектами. Backend построен на FastAPI, SQLAlchemy и PostgreSQL; frontend — на React и Vite.

## Возможности Soprano

- управление организациями, участниками, ролями и проектами;
- задачи с исполнителями, приоритетами, сроками и статусами;
- Kanban-доски, календарь и диаграмма Ганта;
- проектная документация, аналитика и финансовые данные;
- интеграция с GitHub для чтения данных выбранного репозитория.

## AI-советник — агент проекта

Советник на базе Gemini работает как агент: он может поэтапно вызывать инструменты приложения, получать результаты и использовать их для следующего шага. В зависимости от выбранного проекта и прав пользователя агент умеет читать задачи и аналитику, искать и читать документы базы знаний, а также просматривать подключённый GitHub-репозиторий.

Поиск по документам использует RAG: тексты разбиваются на чанки, для них строятся эмбеддинги, а поиск объединяет векторное и полнотекстовое ранжирование. Агент может прочитать документ целиком или запросить диапазон чанков. Для создания и изменения проектов, задач и документов агент формирует предложение; запись выполняется после подтверждения пользователя.

## Требования

- Python 3.11 или новее;
- Node.js и npm;
- PostgreSQL с доступным расширением [pgvector](https://github.com/pgvector/pgvector).

Python-пакет `pgvector` из `backend/requirements.txt` — клиентская библиотека. На сервере PostgreSQL тоже должно быть установлено расширение `vector`.

## Установка и запуск

### 1. Запустите PostgreSQL с pgvector

Можно использовать существующий сервер PostgreSQL, если для него установлено расширение pgvector. Например, с Docker:

```sh
docker run --name soprano-postgres \
  -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD=postgres \
  -e POSTGRES_DB=soprano \
  -p 5432:5432 \
  -d pgvector/pgvector:pg16
```

Имя базы данных выбирается вами. Укажите это имя, пользователя, пароль и адрес сервера в `DATABASE_URL` на следующем шаге.

### 2. Создайте виртуальное окружение и установите Python-зависимости

Из корневой папки репозитория:

**Windows (PowerShell):**

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
```

**macOS / Linux:**

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r backend/requirements.txt
```

### 3. Настройте backend

Создайте `backend/.env` (в PowerShell путь можно записать как `backend\.env`) и укажите параметры подключения. Например:

```env
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/soprano
SECRET_KEY=replace-with-a-long-random-secret
GEMINI_API_KEY=your-gemini-api-key
```

Подставьте в `DATABASE_URL` имя выбранной базы, учётные данные и адрес PostgreSQL. Ключ Gemini нужен AI-советнику и для генерации эмбеддингов. Без ключа приложение запускается, но поиск RAG использует только полнотекстовую часть.

Для шифрования токенов GitHub задайте `INTEGRATIONS_ENCRYPTION_KEY`. Сгенерируйте значение командой:

```sh
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Сохраните ключ в `backend/.env` и не меняйте его после сохранения GitHub-токенов: без прежнего ключа их нельзя расшифровать.

### 4. Создайте таблицы и проиндексируйте документы

Из корня репозитория с активированным виртуальным окружением:

```sh
python backend/init_db.py
python backend/reindex_documents.py
```

Инициализация включает PostgreSQL-расширение `vector` и создаёт таблицы. Скрипт индексации создаёт чанки для существующих документов и пытается получить для них эмбеддинги.

### 5. Установите frontend-зависимости

```sh
cd frontend
npm install
```

### 6. Запустите backend и frontend

Откройте два терминала. Backend запускайте из папки `backend`, frontend — из `frontend`.

Терминал 1 — backend:

```sh
cd backend
python -m uvicorn app.main:app --reload --port 8000
```

Терминал 2 — frontend:

```sh
cd frontend
npm run dev
```

Frontend будет доступен обычно по адресу `http://localhost:5173`, API — `http://localhost:8000`, интерактивная документация API — `http://localhost:8000/docs`.

## Тесты и сборка

Из корня репозитория:

```sh
python -m pytest -c test/pytest.ini
```

Сборка frontend:

```sh
cd frontend
npm run build
```
# GitHub MCP

ИИ-советник читает GitHub через GitHub MCP в режиме только чтения. Для привязки используйте fine-grained токен `github_pat_…`, ограниченный одним репозиторием, с правами Read-only: Contents, Issues, Pull requests и Metadata. Классические токены `ghp_…` отклоняются. Проверить доступность инструментов можно из `backend`: `python check_github_mcp.py https://github.com/owner/repository`.
