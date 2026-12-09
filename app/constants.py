DIMENSIONS = {
    "completeness": "Полнота", "validity": "Допустимость",
    "uniqueness": "Уникальность", "consistency": "Согласованность",
    "timeliness": "Своевременность", "integrity": "Ссылочная целостность",
}
CHECKS = {k: k for k in ("NOT NULL", "UNIQUE", "RANGE", "REGULAR EXPRESSION", "REFERENCE", "FRESHNESS", "SQL")}
SEVERITIES = {"Critical": "Критическая", "High": "Высокая", "Medium": "Средняя", "Low": "Низкая"}
WEIGHTS = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}
ROLES = {"admin": "Администратор", "dq": "Специалист по качеству", "analyst": "Аналитик", "guest": "Гость"}
STATUSES = {"PASS": "Пройдена", "WARNING": "Отклонение", "FAIL": "Порог превышен", "ERROR": "Ошибка"}
INCIDENTS = {"OPEN": "Открыт", "IN PROGRESS": "В работе", "RESOLVED": "Решён", "CLOSED": "Закрыт"}
VIOLATIONS = {"NEW": "Новое", "IN PROGRESS": "В работе", "RESOLVED": "Устранено", "IGNORED": "Исключено"}
ACTIVE = {"active": "Активен", "inactive": "Отключён"}
LABELS = DIMENSIONS | SEVERITIES | ROLES | STATUSES | INCIDENTS | VIOLATIONS | ACTIVE | {"INFO": "Информация", "ERROR": "Ошибка", "WARNING": "Предупреждение", "MANUAL": "Вручную", "SCHEDULED": "По расписанию", "HISTORY": "История"}
NAV = [("dashboard", "Обзор", "◫"), ("sources", "Источники", "▤"), ("datasets", "Наборы данных", "▦"), ("attributes", "Атрибуты", "≡"), ("rules", "Правила качества", "✓"), ("runs", "История проверок", "◷"), ("metrics", "Метрики", "↗"), ("violations", "Нарушения", "!"), ("incidents", "Инциденты", "⚑"), ("reports", "Отчёты", "▥"), ("logs", "Журнал событий", "≣"), ("users", "Пользователи", "◎")]
