"""Script chạy toàn bộ migration schema an toàn (không xóa data cũ) cho cả PostgreSQL 16 và SQLite."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from database.connection import get_connection, get_db_type
from database.models import init_database

ORDERED_SQL_MIGRATIONS = [
    "001_upgrade_schema.sql",
    "v3_pgvector_and_schema.sql",
    "v3_1_image_and_jobs.sql",
    "v3_1_video_jobs.sql",
    "v3_1_market_campaign.sql",
    "v3_1_analytics.sql",
    "v3_2_security_and_ops.sql",
]


def apply():
    # 1. Chạy init_database() idempotent để đảm bảo cả PostgreSQL và SQLite đều có đủ 23 bảng & cột mới
    init_database()

    # 2. Với PostgreSQL, áp dụng thêm các script SQL nâng cấp (chỉ phần trước ROLLBACK SQL)
    conn = get_connection()
    db_type = get_db_type(conn)
    mig_dir = os.path.dirname(os.path.abspath(__file__))
    try:
        if db_type == "postgres":
            cursor = conn.cursor()
            for fname in ORDERED_SQL_MIGRATIONS:
                sql_path = os.path.join(mig_dir, fname)
                if not os.path.exists(sql_path):
                    continue
                raw_sql = open(sql_path, "r", encoding="utf-8").read()
                up_sql = raw_sql.split("-- ROLLBACK SQL")[0].strip()
                if not up_sql:
                    continue
                try:
                    cursor.execute(up_sql)
                    conn.commit()
                    print(f"[Migration] OK: {fname}")
                except Exception as exc:
                    conn.rollback()
                    print(f"[Migration] Skipped/Info ({fname}): {exc}")
            cursor.close()
        print(f"[Migration] Hoan tat dong bo schema tren {db_type.upper()}.")
    finally:
        conn.close()


if __name__ == "__main__":
    apply()
