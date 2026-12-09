import time
import json
from datetime import datetime, UTC
import pymysql
from flask import current_app
from . import db
from .checks import compile_check, evaluate
from .constants import WEIGHTS

RULE_JOIN = """SELECT r.*, d.schema_name, d.table_name, d.source_id,
    a.name AS attribute_name, s.name AS source_name, s.host, s.port,
    s.database_name, s.credential_key FROM rules r
    JOIN datasets d ON d.id=r.dataset_id JOIN sources s ON s.id=d.source_id
    LEFT JOIN attributes a ON a.id=r.attribute_id"""


def safe_error(exc):
    if isinstance(exc, pymysql.MySQLError):
        code = exc.args[0] if exc.args else "unknown"
        return f"Ошибка MySQL {code}. Проверьте доступность источника и параметры правила."
    if isinstance(exc, (ValueError, KeyError)):
        return str(exc)[:500]
    return f"Техническая ошибка {type(exc).__name__}. Проверьте журнал приложения."


def run_one(rule, user_id=None, trigger="MANUAL"):
    start = datetime.now(UTC).replace(tzinfo=None)
    clock = time.monotonic()
    total = failed = 0
    score, status, error = None, "ERROR", None
    db.audit("CHECK_START", "Запуск: " + rule["name"], entity="rules", entity_id=rule["id"])
    db.commit()
    try:
        columns = [a["name"] for a in db.query("SELECT name FROM attributes WHERE dataset_id=%s", (rule["dataset_id"],))]
        sql, params = compile_check(rule, columns)
        with db.source_connection(rule) as source:
            with source.cursor() as cur:
                cur.execute(sql, params)
                result = cur.fetchone()
        total, failed = int(result["total"]), int(result["failed"])
        score, status = evaluate(total, failed, rule["threshold"])
    except Exception as exc:
        error = safe_error(exc)
        current_app.logger.error("Rule %s failed: %s", rule["id"], error)
    duration = round((time.monotonic() - clock) * 1000)
    try:
        run_id = db.execute("""INSERT INTO runs
            (rule_id, started_at, finished_at, total_count, failed_count, dq_score, status,
             error_text, duration_ms, user_id, trigger_type, rule_name, dimension, severity, weight, threshold, definition_snapshot)
            VALUES (%s,%s,UTC_TIMESTAMP(),%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (rule["id"], start, total, failed, score, status, error, duration, user_id, trigger,
             rule["name"], rule["dimension"], rule["severity"], WEIGHTS[rule["severity"]], rule["threshold"],
             json.dumps({"check_type":rule["check_type"], "parameters":json.loads(rule["parameters"]) if isinstance(rule["parameters"],str) else rule["parameters"], "attribute":rule["attribute_name"]}, ensure_ascii=False)))
        db.execute("INSERT INTO metrics (run_id, name, value, unit, measured_at) VALUES (%s,'DQ Score',%s,'%%',%s)", (run_id, score, start))
        if status == "FAIL":
            db.execute("""INSERT INTO violations (rule_id, run_id, detected_at, dq_score, failed_count, severity, status)
                          VALUES (%s,%s,%s,%s,%s,%s,'NEW')""", (rule["id"], run_id, start, score, failed, rule["severity"]))
        db.execute("UPDATE rules SET last_checked_at=%s WHERE id=%s", (start, rule["id"]))
        db.audit("CHECK_ERROR" if status == "ERROR" else "CHECK_FINISH",
                 f"{rule['name']}: {status}" + (f". {error}" if error else ""),
                 "ERROR" if status == "ERROR" else "INFO", "runs", run_id)
        db.commit()
        return {"id": run_id, "status": status, "score": score}
    except Exception:
        db.rollback()
        raise


def run_batch(rule_ids=None, user_id=None, trigger="MANUAL", due_only=False):
    # MySQL advisory lock covers web workers and the optional scheduler process.
    locked = db.query("SELECT GET_LOCK('vtbdq_checks',0) AS acquired", one=True)["acquired"]
    if not locked:
        raise ValueError("Проверки уже выполняются. Повторите действие после завершения запуска.")
    try:
        where = " WHERE r.active=1 AND d.monitored=1 AND s.status='active'"
        params = []
        if rule_ids is not None:
            if not rule_ids:
                return []
            where += " AND r.id IN (" + ",".join(["%s"] * len(rule_ids)) + ")"
            params.extend(rule_ids)
        if due_only:
            where += " AND r.schedule_minutes>0 AND (r.last_checked_at IS NULL OR TIMESTAMPDIFF(MINUTE,r.last_checked_at,UTC_TIMESTAMP())>=r.schedule_minutes)"
        rules = db.query(RULE_JOIN + where + " ORDER BY r.id", params)
        results = []
        for rule in rules:
            results.append(run_one(rule, user_id, trigger))
        return results
    finally:
        db.query("SELECT RELEASE_LOCK('vtbdq_checks') AS released", one=True)
