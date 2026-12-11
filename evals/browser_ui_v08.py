"""Optional real Chromium UI smoke; synthetic data only, no cloud LLM."""

import argparse, json, os, socket, subprocess, sys, tempfile, time
from pathlib import Path
import httpx
from storage.database import Database
from tests.test_statistics_workspace import cohort
from tests.test_project import parameters


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main(binary, output):
    from playwright.sync_api import sync_playwright

    root = Path(__file__).resolve().parents[1]
    out = Path(output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sfc-ui-v08-") as temp:
        port, ui_port = free_port(), free_port()
        url = f"http://127.0.0.1:{port}"
        env = dict(
            os.environ,
            SFC_DATA_DIR=temp,
            SFC_API_URL=url,
            STREAMLIT_BROWSER_GATHER_USAGE_STATS="false",
        )
        procs = []
        with (Path(temp) / "services.log").open("w") as log:
            try:
                for command in [
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "api.main:create_app",
                        "--factory",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(port),
                    ],
                    [
                        sys.executable,
                        "-m",
                        "streamlit",
                        "run",
                        "app.py",
                        "--server.address",
                        "127.0.0.1",
                        "--server.port",
                        str(ui_port),
                        "--server.headless",
                        "true",
                    ],
                ]:
                    procs.append(
                        subprocess.Popen(
                            command,
                            cwd=root,
                            env=env,
                            stdout=log,
                            stderr=subprocess.STDOUT,
                        )
                    )
                for _ in range(150):
                    try:
                        if (
                            httpx.get(
                                url + "/health", timeout=0.5, trust_env=False
                            ).is_success
                            and httpx.get(
                                f"http://127.0.0.1:{ui_port}/_stcore/health",
                                timeout=0.5,
                                trust_env=False,
                            ).is_success
                        ):
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    raise RuntimeError("services not ready")
                user = Database(temp).issue_user("synthetic_browser_only")
                with httpx.Client(
                    base_url=url,
                    headers={"Authorization": "Bearer " + user["token"]},
                    timeout=60,
                    trust_env=False,
                ) as c:

                    def post(path, data=None):
                        r = c.post(path, json=data)
                        r.raise_for_status()
                        return r.json()

                    def worker():
                        subprocess.run(
                            [
                                sys.executable,
                                "-m",
                                "workers.runner",
                                "--once",
                                "--data-dir",
                                temp,
                            ],
                            cwd=root,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            check=True,
                        )

                    pid = post("/projects", dict(name="SFC 示例研究"))["id"]
                    base = "/projects/" + pid
                    dataset = cohort()
                    dataset["name"] = "合成 SC–FC 队列"
                    d = post(base + "/datasets", dataset)
                    post(base + "/datasets/" + d["id"] + "/inspect")
                    worker()
                    plan = post(
                        base + "/plans",
                        dict(
                            dataset_id=d["id"],
                            expected_dataset_hash=d["dataset_hash"],
                            models=["statistical"],
                            parameters=parameters(),
                        ),
                    )
                    post(
                        base + "/plans/" + plan["id"] + "/confirm",
                        dict(expected_plan_hash=plan["plan_hash"]),
                    )
                    r = c.post(
                        base + "/runs",
                        headers={"Idempotency-Key": "browser-demo"},
                        json=dict(
                            plan_id=plan["id"], expected_plan_hash=plan["plan_hash"]
                        ),
                    )
                    r.raise_for_status()
                    worker()
                    with sync_playwright() as p:
                        browser = p.chromium.launch(
                            executable_path=binary,
                            headless=True,
                            args=["--no-sandbox", "--disable-dev-shm-usage"],
                        )
                        page = browser.new_page(
                            viewport=dict(width=1440, height=1150),
                            device_scale_factor=1,
                        )
                        page.goto(f"http://127.0.0.1:{ui_port}")
                        page.get_by_label("Bearer Token", exact=True).fill(
                            user["token"]
                        )
                        page.get_by_label("Bearer Token", exact=True).press("Enter")
                        page.locator(".sfc-section").filter(
                            has_text="数据与模型"
                        ).wait_for(timeout=30000)
                        page.locator('[data-testid="stChatInput"] textarea').fill(
                            "统计模型全脑做描述性统计"
                        )
                        page.locator('[data-testid="stChatInput"] textarea').press(
                            "Enter"
                        )
                        page.get_by_text("统计工具结果", exact=True).wait_for(
                            timeout=30000
                        )
                        assert (
                            page.get_by_text("添加论文或方法文档", exact=True).count()
                            == 0
                        )
                        assert page.locator('[data-testid="stException"]').count() == 0
                        page.screenshot(
                            path=str(out / "SFC_Agent_v0_8_Workbench.png"),
                            full_page=True,
                        )
                        page.get_by_text("设置", exact=True).click()
                        page.get_by_text("知识库", exact=True).click()
                        page.get_by_text("添加论文或方法文档", exact=True).wait_for()
                        page.locator('input[type="file"]').first.set_input_files(
                            dict(
                                name="SFC_method_example.md",
                                mimeType="text/markdown",
                                buffer="# SFC 软件验收资料\nSpearman compares ranked structural and functional connectivity profiles. This synthetic note is not a scientific paper.".encode(),
                            )
                        )
                        page.get_by_text(
                            "已入库 · SFC_method_example.md", exact=True
                        ).wait_for(timeout=45000)
                        summary = c.get(base + "/knowledge").json()
                        assert (
                            summary["local_chunks"] > 0 and summary["wiki_drafts"] > 0
                        )
                        assert summary["documents"][0]["status"] == "ready"
                        page.locator('[data-testid="stMain"]').evaluate(
                            "el=>el.scrollTop=0"
                        )
                        page.screenshot(
                            path=str(out / "SFC_Agent_v0_8_Knowledge.png"),
                            full_page=True,
                        )
                        page.get_by_text("工作台", exact=True).click()
                        page.set_viewport_size(dict(width=390, height=844))
                        collapse = page.locator(
                            '[data-testid="stSidebarCollapseButton"] button'
                        )
                        if collapse.count() and collapse.is_visible():
                            collapse.click()
                        page.locator(".sfc-section").filter(
                            has_text="数据与模型"
                        ).wait_for()
                        page.screenshot(
                            path=str(out / "SFC_Agent_v0_8_Mobile.png"), full_page=True
                        )
                        assert page.evaluate(
                            "document.documentElement.scrollWidth <= window.innerWidth + 2"
                        )
                        assert page.locator('[data-testid="stException"]').count() == 0
                        browser.close()
                    report = dict(
                        version="0.8.0",
                        scope="actual_local_Chromium_synthetic_data_not_real_Qwen",
                        desktop=True,
                        mobile_width=390,
                        no_page_horizontal_overflow=True,
                        chat_statistics=True,
                        knowledge_only_in_settings=True,
                        actual_file_upload_auto_index=True,
                        wiki_created=True,
                        external_llm_calls=0,
                    )
                    (root / "evals/v0_8_browser_smoke.json").write_text(
                        json.dumps(report, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    print(json.dumps(report, ensure_ascii=False, indent=2))
            except Exception:
                if "page" in locals() and not page.is_closed():
                    try:
                        page.screenshot(
                            path="/tmp/sfc_v08_ui_error.png", full_page=True
                        )
                    except Exception:
                        pass
                print((Path(temp) / "services.log").read_text()[-3000:])
                raise
            finally:
                for proc in procs:
                    proc.terminate()
                for proc in procs:
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser-path", default=os.getenv("SFC_BROWSER_PATH"))
    parser.add_argument("--output", default="demo_output/ui_preview")
    a = parser.parse_args()
    if not a.browser_path:
        parser.error("use --browser-path to an installed Chromium or Chrome binary")
    main(a.browser_path, a.output)
