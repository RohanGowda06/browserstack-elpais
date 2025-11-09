# test_bs.py
import os
from selenium.webdriver import Remote
from selenium.webdriver.chrome.options import Options

user = os.environ.get("BROWSERSTACK_USER")
key  = os.environ.get("BROWSERSTACK_KEY")
if not user or not key:
    raise SystemExit("Set BROWSERSTACK_USER and BROWSERSTACK_KEY env vars")

opts = Options()
opts.set_capability("browserName", "Chrome")
opts.set_capability("browserVersion", "120.0")
opts.set_capability("bstack:options", {
    "userName": user,
    "accessKey": key,
    "os": "Windows",
    "osVersion": "10",
    "sessionName": "tiny-test"
})

hub = "https://hub-cloud.browserstack.com/wd/hub"
print("Connecting to:", hub)
try:
    driver = Remote(command_executor=hub, options=opts)
    print("Session id:", driver.session_id)
    driver.quit()
    print("OK - created session and quit")
except Exception as e:
    print("ERROR:", e)
