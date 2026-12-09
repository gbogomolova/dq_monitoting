from contextlib import contextmanager
import pymysql
from flask import current_app, g


def connect(config):
    return pymysql.connect(host=config["host"], port=int(config.get("port", 3306)),
        user=config["user"], password=config["password"], database=config.get("name"),
        charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor, autocommit=False,
        connect_timeout=5, read_timeout=35, write_timeout=10,
        init_command="SET time_zone = '+00:00'")


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["SETTINGS"]["database"])
    return g.db


def query(sql, params=(), one=False):
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone() if one else cur.fetchall()


def execute(sql, params=()):
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        return cur.lastrowid


def commit():
    get_db().commit()


def rollback():
    get_db().rollback()


def audit(event, message, level="INFO", entity=None, entity_id=None):
    user = g.get("user")
    execute("INSERT INTO logs (event, message, level, entity, entity_id, user_id) VALUES (%s,%s,%s,%s,%s,%s)",
            (event, message[:2000], level, entity, entity_id, user["id"] if user else None))


@contextmanager
def source_connection(source):
    key = source["credential_key"]
    # Credentials live outside the metadata database and never enter HTML.
    settings = current_app.config["SETTINGS"]
    credentials = settings["warehouse"] if key == "warehouse" else settings.get("credentials", {}).get(key)
    if not credentials:
        raise ValueError("Профиль подключения отсутствует в config.toml")
    conn = connect({"host": source["host"], "port": source["port"],
                    "name": source["database_name"], **credentials})
    try:
        with conn.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            cur.execute("SET SESSION MAX_EXECUTION_TIME = 25000")
        conn.begin()
        yield conn
    finally:
        conn.rollback()
        conn.close()


def close_db(error=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.rollback()
        conn.close()
