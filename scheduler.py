"""Optional sequential scheduler. Run separately from the HTTP server."""
import time
from app import create_app
from app.engine import run_batch, safe_error

if __name__=='__main__':
    app=create_app()
    print('Планировщик запущен. Для остановки нажмите Ctrl+C.',flush=True)
    try:
        while True:
            with app.app_context():
                try:
                    results=run_batch(trigger='SCHEDULED',due_only=True)
                    if results:
                        print(f'Завершено проверок: {len(results)}',flush=True)
                except Exception as exc:
                    app.logger.error('Scheduler: %s',safe_error(exc))
            time.sleep(30)
    except KeyboardInterrupt:
        print('Планировщик остановлен.')
