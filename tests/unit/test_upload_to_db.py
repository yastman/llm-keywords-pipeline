"""TDD test: issue #7 — upload_to_db.py must import without mysql.connector present.

The bug: tests/unit/test_upload_to_db.py caused ImportError because
scripts/upload_to_db.py had a top-level `import mysql.connector`.
Fix: defer the import to the connect() function (lazy import).
"""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch

import pytest

# Ensure scripts/ is importable even without it being a package
SCRIPTS_DIR = Path(__file__).parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import upload_to_db  # noqa: E402

ENV = {
    "DB_HOST": "db.example",
    "DB_PORT": "3307",
    "MYSQL_DATABASE": "shop",
    "MYSQL_USER": "u",
    "MYSQL_PASSWORD": "not-printed",
}


@pytest.fixture
def db_env(monkeypatch):
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)


class TestImportDoesNotRequireMysql:
    """upload_to_db must be importable even if mysql.connector is missing."""

    def test_module_importable_without_mysql(self, monkeypatch):
        """Removing mysql from sys.modules must not break module import."""
        # Remove mysql from sys.modules to simulate missing package
        saved = {k: v for k, v in sys.modules.items() if "mysql" in k}
        for k in saved:
            sys.modules.pop(k, None)
        try:
            # Re-import must succeed — mysql import is lazy
            import importlib

            importlib.reload(upload_to_db)
        except ImportError as exc:
            pytest.fail(f"upload_to_db import failed without mysql: {exc}")
        finally:
            sys.modules.update(saved)


class TestGetConnectionConfig:
    """get_connection_config reads env vars and has no defaults."""

    def test_reads_from_env(self, db_env):
        assert upload_to_db.get_connection_config() == {
            "host": "db.example",
            "port": 3307,
            "database": "shop",
            "user": "u",
            "password": "not-printed",
        }

    @pytest.mark.parametrize("name", ENV)
    def test_missing_variable_is_named(self, db_env, monkeypatch, name):
        monkeypatch.delenv(name)
        with pytest.raises(SystemExit, match=f"Not set: {name}\\."):
            upload_to_db.get_connection_config()

    def test_port_that_is_not_a_number_is_named(self, db_env, monkeypatch):
        monkeypatch.setenv("DB_PORT", "порт")
        with pytest.raises(SystemExit, match="DB_PORT is not a number"):
            upload_to_db.get_connection_config()


class TestConnect:
    """connect() must raise ImportError if mysql.connector is missing."""

    def test_raises_import_error_if_mysql_missing(self, monkeypatch):
        """When mysql.connector cannot be imported, connect() raises ImportError."""

        def bad_import(name, *args, **kwargs):
            if name == "mysql.connector":
                raise ImportError("No module named 'mysql'")
            return original_import(name, *args, **kwargs)

        import builtins

        original_import = builtins.__import__
        monkeypatch.setattr(builtins, "__import__", bad_import)

        with pytest.raises(ImportError, match="mysql-connector-python"):
            upload_to_db.connect({})

    def test_calls_connector_connect(self):
        """connect() must pass config dict to mysql.connector.connect()."""
        mock_connector = MagicMock()
        mock_connector.connect.return_value = MagicMock()

        mock_mysql = MagicMock()
        mock_mysql.connector = mock_connector

        with patch.dict(sys.modules, {"mysql": mock_mysql, "mysql.connector": mock_connector}):
            config = {
                "host": "localhost",
                "port": 3306,
                "database": "db",
                "user": "u",
                "password": "p",
            }
            upload_to_db.connect(config)

        mock_connector.connect.assert_called_once_with(**config)


class TestExecuteSqlFile:
    """execute_sql_file splits SQL on semicolons outside literals and executes each statement."""

    def test_semicolons_and_escaped_quotes_inside_literals(self, tmp_path):
        first = "INSERT INTO t (body) VALUES ('<p>Шампунь; для авто</p>')"
        second = "UPDATE t SET a='it\\'s; ok' WHERE id=1"
        sql_path = tmp_path / "test.sql"
        sql_path.write_text(f"{first};\n{second};\n", encoding="utf-8")

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        mock_cursor.rowcount = 1

        counts = upload_to_db.execute_sql_file(mock_conn, sql_path)

        assert [c.args[0] for c in mock_cursor.execute.call_args_list] == [first, second]
        assert counts == (2, 2)

    @pytest.mark.parametrize(
        ("sql", "expected"),
        [
            ("SELECT 'a'';b'; SELECT 2", ["SELECT 'a'';b'", "SELECT 2"]),
            ('SELECT "a;b"; SELECT 2', ['SELECT "a;b"', "SELECT 2"]),
            ("SELECT `a;b`; SELECT 2", ["SELECT `a;b`", "SELECT 2"]),
            ("SELECT 'a\\\\'; SELECT 2", ["SELECT 'a\\\\'", "SELECT 2"]),
        ],
    )
    def test_split_statements_quote_forms(self, sql, expected):
        assert upload_to_db.split_statements(sql) == expected

    def test_split_statements_drops_comment_only_last_chunk(self, tmp_path, monkeypatch):
        from llm_keywords_pipeline.generate import sql as sql_mod

        monkeypatch.setattr(sql_mod, "PROJECT_DIR", tmp_path)
        (tmp_path / "project.toml").write_text(
            '[opencart]\ntable_prefix = "oc_"\nlanguage_ids = { ru = 3 }\n', encoding="utf-8"
        )
        content = tmp_path / "categories" / "a" / "content"
        content.mkdir(parents=True)
        (content / "a_ru.md").write_text("# H1\n\nText\n", encoding="utf-8")
        sql = "\n".join(
            [
                "SET NAMES utf8mb4;",
                sql_mod.generate_update_sql("a", 1),
                sql_mod.generate_update_sql("empty", 2),  # no content → comments only
            ]
        )

        statements = upload_to_db.split_statements(sql)

        assert len(statements) == 2
        assert statements[0] == "SET NAMES utf8mb4"
        assert "UPDATE `oc_category_description`" in statements[1]

    def test_returns_statement_and_changed_row_counts(self, tmp_path):
        sql_path = tmp_path / "test.sql"
        sql_path.write_text(
            "INSERT INTO t VALUES (1);\nINSERT INTO t VALUES (2);", encoding="utf-8"
        )

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value = mock_cursor
        type(mock_cursor).rowcount = PropertyMock(side_effect=[-1, 3])

        counts = upload_to_db.execute_sql_file(mock_conn, sql_path)

        assert counts == (2, 3)
        assert mock_cursor.execute.call_count == 2
        mock_conn.commit.assert_called_once()


@pytest.mark.usefixtures("db_env")
class TestMain:
    """main() returns exit codes correctly."""

    @pytest.fixture
    def sql_path(self, tmp_path):
        path = tmp_path / "test.sql"
        path.write_text("SELECT 1; SELECT 2;", encoding="utf-8")
        return path

    def test_help_returns_0(self, capsys):
        assert upload_to_db.main(["--help"]) == 0
        assert "Usage:" in capsys.readouterr().out

    def test_second_file_is_refused_before_connecting(self, sql_path, capsys):
        with patch.object(upload_to_db, "connect") as connect:
            assert upload_to_db.main([str(sql_path), str(sql_path)]) == 1
        connect.assert_not_called()
        assert "Give one file, got 2" in capsys.readouterr().out

    def test_folder_returns_1(self, tmp_path, capsys):
        assert upload_to_db.main([str(tmp_path)]) == 1
        assert f"File not found: {tmp_path}" in capsys.readouterr().out

    def test_no_environment_stops_before_connecting(self, sql_path, monkeypatch):
        for name in ENV:
            monkeypatch.delenv(name)
        with patch.object(upload_to_db, "connect") as connect:
            with pytest.raises(SystemExit, match="Not set: DB_HOST, DB_PORT, MYSQL_DATABASE"):
                upload_to_db.main([str(sql_path)])
        connect.assert_not_called()

    def test_target_is_printed_before_connecting(self, sql_path, capsys):
        printed = []

        def connect(config):
            printed.append(capsys.readouterr().out)
            return MagicMock(**{"cursor.return_value.rowcount": 1})

        with patch.object(upload_to_db, "connect", connect):
            assert upload_to_db.main([str(sql_path)]) == 0
        assert printed == [f"Uploading {sql_path} to db.example:3307, database shop\n"]
        assert "not-printed" not in printed[0]

    def test_connection_error_is_one_line(self, sql_path, capsys):
        with patch.object(upload_to_db, "connect", side_effect=OSError("refused\nby host")):
            assert upload_to_db.main([str(sql_path)]) == 1
        line = capsys.readouterr().out.splitlines()[1:]
        assert line == [f"❌ {sql_path} to db.example:3307, database shop: refused by host"]

    def test_file_that_is_not_utf8_is_named(self, sql_path, capsys):
        sql_path.write_bytes("SELECT 'Піна';".encode("cp1251"))
        with patch.object(upload_to_db, "connect", return_value=MagicMock()):
            assert upload_to_db.main([str(sql_path)]) == 1
        assert f"❌ {sql_path} to" in capsys.readouterr().out.splitlines()[1]

    def test_bom_is_not_sent(self, sql_path):
        sql_path.write_bytes(b"\xef\xbb\xbf" + sql_path.read_bytes())
        conn = MagicMock(**{"cursor.return_value.rowcount": 0})
        with patch.object(upload_to_db, "connect", return_value=conn):
            assert upload_to_db.main([str(sql_path)]) == 0
        assert conn.cursor.return_value.execute.call_args_list[0].args == ("SELECT 1",)

    def test_file_without_statements_returns_1(self, sql_path, capsys):
        sql_path.write_text("-- only a comment\n", encoding="utf-8")
        with patch.object(upload_to_db, "connect", return_value=MagicMock()):
            assert upload_to_db.main([str(sql_path)]) == 1
        assert f"No SQL statements in {sql_path}" in capsys.readouterr().out

    def test_no_args_returns_1(self):
        assert upload_to_db.main([]) == 1

    def test_missing_file_returns_1(self, tmp_path):
        assert upload_to_db.main([str(tmp_path / "nope.sql")]) == 1

    def test_missing_mysql_returns_1(self, tmp_path):
        sql_path = tmp_path / "test.sql"
        sql_path.write_text("SELECT 1;", encoding="utf-8")

        with patch.object(
            upload_to_db, "connect", side_effect=ImportError("mysql-connector-python is required")
        ):
            result = upload_to_db.main([str(sql_path)])
        assert result == 1

    @pytest.mark.parametrize("rows", [0, 1])
    def test_success_prints_changed_rows_and_returns_0(self, tmp_path, capsys, rows):
        sql_path = tmp_path / "test.sql"
        sql_path.write_text("UPDATE t SET a=1 WHERE id=1;", encoding="utf-8")

        mock_conn = MagicMock()
        mock_conn.cursor.return_value.rowcount = rows

        with patch.object(upload_to_db, "connect", return_value=mock_conn):
            result = upload_to_db.main([str(sql_path)])

        assert result == 0
        assert f"changed {rows} row(s)" in capsys.readouterr().out
        mock_conn.close.assert_called_once()
        mock_conn.rollback.assert_not_called()

    def test_failing_statement_rolls_back_closes_and_returns_1(self, tmp_path, capsys):
        sql_path = tmp_path / "test.sql"
        sql_path.write_text("SELECT 1; SELECT broken;", encoding="utf-8")

        mock_conn = MagicMock()
        mock_conn.cursor.return_value.rowcount = 0
        mock_conn.cursor.return_value.execute.side_effect = [None, RuntimeError("syntax error")]

        with patch.object(upload_to_db, "connect", return_value=mock_conn):
            assert upload_to_db.main([str(sql_path)]) == 1

        assert capsys.readouterr().out.splitlines()[-1].endswith("database shop: syntax error")
        mock_conn.commit.assert_not_called()
        mock_conn.rollback.assert_called_once()
        mock_conn.close.assert_called_once()

    @pytest.mark.parametrize(
        ("failing", "reason"),
        [
            (["execute", "rollback"], "lost\nin execute; rollback failed: lost\nin rollback"),
            (["execute", "close"], "lost\nin execute; close failed: lost\nin close"),
            (["close"], "close failed: lost\nin close"),
        ],
    )
    def test_lost_connection_is_one_line_with_every_reason(self, sql_path, capsys, failing, reason):
        conn = MagicMock(**{"cursor.return_value.rowcount": 1})
        calls = {
            "execute": conn.cursor.return_value.execute,
            "rollback": conn.rollback,
            "close": conn.close,
        }
        for name in failing:
            calls[name].side_effect = OSError(f"lost\nin {name}")

        with patch.object(upload_to_db, "connect", return_value=conn):
            assert upload_to_db.main([str(sql_path)]) == 1

        assert capsys.readouterr().out.splitlines()[1:] == [
            f"❌ {sql_path} to db.example:3307, database shop: {' '.join(reason.split())}"
        ]
        conn.close.assert_called_once()

    def test_target_reaches_a_pipe_before_the_first_statement(self, sql_path):
        """The fake connection writes past the buffer of print, straight to the pipe."""
        code = f"""
import os, sys
from unittest.mock import MagicMock
sys.path.insert(0, {str(SCRIPTS_DIR)!r})
import upload_to_db
conn = MagicMock(**{{"cursor.return_value.rowcount": 1}})
conn.cursor.return_value.execute.side_effect = lambda sql: os.write(1, b"execute\\n")
upload_to_db.connect = lambda config: conn
sys.exit(upload_to_db.main([{str(sql_path)!r}]))
"""
        # Without PYTHONUNBUFFERED, which would hide a missing flush
        env = {k: v for k, v in os.environ.items() if k != "PYTHONUNBUFFERED"}
        result = subprocess.run(
            [sys.executable, "-c", code],
            env={**env, "PYTHONIOENCODING": "utf-8"},
            capture_output=True,
            encoding="utf-8",
        )

        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines()[:2] == [
            f"Uploading {sql_path} to db.example:3307, database shop",
            "execute",
        ]
