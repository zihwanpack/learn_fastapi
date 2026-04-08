import random

from sqlalchemy import text

from database import engine

actions = ["click", "view", "edit", "delete"]
data_list = []

for i in range(10000):
    user = f"user_{random.randint(1, 50)}"
    act = random.choice(actions)
    data_list.append({"id": i, "username": user, "action": act})

with engine.connect() as conn:
    conn.execute(
        text(
            "INSERT INTO user_activities (id, username, action) VALUES (:id, :username, :action)"
        ),
        data_list,
    )
    conn.commit()

print("1만건 쿼리로 삽입 완료")
