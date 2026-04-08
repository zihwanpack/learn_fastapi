from contextlib import asynccontextmanager  # 추가
import logging

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from database import Base, engine, get_db
from models import RegionalCredit, UserActivity
from routers import credit

logger = logging.getLogger(__name__)


# 서버 시작 시 맨처음 실행될 로직
@asynccontextmanager
async def lifespan(app: FastAPI):
    # 서버 뜰 때 테이블 생성
    try:
        Base.metadata.create_all(bind=engine)
    except Exception as exc:
        logger.warning("DB init skipped: %s", exc)
    yield
    # 서버 꺼질 때 할 일 있으면 여기에 작성 (예: DB 연결 종료)


app = FastAPI(lifespan=lifespan)


# 헬스 체크용
@app.get("/")
def read_root():
    return {"Hello": "ClickHouse"}


app.include_router(credit.router)


@app.get("/raw-stats")
def get_raw_state(db: Session = Depends(get_db)):
    # 쿼리문 작성
    sql = text("""
        SELECT action, count() as cnt
        From user_activities
        GROUP BY action
        ORDER BY cnt DESC
         """)
    result = db.execute(sql)
    return [{"action": row[0], "cnt": row[1]} for row in result]
