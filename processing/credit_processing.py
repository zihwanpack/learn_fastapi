from sqlalchemy import text
from sqlalchemy.orm import Session


class CreditRepository:
    @staticmethod
    def find_by_region(db: Session, region_code: str):
        sql = text("""
            SELECT avg_income, total_count, quintile
            FROM regional_credits
            WHERE region_code = :rc LIMIT 1
        """)
        return db.execute(sql, {"rc": region_code}).fetchone()
