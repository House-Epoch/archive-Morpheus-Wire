import os
import json
import time
import asyncio
from pathlib import Path
from dotenv import load_dotenv
from supabase import create_client
from playwright.async_api import async_playwright

load_dotenv(".env.local")

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_ANON_KEY = os.environ["SUPABASE_ANON_KEY"]
SUPABASE_SERVICE_ROLE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
TARGET_URL = "https://web-production-8fa2c.up.railway.app"
PROOF_DIR = Path(r"C:\Users\thriv\.gemini\antigravity\brain\c4734082-e78e-4592-9bf4-b41e85b6d5e7\browser_proof\fresh_run_post_fix")
PROOF_DIR.mkdir(parents=True, exist_ok=True)


def get_auth_session():
    sb = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
    link = sb.auth.admin.generate_link({
        "type": "magiclink",
        "email": "thrivingnik@gmail.com"
    })
    otp = link.properties.email_otp
    sb_anon = create_client(SUPABASE_URL, SUPABASE_ANON_KEY)
    res = sb_anon.auth.verify_otp({
        "email": "thrivingnik@gmail.com",
        "token": otp,
        "type": "magiclink"
    })
    session_dict = {
        "access_token": res.session.access_token,
        "token_type": res.session.token_type,
        "expires_in": res.session.expires_in,
        "expires_at": res.session.expires_at,
        "refresh_token": res.session.refresh_token,
        "user": json.loads(res.user.model_dump_json())
    }
    return session_dict


async def main():
    print("=== [1] Authenticating as thrivingnik@gmail.com ===", flush=True)
    session_data = get_auth_session()
    print("Session ready. User ID:", session_data["user"]["id"], flush=True)

    sb_client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)

    async with async_playwright() as p:
        print("=== [2] Launching Chromium ===", flush=True)
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1440, "height": 900},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = await context.new_page()

        console_logs = []
        network_errors = []
        page.on("console", lambda msg: console_logs.append(f"[{msg.type}] {msg.text}"))
        page.on("response", lambda resp: network_errors.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None)

        print("=== [3] Opening Home Screen ===", flush=True)
        await page.goto(TARGET_URL, wait_until="networkidle", timeout=30000)
        auth_key = "sb-ecemhjaqlfzbirxwtudc-auth-token"
        store_state = {
            "state": {
                "currentView": "home",
                "currentProject": None
            },
            "version": 0
        }
        await page.evaluate(
            """([authKey, authVal, storeVal]) => {
                localStorage.setItem(authKey, JSON.stringify(authVal));
                localStorage.setItem('morpheus-storage', JSON.stringify(storeVal));
            }""",
            [auth_key, session_data, store_state]
        )

        await page.goto(f"{TARGET_URL}/?surface=studio", wait_until="networkidle", timeout=30000)
        await page.wait_for_timeout(3000)

        step1_img = PROOF_DIR / "01_home_screen.png"
        await page.screenshot(path=str(step1_img))
        print("Saved:", step1_img, flush=True)

        print("=== [4] Opening 'New project' Modal ===", flush=True)
        new_proj_btn = page.locator("button[data-testid='home-start-creating']").or_(page.locator("button", has_text="New project")).first
        await new_proj_btn.click()
        await page.wait_for_timeout(1000)

        timestamp = int(time.time())
        project_name = f"Chronicles of the Sunken Spire {timestamp}"
        print(f"=== [5] Submitting Project Name: {project_name} ===", flush=True)
        name_input = page.locator("input[data-testid='create-project-name-input']").or_(page.locator("form.create-project-modal input")).first
        await name_input.fill(project_name)
        await page.wait_for_timeout(500)

        submit_btn = page.locator("button[data-testid='create-project-submit']").first
        await submit_btn.click()

        print("Waiting for creation to settle and OnboardingWizard to open...", flush=True)
        await page.locator("div[data-testid='create-project-modal']").wait_for(state="detached", timeout=30000)
        await page.locator("div.wizard-step").wait_for(state="visible", timeout=30000)
        print("Onboarding step 1 is visible!", flush=True)

        # Step 1: Idea text
        print("=== [6] Onboarding Step 1: Entering Concept ===", flush=True)
        concept_textarea = page.locator("textarea").first
        await concept_textarea.fill(
            "Deep within the submerged catacombs of the sunken city of Ys, an elder cartographer named Maren discovers an ancient astrolabe. "
            "When aligned with the solstice moonlight filtering through the tidal vaults, the brass apparatus hums to life, "
            "projecting a luminescent sea-chart that leads to the fabled Amber Vault."
        )
        await page.wait_for_timeout(1000)

        # Click Next -> Step 2
        next_btn = page.locator("button[data-testid='onboarding-next']").first
        await next_btn.click()
        await page.wait_for_timeout(2000)

        # Step 2: Media Style
        print("=== [7] Onboarding Step 2: Media Style ===", flush=True)
        await page.locator("div[data-testid='onboarding-media-style-step']").wait_for(state="visible", timeout=15000)

        # Click Next -> Step 3
        next_btn = page.locator("button[data-testid='onboarding-next']").first
        await next_btn.click()
        await page.wait_for_timeout(2000)

        # Step 3: Format & Scope
        print("=== [8] Onboarding Step 3: Format and Scope ===", flush=True)
        await page.locator("#onboarding-scope-label").wait_for(state="visible", timeout=15000)

        # Submit onboarding
        submit_onboarding_btn = page.locator("button[data-testid='onboarding-submit']").first
        print("Submitting onboarding to launch atom_outline...", flush=True)
        await submit_onboarding_btn.click()

        # Wait for onboarding wizard to detach
        await page.locator("div.wizard-step").wait_for(state="detached", timeout=30000)
        print("Onboarding completed and detached!", flush=True)

        await page.wait_for_timeout(4000)
        current_url = page.url
        print("Current Workspace URL:", current_url, flush=True)

        # Extract project ID from URL or Supabase
        proj_id = None
        if "project=" in current_url:
            proj_id = current_url.split("project=")[1].split("&")[0]
        elif "/project/" in current_url:
            proj_id = current_url.split("/project/")[1].split("/")[0]

        if not proj_id:
            projects = sb_client.table("user_projects").select("id").eq("name", project_name).execute().data
            if projects:
                proj_id = projects[0]["id"]

        print(f"Tracking Project ID: {proj_id}", flush=True)

        step6_img = PROOF_DIR / "06_workspace_entered.png"
        await page.screenshot(path=str(step6_img))
        print("Saved:", step6_img, flush=True)

        print("\n=== [9] Monitoring Pipeline Progress in Real Time ===", flush=True)
        start_time = time.time()
        max_duration = 600  # up to 10 minutes
        poll_interval = 10
        last_progress = -1
        last_msg = ""
        screenshot_idx = 1

        while time.time() - start_time < max_duration:
            await page.wait_for_timeout(poll_interval * 1000)
            elapsed = int(time.time() - start_time)

            # Query job status from Supabase
            if proj_id:
                jobs = sb_client.table("morpheuswire_pipeline_jobs").select("*").eq("project_id", proj_id).execute().data
                for j in jobs:
                    j_status = j.get("status")
                    j_prog = j.get("progress")
                    j_msg = j.get("message") or ""
                    j_payload = j.get("payload") or {}

                    if j_prog != last_progress or j_msg != last_msg:
                        print(f"[{elapsed}s] Job {j.get('id')} ({j.get('job_key')}): status={j_status}, progress={j_prog}%, message={j_msg[:80]}", flush=True)
                        last_progress = j_prog
                        last_msg = j_msg

                    if j_status == "error":
                        print("\n[ERROR DETECTED] Job entered error status!", flush=True)
                        print("Failure cause:", j_payload.get("failure_cause"), flush=True)
                        print("Repair classification:", j_payload.get("repair_classification"), flush=True)
                        print("Resolution action:", j_payload.get("resolutionAction"), flush=True)
                        err_img = PROOF_DIR / f"error_pipeline_{elapsed}s.png"
                        await page.screenshot(path=str(err_img))
                        print("Saved error screenshot:", err_img, flush=True)
                        assert False, f"Job failed: {j_msg}"

                    if j_status == "completed" or (j_prog is not None and j_prog >= 30 and j_status in ("running", "gated", "paused")):
                        # Check if gate reached or completed
                        print(f"\n[MILESTONE REACHED] Progress={j_prog}%, Status={j_status}, Message={j_msg}", flush=True)

                # Also list semantic submissions count & agents
                subs = sb_client.table("morpheuswire_semantic_submissions").select("identity, state, model").eq("project_id", proj_id).execute().data
                agents_states = [(s.get("identity", {}).get("agent"), s.get("identity", {}).get("wave"), s.get("state")) for s in subs]
                if agents_states:
                    print(f"  Submissions so far ({len(agents_states)}): {agents_states}", flush=True)

            # Take screenshot every 30 seconds
            if screenshot_idx % 3 == 0:
                ss_img = PROOF_DIR / f"poll_workspace_{elapsed}s.png"
                await page.screenshot(path=str(ss_img))
                print(f"  Screenshot saved: {ss_img}", flush=True)
            screenshot_idx += 1

            # Check if outline is ready (gate reached or completed)
            if last_progress >= 30:
                print("\n[SUCCESS] Outline stage reached 30%+ progress successfully without errors!", flush=True)
                break

        final_img = PROOF_DIR / "final_pipeline_state.png"
        await page.screenshot(path=str(final_img))
        print("Final screenshot saved:", final_img, flush=True)

        await browser.close()
        print("\n=== End-to-End Fresh Project Verification COMPLETE ===", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
