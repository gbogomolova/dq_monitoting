"""Initialize local MySQL databases through mysql.exe and create configuration."""
import argparse
from datetime import datetime, UTC
import getpass
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import tomllib
import pymysql

ROOT=Path(__file__).resolve().parent


def main():
    parser=argparse.ArgumentParser(description='Настройка VTB DQ Monitor')
    parser.add_argument('--mysql',default=r'C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe')
    parser.add_argument('--root-password',default=None)
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',default=3306,type=int)
    parser.add_argument('--configure-only',action='store_true',help='Настроить приложение после ручного импорта готового дампа')
    args=parser.parse_args()
    password=args.root_password if args.root_password is not None else getpass.getpass('Пароль root MySQL: ')
    config_path=ROOT/'config.toml'
    text=(config_path if config_path.exists() else ROOT/'config.example.toml').read_text(encoding='utf-8')
    cfg=tomllib.loads(text)
    conn=pymysql.connect(host=args.host,port=args.port,user='root',password=password,charset='utf8mb4',autocommit=True)
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT VERSION()')
            version=cur.fetchone()[0]
            if not version.startswith('8.0.'):
                raise RuntimeError('Требуется MySQL Server 8.0. Обнаружен '+version)
            cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema IN ('vtbdq','vtbdq_warehouse')")
            exists=cur.fetchone()[0]>0
        if not args.configure_only:
            if exists:
                raise RuntimeError('Базы уже содержат таблицы. Повторный импорт отменён для сохранения данных. Для настройки используйте --configure-only.')
            mysql=Path(args.mysql)
            if not mysql.is_file():
                raise RuntimeError('Не найден mysql.exe. Укажите путь через --mysql.')
            def option_escape(value):
                return str(value).replace('\\','\\\\').replace('"','\\"').replace('\n','\\n').replace('\r','\\r')
            temp_name=None
            try:
                with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',suffix='.cnf',delete=False,dir=ROOT) as options:
                    temp_name=options.name
                    options.write('[client]\nuser=root\npassword="'+option_escape(password)+'"\nhost="'+option_escape(args.host)+'"\nport='+str(args.port)+'\ndefault-character-set=utf8mb4\n')
                with (ROOT/'sql/vtbdq_dump.sql').open('rb') as dump:
                    result=subprocess.run([str(mysql),'--defaults-extra-file='+temp_name,'--binary-mode'],stdin=dump,capture_output=True)
                if result.returncode:
                    print(result.stderr.decode('utf-8',errors='replace'),file=sys.stderr)
                    raise RuntimeError('Импорт завершился с ошибкой. Повторный запуск не удаляет частично созданные таблицы.')
            finally:
                if temp_name:
                    Path(temp_name).unlink(missing_ok=True)
            # Shift synthetic timestamps once on installation so dashboard and freshness are immediately useful.
            anchor=datetime.fromisoformat(json.loads((ROOT/'docs/data_counts.json').read_text(encoding='utf-8'))['anchor_utc'])
            offset=int((datetime.now(UTC).replace(tzinfo=None)-anchor).total_seconds())
            with conn.cursor() as cur:
                for table,cols in {'sources':['created_at','checked_at'],'datasets':['created_at'],'attributes':['created_at'],'rules':['created_at','updated_at','last_checked_at'],'runs':['started_at','finished_at'],'metrics':['measured_at'],'violations':['detected_at','updated_at'],'incidents':['created_at','updated_at'],'logs':['created_at'],'users':['created_at']}.items():
                    cur.execute('UPDATE vtbdq.`'+table+'` SET '+','.join('`'+col+'`=TIMESTAMPADD(SECOND,%s,`'+col+'`)' for col in cols),[offset]*len(cols))
                cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='vtbdq_warehouse'")
                for (table,) in cur.fetchall():
                    if not __import__('re').fullmatch('[a-z_]+',table):
                        raise RuntimeError('Неожиданное имя таблицы хранилища')
                    cur.execute('UPDATE vtbdq_warehouse.`'+table+'` SET loaded_at=TIMESTAMPADD(SECOND,%s,loaded_at)',(offset,))
                cur.execute('UPDATE vtbdq.sources SET host=%s,port=%s',(args.host,args.port))
        elif not exists:
            raise RuntimeError('Сначала импортируйте sql/vtbdq_dump.sql или запустите setup.py без --configure-only.')
        with conn.cursor() as cur:
            for user,pw,grants,database in [
                (cfg['database']['user'],cfg['database']['password'],'SELECT, INSERT, UPDATE, DELETE','vtbdq'),
                (cfg['warehouse']['user'],cfg['warehouse']['password'],'SELECT','vtbdq_warehouse')]:
                if not __import__('re').fullmatch('[A-Za-z0-9_]+',user):
                    raise RuntimeError('Недопустимое имя пользователя MySQL')
                cur.execute('CREATE USER IF NOT EXISTS %s@\'localhost\' IDENTIFIED BY %s',(user,pw))
                cur.execute('GRANT '+grants+' ON `'+database+'`.* TO %s@\'localhost\'',(user,))
        if not cfg['web']['secret_key']:
            text=text.replace('secret_key = ""','secret_key = "'+secrets.token_hex(32)+'"')
        # Only database connection is adjusted; HTTP remains on loopback.
        parts=text.split('[database]',1)
        before,after=parts
        after=after.replace('host = "'+cfg['database']['host']+'"','host = "'+args.host+'"',1)
        after=after.replace('port = '+str(cfg['database']['port']),'port = '+str(args.port),1)
        config_path.write_text(before+'[database]'+after,encoding='utf-8')
        print('Настройка завершена. Запуск: PY run.py')
        print('Адрес: http://127.0.0.1:8000')
    finally:
        conn.close()

if __name__=='__main__':
    try:
        main()
    except (RuntimeError,OSError,pymysql.MySQLError) as exc:
        print('Ошибка настройки: '+str(exc),file=sys.stderr)
        sys.exit(1)
