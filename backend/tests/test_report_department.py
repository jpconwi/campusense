from types import SimpleNamespace

import pytest

from app.services import common


@pytest.mark.parametrize("kind", ["reports", "concerns"])
def test_report_rows_include_reporter_department(kind):
    class Row:
        __table__ = SimpleNamespace(columns=[
            SimpleNamespace(key="id"),
            SimpleNamespace(key="reporter_name"),
            SimpleNamespace(key="reporter_email"),
        ])
        id = 1
        reporter_name = "Reporter"
        reporter_email = "reporter@example.com"

    class Result:
        def all(self):
            return [(Row(), "student", "Computer Studies")]

    class Database:
        def execute(self, query):
            return Result()

    rows = common.list_rows(Database(), kind)

    assert rows[0]["submitter_department"] == "Computer Studies"
