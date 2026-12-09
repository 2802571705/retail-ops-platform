"""统一执行 E02、E03、E05，准备 E04 真人验收资料，不重跑已通过用例。"""
from __future__ import annotations

import json
import os
import platform
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime
from pathlib import Path

from remaining_support import ROOT, new_context


def run(cmd, log, env, cwd=ROOT):
    with log.open("a",encoding="utf-8") as f:
        print(f"\n=== {cmd[0]} {cmd[1]} ===",flush=True)
        with subprocess.Popen(cmd,cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",bufsize=1) as proc:
            for line in proc.stdout:
                print(line,end="",flush=True)
                f.write(line)
            return proc.wait()


def pytest_stage(name, env, out):
    xml=out/f"{name}_results.xml"
    code=run([sys.executable,"-m","pytest",f"tests/qa/ui/test_{name.lower()}.py","-v","-s","--tb=short",f"--junitxml={xml}"],out/f"{name}_pytest.txt",env)
    result={"exit_code":code,"status":"PASS" if code==0 else "FAIL"}
    if xml.exists():
        suite=ET.parse(xml).find("testsuite")
        if suite is not None:
            result.update({k:int(suite.attrib.get(k,0)) for k in ("tests","failures","errors","skipped")})
            result["passed"]=result["tests"]-result["failures"]-result["errors"]-result["skipped"]
            if result["skipped"] or result["errors"] or result["failures"] or result["tests"]!={"E02":5,"E03":4,"E05":1}[name]:
                result["status"]="FAIL"
    else:
        result["status"]="BLOCKED"
    return result


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        return s.getsockname()[1]


def isolated_deploy(out, base_env):
    log=out/"E05_deploy.txt"
    project="retailops_e05_"+secrets.token_hex(4)
    commit=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    dirty=bool(subprocess.check_output(["git","status","--porcelain"],cwd=ROOT,text=True).strip())
    db_port,web_port=free_port(),free_port()
    while web_port==db_port:
        web_port=free_port()
    info={"project":project,"git_commit":commit,"working_tree_dirty":dirty,"db_port":db_port,"web_port":web_port,"database":"retailops_e05","platform":platform.platform(),"volume":project+"_retailops_pgdata"}
    (out/"E05_environment.json").write_text(json.dumps(info,indent=2),encoding="utf-8")
    print("E05 isolated deployment:",json.dumps(info),flush=True)
    with tempfile.TemporaryDirectory(prefix="retailops_e05_") as temp:
        temp=Path(temp)
        archive=temp/"source.zip"
        subprocess.run(["git","archive","--format=zip",f"--output={archive}",commit],cwd=ROOT,check=True)
        src=temp/"source"
        with zipfile.ZipFile(archive) as z:
            z.extractall(src)
        # 仅使用新的测试环境变量，不继承日常数据库或任何模型服务密钥。
        values={"POSTGRES_USER":"retailops","POSTGRES_PASSWORD":secrets.token_hex(24),"POSTGRES_DB":"retailops_e05","POSTGRES_PORT":str(db_port),"WEB_PORT":str(web_port),"JWT_SECRET":secrets.token_hex(32),"LLM_API_URL":"","LLM_BASE_URL":"","LLM_API_KEY":"","LLM_MODEL":"","LLM_TIMEOUT_SECONDS":"60","CSU_API_KEY":"","CSU_MODEL":"","DEEPSEEK_API_KEY":"","DEEPSEEK_MODEL":""}
        cfg=src/".env.e05"
        cfg.write_text("\n".join(f"{k}={v}" for k,v in values.items())+"\n",encoding="utf-8")
        env={**base_env,**values,"RETAILOPS_REMAINING_CONFIG":str(cfg),"RETAILOPS_E05_SOURCE":str(src),"RETAILOPS_E05_PROJECT":project,"RETAILOPS_E05_COMMIT":commit}
        args=["docker","compose","-p",project,"--env-file",str(cfg),"-f","docker-compose.yml","-f","compose.deploy.yml"]
        try:
            if run(args+["up","-d","--build"],log,env,src)!=0:
                return {"status":"BLOCKED","reason":"独立 Compose 构建或启动失败",**info}
            deadline=time.monotonic()+180
            while True:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/api/stores",timeout=5) as response:
                        if response.status==200:
                            break
                except OSError:
                    pass
                if time.monotonic()>=deadline:
                    raise RuntimeError("独立部署未能提供业务接口")
                time.sleep(2)
            return {**pytest_stage("E05",env,out),**info}
        finally:
            run(args+["ps","-a"],log,env,src)
            run(args+["logs","--no-color","--tail","120","migrate","backend","frontend","mcp"],log,env,src)
            # 只移除本次临时项目容器和网络；保留独立数据卷供复核。
            run(args+["down"],log,env,src)


def main():
    out=ROOT/"tests/results/qa_4c_remaining"/(datetime.now().strftime("%Y%m%d_%H%M%S")+"_"+secrets.token_hex(2))
    out.mkdir(parents=True)
    env=os.environ.copy()
    env.pop("RETAILOPS_REMAINING_CONFIG",None)
    os.environ.pop("RETAILOPS_REMAINING_CONFIG",None)
    env.update(PYTHONUTF8="1",PYTHONIOENCODING="utf-8",RETAILOPS_UI_BASE_URL="http://127.0.0.1:5174",RETAILOPS_UI_EVIDENCE_DIR=str(out/"evidence"))
    print("QA.4C remaining results:",out,flush=True)
    summary={"E01":"已通过，不重复运行","previous_ui":"9 PASS，不重复运行"}
    # Firefox 安装是正式兼容性测试依赖，不作为额外测试用例。
    try:
        install=run([sys.executable,"-m","playwright","install","chromium","firefox"],out/"browser_install.txt",env)
        summary["browser_install_exit_code"]=install
    except Exception as e:
        summary["browser_install_error"]=str(e)
    for name in ("E02","E03"):
        try:
            summary[name]=pytest_stage(name,env,out)
        except Exception as e:
            summary[name]={"status":"BLOCKED","reason":str(e)}
            traceback.print_exc()
    try:
        ctx=new_context(long_name=True)
        # 仅本机保存合成验收账号，不纳入证据压缩包。
        (out/"E04_accounts_PRIVATE.json").write_text(json.dumps(ctx,ensure_ascii=False,indent=2),encoding="utf-8")
        shutil.copyfile(ROOT/"docs/qa/E04_验收记录.csv",out/"E04_验收记录.csv")
        summary["E04"]={"status":"NOT RUN","store_id":ctx["store"]["id"],"store_name":ctx["store"]["name"],"reason":"待实际同学独立执行并填记录"}
    except Exception as e:
        summary["E04"]={"status":"BLOCKED","reason":str(e)}
    try:
        summary["E05"]=isolated_deploy(out,env)
    except Exception as e:
        summary["E05"]={"status":"BLOCKED","reason":str(e)}
        with (out/"E05_deploy.txt").open("a",encoding="utf-8") as f:
            f.write(traceback.format_exc())
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
    # 汇总所有自动化结果；截图只在实际失败时生成，不包含账号上下文。
    report=out/"qa_4c_remaining_results.zip"
    with zipfile.ZipFile(report,"w",zipfile.ZIP_DEFLATED) as z:
        for p in out.rglob("*"):
            if p.is_file() and p!=report and p.name!="E04_accounts_PRIVATE.json":
                z.write(p,p.relative_to(out))
    print("Upload:",report,flush=True)
    print("E04 private accounts:",out/"E04_accounts_PRIVATE.json",flush=True)
    return 0 if all(summary.get(name,{}).get("status")=="PASS" for name in ("E02","E03","E05")) else 1


if __name__=="__main__":
    sys.exit(main())
