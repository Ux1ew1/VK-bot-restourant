# Разработка без Docker

Создайте отдельную пустую базу PostgreSQL 16 для разработки. Укажите строку подключения в окружении терминала. Файл .env автоматически читают Compose и локальный процесс app.vk.

```sh
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL='postgresql+psycopg://USER:PASSWORD@localhost:5432/DB'
alembic upgrade head
alembic check
python -m pytest -q
uvicorn app.main:app --reload
```

Замените параметры URL своими, специальные символы кодируйте для URL. Не сохраняйте реальные пароли в истории терминала. Без DATABASE_URL тест подключения пропускается. Для новой схемы измените app/models.py, выполните `alembic revision --autogenerate -m description`, прочтите upgrade и downgrade. Проверяйте откат исключительно на одноразовой БД. Первая миграция при откате удаляет все три таблицы.

Во втором терминале из корня с Node.js 24 выполните

```sh
cd frontend
npm ci
npm test
npm run build
npm run dev
```

Откройте адрес Vite. /api проксируется на 127.0.0.1:8000. При изменении зависимостей обновите package-lock.json или requirements.in и requirements.txt в чистом окружении Python 3.12. CI запускает тесты, проверку миграций, сборку панели и HTTP-проверку Compose без внешних ключей.
