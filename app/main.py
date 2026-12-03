import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, OperationalError, SQLAlchemyError
from app.database import DatabaseSession
from app.routers import auth, lost, skills, confessions, food
from app.services.lost_images import get_image_bytes

load_dotenv(Path(__file__).resolve().parents[1] / '.env')

app = FastAPI(title='BIRGE Campus Community API',version='1.1.0',description='REST API for Lost & Found, Däm, SkillQos, and Ishimде')
cors_origins = [origin.strip() for origin in os.getenv('CORS_ORIGINS', '').split(',') if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins or ['*'],
    allow_methods=['*'],
    allow_headers=['*'],
)
app.include_router(auth.router)
app.include_router(lost.router)
app.include_router(skills.router)
app.include_router(confessions.router)
app.include_router(food.router)


@app.middleware('http')
async def security_and_cache_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    path = request.url.path
    if request.headers.get('Authorization') or path.startswith(('/auth/', '/users', '/skills', '/confessions')):
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.get('/health')
def health(db: DatabaseSession):
    db.execute(text('SELECT 1'))
    return {'status': 'ok'}


@app.get('/uploads/lost_items/{filename}')
def serve_lost_image(filename: str, db: DatabaseSession):
    data, media_type = get_image_bytes(db, filename)
    return Response(
        content=data,
        media_type=media_type,
        headers={'Cache-Control': 'public, max-age=31536000, immutable'},
    )


@app.exception_handler(SQLAlchemyError)
async def handle_database_error(_request: Request, error: SQLAlchemyError):
    if isinstance(error, IntegrityError):
        return JSONResponse(status_code=409, content={'detail': 'Data conflicts with existing records or constraints'})
    if isinstance(error, DataError):
        return JSONResponse(status_code=422, content={'detail': 'Value cannot be stored'})
    if isinstance(error, OperationalError):
        return JSONResponse(status_code=503, content={'detail': 'Database unavailable; please retry'})
    return JSONResponse(status_code=500, content={'detail': 'Unable to complete the database operation'})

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
