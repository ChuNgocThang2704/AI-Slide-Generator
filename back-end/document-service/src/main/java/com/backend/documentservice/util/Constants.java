package com.backend.documentservice.util;

public class Constants {

    public interface PROJECT_STATUS {
        int CREATE = 0;
        int DONE = 1;
        int FAILED = 2;
    }

    public interface TASK_TYPE {
        int EXTRACT_TEXT = 0;
        int GEN_IMAGE = 1;
    }

    public interface TASK_STATUS {
        int PENDING = 0;
        int PROCESSING = 1;
        int SUCCESS = 2;
        int FAILED = 3;
    }

    public interface EXPORT_TYPE {
        int PPTX = 0;
        int PDF = 1;
    }

    public interface DOCUMENT_TYPE {
        int PDF = 0;
        int DOCX = 1;
        int TEXT_PROMPT = 2;
    }

    public interface USER_ROLES {
        String USER_FREE = "USER_FREE";
        String USER_PRO = "USER_PRO";
        String USER_ULTRA = "USER_ULTRA";
    }

    /** Deck limits kept by subscription-service (package_features). */
    public interface QUOTA_KEY {
        String DECKS_PER_DAY = "MAX_SLIDES_PER_DAY";
        String DECKS_TOTAL = "MAX_SLIDES_TOTAL";
    }
}
