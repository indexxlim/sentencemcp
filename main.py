from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles

from database import init_db
from services.ai_service import init_ai
from services.similarity_service import init_similarity
from routers import auth, worker, admin


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    init_ai()
    init_similarity()
    yield


app = FastAPI(title="문장 데이터 제작 시스템", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

app.include_router(auth.router)
app.include_router(worker.router)
app.include_router(admin.router)


@app.get("/")
async def root():
    return RedirectResponse(url="/login")


@app.exception_handler(401)
async def unauthorized_handler(request: Request, exc):
    return RedirectResponse(url="/login")
