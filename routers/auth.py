from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from auth import create_token, verify_password
from services.db_service import get_user_by_username

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": None})


@router.post("/login")
async def login(
    request: Request,
    response: Response,
    username: str = Form(...),
    password: str = Form(...),
):
    user = get_user_by_username(username)
    if not user or not verify_password(password, user["password_hash"]):
        return templates.TemplateResponse(request, "login.html", {"error": "아이디 또는 비밀번호가 틀렸습니다"})
    token = create_token(user["id"], user["username"], user["role"])
    redirect_url = "/admin" if user["role"] == "admin" else "/worker"
    resp = RedirectResponse(url=redirect_url, status_code=303)
    resp.set_cookie("access_token", token, httponly=True, max_age=60 * 480, samesite="lax")
    return resp


@router.get("/logout")
async def logout():
    resp = RedirectResponse(url="/login", status_code=303)
    resp.delete_cookie("access_token")
    return resp
