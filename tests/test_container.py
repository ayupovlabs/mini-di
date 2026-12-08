import pytest

from mini_di.container import CircularDependencyError, Container


class Database:
    def __init__(self) -> None:
        self.connected = True


class UserRepo:
    def __init__(self, db: Database) -> None:
        self.db = db


class UserService:
    def __init__(self, repo: UserRepo) -> None:
        self.repo = repo


def test_auto_wiring() -> None:
    c = Container()
    svc = c.resolve(UserService)
    assert isinstance(svc, UserService)
    assert isinstance(svc.repo, UserRepo)
    assert isinstance(svc.repo.db, Database)
    assert svc.repo.db.connected is True


# --- Этап 3: scopes и factory ---


def test_transient_creates_new_instances() -> None:
    """Без singleton каждый resolve создаёт новый объект."""
    c = Container()
    c.register(Database)  # transient по умолчанию
    a = c.resolve(Database)
    b = c.resolve(Database)
    assert a is not b


def test_singleton_returns_same_instance() -> None:
    """Singleton кэширует объект внутри контейнера."""
    c = Container()
    c.register(Database, singleton=True)
    a = c.resolve(Database)
    b = c.resolve(Database)
    assert a is b


def test_singleton_shared_across_dependents() -> None:
    """Singleton-зависимость переиспользуется в разных сервисах."""
    c = Container()
    c.register(Database, singleton=True)
    repo1 = c.resolve(UserRepo)
    repo2 = c.resolve(UserRepo)
    # Репозитории разные (transient), но БД внутри — одна и та же.
    assert repo1 is not repo2
    assert repo1.db is repo2.db


def test_factory_provider() -> None:
    """Factory-провайдер вызывается при каждом resolve (transient)."""
    calls: list[int] = []

    def make_db() -> Database:
        calls.append(1)
        return Database()

    c = Container()
    c.register(Database, factory=make_db)
    a = c.resolve(Database)
    b = c.resolve(Database)
    assert a is not b
    assert len(calls) == 2


def test_factory_singleton_called_once() -> None:
    """Factory + singleton: фабрика вызывается только один раз."""
    calls: list[int] = []

    def make_db() -> Database:
        calls.append(1)
        return Database()

    c = Container()
    c.register(Database, factory=make_db, singleton=True)
    a = c.resolve(Database)
    b = c.resolve(Database)
    assert a is b
    assert len(calls) == 1


def test_instance_registration() -> None:
    """Готовый instance всегда возвращается как singleton."""
    c = Container()
    db = Database()
    c.register(Database, instance=db)
    assert c.resolve(Database) is db
    assert c.resolve(Database) is db


class A:
    def __init__(self, b: B) -> None:
        self.b = b


class B:
    def __init__(self, a: A) -> None:
        self.a = a


class SelfRef:
    def __init__(self, other: SelfRef) -> None:
        self.other = other


def test_circular_dependency_detected() -> None:
    c = Container()
    with pytest.raises(CircularDependencyError) as exc_info:
        c.resolve(A)
    # В сообщении должны быть имена классов, а не полные qualified names.
    msg = str(exc_info.value)
    assert "A" in msg and "B" in msg
    assert "Circular dependency" in msg


def test_circular_dependency_direct_self_reference() -> None:
    c = Container()
    with pytest.raises(CircularDependencyError):
        c.resolve(SelfRef)


def test_no_false_positive_on_diamond() -> None:
    """Ромбовидная зависимость — не цикл."""

    class D:
        pass

    class B1:
        def __init__(self, d: D) -> None:
            self.d = d

    class B2:
        def __init__(self, d: D) -> None:
            self.d = d

    class Root:
        def __init__(self, b1: B1, b2: B2) -> None:
            self.b1 = b1
            self.b2 = b2

    c = Container()
    root = c.resolve(Root)
    assert isinstance(root, Root)
    assert isinstance(root.b1, B1)
    assert isinstance(root.b2, B2)
