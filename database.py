from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

# ClickHouse 연결 정보
# 포트는 HTTP 인터페이스인 8123을 사용합니다.
# 형식: clickhouse+http://<user>:<password>@<host>:<port>/<database>
CLICKHOUSE_URL = "clickhouse+http://default:123@localhost:8123/default"

# 1. Engine 생성
# ClickHouse는 커넥션 풀링 방식이 일반 DB와 조금 다를 수 있지만,
# 기본적으로 create_engine을 사용합니다.
engine = create_engine(
    CLICKHOUSE_URL,
    pool_size=20,
    max_overflow=10,
    pool_timeout=30,
    echo=True,
)  # echo=True는 로그 확인용

# 2. 세션 팩토리 생성
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 3. 모델 작성을 위한 Base 클래스
Base = declarative_base()


# DB 세션 의존성 (FastAPI 엔드포인트에서 사용)
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
