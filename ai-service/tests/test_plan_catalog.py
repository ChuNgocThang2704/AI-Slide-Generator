"""Hạn mức theo gói đọc từ subscription-service, có số dự phòng trong config."""
import services.source.plan_catalog as catalog
import services.source.plan_limits as limits

PACKAGES = [
    {"code": "FREE", "billingCycle": 0, "features": [
        {"featureKey": "MAX_SLIDES_PER_DECK", "featureValue": 8},
        {"featureKey": "MAX_CHARS_PER_DECK", "featureValue": 5000},
        {"featureKey": "MAX_IMAGES_PER_SLIDE", "featureValue": 3},
        {"featureKey": "MAX_SLIDES_TOTAL", "featureValue": 5},
    ]},
    {"code": "PRO", "billingCycle": 1, "features": [{"featureKey": "MAX_SLIDES_PER_DECK", "featureValue": 99}]},
    {"code": "PRO", "billingCycle": 0, "features": [{"featureKey": "MAX_SLIDES_PER_DECK", "featureValue": 25}]},
    {"code": "ULTRA", "billingCycle": 0, "features": [{"featureKey": "MAX_SLIDES_PER_DECK", "featureValue": 0}]},
]


def test_packages_become_limits_per_plan_with_the_monthly_package_winning():
    plans = catalog.plans_from_packages(PACKAGES)
    assert plans["free"] == {"max_slides": 8, "max_chars": 5000, "max_images": 3}
    assert plans["pro"] == {"max_slides": 25}
    assert plans["ultra"] == {}  # 0 is not a usable limit


def test_limits_come_from_the_catalog_and_fall_back_to_config(monkeypatch):
    catalog.reset_cache()
    monkeypatch.setattr(catalog, "SUBSCRIPTION_SERVICE_URL", "http://subscription-service")
    monkeypatch.setattr(catalog, "_fetch_packages", lambda: PACKAGES)
    monkeypatch.setattr(catalog, "_plans", lambda fetch=None, now=None: catalog.plans_from_packages(PACKAGES))
    try:
        assert limits.plan_slide_maximum("free") == 8
        assert limits.plan_slide_maximum("pro") == 25
        assert limits.plan_slide_maximum("ultra") == 50  # missing in the catalog: config value
        assert limits.resolve_plan_image_limit("free", 20) == 3
    finally:
        catalog.reset_cache()


def test_a_failed_read_keeps_the_last_limits_and_waits_before_trying_again():
    catalog.reset_cache()
    calls = []

    def ok():
        calls.append("ok")
        return PACKAGES

    def down():
        calls.append("down")
        raise ConnectionError("subscription-service is down")

    try:
        assert catalog._plans(ok, now=0.0)["free"]["max_slides"] == 8
        assert catalog._plans(down, now=1.0)["free"]["max_slides"] == 8  # still fresh: no call
        assert catalog._plans(down, now=catalog.PLAN_LIMITS_TTL_SECONDS + 1)["free"]["max_slides"] == 8
        assert catalog._plans(down, now=catalog.PLAN_LIMITS_TTL_SECONDS + 10)["free"]["max_slides"] == 8
        assert calls == ["ok", "down"]  # after a failure the next try waits a minute
    finally:
        catalog.reset_cache()


def test_without_an_address_only_config_values_are_used():
    catalog.reset_cache()
    assert catalog.plan_limit("free", "max_slides", 10) == 10
