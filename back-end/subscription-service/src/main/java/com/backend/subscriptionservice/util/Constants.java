package com.backend.subscriptionservice.util;

public class Constants {

    public interface SUBSCRIPTION_ACTION {
        int REGISTER = 0;
        int UPGRADE = 1;
        int DOWNGRADE = 2;
        int CANCEL = 3;
        int EXTEND = 4;
    }

    public interface BILLING_CYCLE {
        int MONTHLY = 0;
        int YEARLY = 1;
    }

    public interface SUBSCRIPTION_STATUS {
        int PENDING_PAYMENT = 0;
        int ACTIVE = 1;
        int EXPIRED = 2;
        int CANCELED = 3;
    }

    public interface FEATURE_KEY {
        String MAX_SLIDES_PER_DAY = "MAX_SLIDES_PER_DAY";
        // No DAY or MONTH in the name, so the usage never resets: a number of decks for the whole account.
        String MAX_SLIDES_TOTAL = "MAX_SLIDES_TOTAL";
        String MAX_IMAGES_PER_SLIDE = "MAX_IMAGES_PER_SLIDE";
        // Caps on one deck, read by ai-service (GET /packages); not usage counters.
        String MAX_SLIDES_PER_DECK = "MAX_SLIDES_PER_DECK";
        String MAX_CHARS_PER_DECK = "MAX_CHARS_PER_DECK";
        // 1 = the plan may upload its own PowerPoint template (Ultra), 0 = not included; checked by template-service.
        String ALLOW_CUSTOM_TEMPLATE = "ALLOW_CUSTOM_TEMPLATE";
        String MAX_REVISIONS_PER_DAY = "MAX_REVISIONS_PER_DAY";
    }

    public interface PACKAGE_CODE {
        String FREE = "FREE";
        String PRO = "PRO";
        String ULTRA = "ULTRA";
    }

    public interface PAYMENT_PROVIDER {
        String STRIPE = "STRIPE";
        String PAYOS = "PAYOS";
    }

    public interface PAYMENT_STATUS {
        String PENDING = "PENDING";
        String SUCCESS = "SUCCESS";
        String CANCELLED = "CANCELLED";
        String FAILED = "FAILED";
        String EXPIRED = "EXPIRED";
    }
}
