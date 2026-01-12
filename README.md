# Nokta Chat Bot

Telegram-бот для модерации чата с AI-аналитикой, системой кредитов и мини-играми.

## Возможности

### 🛡 Модерация
- **Бан пользователей** — временный или постоянный
- **Мут пользователей** — временное ограничение отправки сообщений
- **Управление модераторами** — назначение и удаление модераторов
- **Капча для новых участников** — защита от ботов

### 🤖 AI-аналитика
- Автоматическое определение нецензурной лексики
- Обнаружение конфликтов в чате
- Ежедневная AI-сводка активности чата (в 00:00 MSK)

### 🎮 Игры и NC (Nokta Credits)
- **Слот-машина** — игра с Telegram-слотами
- **Камень-ножницы-бумага** — PvP-игра
- **Кости** — PvP-игра с Telegram-кубиками
- **Ежедневный бонус** — 10 NC каждые 24 часа
- **Промокоды** — создание и активация промокодов

### 🎁 Розыгрыши
- Создание розыгрышей с NC или кастомными призами
- Автоматический выбор победителей
- Автоматическое начисление NC-призов

### 📊 Статистика
- Топ по нецензурной лексике
- Топ по участию в конфликтах
- Статистика сообщений за день/неделю/месяц

## Установка

### Требования
- Python 3.11+
- Telegram Bot Token (от [@BotFather](https://t.me/BotFather))
- Google Gemini API Key

### Шаги установки

1. **Клонируйте репозиторий**
```bash
git clone https://github.com/leafageteam/noktachatbot.git
cd noktachatbot
```

2. **Создайте виртуальное окружение**
```bash
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/macOS
source venv/bin/activate
```

3. **Установите зависимости**
```bash
pip install -r requirements.txt
```

4. **Настройте переменные окружения**
```bash
cp .env.example .env
```

Отредактируйте `.env` файл:
```env
# Telegram Bot Token от @BotFather
BOT_TOKEN=your_bot_token_here

# ID чата для мониторинга
CHAT_ID=123456789

# ID администраторов (через запятую)
ADMIN_IDS=123456789,987654321

# Google Gemini API Key
GEMINI_API_KEY=your_gemini_api_key_here

# URL базы данных (по умолчанию SQLite)
DATABASE_URL=sqlite+aiosqlite:///nokta.db
```

5. **Запустите бота**
```bash
python run.py
```

## Команды

### Команды в чате (для модераторов)

| Команда | Описание |
|---------|----------|
| `/ban` | Забанить пользователя (ответом на сообщение) |
| `/ban Nd` | Забанить на N дней |
| `/ban Nh` | Забанить на N часов |
| `/ban Nm` | Забанить на N минут |
| `/mute` | Замутить на 60 минут (ответом на сообщение) |
| `/mute Nd` | Замутить на N дней |
| `/mute Nh` | Замутить на N часов |
| `/mute Nm` | Замутить на N минут |
| `/game` | Открыть игровое меню |

### Команды в личных сообщениях (для админов)

| Команда | Описание |
|---------|----------|
| `/start` | Открыть админ-панель |
| `/admin` | Открыть админ-панель |

## Админ-панель

Админ-панель доступна только администраторам в личных сообщениях с ботом.

### Разделы админ-панели

- **📊 Статистика** — просмотр статистики чата
- **🛡 Модерация** — управление банами, мутами и модераторами
- **🎫 Промокоды** — создание и управление промокодами
- **🎁 Розыгрыши** — создание и управление розыгрышами

## Структура проекта

```
nokta-chat-bot/
├── bot/
│   ├── __init__.py
│   ├── config.py           # Конфигурация (pydantic-settings)
│   ├── main.py             # Точка входа бота
│   ├── filters/            # Фильтры авторизации
│   │   ├── __init__.py
│   │   └── auth.py         # AdminFilter, ModeratorFilter, ChatFilter
│   ├── handlers/           # Обработчики команд
│   │   ├── __init__.py
│   │   ├── chat.py         # Команды в чате
│   │   └── private.py      # Админ-панель
│   ├── keyboards/          # Inline-клавиатуры
│   │   ├── __init__.py
│   │   └── inline.py
│   ├── models/             # SQLAlchemy модели
│   │   ├── __init__.py
│   │   ├── base.py         # База и сессия
│   │   ├── user.py         # Пользователи
│   │   ├── message.py      # Сообщения
│   │   ├── moderation.py   # Баны, муты, модераторы
│   │   ├── game.py         # Игры, промокоды, розыгрыши
│   │   └── captcha.py      # Капча
│   ├── services/           # Бизнес-логика
│   │   ├── __init__.py
│   │   ├── moderation.py   # Сервис модерации
│   │   ├── game.py         # Сервис игр и NC
│   │   ├── giveaway.py     # Сервис розыгрышей
│   │   ├── captcha.py      # Сервис капчи
│   │   ├── ai_analyzer.py  # AI-анализатор
│   │   └── stats.py        # Сервис статистики
│   └── tasks/              # Планировщик задач
│       ├── __init__.py
│       └── scheduler.py    # APScheduler задачи
├── .env                    # Переменные окружения
├── .env.example            # Пример .env файла
├── requirements.txt        # Зависимости
├── run.py                  # Скрипт запуска
└── README.md               # Документация
```

## Технологии

- **[aiogram 3.x](https://docs.aiogram.dev/)** — асинхронный Telegram Bot API
- **[google-genai](https://ai.google.dev/gemini-api/docs)** — Google Gemini API для AI-анализа
- **[SQLAlchemy](https://www.sqlalchemy.org/)** — ORM для работы с базой данных
- **[aiosqlite](https://aiosqlite.omnilib.dev/)** — асинхронный драйвер SQLite
- **[APScheduler](https://apscheduler.readthedocs.io/)** — планировщик задач
- **[pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)** — управление конфигурацией

## Лицензия

MIT License
