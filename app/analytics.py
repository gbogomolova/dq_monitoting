from collections import defaultdict
from datetime import datetime, timedelta
from . import db
from .constants import DIMENSIONS, WEIGHTS


def filters_sql(args, mapping, search, date_col):
    clauses, params = [], []
    q = args.get('q', '').strip()[:200]
    if q:
        clauses.append(search + ' LIKE %s')
        params.append('%' + q + '%')
    for key, col in mapping.items():
        value = args.get(key, '').strip()
        if value:
            clauses.append(col + '=%s')
            params.append(value)
    for key, op in [('date_from', '>='), ('date_to', '<')]:
        value = args.get(key, '')
        if value:
            try:
                value = datetime.strptime(value, '%Y-%m-%d')
            except ValueError:
                raise ValueError('Неверный формат даты') from None
            if key == 'date_to':
                value += timedelta(days=1)
            clauses.append(date_col + op + '%s')
            params.append(value)
    return (' WHERE ' + ' AND '.join(clauses)) if clauses else '', params


def weighted(rows):
    usable = [x for x in rows if x.get('dq_score') is not None and x.get('status') != 'ERROR']
    denominator = sum(int(x['weight']) for x in usable)
    return round(sum(float(x['dq_score']) * int(x['weight']) for x in usable) / denominator, 2) if denominator else None


def dashboard_data(args):
    mapping = {'source_id':'s.id', 'dataset_id':'d.id', 'dimension':'x.dimension', 'severity':'x.severity', 'status':'x.status'}
    where, params = filters_sql(args, mapping, 'x.rule_name', 'x.started_at')
    tail = "r.active=1 AND d.monitored=1 AND s.status='active'"
    where += (' AND ' if where else ' WHERE ') + tail
    rows = db.query('''SELECT x.*,r.dataset_id,d.name dataset_name,s.name source_name
        FROM runs x JOIN rules r ON r.id=x.rule_id JOIN datasets d ON d.id=r.dataset_id
        JOIN sources s ON s.id=d.source_id''' + where + ' ORDER BY x.started_at,x.id', params)
    latest = {}
    daily = defaultdict(dict)
    for row in rows:
        latest[row['rule_id']] = row
        day = row['started_at'].strftime('%Y-%m-%d')
        daily[day][row['rule_id']] = row
    current = list(latest.values())
    dimensions = [{'key':k, 'name':name, 'score':weighted([r for r in current if r['dimension']==k])} for k,name in DIMENSIONS.items()]
    dataset_map = defaultdict(list)
    for row in current:
        dataset_map[(row['dataset_id'],row['dataset_name'])].append(row)
    datasets = [{'id':k[0], 'name':k[1], 'dq_score':weighted(v), 'count':len(v)} for k,v in dataset_map.items()]
    datasets.sort(key=lambda x: x['dq_score'] if x['dq_score'] is not None else -1)
    trend = [{'day':day,'score':weighted(list(v.values()))} for day,v in sorted(daily.items())][-30:]
    points = []
    for i, item in enumerate(trend):
        if item['score'] is not None:
            points.append(f"{50+i*650/max(len(trend)-1,1):.1f},{190-item['score']*1.5:.1f}")
    v_where, v_params = filters_sql(args, {'source_id':'s.id','dataset_id':'d.id','dimension':'r.dimension','severity':'v.severity'}, 'r.name', 'v.detected_at')
    violations = db.query('''SELECT v.*,r.name rule_name,r.dataset_id FROM violations v JOIN rules r ON r.id=v.rule_id
        JOIN datasets d ON d.id=r.dataset_id JOIN sources s ON s.id=d.source_id''' + v_where + ' ORDER BY v.detected_at DESC,v.id DESC', v_params)
    if args.get('status'):
        allowed_runs = {r['id'] for r in rows}
        violations = [v for v in violations if v['run_id'] in allowed_runs]
    open_violations = [v for v in violations if v['status'] in ('NEW','IN PROGRESS')]
    criticality = {s:len([v for v in open_violations if v['severity']==s]) for s in WEIGHTS}
    problems = sorted(open_violations, key=lambda v:(-WEIGHTS[v['severity']],float(v['dq_score']),-v['id']))[:8]
    active_params = []
    active_clauses = ["r.active=1", "d.monitored=1", "s.status='active'"]
    if args.get('q', '').strip():
        active_clauses.append('r.name LIKE %s')
        active_params.append('%'+args['q'].strip()[:200]+'%')
    for key,col in {'source_id':'s.id','dataset_id':'d.id','dimension':'r.dimension','severity':'r.severity'}.items():
        if args.get(key):
            active_clauses.append(col+'=%s'); active_params.append(args[key])
    active_count = db.query('SELECT COUNT(*) n FROM rules r JOIN datasets d ON d.id=r.dataset_id JOIN sources s ON s.id=d.source_id WHERE '+' AND '.join(active_clauses), active_params, one=True)['n']
    return dict(score=weighted(current), active_count=active_count, checked_count=len(current),
        failed_checks=sum(r['status'] in ('FAIL','ERROR') for r in current),
        error_count=sum(r['status']=='ERROR' for r in current),
        critical_count=criticality['Critical'], dimensions=dimensions, datasets=datasets,
        trend=trend, points=' '.join(points), current=current, problems=problems,
        criticality=criticality, open_count=len(open_violations), run_count=len(rows))
