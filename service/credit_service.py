import math

from processing.credit_processing import CreditRepository


class CreditService:
    @staticmethod
    def get_adjusted_credit(db, region_code: str, q_shift: int):
        # 1. 데이터 가져오기 (Repo 호출)
        base_data = CreditRepository.find_by_region(db, region_code)
        if not base_data:
            return None

        avg_inc, total_cnt, quintile = base_data

        # 2. 비즈니스 로직 (회전 및 가공)
        # 프로덕션에서는 여기서 유효성 검사(Validation)도 진행합니다.
        adj_income = math.floor(avg_inc * 1.045)
        adj_count = math.floor(total_cnt * 1.08)
        shifted_q = quintile[q_shift:] + quintile[:q_shift]

        return {
            "avg_income": adj_income,
            "total_count": adj_count,
            "quintile": shifted_q,
        }
