import csv
import io
import json
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re
import secrets
from urllib.parse import urlencode
import pymysql
from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from . import db
from .analytics import dashboard_data, filters_sql, weighted
from .catalog import CATALOG, list_spec
from .checks import compile_check, identifier
from .constants import ACTIVE, DIMENSIONS, INCIDENTS, ROLES, SEVERITIES, STATUSES, VIOLATIONS
from .engine import run_batch, safe_error
from .security import can_manage, login_limited, require_edit, require_login

web = Blueprint('web', __name__)


def check_section(section):
    if section not in CATALOG:
        abort(404)
    if section in ('users','logs') and g.user['role'] not in ('admin','guest'):
        abort(403)


def lookup_options():
    return dict(sources=db.query('SELECT id,name FROM sources ORDER BY name'),
        datasets=db.query('SELECT id,name,source_id FROM datasets ORDER BY name'),
        attributes=db.query('SELECT a.id,CONCAT(d.name,\' · \',a.label,\' (\',a.name,\')\') name,a.dataset_id FROM attributes a JOIN datasets d ON d.id=a.dataset_id ORDER BY d.name,a.id'),
        owners=db.query("SELECT id,full_name name FROM users WHERE active=1 AND role IN ('admin','dq') ORDER BY full_name"))


def get_statuses(section):
    if section in ('runs','metrics','dashboard','reports'):
        return STATUSES
    if section == 'violations':
        return VIOLATIONS
    if section == 'incidents':
        return INCIDENTS
    if section == 'sources':
        return ACTIVE
    if section == 'logs':
        return {'INFO':'Информация','WARNING':'Предупреждение','ERROR':'Ошибка'}
    return {'1':'Да','0':'Нет'}


def filter_context(section, args=None):
    if section in ('dashboard','reports'):
        keys = ['source_id','dataset_id','dimension','severity','status']
    else:
        keys = list(list_spec(section)[2])
    return dict(filter_keys=keys, filter_options=lookup_options(), dimensions=DIMENSIONS,
        severities=SEVERITIES, statuses=get_statuses(section), filters=args if args is not None else request.args)


def get_rows(section, args, paginate=True):
    select, table, mapping, search, date_col, id_col = list_spec(section)
    where, params = filters_sql(args, mapping, search, date_col)
    count = db.query('SELECT COUNT(*) n FROM '+table+where, params, one=True)['n']
    try:
        page = max(1,min(int(args.get('page',1)),max(1,(count+24)//25)))
    except (ValueError, TypeError):
        page = 1
    suffix = ' ORDER BY '+id_col+' DESC'
    rows = db.query('SELECT '+select+' FROM '+table+where+suffix+(' LIMIT 25 OFFSET %s' if paginate else ''), params+([(page-1)*25] if paginate else []))
    if section == 'datasets':
        scores = dashboard_data({})['datasets']
        scores = {d['id']:d['dq_score'] for d in scores}
        for row in rows:
            row['dq_score'] = scores.get(row['id'])
    return rows, count, page


@web.route('/login', methods=['GET','POST'])
def login():
    if g.get('user'):
        return redirect(url_for('web.dashboard'))
    if request.method == 'POST':
        if login_limited():
            return render_template('login.html', error='Слишком много попыток. Повторите вход через 5 минут.'), 429
        user = db.query('SELECT * FROM users WHERE username=%s AND active=1', (request.form.get('username','')[:80],), one=True)
        if user and check_password_hash(user['password_hash'], request.form.get('password','')):
            session.clear()
            session['user_id'] = user['id']
            session['csrf'] = secrets.token_hex(32)
            session.permanent = True
            g.user = user
            db.audit('LOGIN', 'Вход пользователя: '+user['username'])
            db.commit()
            return redirect(url_for('web.dashboard'))
        return render_template('login.html', error='Неверный логин или пароль.'), 401
    return render_template('login.html')


@web.post('/logout')
@require_login
def logout():
    session.clear()
    return redirect(url_for('web.login'))


@web.get('/')
@require_login
def dashboard():
    try:
        data = dashboard_data(request.args)
    except ValueError as exc:
        flash(str(exc),'error')
        return redirect(url_for('web.dashboard'))
    return render_template('dashboard.html', title='Обзор качества данных', section='dashboard', data=data, **filter_context('dashboard'))


@web.get('/reports')
@require_login
def reports():
    try:
        data = dashboard_data(request.args)
    except ValueError as exc:
        flash(str(exc),'error')
        return redirect(url_for('web.reports'))
    return render_template('reports.html', title='Отчёт о качестве', section='reports', data=data, **filter_context('reports'))


@web.get('/reports/export')
@require_login
def report_export():
    data = dashboard_data(request.args)
    columns = [('rule_name','Правило'),('dataset_name','Набор данных'),('dimension','Измерение'),('severity','Критичность'),('started_at','Время UTC'),('total_count','Проверено'),('failed_count','Нарушений'),('dq_score','DQ Score'),('status','Результат')]
    return csv_response(data['current'], columns, 'vtbdq_report.csv')


def csv_response(rows, columns, filename):
    from .constants import LABELS
    output = io.StringIO(newline='')
    writer = csv.writer(output, delimiter=';')
    writer.writerow([label for _,label in columns])
    for row in rows:
        values = []
        for key,_ in columns:
            value = row.get(key)
            value = '' if value is None else str(LABELS.get(str(value),value))
            if value.startswith(('=','+','-','@','\t','\r')):
                value = "'"+value
            values.append(value)
        writer.writerow(values)
    return Response('\ufeff'+output.getvalue(), mimetype='text/csv; charset=utf-8', headers={'Content-Disposition':f'attachment; filename="{filename}"'})


@web.get('/<section>')
@require_login
def listing(section):
    check_section(section)
    try:
        rows,count,page = get_rows(section, request.args)
    except ValueError as exc:
        flash(str(exc),'error')
        return redirect(url_for('web.listing',section=section))
    args = request.args.to_dict()
    args.pop('page',None)
    def page_url(p):
        return url_for('web.listing',section=section)+'?'+urlencode(args|{'page':p})
    return render_template('list.html', title=CATALOG[section]['title'], section=section,
        meta=CATALOG[section], rows=rows, count=count, page=page, pages=max(1,(count+24)//25),
        page_url=page_url, **filter_context(section))


@web.get('/<section>/export')
@require_login
def export(section):
    check_section(section)
    rows,_,_ = get_rows(section,request.args,False)
    return csv_response(rows,CATALOG[section]['columns'],f'vtbdq_{section}.csv')


@web.get('/<section>/<int:record_id>')
@require_login
def detail(section,record_id):
    check_section(section)
    select,table,_,_,_,id_col = list_spec(section)
    row = db.query('SELECT '+select+' FROM '+table+' WHERE '+id_col+'=%s',(record_id,),one=True)
    if not row:
        abort(404)
    extra = []
    if section == 'rules':
        extra = [('Описание',row['description']),('Тип проверки',row['check_type']),('Параметры',row['parameters']),('Допустимая доля нарушений, %',row['threshold']),('Интервал, минут',row['schedule_minutes'])]
    elif section == 'runs':
        extra = [('Длительность, мс',row['duration_ms']),('Критичность',row['severity']),('Порог на момент запуска, %',row['threshold']),('Параметры на момент запуска',row['definition_snapshot']),('Техническая ошибка',row['error_text'])]
    elif section == 'violations':
        extra = [('Комментарий',row['comment']),('DQ Score',row['dq_score']),('Запуск',row['run_id'])]
    elif section == 'incidents':
        extra = [('Описание',row['description']),('Результат решения',row['resolution']),('Нарушение',row['violation_id'])]
    elif section == 'sources':
        extra = [('Описание',row['description']),('Сервер',row['host']),('Порт',row['port']),('Профиль доступа',row['credential_key'])]
    elif section in ('datasets','attributes'):
        extra = [('Описание',row['description'])]
    return render_template('detail.html',title=CATALOG[section]['singular']+' №'+str(record_id),section=section,meta=CATALOG[section],row=row,extra=extra)


def validate_form(section, form, old):
    values = {}
    for field in CATALOG[section]['fields']:
        key,kind = field['name'],field['kind']
        if kind == 'checkbox':
            value = 1 if form.get(key) else 0
        else:
            value = form.get(key,'').strip()
            if field['required'] and not value:
                raise ValueError('Заполните поле «'+field['label']+'»')
            if len(value)> (4000 if kind=='textarea' else 200):
                raise ValueError('Слишком длинное значение: '+field['label'])
            if isinstance(field.get('options'),dict) and value not in field['options']:
                raise ValueError('Недопустимое значение: '+field['label'])
            if key.endswith('_id'):
                value = int(value) if value else None
        values[key] = value
    if section == 'sources':
        identifier(values['database_name'])
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,200}', values['host']):
            raise ValueError('Неверное имя сервера')
        if not re.fullmatch(r'[A-Za-z0-9_]{1,80}',values['credential_key']):
            raise ValueError('Неверное имя профиля доступа')
        values['port'] = int(values['port'])
        if not 1 <= values['port'] <= 65535:
            raise ValueError('Порт должен находиться в диапазоне 1-65535')
        if len(values['name'])>160:
            raise ValueError('Наименование: максимум 160 символов')
    if section == 'datasets':
        identifier(values['schema_name']); identifier(values['table_name'])
        source = db.query('SELECT * FROM sources WHERE id=%s',(values['source_id'],),one=True)
        if not source or source['database_name'] != values['schema_name']:
            raise ValueError('Схема должна совпадать с базой выбранного источника')
        if old and (values['source_id']!=old['source_id'] or values['schema_name']!=old['schema_name'] or values['table_name']!=old['table_name']):
            raise ValueError('Для другой физической таблицы создайте новый набор. История текущего набора сохранится.')
    if section == 'attributes':
        identifier(values['name'])
        if old and (values['dataset_id']!=old['dataset_id'] or values['name']!=old['name']):
            raise ValueError('Для другого SQL-атрибута создайте новую запись')
        if not db.query('SELECT id FROM datasets WHERE id=%s',(values['dataset_id'],),one=True):
            raise ValueError('Набор данных не найден')
    if section == 'rules':
        dataset = db.query('SELECT * FROM datasets WHERE id=%s',(values['dataset_id'],),one=True)
        if not dataset:
            raise ValueError('Набор данных не найден')
        if old and values['dataset_id']!=old['dataset_id']:
            raise ValueError('Для другого набора создайте отдельное правило. Это сохраняет привязку истории.')
        attributes = db.query('SELECT id,name FROM attributes WHERE dataset_id=%s',(values['dataset_id'],))
        attribute = next((a for a in attributes if a['id']==values['attribute_id']),None)
        if values['attribute_id'] and not attribute:
            raise ValueError('Атрибут не принадлежит выбранному набору')
        values['threshold'] = Decimal(values['threshold'])
        if not values['threshold'].is_finite() or not 0<=values['threshold']<=100:
            raise ValueError('Порог должен находиться в диапазоне 0-100')
        values['schedule_minutes'] = int(values['schedule_minutes'])
        if not 0 <= values['schedule_minutes'] <= 525600:
            raise ValueError('Интервал должен находиться в диапазоне 0-525600 минут')
        parameters = json.loads(values['parameters'])
        compile_check(values | {'parameters':parameters,'schema_name':dataset['schema_name'],'table_name':dataset['table_name'],'attribute_name':attribute['name'] if attribute else None}, [a['name'] for a in attributes])
        values['parameters'] = json.dumps(parameters,ensure_ascii=False)
    if section == 'users':
        if not re.fullmatch(r'[A-Za-z0-9_.-]{3,80}',values['username']):
            raise ValueError('Логин: 3-80 латинских символов. Допустимы цифры и ._-')
        password = values.pop('password')
        if old and old['username'] in ('admin','guest'):
            if values['username']!=old['username'] or values['role']!=old['role'] or not values['active']:
                raise ValueError('Основные учётные записи admin и guest должны оставаться активными со своей ролью')
        if old and old['id']==g.user['id'] and (not values['active'] or values['role']!='admin'):
            raise ValueError('Нельзя отключить собственную запись или снять с неё роль администратора')
        if not old and not password:
            raise ValueError('Укажите пароль нового пользователя')
        if password:
            if len(password)<8:
                raise ValueError('Новый пароль должен содержать минимум 8 символов')
            values['password_hash'] = generate_password_hash(password)
    if section == 'incidents':
        if values['owner_id'] and not db.query("SELECT id FROM users WHERE id=%s AND active=1 AND role IN ('admin','dq')",(values['owner_id'],),one=True):
            raise ValueError('Ответственным может быть действующий администратор или специалист по качеству')
        if values['status'] in ('RESOLVED','CLOSED') and not values['resolution']:
            raise ValueError('Укажите результат решения инцидента')
    return values


@web.route('/<section>/new',methods=['GET','POST'])
@web.route('/<section>/<int:record_id>/edit',methods=['GET','POST'])
@require_login
def edit(section,record_id=None):
    check_section(section)
    if not can_manage(section) or not CATALOG[section].get('writable'):
        abort(403)
    if section=='violations' and record_id is None:
        abort(405)
    if section=='incidents' and record_id is None:
        abort(405)
    old = db.query('SELECT * FROM '+section+' WHERE id=%s',(record_id,),one=True) if record_id else None
    if record_id and not old:
        abort(404)
    row = dict(old) if old else {'active':1,'monitored':1,'port':3306,'host':'127.0.0.1','database_name':'vtbdq_warehouse','schema_name':'vtbdq_warehouse','credential_key':'warehouse','threshold':0,'schedule_minutes':0,'parameters':'{}'}
    error = None
    if request.method=='POST':
        try:
            values = validate_form(section,request.form,old)
            if record_id:
                db.execute('UPDATE '+section+' SET '+','.join('`'+k+'`=%s' for k in values)+' WHERE id=%s',list(values.values())+[record_id])
            else:
                record_id = db.execute('INSERT INTO '+section+' ('+','.join('`'+k+'`' for k in values)+') VALUES ('+','.join(['%s']*len(values))+')',list(values.values()))
            db.audit('RULE_CHANGE' if section=='rules' else 'RECORD_CHANGE',f"Сохранена запись: {CATALOG[section]['singular']} №{record_id}",entity=section,entity_id=record_id)
            db.commit()
            flash('Изменения сохранены.','success')
            return redirect(url_for('web.detail',section=section,record_id=record_id))
        except (ValueError,KeyError,InvalidOperation,TypeError) as exc:
            db.rollback(); error = str(exc) if str(exc) else 'Проверьте значения полей'
        except pymysql.MySQLError as exc:
            db.rollback(); error = 'Запись не сохранена. Проверьте уникальность и связи выбранных значений.'
        row.update(request.form.to_dict())
        for f in CATALOG[section]['fields']:
            if f['kind']=='checkbox':
                row[f['name']] = 1 if request.form.get(f['name']) else 0
    row.pop('password_hash',None)
    row.pop('password',None)
    return render_template('form.html',section=section,title=('Изменить: ' if old else 'Создать: ')+CATALOG[section]['singular'],meta=CATALOG[section],row=row,error=error,options=lookup_options()), (422 if error else 200)


@web.post('/checks/run')
@require_edit('runs')
def execute_checks():
    try:
        ids = [int(request.form['rule_id'])] if request.form.get('rule_id') else None
        results = run_batch(ids,g.user['id'])
        flash(f"Проверки завершены: {len(results)}. Ошибок выполнения: {sum(r['status']=='ERROR' for r in results)}.",'success')
    except ValueError as exc:
        flash(str(exc),'error')
    return redirect(url_for('web.listing',section='runs'))


@web.post('/sources/<int:record_id>/test')
@require_edit('sources')
def test_source(record_id):
    source = db.query('SELECT * FROM sources WHERE id=%s',(record_id,),one=True)
    if not source:
        abort(404)
    status='PASS'
    try:
        with db.source_connection(source) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT 1 AS available')
                cur.fetchone()
        message = 'Источник доступен: '+source['name']
    except Exception as exc:
        status='ERROR'; message = safe_error(exc)
    db.execute('UPDATE sources SET checked_at=UTC_TIMESTAMP(),connection_status=%s WHERE id=%s',(status,record_id))
    db.audit('CONNECTION_TEST' if status=='PASS' else 'CONNECTION_ERROR',message,'INFO' if status=='PASS' else 'ERROR','sources',record_id)
    db.commit()
    flash(message,'success' if status=='PASS' else 'error')
    return redirect(url_for('web.detail',section='sources',record_id=record_id))


@web.post('/violations/<int:record_id>/incident')
@require_edit('incidents')
def create_incident(record_id):
    v = db.query('SELECT v.*,r.name rule_name FROM violations v JOIN rules r ON r.id=v.rule_id WHERE v.id=%s',(record_id,),one=True)
    if not v:
        abort(404)
    existing = db.query('SELECT id FROM incidents WHERE violation_id=%s',(record_id,),one=True)
    if existing:
        return redirect(url_for('web.detail',section='incidents',record_id=existing['id']))
    try:
        incident_id = db.execute("INSERT INTO incidents (violation_id,title,description,status,owner_id) VALUES (%s,%s,%s,'OPEN',%s)",
            (record_id,('Нарушение: '+v['rule_name'])[:200],f"Нарушение №{record_id}. Проблемных строк: {v['failed_count']}. DQ Score: {v['dq_score']}%.",g.user['id']))
        db.execute("UPDATE violations SET status='IN PROGRESS' WHERE id=%s",(record_id,))
        db.audit('INCIDENT_CREATE','Зарегистрирован инцидент №'+str(incident_id),entity='incidents',entity_id=incident_id)
        db.commit()
    except pymysql.IntegrityError:
        db.rollback()
        incident_id = db.query('SELECT id FROM incidents WHERE violation_id=%s',(record_id,),one=True)['id']
    return redirect(url_for('web.edit',section='incidents',record_id=incident_id))
