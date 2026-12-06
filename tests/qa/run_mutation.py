"""D08 可选：在临时源码副本中修改库存谓词，并复用 D04 真实测例。"""
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[2]
NODE='tests/qa/test_whitebox.py::test_D04_inventory_property[exact]'


def main():
    out=ROOT/'tests/results/qa_1c'/('mutation_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid4().hex[:6])
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix='retailops_qa_mutation_') as temp:
        backend=Path(temp)/'backend'
        shutil.copytree(ROOT/'backend/app',backend/'app',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        env={**os.environ,'RETAILOPS_QA_BACKEND':str(backend)}
        def run(report):
            return subprocess.run([sys.executable,'-m','pytest',NODE,'-q','--tb=short',
                                   '--hypothesis-seed=20261206',f'--junitxml={report}'],cwd=ROOT,env=env).returncode
        if run(out/'baseline.xml')!=0:
            raise SystemExit('原实现未通过，不能判断变异测试结果。')
        target=backend/'app/api/orders.py'
        original=target.read_text(encoding='utf-8')
        old='Inventory.available_qty >= qty)'
        new='Inventory.available_qty > qty)'
        assert original.count(old)==1, '源码与本次变异目标不一致'
        target.write_text(original.replace(old,new),encoding='utf-8')
        # 两次子进程分开导入源码；去掉第一轮产生的缓存，确保执行变异版本。
        for cache in backend.rglob('__pycache__'):
            shutil.rmtree(cache)
        report=out/'mutant.xml'
        status=run(report)
        if status!=1 or not report.exists():
            raise SystemExit(f'变异未被预期断言发现或执行异常，退出码={status}，请查看报告。')
        cases=ET.parse(report).findall('.//testcase')
        failures=ET.parse(report).findall('.//failure')
        errors=ET.parse(report).findall('.//error')
        if len(cases)!=1 or len(failures)!=1 or errors:
            raise SystemExit('结果不是单个预期业务断言失败，不能认定变异被检出。')
        text=(failures[0].get('message','')+' '+(failures[0].text or ''))
        if 'OUT_OF_STOCK' not in text or '预期 200，实际 409' not in text:
            raise SystemExit('失败原因与库存边界变异不匹配，不能认定变异被检出。')
        print('D08：原实现通过；库存等量边界变异被 D04 的预期业务断言检出。')
        print(f'证据目录：{out.relative_to(ROOT)}')


if __name__=='__main__':
    main()
