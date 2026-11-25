import os

import pytest
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait

from conftest import PASSWORD

pytestmark = [
    pytest.mark.browser,
    pytest.mark.skipif(os.getenv("RUN_SELENIUM") != "1", reason="Bật RUN_SELENIUM=1 để chạy trình duyệt."),
]


def test_reception_browser(app, server):
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1365,900")
    driver = webdriver.Chrome(options=options)
    wait = WebDriverWait(driver, 10)
    try:
        driver.get(server + "/login")
        driver.find_element(By.ID, "username").send_keys("reception")
        password = driver.find_element(By.ID, "password")
        password.send_keys(PASSWORD)
        eye = driver.find_element(By.CSS_SELECTOR, ".toggle-password")
        eye.click()
        assert password.get_attribute("type") == "text"
        eye.click()
        driver.find_element(By.CSS_SELECTOR, "form button.btn-primary").click()
        wait.until(lambda d: d.current_url == server + "/")
        driver.find_element(By.LINK_TEXT, "Tiếp nhận thiết bị").click()
        Select(driver.find_element(By.ID, "customer_id")).select_by_value(str(app.config["TEST_CUSTOMER_ID"]))
        driver.find_element(By.ID, "device").send_keys("Laptop Selenium")
        driver.find_element(By.ID, "condition").send_keys("Không lên nguồn")
        driver.find_element(By.CSS_SELECTOR, "main form button").click()
        wait.until(lambda d: d.find_element(By.TAG_NAME, "h1").text == "Laptop Selenium")
        assert "Tiếp nhận" in driver.find_element(By.CLASS_NAME, "status").text
        driver.get(server + "/accounts")
        assert "Không thể xử lý yêu cầu" in driver.find_element(By.TAG_NAME, "h1").text
        driver.set_window_size(390, 800)
        driver.find_element(By.ID, "menu").click()
        assert driver.find_element(By.ID, "menu").get_attribute("aria-expanded") == "true"
    finally:
        driver.quit()