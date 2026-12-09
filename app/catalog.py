from .constants import ACTIVE, CHECKS, DIMENSIONS, INCIDENTS, ROLES, SEVERITIES, VIOLATIONS


def field(name, label, kind="text", options=None, required=True, help=""):
    return dict(name=name, label=label, kind=kind, options=options, required=required, help=help)


CATALOG = {
 "sources": dict(title="Источники данных", singular="Источник", writable=True,
    columns=[("name","Источник"),("database_name","База данных"),("status","Статус"),("connection_status","Доступность"),("checked_at","Последняя проверка")],
    fields=[field("name","Наименование"),field("description","Описание","textarea"),field("status","Статус","select",ACTIVE),field("host","Сервер"),field("port","Порт","number"),field("database_name","База данных"),field("credential_key","Профиль учётных данных",help="Имя секции в config.toml. Для модельного хранилища: warehouse.")]),
 "datasets": dict(title="Наборы данных", singular="Набор данных", writable=True,
    columns=[("name","Набор данных"),("source_name","Источник"),("table_name","Таблица"),("monitored","Мониторинг"),("dq_score","DQ Score")],
    fields=[field("source_id","Источник","select","sources"),field("name","Наименование"),field("schema_name","Схема"),field("table_name","Таблица"),field("description","Описание","textarea"),field("monitored","Мониторинг включён","checkbox")]),
 "attributes": dict(title="Атрибуты", singular="Атрибут", writable=True,
    columns=[("label","Атрибут"),("name","SQL-имя"),("dataset_name","Набор данных"),("data_type","Тип данных"),("required","Обязательный")],
    fields=[field("dataset_id","Набор данных","select","datasets"),field("name","SQL-имя"),field("label","Наименование"),field("data_type","Тип данных"),field("required","Обязательный","checkbox"),field("description","Описание","textarea")]),
 "rules": dict(title="Правила качества", singular="Правило", writable=True,
    columns=[("name","Правило"),("dataset_name","Набор данных"),("dimension","Измерение"),("severity","Критичность"),("active","Активно"),("latest_status","Результат")],
    fields=[field("name","Наименование"),field("description","Описание","textarea"),field("dataset_id","Набор данных","select","datasets"),field("attribute_id","Атрибут","select","attributes",False),field("dimension","Измерение качества","select",DIMENSIONS),field("check_type","Тип проверки","select",CHECKS),field("parameters","Параметры проверки","textarea",help="JSON-объект. Примеры приведены ниже."),field("threshold","Допустимая доля проблемных строк, %","number",help="0 – любое нарушение даёт FAIL. В пределах порога – WARNING. Без нарушений – PASS."),field("severity","Критичность","select",SEVERITIES),field("active","Правило включено","checkbox"),field("schedule_minutes","Интервал, минут","number",help="0 – только ручной запуск. Расписание работает при отдельном запуске scheduler.py.")]),
 "runs": dict(title="История проверок", singular="Запуск", writable=False,
    columns=[("id","№"),("rule_name","Правило"),("started_at","Время UTC"),("total_count","Проверено"),("failed_count","Нарушений"),("dq_score","DQ Score"),("status","Результат")]),
 "metrics": dict(title="Метрики качества", singular="Метрика", writable=False,
    columns=[("id","№"),("rule_name","Правило"),("dimension","Измерение"),("measured_at","Время UTC"),("value","DQ Score"),("status","Результат")]),
 "violations": dict(title="Нарушения", singular="Нарушение", writable=True,
    columns=[("id","№"),("rule_name","Правило"),("detected_at","Обнаружено UTC"),("failed_count","Проблемных строк"),("severity","Критичность"),("status","Обработка")],
    fields=[field("status","Статус обработки","select",VIOLATIONS),field("comment","Комментарий","textarea",required=False)]),
 "incidents": dict(title="Инциденты", singular="Инцидент", writable=True,
    columns=[("title","Инцидент"),("rule_name","Правило"),("severity","Критичность"),("owner_name","Ответственный"),("status","Статус"),("created_at","Создан UTC")],
    fields=[field("title","Заголовок"),field("description","Описание","textarea"),field("status","Статус","select",INCIDENTS),field("owner_id","Ответственный","select","owners",False),field("resolution","Результат решения","textarea",required=False)]),
 "users": dict(title="Пользователи", singular="Пользователь", writable=True,
    columns=[("username","Логин"),("full_name","Пользователь"),("role","Роль"),("active","Активен"),("created_at","Создан UTC")],
    fields=[field("username","Логин"),field("full_name","Полное имя"),field("role","Роль","select",ROLES),field("active","Учётная запись активна","checkbox"),field("password","Пароль","password",required=False,help="При редактировании оставьте пустым, чтобы сохранить пароль. Для нового пользователя минимум 8 символов.")]),
 "logs": dict(title="Журнал событий", singular="Событие", writable=False,
    columns=[("created_at","Время UTC"),("level","Уровень"),("event","Событие"),("message","Сообщение"),("user_name","Пользователь")]),
}

BASE_JOIN = " JOIN rules r ON r.id=x.rule_id JOIN datasets d ON d.id=r.dataset_id JOIN sources s ON s.id=d.source_id"


def list_spec(section):
    common = {"source_id":"s.id", "dataset_id":"d.id", "dimension":"r.dimension", "severity":"r.severity"}
    if section == "sources":
        return "s.*", "sources s", {"status":"s.status"}, "s.name", "s.created_at", "s.id"
    if section == "datasets":
        return "d.*, s.name source_name", "datasets d JOIN sources s ON s.id=d.source_id", {"source_id":"s.id", "status":"d.monitored"}, "CONCAT(d.name,' ',d.table_name)", "d.created_at", "d.id"
    if section == "attributes":
        return "a.*,d.name dataset_name,s.id source_id", "attributes a JOIN datasets d ON d.id=a.dataset_id JOIN sources s ON s.id=d.source_id", {"source_id":"s.id","dataset_id":"d.id","status":"a.required"}, "CONCAT(a.name,' ',a.label)", "a.created_at", "a.id"
    if section == "rules":
        return "r.*,d.name dataset_name,s.name source_name,(SELECT status FROM runs WHERE rule_id=r.id ORDER BY started_at DESC,id DESC LIMIT 1) latest_status", "rules r JOIN datasets d ON d.id=r.dataset_id JOIN sources s ON s.id=d.source_id", common | {"status":"r.active"}, "r.name", "r.created_at", "r.id"
    if section == "runs":
        return "x.*,d.name dataset_name,s.name source_name", "runs x" + BASE_JOIN, common | {"dimension":"x.dimension","severity":"x.severity","status":"x.status","rule_id":"r.id"}, "x.rule_name", "x.started_at", "x.id"
    if section == "metrics":
        return "m.*,x.rule_name,x.dimension,x.status,x.rule_id,d.name dataset_name,s.name source_name", "metrics m JOIN runs x ON x.id=m.run_id" + BASE_JOIN, common | {"dimension":"x.dimension","severity":"x.severity","status":"x.status","rule_id":"r.id"}, "x.rule_name", "m.measured_at", "m.id"
    if section == "violations":
        return "x.*,r.name rule_name,d.name dataset_name,s.name source_name", "violations x" + BASE_JOIN, common | {"severity":"x.severity","status":"x.status","rule_id":"r.id"}, "r.name", "x.detected_at", "x.id"
    if section == "incidents":
        return "i.*,x.severity,r.name rule_name,r.id rule_id,d.name dataset_name,u.full_name owner_name", "incidents i JOIN violations x ON x.id=i.violation_id" + BASE_JOIN + " LEFT JOIN users u ON u.id=i.owner_id", common | {"severity":"x.severity","status":"i.status","rule_id":"r.id"}, "CONCAT(i.title,' ',r.name)", "i.created_at", "i.id"
    if section == "users":
        return "u.id,u.username,u.full_name,u.role,u.active,u.created_at", "users u", {"status":"u.active","role":"u.role"}, "CONCAT(u.username,' ',u.full_name)", "u.created_at", "u.id"
    return "l.*,u.full_name user_name", "logs l LEFT JOIN users u ON u.id=l.user_id", {"status":"l.level"}, "CONCAT(l.event,' ',l.message)", "l.created_at", "l.id"
