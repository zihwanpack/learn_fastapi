from pydantic import BaseModel


class CreditResponse(BaseModel):
    region_code: str
    avgIncome: int
    totalCount: int
    quintile: list[int]

