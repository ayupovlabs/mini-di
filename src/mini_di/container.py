"""Mini DI Container — минимальный контейнер внедрения зависимостей.

Что такое DI (Dependency Injection)?
------------------------------------
Обычно объекты сами создают свои зависимости:

    class UserService:
        def __init__(self):
            self.repo = UserRepo()   # сервис САМ создаёт репозиторий

Проблема: UserService жёстко привязан к конкретному UserRepo. Трудно
тестировать, трудно подменять реализацию.

DI переворачивает это: объект получает зависимости СНАРУЖИ:

    class UserService:
        def __init__(self, repo: UserRepo):
            self.repo = repo         # репозиторий ПЕРЕДАЛИ

Контейнер — это объект, который умеет:
  1. Хранить реестр: "когда попросят X — отдай вот это".
  2. Автоматически создавать объекты, читая type hints конструктора.
  3. Кэшировать то, что должно быть в единственном экземпляре (singleton).
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any, get_type_hints


class ContainerError(Exception):
    """Базовый класс для всех ошибок контейнера.

    Наследуемся от Exception. Всё, что контейнер кидает «по своей вине»,
    должно быть подклассом этого класса — тогда пользователь может написать:

        try:
            container.resolve(Foo)
        except ContainerError:
            ...
    """


class MissingDependencyError(ContainerError):
    """Кидается, когда зависимость нельзя разрешить.

    Примеры:
      - В реестре нет токена, и это не класс (например, строка "db_url").
      - У параметра конструктора нет type hint и нет значения по умолчанию.
    """


class CircularDependencyError(ContainerError):
    """Кидается, когда при разрешении обнаруживается цикл.

    Пример: A зависит от B, B зависит от A.
    Мы не можем создать A, пока не создадим B, а B — пока не создадим A.
    Это тупик, и контейнер должен явно об этом сказать.
    """

    def __init__(self, chain: list[type[Any] | str]) -> None:
        """Summary одной строкой.

        Дополнительное описание (опционально).

        Args:
            chain: описание."""
        self.chain = chain
        rendered = " -> ".join(_render_token(t) for t in chain)
        super().__init__(f"Circular dependency detected: {rendered}")


def _render_token(token: type[Any] | str) -> str:
    """Превращает токен в человекочитаемое имя для сообщений об ошибках.

        Токен может быть:
          - строкой (например, "db_url") — возвращаем как есть;
          - классом (например, Database) — возвращаем его __qualname__,
            то есть "Database" (а не "<class 'app.Database'>").

    Args:
        token: описание.

    Returns:
        str: описание."""
    if isinstance(token, str):
        return token
    return token.__qualname__


class Container:
    """Минимальный DI-контейнер.

    Публичный API — всего два метода:
      - register(token, ...) — сказать контейнеру, как создавать зависимость.
      - resolve(token)       — попросить готовый объект.

    Всё остальное (_resolve, _auto_resolve, _instantiate) — внутренняя кухня,
    помечена подчёркиванием в начале имени.
    """

    def __init__(self) -> None:
        """Summary одной строкой.

        Дополнительное описание (опционально)."""
        self._registry: dict[type[Any] | str, _Provider] = {}
        self._singletons: dict[type[Any] | str, Any] = {}

    def register(
        self,
        token: type[Any] | str,
        *,
        instance: Any | None = None,
        factory: Callable[[], Any] | None = None,
        singleton: bool = False,
    ) -> None:
        """Зарегистрировать зависимость.

                Параметры:
                  token     — под каким "именем" зависимость будет доступна.
                              Обычно это класс (Database, UserRepo), но может быть и строка.

                  instance  — готовый объект. Если передать его, контейнер всегда будет
                              возвращать именно этот объект (instance = всегда singleton).

                  factory   — функция без аргументов, которая создаёт объект.
                              Вызывается при каждом resolve (или один раз, если singleton=True).

                  singleton — если True, объект создаётся один раз и кэшируется.

                Звёздочка (*) после token делает instance, factory и singleton
                "keyword-only" — их можно передавать только по имени:
                    c.register(Database, singleton=True)   # OK
                    c.register(Database, True)              # ОШИБКА
                Это защита от случайной путаницы аргументов.

        Args:
            token: описание.
            instance: описание.
            factory: описание.
            singleton: описание.

        Raises:
            ContainerError: условие, при котором кидается."""
        if instance is not None and factory is not None:
            raise ContainerError("Provide either `instance` or `factory`, not both.")
        if instance is not None:
            self._registry[token] = _Provider(kind="instance", value=instance, singleton=True)
        elif factory is not None:
            self._registry[token] = _Provider(kind="factory", value=factory, singleton=singleton)
        else:
            self._registry[token] = _Provider(kind="class", value=token, singleton=singleton)

    def resolve(self, token: type[Any] | str) -> Any:
        """Получить готовый объект по токену.

                Это единственная точка входа. Вся рекурсия — внутри _resolve.

        Args:
            token: описание.

        Returns:
            Any: описание."""
        return self._resolve(token, resolving=[])

    def _resolve(self, token: type[Any] | str, resolving: list[type[Any] | str]) -> Any:
        """Сердце контейнера: разрешить один токен.

                resolving — путь, по которому мы пришли сюда. Например, если
                resolve(UserService) вызывает resolve(UserRepo), то при разрешении
                UserRepo список будет [UserService].

        Args:
            token: описание.
            resolving: описание.

        Returns:
            Any: описание.

        Raises:
            ContainerError: условие, при котором кидается.
            CircularDependencyError: условие, при котором кидается.
            MissingDependencyError: условие, при котором кидается."""
        if token in resolving:
            raise CircularDependencyError([*resolving, token])
        if token in self._singletons:
            return self._singletons[token]
        provider = self._registry.get(token)
        if provider is None:
            if isinstance(token, type):
                return self._auto_resolve(token, resolving)
            raise MissingDependencyError(f"No registration found for {token!r}")
        if provider.kind == "instance":
            self._singletons[token] = provider.value
            return provider.value
        if provider.kind == "factory":
            value = provider.value()
            if provider.singleton:
                self._singletons[token] = value
            return value
        if provider.kind == "class":
            value = self._instantiate(provider.value, resolving)
            if provider.singleton:
                self._singletons[token] = value
            return value
        raise ContainerError(f"Unknown provider kind: {provider.kind}")

    def _auto_resolve(self, cls: type[Any], resolving: list[type[Any] | str]) -> Any:
        """Собрать класс, который НЕ был явно зарегистрирован.

                По сути — просто вызываем _instantiate. Отдельный метод нужен,
                чтобы подчеркнуть: это "неявный" путь (пользователь не звал register).

        Args:
            cls: описание.
            resolving: описание.

        Returns:
            Any: описание."""
        return self._instantiate(cls, resolving)

    def _instantiate(self, cls: type[Any], resolving: list[type[Any] | str]) -> Any:
        """Создать экземпляр cls, разрешив все его зависимости из __init__.

                Алгоритм:
                  1. Прочитать type hints конструктора (get_type_hints).
                  2. Прочитать сигнатуру конструктора (inspect.signature).
                  3. Для каждого параметра:
                     - если есть тип — рекурсивно resolve;
                     - если нет типа и нет дефолта — ошибка;
                     - если *args / **kwargs — пропустить.
                  4. Вызвать cls(**kwargs).

        Args:
            cls: описание.
            resolving: описание.

        Returns:
            Any: описание.

        Raises:
            ContainerError: условие, при котором кидается.
            MissingDependencyError: условие, при котором кидается."""
        try:
            hints = get_type_hints(cls.__init__)
        except Exception as exc:
            raise ContainerError(f"Failed to get type hints for {cls!r}: {exc}") from exc
        sig = inspect.signature(cls.__init__)
        kwargs: dict[str, Any] = {}
        new_resolving = [*resolving, cls]
        for name, param in sig.parameters.items():
            if name == "self":
                continue
            if param.kind in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            ):
                continue
            if name in hints:
                dep_type = hints[name]
                if _is_primitive(dep_type) and param.default is not inspect.Parameter.empty:
                    continue
                kwargs[name] = self._resolve(dep_type, new_resolving)
            elif param.default is not inspect.Parameter.empty:
                continue
            else:
                raise MissingDependencyError(
                    f"Cannot resolve parameter '{name}' of {cls!r}: no type hint and no default value."
                )
        return cls(**kwargs)


def _is_primitive(tp: Any) -> bool:
    """True, если тип — примитив, который контейнер не должен разрешать сам.

        Идея: int, str, bool, float, bytes — это "значения", а не "сервисы".
        Какое именно значение нужно — знает только пользователь, поэтому
        такие параметры должны либо иметь дефолт, либо регистрироваться явно.

    Args:
        tp: описание.

    Returns:
        bool: описание."""
    return tp in (int, float, str, bool, bytes)


class _Provider:
    """Внутренний дескриптор: одно правило из реестра.

    Поля:
      kind      — "instance" | "factory" | "class". Определяет, ЧТО делать.
      value     — сам объект / функция / класс.
      singleton — кэшировать ли результат.

    __slots__ — микро-оптимизация: запрещает добавлять новые атрибуты
    и экономит память. Для внутреннего класса это уместно.
    """

    __slots__ = ("kind", "value", "singleton")

    def __init__(self, kind: str, value: Any, singleton: bool) -> None:
        """Summary одной строкой.

        Дополнительное описание (опционально).

        Args:
            kind: описание.
            value: описание.
            singleton: описание."""
        self.kind = kind
        self.value = value
        self.singleton = singleton
