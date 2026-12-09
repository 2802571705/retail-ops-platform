"""仅在独立 retailops_qa 数据库中创建浏览器端到端测试账号与业务夹具。"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import psycopg
from dotenv import dotenv_values
from pwdlib import PasswordHash

ROOT = Path(__file__).resolve().parents[3]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="测试账号上下文 JSON 的输出路径")
    args = parser.parse_args()

    cfg = dotenv_values(ROOT / ".env.qa")
    if cfg.get("POSTGRES_DB") != "retailops_qa" or str(cfg.get("POSTGRES_PORT")) != "5434":
        raise SystemExit("拒绝执行：仅允许 .env.qa 中的 retailops_qa / 5434 独立测试数据库。")

    suffix = uuid4().hex[:10]
    password = "QaUIOnly_2026!"
    hasher = PasswordHash.recommended()
    password_digest = hasher.hash(password)

    consumer_email = f"qa-ui-consumer-{suffix}@retailops.com"
    store_admin_email = f"qa-ui-store-{suffix}@retailops.com"
    hq_admin_email = f"qa-ui-hq-{suffix}@retailops.com"
    employee_email = f"qa-ui-employee-{suffix}@retailops.com"

    store_name = f"QA端到端门店-{suffix}"
    product_name = f"QA端到端商品-{suffix}"
    sku = f"QAUI-{suffix}"

    with psycopg.connect(
        host="127.0.0.1",
        port=5434,
        dbname="retailops_qa",
        user=cfg["POSTGRES_USER"],
        password=cfg["POSTGRES_PASSWORD"],
        autocommit=True,
    ) as conn:
        current_db = conn.execute("SELECT current_database()").fetchone()[0]
        if current_db != "retailops_qa":
            raise SystemExit(f"拒绝执行：实际连接数据库为 {current_db}。")

        with conn.transaction():
            store_id = conn.execute(
                """INSERT INTO stores(name, city, address)
                   VALUES (%s, '长沙', '麓山南路 QA 测试地址') RETURNING id""",
                (store_name,),
            ).fetchone()[0]

            product_id = conn.execute(
                """INSERT INTO products(sku, name, category)
                   VALUES (%s, %s, 'QA测试饮品') RETURNING id""",
                (sku, product_name),
            ).fetchone()[0]

            conn.execute(
                """INSERT INTO store_products(
                       store_id, product_id, price_cents, estimated_cost_cents,
                       min_price_cents, max_price_cents
                   ) VALUES (%s, %s, 1500, 500, 500, 3000)""",
                (store_id, product_id),
            )
            conn.execute(
                """INSERT INTO inventory(store_id, product_id, available_qty)
                   VALUES (%s, %s, 200)""",
                (store_id, product_id),
            )

            consumer_id = conn.execute(
                """INSERT INTO users(email, password_hash, display_name, role, status)
                   VALUES (%s, %s, 'QA UI 消费者', 'CONSUMER', 'ACTIVE') RETURNING id""",
                (consumer_email, password_digest),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO member_accounts(user_id, points_balance) VALUES (%s, 0)",
                (consumer_id,),
            )

            store_admin_id = conn.execute(
                """INSERT INTO users(email, password_hash, display_name, role, status)
                   VALUES (%s, %s, 'QA UI 门店管理员', 'STORE_ADMIN', 'ACTIVE') RETURNING id""",
                (store_admin_email, password_digest),
            ).fetchone()[0]
            employee_id = conn.execute(
                """INSERT INTO employees(store_id, user_id, name, status)
                   VALUES (%s, %s, 'QA UI 门店管理员', 'ACTIVE') RETURNING id""",
                (store_id, store_admin_id),
            ).fetchone()[0]

            hq_admin_id = conn.execute(
                """INSERT INTO users(email, password_hash, display_name, role, status)
                   VALUES (%s, %s, 'QA UI 总部管理员', 'HQ_ADMIN', 'ACTIVE') RETURNING id""",
                (hq_admin_email, password_digest),
            ).fetchone()[0]

    context = {
        "base_url": os.getenv("RETAILOPS_UI_BASE_URL", "http://127.0.0.1:5174"),
        "database": "retailops_qa",
        "run_suffix": suffix,
        "store": {"id": store_id, "name": store_name, "city": "长沙"},
        "product": {"id": product_id, "name": product_name, "sku": sku, "price_cents": 1500, "initial_stock": 200},
        "consumer": {"id": consumer_id, "email": consumer_email, "password": password, "display_name": "QA UI 消费者"},
        "store_admin": {"id": store_admin_id, "employee_id": employee_id, "email": store_admin_email, "password": password},
        "hq_admin": {"id": hq_admin_id, "email": hq_admin_email, "password": password},
        "employee_to_create": {"email": employee_email, "password": password, "name": f"QA UI 新员工-{suffix}"},
    }
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(context, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"QA UI 夹具创建完成：数据库={current_db}，门店ID={store_id}，商品ID={product_id}")
    print(f"消费者账号：{consumer_email}")
    print(f"门店管理员账号：{store_admin_email}")
    print(f"总部管理员账号：{hq_admin_email}")
    print(f"账号上下文文件：{output}")
    print("测试账号密码保存在本轮结果目录中的 ui_context.json，不要提交到 Git。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
