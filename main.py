from contextlib import asynccontextmanager  # 추가

from fastapi import FastAPI

from database import Base, engine
from models import UserActivity


# 서버 시작 시 실행될 로직
@asynccontextmanager
async def lifespan(app: FastAPI):
    # 서버 뜰 때 테이블 생성
    Base.metadata.create_all(bind=engine)
    yield
    # 서버 꺼질 때 할 일 있으면 여기에 작성 (예: DB 연결 종료)


app = FastAPI(lifespan=lifespan)


@app.get("/")
def read_root():
    return {"Hello": "ClickHouse"}
