from datetime import datetime

from clickhouse_sqlalchemy import engines  # 중요: ClickHouse 전용 엔진
from sqlalchemy import Column, DateTime, Integer, String

from database import Base


class UserActivity(Base):
    __tablename__ = "user_activities"

    # ClickHouse는 테이블 생성 시 엔진(MergeTree 등)과 정렬 기준(order_by)이 필수입니다.
    __table_args__ = (engines.MergeTree(order_by=["id"]),)

    id = Column(Integer, primary_key=True)
    username = Column(String)
    action = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)
