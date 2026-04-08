from datetime import datetime

from clickhouse_sqlalchemy import engines, types  # 중요: ClickHouse 전용 엔진

# 테이블 컬럼 타입
from sqlalchemy import Column, DateTime, String

from database import Base


class UserActivity(Base):
    __tablename__ = "user_activities"

    # ClickHouse는 테이블 생성 시 엔진(MergeTree 등)과 정렬 기준(order_by)이 필수입니다.
    # 스토리지 엔진: 트랜잭션, 정렬, 잠금, 복구, 인덱스 등을 지원하는 엔진
    __table_args__ = (engines.MergeTree(order_by=["id"]),)

    id = Column(types.Int32, primary_key=True)
    username = Column(String)
    action = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)


class RegionalCredit(Base):
    # 테이블이름 알려주기
    __tablename__ = "regional_credits"

    # ClickHouse는 테이블 생성 시 엔진(MergeTree 등)과 정렬 기준(order_by)이 필수입니다.
    __table_args__ = (engines.MergeTree(order_by=["region_code"]),)

    region_code = Column(String, primary_key=True)
    region_name = Column(String)
    # 기준 소득
    avg_income = Column(types.Int32)
    # 기준 인원수
    total_count = Column(types.Int32)
    # 5분위 데이터
    quintile = Column(types.Array(types.Int32))
