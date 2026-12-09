"""Start the HTTP application with Waitress."""
from app import create_app
from waitress import serve

if __name__ == '__main__':
    app=create_app()
    web=app.config['SETTINGS']['web']
    print(f"VTB DQ Monitor: http://{web['host']}:{web['port']}",flush=True)
    serve(app,host=web['host'],port=int(web['port']),threads=4,channel_timeout=900)
