from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import schemas
from database import get_db
from service.credit_service import CreditService

# prefix를 지정하면 이 라우터 안의 모든 경로는 /api/credit으로 시작합니다.
# tags는 Swagger UI에서 그룹화할 때 쓰입니다.
router = APIRouter(prefix="/api/credit", tags=["Credit Data"])


@router.get("/{region_code}", response_model=schemas.CreditResponse)
async def read_credit(region_code: str, db: Session = Depends(get_db)):
    # 서비스 계층 호출
    result = CreditService.get_adjusted_credit(db, region_code, q_shift=1)

    if not result:
        raise HTTPException(status_code=404, detail="Region not found")

    return {
        "region_code": region_code,
        "avgIncome": result["avg_income"],
        "totalCount": result["total_count"],
        "quintile": result["quintile"],
    }
