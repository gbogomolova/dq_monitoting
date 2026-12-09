from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import create_app, db

if __name__=='__main__':
    app=create_app()
    with app.app_context():
        tables=db.query("SELECT table_name FROM information_schema.tables WHERE table_schema='vtbdq' ORDER BY table_name")
        for row in tables:
            name=row['TABLE_NAME'] if 'TABLE_NAME' in row else row['table_name']
            count=db.query('SELECT COUNT(*) n FROM `'+name+'`',one=True)['n']
            print(name+': '+str(count))
            if name!='users' and count<20: raise SystemExit('Недостаточно строк: '+name)
        with db.source_connection(db.query('SELECT * FROM sources ORDER BY id LIMIT 1',one=True)) as conn:
            with conn.cursor() as cur:
                cur.execute('SELECT COUNT(*) n FROM vtbdq_warehouse.retail_loans')
                print('retail_loans: '+str(cur.fetchone()['n']))
                cur.execute('SHOW GRANTS FOR CURRENT_USER()')
                for row in cur.fetchall(): print(next(iter(row.values())))
        print('Подключения и контроль наполнения: OK')
