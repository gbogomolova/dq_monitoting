import json
import math
import re
from decimal import Decimal

IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
REGISTRY = {}


def identifier(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("Допустимы SQL-имена из латинских букв, цифр и символа подчёркивания")
    return "`" + value + "`"


def register(name):
    def decorator(fn):
        REGISTRY[name] = fn
        return fn
    return decorator


def custom_condition(expression, columns):
    if not expression or len(expression) > 2000:
        raise ValueError("Укажите SQL-условие длиной до 2000 символов")
    # Recognize the entire input; reject comments, statements, variables and subqueries.
    token_re = re.compile(r"\s+|'(?:[^'\\]|'')*'|[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|<>|!=|<=|>=|[()=<>+*/%,.-]")
    tokens = []
    pos = 0
    while pos < len(expression):
        m = token_re.match(expression, pos)
        if not m:
            raise ValueError("Недопустимый символ в SQL-условии")
        token = m.group(0)
        if not token.isspace():
            tokens.append(token)
        pos = m.end()
    if any(x in expression for x in ("--", "/*", "*/", "#", ";")):
        raise ValueError("Комментарии и несколько SQL-команд запрещены")
    keywords = {"AND", "OR", "NOT", "IS", "NULL", "BETWEEN", "IN", "LIKE", "TRUE", "FALSE"}
    functions = {"ABS", "COALESCE", "LENGTH", "CHAR_LENGTH", "TRIM", "UPPER", "LOWER", "ROUND"}
    out = []
    for i, token in enumerate(tokens):
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", token):
            upper = token.upper()
            if upper in functions and i + 1 < len(tokens) and tokens[i + 1] == "(":
                out.append(upper)
            elif upper in keywords:
                out.append(upper)
            elif token in columns:
                if i + 1 < len(tokens) and tokens[i + 1] == "(":
                    raise ValueError("Вызов этой функции запрещён")
                out.append("t." + identifier(token))
            else:
                raise ValueError(f"Неизвестный атрибут или недопустимая операция: {token}")
        elif token == ".":
            raise ValueError("Укажите имя атрибута без схемы или псевдонима")
        else:
            out.append(token)
    if sum(t == "(" for t in tokens) != sum(t == ")" for t in tokens):
        raise ValueError("Проверьте скобки SQL-условия")
    return " ".join(out)


@register("NOT NULL")
def not_null(col, options, table, columns):
    return f"{col} IS NOT NULL AND TRIM(CAST({col} AS CHAR)) <> ''", ()


@register("UNIQUE")
def unique(col, options, table, columns):
    name = col.removeprefix("t.")
    return f"{col} IS NOT NULL AND (SELECT COUNT(*) FROM {table} u WHERE u.{name} <=> {col}) = 1", ()


@register("RANGE")
def range_check(col, options, table, columns):
    low, high = Decimal(str(options["min"])), Decimal(str(options["max"]))
    if not low.is_finite() or not high.is_finite() or low > high:
        raise ValueError("Нижняя граница должна быть не больше верхней")
    return f"{col} BETWEEN %s AND %s", (low, high)


@register("REGULAR EXPRESSION")
def regex(col, options, table, columns):
    pattern = options["pattern"]
    if not isinstance(pattern, str) or not 1 <= len(pattern) <= 500:
        raise ValueError("Укажите регулярное выражение длиной до 500 символов")
    return f"REGEXP_LIKE(CAST({col} AS CHAR), %s, 'c')", (pattern,)


@register("REFERENCE")
def reference(col, options, table, columns):
    target = identifier(options["schema"]) + "." + identifier(options["table"])
    target_col = identifier(options["column"])
    return f"{col} IS NOT NULL AND EXISTS (SELECT 1 FROM {target} ref WHERE ref.{target_col} = {col})", ()


@register("FRESHNESS")
def freshness(col, options, table, columns):
    hours = float(options["max_age_hours"])
    if not math.isfinite(hours) or not 0 < hours <= 87600:
        raise ValueError("Допустимый возраст должен быть от 0 до 87600 часов")
    return f"{col} BETWEEN TIMESTAMPADD(SECOND, -%s, UTC_TIMESTAMP()) AND UTC_TIMESTAMP()", (int(hours * 3600),)


@register("SQL")
def sql_check(col, options, table, columns):
    return custom_condition(options["condition"], columns), ()


def compile_check(rule, columns):
    kind = rule["check_type"]
    if kind not in REGISTRY:
        raise ValueError("Неизвестный тип проверки")
    table = identifier(rule["schema_name"]) + "." + identifier(rule["table_name"])
    attribute = rule.get("attribute_name")
    if kind != "SQL" and (not attribute or attribute not in columns):
        raise ValueError("Выберите атрибут контролируемого набора")
    col = "t." + identifier(attribute) if attribute else ""
    options = rule.get("parameters", {})
    if isinstance(options, str):
        options = json.loads(options)
    if not isinstance(options, dict):
        raise ValueError("Параметры должны быть JSON-объектом")
    predicate, params = REGISTRY[kind](col, options, table, columns)
    # PyMySQL interpolates percent signs when bound values are used.
    if not params:
        predicate = predicate.replace("%", "%%")
    query = (f"SELECT /*+ MAX_EXECUTION_TIME(25000) */ COUNT(*) AS total, "
             f"COALESCE(SUM(CASE WHEN ({predicate}) THEN 0 ELSE 1 END),0) AS failed "
             f"FROM {table} t")
    return query, params


def evaluate(total, failed, threshold):
    if total < 0 or failed < 0 or failed > total:
        raise ValueError("Некорректные счётчики результата")
    if total == 0:
        return None, "WARNING"
    score = Decimal(total - failed) * 100 / Decimal(total)
    if failed == 0:
        status = "PASS"
    elif Decimal(failed) * 100 > Decimal(str(threshold)) * total:
        status = "FAIL"
    else:
        status = "WARNING"
    return score.quantize(Decimal("0.0001")), status
