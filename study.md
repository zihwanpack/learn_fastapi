# FastAPI 실무 수준 학습 가이드

학습 프로젝트(ClickHouse + 동기 코드)에서 실무 수준(PostgreSQL + 비동기 + 고급 패턴)으로 성장하기 위한 가이드.

각 주제마다 현재 코드 → 실무 코드 비교로 구성.

---

## 목차

| 우선순위 | 주제 |
|---------|------|
| 🔴 필수 | [1. 비동기 SQLAlchemy](#1-비동기-sqlalchemy) |
| 🔴 필수 | [2. 의존성 주입 팩토리 패턴](#2-의존성-주입-팩토리-패턴) |
| 🔴 필수 | [3. 예외 처리 + 자동 재연결](#3-예외-처리--자동-재연결) |
| 🟡 중요 | [4. Async Context Manager](#4-async-context-manager) |
| 🟡 중요 | [5. 환경 변수 관리](#5-환경-변수-관리) |
| 🟡 중요 | [6. 구조화된 로깅](#6-구조화된-로깅) |
| 🟡 중요 | [7. Pydantic 입력 검증](#7-pydantic-입력-검증) |
| 🟢 심화 | [8. HTTP 미들웨어 + Lifespan](#8-http-미들웨어--lifespan) |
| 🟢 심화 | [9. 외부 서비스 비동기 클라이언트](#9-외부-서비스-비동기-클라이언트) |
| 🟢 심화 | [10. 비동기 병렬 처리](#10-비동기-병렬-처리) |

---

## 1. 비동기 SQLAlchemy

### 언제 필요한가
FastAPI는 비동기 프레임워크다. DB 호출이 동기이면 요청을 처리하는 동안 이벤트 루프가 블로킹되어 다른 요청을 못 받는다. 실무에서는 반드시 비동기 DB 드라이버를 사용한다.

### 현재 코드 (동기)

```python
# database.py
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

engine = create_engine(
    "clickhouse+http://default:123@localhost:8123/default",
    pool_size=20,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# 라우터
def read_data(db: Session = Depends(get_db)):
    result = db.execute(text("SELECT ..."))  # 블로킹 호출!
    return result
```

### 실무 코드 (비동기)

```python
# database.py
import os
from sqlalchemy.ext.asyncio import create_async_engine, AsyncConnection
from dotenv import load_dotenv

load_dotenv()

# asyncpg 드라이버 사용 (postgresql+asyncpg://)
engine = create_async_engine(
    os.getenv("POSTGRES_URL"),  # postgresql+asyncpg://user:pass@host/db
    pool_size=30,
    max_overflow=0,      # 풀 초과 연결 허용 안 함
    pool_recycle=300,    # 5분마다 연결 재사용 (타임아웃 방지)
    echo=False,
)

async def get_db():
    async with engine.connect() as conn:
        yield conn  # AsyncConnection 반환

# 라우터
async def read_data(conn: AsyncConnection = Depends(get_db)):
    result = await conn.execute(text("SELECT ..."))  # 비블로킹!
    return result.mappings().all()
```

### 핵심 포인트

- `create_engine` → `create_async_engine`
- `Session` → `AsyncConnection`
- `postgresql+asyncpg://` 드라이버 URL 사용 (패키지: `asyncpg`)
- `pool_recycle=300`: DB 서버의 연결 타임아웃(보통 10분)보다 짧게 설정
- 결과는 `.mappings().all()` 로 dict 형태로 변환

---

## 2. 의존성 주입 팩토리 패턴

### 언제 필요한가
라우터가 많아지면 모든 라우터가 DB 연결을 직접 관리하는 코드가 중복된다. 팩토리 패턴으로 "연결 생성 → 서비스 주입 → 연결 해제"를 한 곳에서 관리한다.

### 현재 코드 (단순 패턴)

```python
# 라우터마다 직접 DB 연결 주입
@router.get("/{region_code}")
async def read_credit(
    region_code: str,
    db: Session = Depends(get_db)  # DB만 주입, 서비스는 직접 호출
):
    result = CreditService.get_adjusted_credit(db, region_code)
    return result
```

### 실무 코드 (팩토리 패턴)

```python
# config/database.py
from typing import TypeVar, Type
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from fastapi import Depends, HTTPException
from sqlalchemy.exc import OperationalError
import logging

logger = logging.getLogger(__name__)

T = TypeVar("T")  # 어떤 Service 클래스든 받을 수 있게

engine = create_async_engine(os.getenv("POSTGRES_URL"), pool_size=30)

def get_dep(service_class: Type[T]):
    """
    FastAPI Depends용 팩토리 함수.
    1. DB 연결 생성
    2. Service 인스턴스에 연결 주입
    3. 요청 완료 후 연결 해제
    """

    async def _get_conn():
        conn = None
        try:
            conn = await engine.connect()
            yield conn
        except (OperationalError, ConnectionError, OSError) as e:
            logger.warning(f"⚠️ DB 연결 오류, 재연결 시도: {e}")
            try:
                conn = await engine.connect()
                logger.info("✅ 재연결 성공")
                yield conn
            except Exception as retry_e:
                logger.error(f"❌ 재연결 실패: {retry_e}")
                raise HTTPException(status_code=503, detail="DB 연결 실패")
        finally:
            if conn:
                await conn.close()

    async def _get_service(client: AsyncConnection = Depends(_get_conn)):
        return service_class(client)  # Service 인스턴스 반환

    return _get_service


# service/credit_service.py
class CreditService:
    def __init__(self, client: AsyncConnection):
        self.client = client  # 연결을 생성자에서 받음

    async def get_credit(self, region_code: str) -> dict:
        result = await self.client.execute(
            text("SELECT * FROM credits WHERE region_code = :rc"),
            {"rc": region_code}
        )
        return dict(result.mappings().first())


# routers/credit.py
@router.get("/{region_code}")
async def read_credit(
    region_code: str,
    service: CreditService = Depends(get_dep(CreditService))  # 팩토리 사용
):
    result = await service.get_credit(region_code)
    if not result:
        raise HTTPException(status_code=404, detail="데이터 없음")
    return result
```

### 핵심 포인트

- `TypeVar("T")` + `Type[T]`: 어떤 서비스 클래스든 타입 안전하게 받는다
- 중첩 함수: `_get_conn` → `_get_service` → 라우터 순서로 체인
- 서비스는 `AsyncConnection`만 알고, DB 풀/재연결 로직은 팩토리에 캡슐화
- 여러 스키마/DB가 있으면 `is_log: bool = False` 같은 플래그로 엔진 선택 가능

```python
# 스키마별 엔진 분리 예시
engine_main = create_async_engine(url, connect_args={"server_settings": {"search_path": "main"}})
engine_log  = create_async_engine(url, connect_args={"server_settings": {"search_path": "log"}})

def get_dep(service_class: Type[T], is_log: bool = False):
    engine = engine_log if is_log else engine_main
    # 이하 동일
```

---

## 3. 예외 처리 + 자동 재연결

### 언제 필요한가
운영 환경에서 네트워크 순간 단절, DB 재시작, 연결 타임아웃이 발생한다. 이를 처리하지 않으면 서버 재시작 없이는 복구가 안 된다.

### 현재 코드 (기본 예외만)

```python
@router.get("/{region_code}")
async def read_credit(region_code: str, db = Depends(get_db)):
    result = CreditService.get_credit(db, region_code)
    if not result:
        raise HTTPException(status_code=404, detail="Not found")
    return result
    # 네트워크 오류 발생 시 500 에러 + 스택 트레이스 노출
```

### 실무 코드 (자동 재연결 + 타입별 예외 처리)

```python
# utils/query_utils.py
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from fastapi import HTTPException
import logging

logger = logging.getLogger(__name__)

async def execute_query(
    conn: AsyncConnection,
    query: str,
    params: dict = None,
    fetch: str = "all"  # "all" | "one" | "none"
):
    """
    쿼리 실행 유틸. 자동 재연결 포함.
    fetch="all"  → 전체 행 반환 (list of dict)
    fetch="one"  → 단일 행 반환 (dict)
    fetch="none" → INSERT/UPDATE 실행 후 commit
    """
    try:
        result = await conn.execute(text(query), params or {})

        if fetch == "all":
            return result.mappings().all()
        elif fetch == "one":
            return result.mappings().first()
        else:
            await conn.commit()
            return None

    except (OperationalError, ConnectionError, OSError) as e:
        # 네트워크/연결 오류 → 1회 재시도
        logger.warning(f"⚠️ 연결 오류 발생, 재연결 시도 중: {e}")
        try:
            engine = conn.get_bind()
            async with engine.connect() as new_conn:
                result = await new_conn.execute(text(query), params or {})
                logger.info("✅ 재연결 후 쿼리 성공")
                if fetch == "all":
                    return result.mappings().all()
                elif fetch == "one":
                    return result.mappings().first()
                else:
                    await new_conn.commit()
                    return None
        except Exception as retry_e:
            logger.error(f"❌ 재연결 실패: {retry_e}")
            raise HTTPException(status_code=503, detail="DB 재연결 실패")

    except SQLAlchemyError as e:
        # 쿼리 문법 오류, 제약 조건 위반 등
        logger.error(f"❌ SQLAlchemy 오류: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="DB 쿼리 실행 실패")


# 서비스에서 사용
class CreditService:
    def __init__(self, client: AsyncConnection):
        self.client = client

    async def get_credit(self, region_code: str):
        try:
            row = await execute_query(
                self.client,
                "SELECT * FROM credits WHERE region_code = :rc LIMIT 1",
                {"rc": region_code},
                fetch="one"
            )
            if not row:
                return None
            return dict(row)
        except HTTPException:
            raise  # 이미 처리된 예외는 그대로 전파
        except Exception as e:
            logger.error("[CreditService] 예상치 못한 오류", exc_info=True)
            raise HTTPException(status_code=500, detail=str(e))
```

### 핵심 포인트

- 예외 3종 구분:
  - `(OperationalError, ConnectionError, OSError)` → 연결 문제 → 재시도
  - `SQLAlchemyError` → 쿼리 문제 → 500
  - 그 외 → 최상위에서 캐치
- `except HTTPException: raise` 패턴: 이미 처리된 예외를 다시 감싸지 않음
- `exc_info=True`: 스택 트레이스를 로그에 포함 (운영 디버깅 필수)
- HTTP 상태 코드 구분: 503(연결 불가) vs 500(서버 오류) vs 404(데이터 없음)

---

## 4. Async Context Manager

### 언제 필요한가
비동기 자원(DB 연결, HTTP 세션, 파일)을 `async with` 구문으로 자동 해제하고 싶을 때. `try/finally`를 매번 쓰는 대신 재사용 가능한 컨텍스트 매니저를 만든다.

### 현재 코드 (직접 관리)

```python
# 연결을 직접 열고 닫아야 함
conn = await engine.connect()
try:
    result = await conn.execute(...)
    return result
finally:
    await conn.close()  # 매번 작성해야 함
```

### 실무 코드 (컨텍스트 매니저)

```python
from contextlib import asynccontextmanager
from sqlalchemy.ext.asyncio import AsyncEngine
import logging

logger = logging.getLogger(__name__)

@asynccontextmanager
async def get_conn(engine: AsyncEngine):
    """
    DB 연결을 async with로 자동 관리.
    에러 발생해도 반드시 연결 해제.
    """
    conn = None
    try:
        conn = await engine.connect()
        yield conn  # ← 이 시점에 호출자가 conn을 사용
    except (OperationalError, ConnectionError) as e:
        logger.warning(f"⚠️ 연결 실패, 재시도: {e}")
        conn = await engine.connect()
        logger.info("✅ 재연결 성공")
        yield conn
    finally:
        if conn:
            await conn.close()  # 항상 실행됨


# 사용 예시
async def some_task():
    async with get_conn(engine) as conn:
        result = await conn.execute(text("SELECT 1"))
        return result.scalar()
    # 블록을 벗어나면 자동으로 conn.close() 호출


# FastAPI Depends에서도 사용 가능
async def get_db():
    async with get_conn(engine) as conn:
        yield conn
```

### 핵심 포인트

- `@asynccontextmanager` + `yield`: 동기의 `@contextmanager`와 동일한 방식
- `yield` 앞 = 진입 코드 (자원 획득)
- `yield` 뒤 (finally) = 정리 코드 (자원 해제)
- FastAPI의 `yield` 의존성과 원리가 같음

---

## 5. 환경 변수 관리

### 언제 필요한가
DB 비밀번호, API 키 등 민감 정보를 코드에 하드코딩하면 Git에 올라가는 순간 보안 사고다. 환경 변수로 분리한다.

### 현재 코드 (하드코딩)

```python
# database.py
CLICKHOUSE_URL = "clickhouse+http://default:123@localhost:8123/default"
#                                         ^^^ 비밀번호 노출!
engine = create_engine(CLICKHOUSE_URL)
```

### 실무 코드 (환경 변수)

```bash
# .env 파일 (절대 Git에 커밋하지 않음)
POSTGRES_URL=postgresql+asyncpg://user:password@localhost:5432/mydb
OPENSEARCH_HOST=http://localhost:9200
OPENSEARCH_USER=admin
OPENSEARCH_PASS=secret
```

```python
# database.py
import os
from dotenv import load_dotenv

load_dotenv()  # .env 파일 로드

POSTGRES_URL = os.getenv("POSTGRES_URL")

if not POSTGRES_URL:
    raise ValueError("POSTGRES_URL 환경 변수가 설정되지 않았습니다")

engine = create_async_engine(POSTGRES_URL)
```

```gitignore
# .gitignore
.env
.env.local
.env.*.local
```

### Pydantic Settings 사용 (고급)

```python
# config/settings.py
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    postgres_url: str
    opensearch_host: str
    opensearch_user: str
    opensearch_pass: str

    class Config:
        env_file = ".env"

settings = Settings()  # .env 자동 로드 + 타입 검증

# 사용
engine = create_async_engine(settings.postgres_url)
```

### 핵심 포인트

- `.env` 파일은 반드시 `.gitignore`에 추가
- `os.getenv()` 반환값은 `None`일 수 있으므로 None 체크 필수
- `pydantic-settings`: 환경 변수 자동 로드 + 타입 검증 + IDE 자동완성 지원

---

## 6. 구조화된 로깅

### 언제 필요한가
`print()`는 운영 환경에서 로그 레벨 조절, 파일 저장, 외부 수집이 안 된다. `logging` 모듈을 사용해야 운영에서 문제를 추적할 수 있다.

### 현재 코드 (print 사용)

```python
print(f"DB 조회 시간: {end_time - start_time:.4f}초")
# 레벨 구분 없음, 운영에서 끄기 어려움
```

### 실무 코드 (logging 모듈)

```python
# 파일마다 상단에 선언
import logging

logger = logging.getLogger(__name__)  # 모듈명이 로그 이름이 됨
# __name__ 예: "routers.credit", "service.credit_service"

# main.py에서 전역 설정
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

# 사용 예시
logger.debug("상세 디버그 정보 (개발용)")
logger.info("✅ 서버 시작 완료")
logger.warning("⚠️ 연결 오류, 재시도 중")
logger.error("❌ 쿼리 실패", exc_info=True)  # exc_info=True: 스택 트레이스 포함
logger.critical("💥 치명적 오류, 서비스 중단")
```

### 레벨별 사용 기준

```python
# DEBUG: 개발 시 상세 추적 (운영에서는 끔)
logger.debug(f"쿼리 파라미터: {params}")

# INFO: 정상 흐름 기록 (요청 처리, 연결 성공 등)
logger.info(f"Request {request.url.path} 처리 완료: {process_time:.3f}s")

# WARNING: 문제가 생겼지만 계속 실행 가능 (재시도, 폴백 등)
logger.warning(f"⚠️ DB 연결 끊김, 재연결 시도 중: {e}")

# ERROR: 요청 실패, 하지만 서버는 살아있음
logger.error("[CreditService] 쿼리 실패", exc_info=True)

# CRITICAL: 서버 전체 문제 (DB 완전 불가, 필수 설정 누락 등)
logger.critical("POSTGRES_URL 설정 없음, 서버를 시작할 수 없음")
```

### 핵심 포인트

- `getLogger(__name__)`: 어느 파일에서 나온 로그인지 자동으로 이름 붙음
- `exc_info=True`: Exception 정보를 자동으로 포함. `except` 블록에서만 사용
- 운영 환경: `level=logging.WARNING`으로 올려서 INFO/DEBUG 숨김
- `print()` 대신 `logger.info()` 습관 들이기

---

## 7. Pydantic 입력 검증

### 언제 필요한가
API 요청으로 들어오는 날짜, 범위 등을 타입 체크 외에 비즈니스 규칙으로 검증해야 할 때. `@field_validator`로 Pydantic 모델 안에서 처리한다.

### 현재 코드 (검증 없음)

```python
# response_model만 사용, 입력 검증 없음
@router.get("/{region_code}")
async def read_credit(region_code: str, db = Depends(get_db)):
    # region_code가 유효한 형식인지 확인 안 함
    result = CreditService.get_credit(db, region_code)
    return result
```

### 실무 코드 (field_validator)

```python
from pydantic import BaseModel, field_validator, model_validator
from datetime import datetime
from typing import Optional

class StatsRequest(BaseModel):
    region_cd: int
    start_date: int  # YYYYMMDD 형식의 정수
    end_date: int    # YYYYMMDD 형식의 정수
    limit: Optional[int] = 10

    @field_validator("start_date", "end_date")
    @classmethod
    def validate_date_format(cls, v, info):
        """날짜가 YYYYMMDD 형식인지 검증"""
        str_v = str(v)
        if len(str_v) != 8:
            raise ValueError(f"{info.field_name}은 8자리 숫자여야 합니다 (예: 20250101)")
        try:
            datetime.strptime(str_v, "%Y%m%d")
        except ValueError:
            raise ValueError(f"{info.field_name}은 올바른 날짜가 아닙니다: {v}")
        return v

    @field_validator("limit")
    @classmethod
    def validate_limit(cls, v):
        """limit은 1~100 사이여야 함"""
        if v is not None and not (1 <= v <= 100):
            raise ValueError("limit은 1에서 100 사이여야 합니다")
        return v

    @model_validator(mode="after")
    def validate_date_range(self):
        """start_date가 end_date보다 작아야 함"""
        if self.start_date >= self.end_date:
            raise ValueError("start_date는 end_date보다 이전이어야 합니다")
        return self

    model_config = {
        "json_schema_extra": {
            "example": {
                "region_cd": 41117,
                "start_date": 20250101,
                "end_date": 20250401,
                "limit": 10
            }
        }
    }


# 라우터에서 사용 (POST)
@router.post("/stats")
async def get_stats(
    params: StatsRequest,  # 자동으로 검증됨
    service: StatsService = Depends(get_dep(StatsService))
):
    return await service.get_stats(params)
```

### 유효성 검증 오류 응답 예시

```json
{
  "detail": [
    {
      "type": "value_error",
      "loc": ["body", "start_date"],
      "msg": "Value error, start_date은 8자리 숫자여야 합니다",
      "input": 2025
    }
  ]
}
```

### 핵심 포인트

- `@field_validator`: 단일 필드 검증
- `@model_validator(mode="after")`: 여러 필드 간 관계 검증 (start < end 등)
- `info.field_name`: 현재 검증 중인 필드명
- `model_config`: Swagger UI에 예시 값 표시

---

## 8. HTTP 미들웨어 + Lifespan

### 언제 필요한가
- 미들웨어: 모든 요청에 공통 처리가 필요할 때 (처리 시간 측정, 인증, CORS 등)
- Lifespan: 서버 시작/종료 시 외부 서비스 연결 초기화/정리

### 현재 코드 (기본 lifespan)

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)  # 테이블 생성만
    yield

app = FastAPI(lifespan=lifespan)
```

### 실무 코드 (미들웨어 + lifespan)

```python
import time
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request

logger = logging.getLogger(__name__)

# Lifespan: 서버 시작/종료 시 외부 서비스 관리
@asynccontextmanager
async def lifespan(app: FastAPI):
    # === 시작 시 ===
    logger.info("서버 시작 중...")

    # DB 연결 확인
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        logger.info("✅ PostgreSQL 연결 확인")
    except Exception as e:
        logger.critical(f"❌ PostgreSQL 연결 실패: {e}")
        raise

    # 외부 서비스 초기화
    search_client = get_search_client()
    if not await search_client.ping():
        logger.warning("⚠️ 검색 서버 연결 실패 (서비스 일부 제한)")

    logger.info("🚀 서버 준비 완료")

    yield  # ← 서버 실행 구간

    # === 종료 시 ===
    logger.info("서버 종료 중...")
    await search_client.close()
    await engine.dispose()  # 연결 풀 정리
    logger.info("✅ 서버 종료 완료")


app = FastAPI(
    title="My API",
    description="FastAPI 실무 예제",
    version="1.0.0",
    lifespan=lifespan,
)


# 미들웨어: 모든 요청의 처리 시간 측정
@app.middleware("http")
async def log_request_time(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    duration = time.time() - start

    logger.info(f"{request.method} {request.url.path} → {response.status_code} ({duration:.3f}s)")
    return response
```

### 핵심 포인트

- `lifespan`은 `@app.on_event` 대신 사용하는 최신 방식 (FastAPI 0.93+)
- 미들웨어는 모든 요청/응답을 거쳐가므로 성능 영향에 주의
- `engine.dispose()`: 종료 시 연결 풀 모두 해제

---

## 9. 외부 서비스 비동기 클라이언트

### 언제 필요한가
OpenSearch, Redis, 외부 API 등 HTTP 기반 서비스를 호출할 때. `requests` 라이브러리는 동기이므로 `aiohttp`로 비동기 처리한다.

### 실무 코드 (aiohttp 비동기 클라이언트)

```python
# config/search_client.py
import aiohttp
import random
import logging
from functools import lru_cache

logger = logging.getLogger(__name__)

class AsyncSearchClient:
    def __init__(self, hosts: list[str], user: str, password: str):
        self.hosts = hosts
        self.user = user
        self.password = password
        self.session: aiohttp.ClientSession | None = None

    async def _init_session(self):
        """실제 사용 시점에 세션 생성 (Lazy Initialization)"""
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                auth=aiohttp.BasicAuth(self.user, self.password),
                connector=aiohttp.TCPConnector(verify_ssl=False),
            )

    def _random_host(self) -> str:
        """여러 노드 중 무작위 선택 (로드 밸런싱)"""
        return random.choice(self.hosts)

    async def search(self, index: str, query: dict) -> dict:
        await self._init_session()
        host = self._random_host()
        url = f"{host}/{index}/_search"

        async with self.session.post(url, json=query) as resp:
            if resp.status != 200:
                text = await resp.text()
                logger.error(f"검색 실패 [{resp.status}]: {text}")
                raise RuntimeError(f"검색 요청 실패: {resp.status}")
            return await resp.json()

    async def ping(self) -> bool:
        """헬스 체크"""
        await self._init_session()
        for host in self.hosts:
            try:
                async with self.session.get(host) as resp:
                    if resp.status == 200:
                        return True
            except Exception as e:
                logger.warning(f"⚠️ {host} 응답 없음: {e}")
        return False

    async def close(self):
        if self.session and not self.session.closed:
            await self.session.close()


@lru_cache(maxsize=1)
def get_search_client() -> AsyncSearchClient:
    """싱글톤 패턴 - 앱 전체에서 하나의 인스턴스 공유"""
    hosts = os.getenv("SEARCH_HOSTS", "http://localhost:9200").split(",")
    return AsyncSearchClient(
        hosts=hosts,
        user=os.getenv("SEARCH_USER", ""),
        password=os.getenv("SEARCH_PASS", ""),
    )
```

### 핵심 포인트

- `@lru_cache(maxsize=1)`: 싱글톤. 팩토리 함수에 붙이면 항상 같은 인스턴스 반환
- Lazy Initialization: `__init__`에서 세션을 만들면 이벤트 루프가 없어서 오류 발생. 실제 호출 시 생성
- `random.choice(hosts)`: 여러 노드가 있을 때 간단한 로드 밸런싱

---

## 10. 비동기 병렬 처리

### 언제 필요한가
API 하나가 여러 개의 독립적인 DB 쿼리를 실행해야 할 때. 순차 실행 대신 병렬 실행으로 응답 속도를 크게 줄일 수 있다.

### 현재 코드 (순차 실행)

```python
async def get_dashboard_data(region_code: str):
    # 각 쿼리가 순서대로 실행됨: 총 300ms
    population = await query_population(region_code)   # 100ms
    income     = await query_income(region_code)       # 100ms
    trend      = await query_trend(region_code)        # 100ms

    return {"population": population, "income": income, "trend": trend}
```

### 실무 코드 (병렬 실행)

```python
import asyncio

# 방법 1: asyncio.gather (간단, 순서 보장)
async def get_dashboard_data(region_code: str):
    # 3개 쿼리를 동시에 실행: 총 ~100ms
    population, income, trend = await asyncio.gather(
        query_population(region_code),
        query_income(region_code),
        query_trend(region_code),
    )
    return {"population": population, "income": income, "trend": trend}


# 방법 2: asyncio.create_task (이름 있는 태스크, 더 유연)
async def get_stats_data(params: StatsRequest):
    queries = {
        "by_age":    query_by_age(params),
        "by_gender": query_by_gender(params),
        "by_time":   query_by_time(params),
    }

    # 태스크 생성 (즉시 실행 시작)
    tasks = {key: asyncio.create_task(coro) for key, coro in queries.items()}

    # 결과 수집
    results = {}
    for key, task in tasks.items():
        try:
            results[key] = await task
        except Exception as e:
            logger.error(f"쿼리 실패 [{key}]: {e}")
            results[key] = None  # 일부 실패해도 나머지는 반환

    return results


# 방법 3: gather에서 예외 처리
async def get_safe_parallel_data():
    results = await asyncio.gather(
        risky_query_1(),
        risky_query_2(),
        return_exceptions=True,  # 예외를 raise 대신 결과에 포함
    )

    for i, result in enumerate(results):
        if isinstance(result, Exception):
            logger.error(f"쿼리 {i} 실패: {result}")
```

### gather vs create_task 비교

| | `asyncio.gather` | `asyncio.create_task` |
|---|---|---|
| 사용 편의성 | 간단 | 약간 복잡 |
| 결과 순서 | 입력 순서 보장 | dict 키로 접근 |
| 예외 처리 | `return_exceptions=True` | try/except per task |
| 중간 취소 | 어려움 | `task.cancel()` 가능 |
| 적합한 상황 | 고정된 소수 태스크 | 동적으로 생성되는 태스크 |

### 핵심 포인트

- `await coro()` 단독 호출은 순차 실행. 병렬은 반드시 `gather` 또는 `create_task` 사용
- CPU 작업(계산)은 병렬 효과 없음. I/O 작업(DB, HTTP)만 효과 있음
- `return_exceptions=True`: 하나가 실패해도 나머지 결과는 받을 수 있음

---

## 학습 로드맵 요약

```
학습 프로젝트 수준
      │
      ▼ Phase 1: 필수 (비동기 전환)
   1. 비동기 SQLAlchemy (create_async_engine)
   2. 의존성 주입 팩토리 패턴 (Type[T])
   3. 예외 처리 + 자동 재연결
      │
      ▼ Phase 2: 중요 (코드 품질)
   4. Async Context Manager
   5. 환경 변수 관리 (dotenv)
   6. 구조화된 로깅 (logging 모듈)
   7. Pydantic 입력 검증 (@field_validator)
      │
      ▼ Phase 3: 심화 (운영 레벨)
   8. HTTP 미들웨어 + Lifespan
   9. 외부 서비스 비동기 클라이언트 (aiohttp)
  10. 비동기 병렬 처리 (asyncio.gather)
      │
      ▼
실무 프로젝트 수준
```
