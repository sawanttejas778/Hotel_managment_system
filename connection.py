import logging
import mysql.connector
from dotenv import load_dotenv
import os
import json
import re
import uuid
from flask import g, has_app_context, has_request_context, request, session

load_dotenv()

_DML_START = re.compile(r"^\s*(?:/\*.*?\*/\s*)*(INSERT|UPDATE|DELETE|REPLACE)\b", re.I | re.S)
_INSERT_COLUMNS = re.compile(
    r"\bINSERT\s+(?:IGNORE\s+)?INTO\s+[\w.`\"]+\s*\((.*?)\)\s*VALUES\b",
    re.I | re.S,
)
_SENSITIVE_FIELD = re.compile(
    r"password|passwd|token|otp|secret|api[_-]?key|bank[_-]?(?:account|ifsc)|"
    r"account[_-]?number|customer[_-]?name|customer[_-]?(?:phone|email)|"
    r"(?:^|[_-])(?:phone|mobile|email|id[_-]?(?:number|no))(?:$|[_-])",
    re.I,
)


def current_actor():
    """Return a non-sensitive actor summary for database audit logs."""
    if not has_request_context():
        return {"request_id": None, "userid": "system"}

    return {
        "request_id": request.headers.get("X-Request-ID") or getattr(request, "request_id", None),
        "userid": session.get("userid") or "anonymous",
    }


def _json_value(value):
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (bytes, bytearray)):
        return "<binary data>"
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {
            str(key): (
                "<redacted>" if _SENSITIVE_FIELD.search(str(key))
                else _json_value(item)
            )
            for key, item in value.items()
        }
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _parameter_fields(statement, parameters):
    """Associate common INSERT/UPDATE placeholders with their column names."""
    if parameters is None:
        return {}
    if isinstance(parameters, dict):
        return {
            str(key): ("<redacted>" if _SENSITIVE_FIELD.search(str(key)) else _json_value(value))
            for key, value in parameters.items()
        }

    values = list(parameters) if isinstance(parameters, (list, tuple)) else [parameters]
    fields = {}
    insert_match = _INSERT_COLUMNS.search(statement)
    if insert_match:
        columns = [column.strip().strip("`\"") for column in insert_match.group(1).split(",")]
        for index, (column, value) in enumerate(zip(columns, values)):
            fields[column] = "<redacted>" if _SENSITIVE_FIELD.search(column) else _json_value(value)
        for index, value in enumerate(values[len(columns):], start=len(columns)):
            fields[f"parameter_{index + 1}"] = _json_value(value)
        return fields

    update_match = re.search(r"\bSET\b(.*?)(?:\bWHERE\b|$)", statement, re.I | re.S)
    if update_match:
        for assignment in re.finditer(
            r"(?:`([^`]+)`|([\w]+))\s*=\s*(.*?)(?=,\s*(?:`[^`]+`|[\w]+)\s*=|$)",
            update_match.group(1),
            re.S,
        ):
            column = assignment.group(1) or assignment.group(2)
            expression = assignment.group(3).strip()
            first_index = (
                statement[:update_match.start(1) + assignment.start(3)].count("%s")
            )
            placeholder_count = expression.count("%s")
            if placeholder_count:
                assigned_value = values[first_index:first_index + placeholder_count]
                if len(assigned_value) == 1:
                    assigned_value = assigned_value[0]
            else:
                assigned_value = expression
            fields[column] = (
                "<redacted>" if _SENSITIVE_FIELD.search(column)
                else _json_value(assigned_value)
            )

    where_match = re.search(r"\bWHERE\b(.*?)(?:\bORDER\s+BY\b|\bLIMIT\b|$)", statement, re.I | re.S)
    if where_match:
        for condition in re.finditer(
            r"(?:`([^`]+)`|([\w]+))\s*(?:=|<>|!=|>=|<=|>|<|LIKE)\s*%s",
            where_match.group(1),
            re.I,
        ):
            index = statement[:where_match.start(1) + condition.end()].count("%s") - 1
            if 0 <= index < len(values):
                column = condition.group(1) or condition.group(2)
                label = f"where_{column}"
                fields[label] = (
                    "<redacted>" if _SENSITIVE_FIELD.search(column)
                    else _json_value(values[index])
                )

    if not fields:
        for index, value in enumerate(values):
            fields[f"parameter_{index + 1}"] = _json_value(value)
    return fields


def _audit_statement(connection, statement, parameters, rowcount, lastrowid):
    match = _DML_START.match(statement or "")
    if not match:
        return

    operation = match.group(1).upper()
    table_match = re.search(
        r"\b(?:INSERT\s+(?:IGNORE\s+)?INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO)\s+([`\w.]+)",
        statement,
        re.I,
    )
    connection.pending_audit.append({
        "transaction_id": connection.transaction_id,
        "request_id": current_actor().get("request_id"),
        "actor": current_actor(),
        "operation": operation,
        "table": table_match.group(1).replace("`", "") if table_match else None,
        "statement": " ".join(statement.split()),
        "changed_fields": _parameter_fields(statement, parameters),
        "affected_rows": rowcount,
        "last_insert_id": lastrowid,
    })


class _AuditedCursor:
    def __init__(self, cursor, connection):
        self._cursor = cursor
        self._connection = connection
        self._closed = False

    def execute(self, operation, params=None, *args, **kwargs):
        result = self._cursor.execute(operation, params, *args, **kwargs)
        _audit_statement(
            self._connection,
            operation,
            params,
            self._cursor.rowcount,
            self._cursor.lastrowid,
        )
        return result

    def executemany(self, operation, seq_params, *args, **kwargs):
        params_list = list(seq_params)
        result = self._cursor.executemany(operation, params_list, *args, **kwargs)
        for params in params_list:
            _audit_statement(
                self._connection,
                operation,
                params,
                1,
                None,
            )
        return result

    def __getattr__(self, name):
        return getattr(self._cursor, name)

    def __enter__(self):
        self._cursor.__enter__()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return self._cursor.__exit__(exc_type, exc_value, traceback)
        finally:
            self._closed = True

    def close(self):
        if not self._closed:
            self._cursor.close()
            self._closed = True

    def __iter__(self):
        return iter(self._cursor)

    def __next__(self):
        return next(self._cursor)


class _AuditedConnection:
    def __init__(self, connection):
        self._connection = connection
        self.pending_audit = []
        self.transaction_id = uuid.uuid4().hex
        self._closed = False

    def cursor(self, *args, **kwargs):
        return _AuditedCursor(self._connection.cursor(*args, **kwargs), self)

    def commit(self):
        result = self._connection.commit()
        audit_logger = logging.getLogger("data_changes")
        for event in self.pending_audit:
            audit_logger.info(json.dumps(event, default=str, separators=(",", ":")))
        self.pending_audit.clear()
        self.transaction_id = uuid.uuid4().hex
        return result

    def rollback(self):
        result = self._connection.rollback()
        self.pending_audit.clear()
        self.transaction_id = uuid.uuid4().hex
        return result

    @property
    def closed(self):
        return self._closed

    def close(self):
        if not self._closed:
            self._connection.close()
            self._closed = True

    def __getattr__(self, name):
        return getattr(self._connection, name)


def close_db(_exception=None):
    """Release every connection opened during this Flask app context."""
    resources = g.pop("_db_resources", [])
    for cursor, conn in reversed(resources):
        if not conn.closed:
            try:
                if conn.in_transaction or conn.pending_audit:
                    conn.rollback()
            except mysql.connector.Error:
                logging.getLogger(__name__).exception(
                    "Failed to roll back an open database transaction during cleanup"
                )

        try:
            cursor.close()
        except mysql.connector.Error:
            logging.getLogger(__name__).exception(
                "Failed to close a database cursor during cleanup"
            )
        try:
            conn.close()
        except mysql.connector.Error:
            logging.getLogger(__name__).exception(
                "Failed to close a database connection during cleanup"
            )


def get_db():
    """Open an audited MySQL connection tracked for Flask-context cleanup."""
    raw_connection = mysql.connector.connect(
        host=os.getenv("host"),
        user=os.getenv("user"),
        password=os.getenv("password"),
        database=os.getenv("database")
    )
    audited_conn = _AuditedConnection(raw_connection)
    try:
        cursor = audited_conn.cursor(dictionary=True)
    except BaseException:
        audited_conn.close()
        raise

    if has_app_context():
        resources = g.get("_db_resources")
        if resources is None:
            resources = []
            g._db_resources = resources
        resources.append((cursor, audited_conn))

    return audited_conn, cursor