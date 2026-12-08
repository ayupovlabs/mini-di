from mini_di.container import Container


class Database:
    def __init__(self) -> None:
        self.rows: list[str] = []


class UserRepo:
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, name: str) -> None:
        self.db.rows.append(name)

    def all(self) -> list[str]:
        return list(self.db.rows)


class UserService:
    def __init__(self, repo: UserRepo) -> None:
        self.repo = repo

    def register(self, name: str) -> None:
        self.repo.add(name)


def main() -> None:
    c = Container()
    # Одна БД на всё приложение — иначе каждый сервис получит свою.
    c.register(Database, singleton=True)

    svc = c.resolve(UserService)
    svc.register("alice")
    svc.register("bob")

    # Второй сервис видит те же данные, потому что Database — singleton.
    svc2 = c.resolve(UserService)
    assert svc2.repo.all() == ["alice", "bob"]
    print("OK:", svc2.repo.all())


if __name__ == "__main__":
    main()
