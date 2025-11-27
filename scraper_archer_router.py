import os
import time
import json
import tempfile
import shutil
from datetime import datetime, timezone
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
import re
import atexit
from dotenv import load_dotenv
from pathlib import Path
import platform
import logging
from pathlib import Path

load_dotenv()

def _abs_from_project_root(p: str | None) -> str | None:
    """If p is relative, make it absolute relative to this script's directory."""
    if not p:
        return None
    p = _strip_quotes(p)
    if os.path.isabs(p):
        return p
    return str((Path(__file__).resolve().parent / p).resolve())


HEADLESS = os.getenv('HEADLESS', 'True').lower() == 'true'
ROUTER_URL = os.getenv('ROUTER_URL', 'http://192.168.1.1')
PASSWORD = os.getenv('ROUTER_PASSWORD')

BROWSER_BINARY_WIN = os.getenv('BROWSER_BINARY_WIN')
CHROMEDRIVER_PATH_WIN = os.getenv('CHROMEDRIVER_PATH_WIN')

BROWSER_BINARY_LINUX = os.getenv('BROWSER_BINARY_LINUX')
CHROMEDRIVER_PATH_LINUX = os.getenv('CHROMEDRIVER_PATH_LINUX')

BROWSER_BINARY = os.getenv('BROWSER_BINARY')           
CHROMEDRIVER_PATH = os.getenv('CHROMEDRIVER_PATH')      # generic fallback

STATE_FILE = os.getenv('STATE_FILE', '/data/client_state.json')
if not os.path.isabs(STATE_FILE):
    STATE_FILE = os.path.join('/data', STATE_FILE)
USE_USER_DATA_DIR = os.getenv('USE_USER_DATA_DIR', 'true').lower() == 'true'

# extra logging
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO').upper()
logger = logging.getLogger("archer_scraper")
logger.setLevel(getattr(logging, LOG_LEVEL, logging.INFO))
_handler = logging.StreamHandler()
_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logger.handlers.clear()
logger.addHandler(_handler)

# Detect OS and log it up front (helps Windows debugging)
OS_NAME = platform.system().lower()
IS_WINDOWS = OS_NAME == "windows"
IS_LINUX = OS_NAME == "linux"
IS_MAC = OS_NAME == "darwin"
logger.info("Detected OS: %s | HEADLESS=%s", OS_NAME, HEADLESS)

if not PASSWORD:
    logger.warning("ROUTER_PASSWORD is not set—login will likely fail.")

DEBUG_DIR = Path(os.getenv("DEBUG_DIR", "/data/debug"))
DEBUG_DIR.mkdir(parents=True, exist_ok=True)

logger.info("STATE_FILE: %s", STATE_FILE)
logger.info("DEBUG_DIR: %s", str(DEBUG_DIR))


def debug_dump(stage: str):
    """Dump page HTML + screenshot to debug directory for offline inspection."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = DEBUG_DIR / f"{ts}_{stage.replace(' ','_')}"
    try:
        html_path = f"{base}.html"
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        png_path = f"{base}.png"
        try:
            driver.save_screenshot(png_path)
        except Exception as _:
            pass
        print(f"📝 Debug dump saved: {html_path} (+ .png if possible)")
    except Exception as e:
        print(f"⚠️ Failed debug dump at stage '{stage}': {e}")

def js_click(el):
    """Click via JS as a fallback when normal .click() is intercepted."""
    driver.execute_script("arguments[0].click();", el)

def wait_css(css, timeout=15):
    return WebDriverWait(driver, timeout).until(EC.presence_of_element_located((By.CSS_SELECTOR, css)))

def wait_xpath(xpath, timeout=15):
    return WebDriverWait(driver, timeout).until(EC.presence_of_element_located((By.XPATH, xpath)))
    
def cleanup_old_debug_files(debug_dir: str, keep_cycles: int = 3):
    """
    Keeps only the last N scrape cycles worth of .html/.png debug files
    """
    debug_path = Path(debug_dir)
    if not debug_path.exists():
        return

    # Oldest ? newest
    files = sorted(debug_path.glob('*.*'), key=lambda f: f.stat().st_mtime)

    cycles = {}
    for f in files:
        prefix = f.name.split('_', 1)[0]
        cycles.setdefault(prefix, []).append(f)

    if len(cycles) > keep_cycles:
        to_delete = list(cycles.keys())[:-keep_cycles]
        for prefix in to_delete:
            for f in cycles[prefix]:
                try:
                    f.unlink()
                except Exception as e:
                    print(f"?? could not delete {f}: {e}")

    print(f"?? Debug cleanup complete. Kept {min(len(cycles), keep_cycles)} latest cycles.")

# ===============================
# TEMP PROFILE
# ===============================

PROFILE_DIR = tempfile.mkdtemp(prefix="router_profile_")
print("🟣 Using temporary user profile:", PROFILE_DIR)

def cleanup():
    print(f"🧹 Cleaning up temporary Chrome profile at {PROFILE_DIR}")
    shutil.rmtree(PROFILE_DIR, ignore_errors=True)

atexit.register(cleanup)

# ===============================
# SELENIUM CONFIG
# ===============================

def _strip_quotes(p):
    if not p:
        return p
    p = p.strip()
    if (p.startswith('"') and p.endswith('"')) or (p.startswith("'") and p.endswith("'")):
        return p[1:-1]
    return p

def _is_file(p):
    return bool(p) and os.path.isfile(p)

def resolve_paths_per_os():
    """Resolve browser binary and chromedriver path based on the detected OS."""
    if IS_WINDOWS:
        browser_candidates = [_abs_from_project_root(BROWSER_BINARY_WIN), _abs_from_project_root(BROWSER_BINARY)]
        driver_candidates  = [_abs_from_project_root(CHROMEDRIVER_PATH_WIN), _abs_from_project_root(CHROMEDRIVER_PATH)]
    elif IS_LINUX:
        browser_candidates = [_abs_from_project_root(BROWSER_BINARY_LINUX), _abs_from_project_root(BROWSER_BINARY)]
        driver_candidates  = [_abs_from_project_root(CHROMEDRIVER_PATH_LINUX), _abs_from_project_root(CHROMEDRIVER_PATH)]
    else:
        browser_candidates = [_abs_from_project_root(BROWSER_BINARY)]
        driver_candidates  = [_abs_from_project_root(CHROMEDRIVER_PATH)]

    chosen_browser = next((b for b in browser_candidates if _is_file(b)), None)
    for b in browser_candidates:
        if b and not _is_file(b):
            logger.warning("BROWSER_BINARY candidate not found: %s", b)

    chosen_driver = next((d for d in driver_candidates if _is_file(d)), None)
    for d in driver_candidates:
        if d and not _is_file(d):
            logger.warning("CHROMEDRIVER_PATH candidate not found: %s", d)

    logger.info("Resolved browser binary: %s", chosen_browser or "(auto)")
    logger.info("Resolved chromedriver: %s", chosen_driver or "(Selenium Manager auto)")
    return chosen_browser, chosen_driver

chrome_options = Options()
browser_binary_path, chromedriver_path = resolve_paths_per_os()
if browser_binary_path:
    chrome_options.binary_location = browser_binary_path
    logger.info("Using custom browser binary: %s", browser_binary_path)

if USE_USER_DATA_DIR and not HEADLESS:
    chrome_options.add_argument(f"--user-data-dir={PROFILE_DIR}")
    logger.info("Using user-data-dir profile: %s", PROFILE_DIR)
else:
    logger.info("Not using user-data-dir (USE_USER_DATA_DIR=%s, HEADLESS=%s)", USE_USER_DATA_DIR, HEADLESS)

if HEADLESS:
    print("?? Running in headless mode")
    chrome_options.add_argument("--headless=new")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--window-size=1920,1080")
else:
    print("?? Running with visible browser (GUI mode)")

chrome_options.add_argument("--no-first-run")
chrome_options.add_argument("--no-default-browser-check")
chrome_options.add_argument("--disable-features=Translate,BackForwardCache,MediaRouter,AutofillServerCommunication,OptimizationHints")
chrome_options.add_argument("--disable-blink-features=AutomationControlled")
chrome_options.add_argument("--remote-debugging-port=0")

try:
    if chromedriver_path:
        driver = webdriver.Chrome(service=Service(chromedriver_path), options=chrome_options)
    else:
        driver = webdriver.Chrome(options=chrome_options)
except Exception as e:
    logger.error("Failed to initialize Chrome driver: %s", e)
    raise


def now():
    return int(time.time()), datetime.now(timezone.utc).isoformat()

def parse_uptime(text):
    """Parses uptime like '5 Days 16 hours 28 minutes' into seconds"""
    days = int(re.search(r'(\d+)\s+Days?', text).group(1)) if "Day" in text else 0
    hours = int(re.search(r'(\d+)\s+hours?', text).group(1)) if "hour" in text else 0
    minutes = int(re.search(r'(\d+)\s+minutes?', text).group(1)) if "minute" in text else 0
    return days * 86400 + hours * 3600 + minutes * 60

# =========
# LOGIN 
# =========

def login():
    print("🔄 Loading login page...")
    driver.get(ROUTER_URL)
    debug_dump("after_login_page_load")
    time.sleep(5)  
    try:
        # immediate selectors
        pwd_field = driver.find_element(By.CSS_SELECTOR, "input[type='password']")
        login_button = driver.find_element(By.ID, "local-login-button")
        print("✅ Found password field and login button")
        pwd_field.send_keys(PASSWORD)
        login_button.click()
        print("🔐 Password submitted")
        time.sleep(10)  

        # Handle conflict dialog
        try:
            conflict_btn = driver.find_element(By.ID, "user-conflict-prompt-btn-ok")
            conflict_btn.click()
            print("⚠️ Conflict detected and resolved by clicking 'LOG IN'")
            time.sleep(5)  
        except:
            print("✅ No conflict detected")

        time.sleep(15)  

    except Exception as e:
        print(f"❌ Login failed: {e}")
        driver.quit()
        exit(1)

# ===============================
# SCRAPE 
# ===============================

def scrape_clients():
    print("🔄 Navigating to clients section...")
    clients = {}
    try:
        clients_button = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((By.ID, "map-clients")))
        clients_button.click()
        print("🟣 Clicked on 'Clients' button")
        time.sleep(20)
        debug_dump("after_clients_click_before_wait")
        WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.ID, "connected-clients-grid")))
    except Exception as e:
        print(f"❌ Failed during clients page load: {e}")
        return clients

    soup = BeautifulSoup(driver.page_source, "html.parser")
    rows = soup.select("tr.grid-content-tr")

    for row in rows:
        mac_tag = row.find("div", class_="mac")
        if not mac_tag:
            continue
        mac = mac_tag.text.strip()
        device_name_tag = row.find("div", class_="name")
        ip_tag = row.find("div", class_="ip")
        device_name = device_name_tag.text.strip() if device_name_tag else "Unknown"
        ip = ip_tag.text.strip() if ip_tag else "Unknown"
        clients[mac] = {
            "name": device_name,
            "ip": ip,
            "connected": True
        }

    print(f"✅ Found {len(clients)} clients")
    return clients

# ===============================
# SCRAPE EXTRA METRICS
# ===============================

def scrape_status_info():
    print("🟣 Clicking 'Advanced' and collecting Online Duration...")
    advanced_btn = driver.find_element(By.CSS_SELECTOR, "li[navi-value='advanced'] > a")
    debug_dump("before_advanced_click")
    advanced_btn.click()
    debug_dump("after_advanced_click")
    time.sleep(3) 

    soup = BeautifulSoup(driver.page_source, "html.parser")
    duration_tag = soup.find("div", {"data-bind": "{wanStatus.wanIpv4Uptime}"})
    if duration_tag:
        uptime_str = duration_tag.find("span", class_="text-wrap-display").text.strip()
        uptime_seconds = parse_uptime(uptime_str)
        print(f"✅ Online Duration: {uptime_str} ({uptime_seconds} seconds)")
    else:
        uptime_str = "Unknown"
        uptime_seconds = 0
        print("❌ Failed to get Online Duration")
    return uptime_seconds, uptime_str

def scrape_port_forwarding_status():
    print("🟣 Checking Port Forwarding status for PiVPN rule...")
    try:
        debug_dump("before_nat_menu")
        nat_btn = driver.find_element(By.XPATH, "//span[text()='NAT Forwarding']/..")
        nat_btn.click()
        time.sleep(2) 
        debug_dump("after_nat_menu")
        pf_btn = driver.find_element(By.XPATH, "//span[text()='Port Forwarding']/..")
        pf_btn.click()
        time.sleep(5)
        debug_dump("after_port_forwarding_menu")

        soup = BeautifulSoup(driver.page_source, "html.parser")
        rule_row = soup.find("tr", id=lambda x: x and "port-forwarding" in x)
        if rule_row and "PiVPN" in rule_row.text:
            enabled = bool(rule_row.find("label", class_="switch-label checked"))
            print(f"✅ PiVPN Port Forwarding rule is {'ENABLED' if enabled else 'DISABLED'}")
            return int(enabled)
        else:
            print("⚠️ PiVPN rule not found")
            return 0
    except Exception as e:
        print(f"❌ Failed to check port forwarding: {e}")
        return 0

# ===============================
# LOGOUT
# ===============================

def logout():
    print("🔄 Logging out...")
    try:
        logout_button = driver.find_element(By.CSS_SELECTOR, "a[title='Log Out']")
        logout_button.click()
        print("✅ Logout button clicked")
        time.sleep(5)
    except Exception as e:
        print(f"⚠️ Failed to logout properly: {e}")

# ===============================
# STATE HANDLING
# ===============================

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    return {}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

# ===============================
# MAIN
# ===============================

def main():
    login()
    state = load_state()
    scraped = scrape_clients()
    uptime_sec, uptime_str = scrape_status_info()
    pf_status = scrape_port_forwarding_status()
    now_unix, now_iso = now()

    state["_router_status"] = {
        "uptime_seconds": uptime_sec,
        "uptime_human": uptime_str,
        "pivpn_port_forwarding": pf_status,
        "last_updated": now_iso
    }

    for mac, client in state.items():
        if not mac.startswith("_"):
            client["connected"] = False

    for mac, data in scraped.items():
        if mac not in state:
            state[mac] = {"connected_since": now_unix, "connected_since_iso": now_iso}
        state[mac].update({
            "name": data["name"],
            "ip": data["ip"],
            "connected": True,
            "last_seen": now_unix,
            "last_seen_iso": now_iso
        })

    save_state(state)
    logout()
    driver.quit()
    
    # only the last 3 debug cycles
    keep_cycles = int(os.getenv("KEEP_DEBUG_CYCLES", "3"))
    cleanup_old_debug_files(str(DEBUG_DIR), keep_cycles=keep_cycles)

if __name__ == "__main__":
    main()
