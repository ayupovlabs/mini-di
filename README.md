# Mini DI Container

Минимальный контейнер внедрения зависимостей (Dependency Injection) на чистом Python: реестр провайдеров, auto-wiring по type hints конструктора, singleton-кэш, детекция циклических зависимостей.

- **Python:** `>=3.14`
- **Зависимостей в рантайме:** нет
- **Dev:** `ruff`, `pyrefly`, `pytest`

## Установка

```bash
# через uv (рекомендуется)
uv sync

# или обычным pip в editable-режиме
pip install -e .
pip install -e ".[dev]"
```

## Быстрый старт

```python
from mini_di import Container


class Database:
    def __init__(self) -> None:
        self.dsn = "sqlite://"


class UserRepo:
    def __init__(self, db: Database) -> None:
        self.db = db


class UserService:
    def __init__(self, repo: UserRepo) -> None:
        self.repo = repo


container = Container()

# 1. Auto-wiring: ни один класс явно не регистрировали —
#    контейнер сам прочитал __init__ и собрал граф.
service = container.resolve(UserService)
assert isinstance(service.repo.db, Database)

# 2. Singleton
container.register(Database, singleton=True)
assert container.resolve(Database) is container.resolve(Database)

# 3. Готовый instance
container.register("db_url", instance="postgres://localhost/app")
assert container.resolve("db_url") == "postgres://localhost/app"

# 4. Factory
container.register("clock", factory=lambda: 12345, singleton=True)
assert container.resolve("clock") == 12345
```

## API

| Метод                                                              | Назначение                                                                               |
| ------------------------------------------------------------------ | ---------------------------------------------------------------------------------------- |
| `Container()`                                                      | Создать контейнер                                                                        |
| `register(token, *, instance=None, factory=None, singleton=False)` | Зарегистрировать правило: готовый объект, фабрику или класс (по умолчанию — auto-wiring) |
| `resolve(token)`                                                   | Получить объект по токену (класс или строка)                                             |

**Ошибки** (все наследуются от `ContainerError`):

- `MissingDependencyError` — токен не зарегистрирован и не является классом; либо у параметра нет type hint и нет дефолта.
- `CircularDependencyError` — цикл в графе зависимостей; в `.chain` лежит путь, например `[A, B, A]`.

## Запуск тестов

```bash
# через pytest напрямую (pythonpath уже прописан в pyproject.toml)
pytest

# или через uv
uv run pytest

# с подробным выводом
pytest -vv
```

`pythonpath = ["src", "examples"]` в `pyproject.toml` означает, что `mini_di` и модули из `examples/` импортируются без установки пакета.

## Запуск примера

```bash
# через uv
uv run python examples/app.py

# или напрямую, если активировано venv
python examples/app.py
```

## Линтеры и типы

```bash
ruff check .
ruff format .
pyrefly check
```

## Структура проекта

```
.
├── examples/
│   └── app.py            # демонстрационный сценарий
├── src/
│   └── mini_di/
│       ├── __init__.py   # публичный экспорт: Container, ошибки
│       └── container.py  # реализация
├── tests/
│   └── test_container.py
├── pyproject.toml
└── README.md
```

## Как это работает (кратко)

1. `resolve(token)` проверяет, нет ли `token` в стеке `resolving` — если да, кидает `CircularDependencyError`.
2. Проверяет singleton-кэш.
3. Ищет правило в `_registry`. Если правила нет, но `token` — класс, идёт в auto-wiring.
4. Для `kind == "class"` вызывает `_instantiate`, который:
    - читает `get_type_hints(cls.__init__)`,
    - читает `inspect.signature(cls.__init__)`,
    - для каждого параметра рекурсивно резолвит зависимость,
    - примитивы (`int`, `str`, `bool`, `float`, `bytes`) без дефолта не трогает — их нужно регистрировать явно,
    - вызывает `cls(**kwargs)`.

## Лицензия

Добавьте свою (например, MIT).
