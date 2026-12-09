import asyncio
from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
from threading import Event, Thread
from dotenv import load_dotenv
from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy import text
from app.database import DatabaseSession, session_factory
from app.routers import academic, auth, chat, lost, skills, confessions, food, orders, moodle, notifications, profile
from app.services.lost_images import get_image_bytes

load_dotenv(Path(__file__).resolve().parents[1] / '.env')


@asynccontextmanager
async def lifespan(_app):
    if os.getenv('BIRGE_RUN_ACADEMIC_WORKER') != '1':
        yield
        return

    from scripts.run_academic_jobs import watch

    stop = Event()
    worker = Thread(target=watch, args=(session_factory(), stop),
                    name='birge-academic-worker', daemon=True)
    worker.start()
    logging.getLogger('uvicorn.error').info('Academic worker started.')
    try:
        yield
    finally:
        stop.set()
        await asyncio.to_thread(worker.join, 10)


app = FastAPI(title='BIRGE Campus Community API',version='1.1.0',description='REST API for Lost & Found, Däm, SkillQos, and Ishimде',
              lifespan=lifespan)
origins = [origin.strip() for origin in os.getenv('CORS_ORIGINS', '').split(',') if origin.strip()]
if origins:
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=['*'], allow_headers=['*'])
app.include_router(auth.router)
app.include_router(lost.router)
app.include_router(skills.router)
app.include_router(confessions.router)
app.include_router(food.router)
app.include_router(orders.router)
app.include_router(moodle.router)
app.include_router(academic.router)
app.include_router(notifications.router)
app.include_router(profile.router)
app.include_router(chat.router)


@app.middleware('http')
async def response_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    if (request.headers.get('Authorization') or request.url.path in {'/api/profile', '/api/chat'}
            or request.url.path.startswith(('/auth/', '/moodle/', '/academic/', '/notifications',
                                            '/users', '/skills', '/confessions'))):
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.get('/health')
def health(db: DatabaseSession):
    db.execute(text('SELECT 1'))
    return {'status': 'ok'}

@app.exception_handler(SQLAlchemyError)
async def handle_database_error(_request: Request, error: SQLAlchemyError):
    if isinstance(error, IntegrityError):
        return JSONResponse(status_code=409, content={'detail': 'Data conflicts with existing records or constraints'})
    if isinstance(error, DataError):
        return JSONResponse(status_code=422, content={'detail': 'Value cannot be stored'})
    if isinstance(error, OperationalError):
        return JSONResponse(status_code=503, content={'detail': 'Database unavailable; please retry'})
    return JSONResponse(status_code=500, content={'detail': 'Unable to complete the database operation'})

@app.get('/uploads/lost_items/{filename}')
def serve_lost_image(filename: str, db: DatabaseSession):
    data, media_type = get_image_bytes(db, filename)
    return Response(content=data, media_type=media_type, headers={'Cache-Control': 'no-store'})


@app.get('/')
def home():
    return {'app':'BIRGE API','docs':'/docs','status':'running'}

FRONTEND = Path(__file__).resolve().parent.parent / 'frontend'
ASSETS = FRONTEND.parent / 'static'
ASSETS.mkdir(exist_ok=True)
app.mount('/static/images', StaticFiles(directory=ASSETS / 'images'), name='images')
app.mount('/static/fonts', StaticFiles(directory=ASSETS / 'fonts'), name='fonts')
app.mount('/static', StaticFiles(directory=FRONTEND), name='static')

app.mount('/app', StaticFiles(directory=FRONTEND, html=True), name='frontend')
