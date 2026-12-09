from datetime import datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from werkzeug.security import generate_password_hash
from app.checks import evaluate
from app.constants import WEIGHTS

ROOT = Path(__file__).resolve().parents[1]
ANCHOR = datetime(2026,9,13,12,0,0)
DOMAINS = [
 ('branches','Филиалы и офисы','Организационная структура','Операционный лимит','Использованный лимит'),
 ('retail_loans','Потребительские кредиты','АБС розничного кредитования','Сумма кредита','Остаток долга'),
 ('mortgage_loans','Ипотечные кредиты','Ипотечная платформа','Сумма договора','Остаток задолженности'),
 ('corporate_loans','Корпоративные кредиты','АБС корпоративного бизнеса','Кредитный лимит','Выбранный лимит'),
 ('deposits','Срочные вклады','Депозитная система','Сумма вклада','Зарезервированная сумма'),
 ('accounts','Расчётные счета','Операционный банковский день','Остаток на счёте','Заблокированная сумма'),
 ('cards','Карточные договоры','Карточный процессинг','Лимит договора','Использованный лимит'),
 ('payments','Рублёвые платежи','Платёжный шлюз','Сумма платежа','Комиссия'),
 ('transfers','Межбанковские переводы','Расчётный центр','Сумма перевода','Комиссия перевода'),
 ('guarantees','Банковские гарантии','Платформа гарантий','Сумма гарантии','Сумма требования'),
 ('collateral','Залоговое обеспечение','Реестр залогов','Оценочная стоимость','Обременённая стоимость'),
 ('leasing','Лизинговые договоры','Лизинговая платформа','Стоимость договора','Остаток обязательств'),
 ('factoring','Факторинговые сделки','Факторинговая платформа','Сумма финансирования','Непогашенная сумма'),
 ('securities','Портфель ценных бумаг','Депозитарный учёт','Стоимость позиции','Заложенная стоимость'),
 ('fx_deals','Валютные сделки','Валютный шлюз','Объём сделки','Обеспечение сделки'),
 ('cash_operations','Кассовые операции','Кассовая система','Сумма операции','Комиссия кассы'),
 ('acquiring','Торговый эквайринг','Эквайринговый процессинг','Оборот терминала','Комиссия эквайринга'),
 ('credit_limits','Кредитные лимиты','Лимитная система','Установленный лимит','Использованный лимит'),
 ('reserves','Резервы по ссудам','Расчёт резервов','База резервирования','Сформированный резерв'),
 ('overdue','Просроченная задолженность','Система взыскания','Общий долг','Просроченный долг'),
]
CITIES = ['Москва','Санкт-Петербург','Казань','Екатеринбург','Новосибирск','Нижний Новгород','Самара','Омск','Воронеж','Уфа','Пермь','Краснодар','Тюмень','Тула','Иркутск','Хабаровск','Владивосток','Калининград','Саратов','Ярославль']
ENTITIES = ['Северный вектор','Волга Тех','Уральские системы','Камский ресурс','Нева Сервис','Алтай Энерго','Донской терминал','Сибирский контур','Балтийский склад','Амур Логистика','Тульский инструмент','Омский трансфер','Кубань Механика','Пермский агрегат','Иртыш Поставка','Вятский комплекс','Байкал Техника','Ярославский модуль','Каспийский маршрут','Тверской проект']
COUNTS = {}


def quote(value):
    if value is None:
        return 'NULL'
    if isinstance(value,(int,float,Decimal)):
        return str(value)
    if isinstance(value,datetime):
        value = value.strftime('%Y-%m-%d %H:%M:%S')
    return "'"+str(value).replace('\\','\\\\').replace("'","''")+"'"


def main():
    output = [ROOT.joinpath('sql/schema.sql').read_text(encoding='utf-8')]
    def insert(table, **values):
        output.append('INSERT INTO '+table+' ('+','.join('`'+key+'`' for key in values)+') VALUES ('+','.join(quote(v) for v in values.values())+');')
        COUNTS[table] = COUNTS.get(table,0)+1
    for user_id,username,name,role,password in [(1,'admin','Администратор системы','admin','admin'),(2,'guest','Гостевой доступ','guest','guest'),(3,'dq','Специалист по качеству','dq','DqMonitor2026!'),(4,'analyst','Аналитик хранилища','analyst','Analyst2026!')]:
        insert('vtbdq.users',id=user_id,username=username,full_name=name,password_hash=generate_password_hash(password),role=role,active=1,created_at=ANCHOR-timedelta(days=40))
    all_rules=[]
    attrs = [('id','Идентификатор','BIGINT'),('code','Номер записи','VARCHAR(40)'),('name','Наименование','VARCHAR(160)'),('amount','Сумма','DECIMAL(16,2)'),('balance','Остаток','DECIMAL(16,2)'),('branch_id','Код филиала','BIGINT'),('loaded_at','Время загрузки','DATETIME'),('currency','Код валюты','CHAR(3)')]
    for d,(table,name,source,amount_label,balance_label) in enumerate(DOMAINS,1):
        output.append(f'''CREATE TABLE vtbdq_warehouse.`{table}` (
 id BIGINT PRIMARY KEY, code VARCHAR(40), name VARCHAR(160), amount DECIMAL(16,2),
 balance DECIMAL(16,2), branch_id BIGINT, loaded_at DATETIME, currency VARCHAR(8),
 INDEX idx_code(code), INDEX idx_branch(branch_id), INDEX idx_loaded(loaded_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;''')
        for n in range(1,61):
            entity = (f"Филиал {CITIES[(n-1)%20]} · офис {(n-1)//20+1:02d}" if d==1 else f"{name} · {ENTITIES[(n-1)%20]} · договор {d:02d}-{n:04d}")
            insert('vtbdq_warehouse.'+table,id=n,code=f'VTB-{d:02d}-{(9 if n==10 and d%3 else n):04d}',
                name=None if (n==5 and d%4) or (n==25 and d%3==0) else entity,
                amount=-15000 if n==15 and d%4 else 100000*d+n*1700,
                balance=(100000*d+n*1700)* (1.2 if n==20 and d%3 else .4),
                branch_id=9999 if n==30 and d%4 else (n-1)%60+1,
                loaded_at=ANCHOR-timedelta(hours=120 if 35<=n<35+d%5+1 else 2),
                currency='РУБ' if n==40 and d%5 else 'RUB')
        insert('vtbdq.sources',id=d,name=source,description=f'Источник предметной области «{name}». Модельные банковские данные.',status='active',host='127.0.0.1',port=3306,database_name='vtbdq_warehouse',credential_key='warehouse',created_at=ANCHOR-timedelta(days=35),checked_at=ANCHOR-timedelta(hours=1),connection_status='PASS')
        insert('vtbdq.datasets',id=d,source_id=d,schema_name='vtbdq_warehouse',table_name=table,name=name,description=f'Контроль данных: {name.lower()}. Все записи сформированы синтетически.',monitored=1,created_at=ANCHOR-timedelta(days=35))
        attribute_ids={}
        for i,(col,label,typ) in enumerate(attrs,1):
            a_id=(d-1)*len(attrs)+i
            attribute_ids[col]=a_id
            label = amount_label if col=='amount' else balance_label if col=='balance' else label
            insert('vtbdq.attributes',id=a_id,dataset_id=d,name=col,label=label,data_type=typ,required=1,description=f'{label} набора «{name}».',created_at=ANCHOR-timedelta(days=35))
        patterns=[
            ('Обязательное наименование','name','completeness','NOT NULL',{},0,'Critical',int(bool(d%4))+int(d%3==0)),
            ('Уникальный номер записи','code','uniqueness','UNIQUE',{},0,'High',2 if d%3 else 0),
            ('Неотрицательная сумма','amount','validity','RANGE',{'min':0,'max':1000000000},2,'Medium',int(bool(d%4))),
            ('Код валюты ISO','currency','validity','REGULAR EXPRESSION',{'pattern':'^[A-Z]{3}$'},0,'Low',int(bool(d%5))),
            ('Существующий филиал','branch_id','integrity','REFERENCE',{'schema':'vtbdq_warehouse','table':'branches','column':'id'},0,'Critical',int(bool(d%4))),
            ('Загрузка не старше 48 часов','loaded_at','timeliness','FRESHNESS',{'max_age_hours':48},1,'High',d%5+1),
            ('Остаток в пределах суммы',None,'consistency','SQL',{'condition':'balance <= amount AND balance >= 0'},0,'High',int(bool(d%4))+int(bool(d%3))),
        ]
        for i,(title,col,dim,kind,params,threshold,severity,failed) in enumerate(patterns,1):
            rule_id=(d-1)*7+i
            full_title=f'{name}: {title.lower()}'
            insert('vtbdq.rules',id=rule_id,name=full_title,description=f'{title} в наборе «{name}».',dataset_id=d,attribute_id=attribute_ids.get(col),dimension=dim,check_type=kind,parameters=json.dumps(params,ensure_ascii=False),threshold=threshold,severity=severity,active=1,schedule_minutes=0,created_at=ANCHOR-timedelta(days=30),last_checked_at=ANCHOR-timedelta(hours=1))
            all_rules.append(dict(id=rule_id,name=full_title,dim=dim,kind=kind,params=params,severity=severity,threshold=threshold,failed=failed,col=col,dataset=d))
    violation_id=0
    incident_candidates=[]
    for day in range(14):
        for r in all_rules:
            run_id=day*len(all_rules)+r['id']
            started=ANCHOR-timedelta(days=13-day,hours=1)+timedelta(seconds=r['id'])
            failed = r['failed'] if day==13 else max(0, r['failed']+(13-day)//3-(r['id']+day)%4)
            score,status=evaluate(60,failed,r['threshold'])
            error=None
            if day in (2,6) and r['id']%67==0:
                score,status,error=None,'ERROR','Ошибка MySQL 2003. Источник был недоступен во время загрузки.'
            snapshot=json.dumps({'check_type':r['kind'],'parameters':r['params'],'attribute':r['col']},ensure_ascii=False)
            insert('vtbdq.runs',id=run_id,rule_id=r['id'],started_at=started,finished_at=started+timedelta(seconds=1),total_count=60 if status!='ERROR' else 0,failed_count=failed if status!='ERROR' else 0,dq_score=score,status=status,error_text=error,duration_ms=30+r['id']%70,user_id=3,trigger_type='HISTORY',rule_name=r['name'],dimension=r['dim'],severity=r['severity'],weight=WEIGHTS[r['severity']],threshold=r['threshold'],definition_snapshot=snapshot)
            insert('vtbdq.metrics',id=run_id,run_id=run_id,name='DQ Score',value=score,unit='%',measured_at=started)
            if status=='FAIL':
                violation_id+=1
                vstatus='RESOLVED' if day<12 else 'NEW'
                insert('vtbdq.violations',id=violation_id,rule_id=r['id'],run_id=run_id,detected_at=started,dq_score=score,failed_count=failed,severity=r['severity'],status=vstatus,comment='Историческое отклонение после загрузки банковской витрины.' if day<12 else 'Отклонение требует проверки владельцем данных.',updated_at=started+timedelta(minutes=20))
                if day==0 and (r['id']-1)%7==0:
                    incident_candidates.append((violation_id,r,started))
    for i,(vid,r,started) in enumerate(incident_candidates,1):
        status=['OPEN','IN PROGRESS','RESOLVED','CLOSED'][(i-1)%4]
        insert('vtbdq.incidents',id=i,violation_id=vid,title=f"Неполные реквизиты: {DOMAINS[r['dataset']-1][1]}",description='После загрузки обнаружены записи без обязательного наименования. Требуется сверка правил заполнения с источником.',status=status,owner_id=3,resolution='Проверены правила переноса реквизитов. Корректировка выполнена в системе-источнике.' if status in ('RESOLVED','CLOSED') else None,created_at=started+timedelta(minutes=5),updated_at=started+timedelta(minutes=30))
        output.append(f"UPDATE vtbdq.violations SET status='{('RESOLVED' if status in ('RESOLVED','CLOSED') else 'IN PROGRESS')}' WHERE id={vid};")
    for i,(table,name,source,*_) in enumerate(DOMAINS,1):
        insert('vtbdq.logs',id=2*i-1,created_at=ANCHOR-timedelta(hours=1,minutes=1),level='INFO',event='CHECK_START',message=f'Начат контроль набора «{name}».',entity='datasets',entity_id=i,user_id=3)
        insert('vtbdq.logs',id=2*i,created_at=ANCHOR-timedelta(hours=1),level='INFO',event='CHECK_FINISH',message=f'Завершён контроль набора «{name}». Результаты сохранены.',entity='datasets',entity_id=i,user_id=3)
    assert len(incident_candidates) == 20
    assert all(count >= 20 for table,count in COUNTS.items() if table != 'vtbdq.users')
    output.append('COMMIT;')
    ROOT.joinpath('sql/vtbdq_dump.sql').write_text('\n'.join(output)+'\n',encoding='utf-8')
    ROOT.joinpath('docs/data_counts.json').write_text(json.dumps({'anchor_utc':str(ANCHOR),'tables':COUNTS},ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Dump created: {sum(COUNTS.values())} rows in {len(COUNTS)} tables')

if __name__=='__main__':
    main()
