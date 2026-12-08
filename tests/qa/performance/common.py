"""性能专项共用的隔离数据库及容器访问。"""
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import psycopg
from dotenv import dotenv_values
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[3]
CFG = dotenv_values(ROOT / '.env.qa')
assert (CFG.get('POSTGRES_DB'), CFG.get('POSTGRES_PORT'), CFG.get('WEB_PORT')) == ('retailops_qa', '5434', '5174')
ENV = {**os.environ, **{k: v for k, v in CFG.items() if v is not None}}
COMPOSE = ['docker', 'compose', '-p', 'retailops_qa', '--env-file', '.env.qa', '-f', 'docker-compose.yml', '-f', 'compose.deploy.yml']
URL = 'http://127.0.0.1:5174/api'
PASSWORD = 'QaTestOnly_2026!'


def key():
    return uuid4().hex


def connect(name='retailops_qa'):
    assert name == 'retailops_qa' or name.startswith('retailops_qa_perf_')
    return psycopg.connect(host='127.0.0.1', port=5434, dbname=name, user=CFG['POSTGRES_USER'],
                           password=CFG['POSTGRES_PASSWORD'], autocommit=True, row_factory=dict_row)


def command(args):
    return subprocess.run(args, cwd=ROOT, env=ENV, check=True, capture_output=True,
                          text=True, encoding='utf-8', errors='replace', timeout=180).stdout


def compose(*args):
    return command([*COMPOSE, *args])


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
