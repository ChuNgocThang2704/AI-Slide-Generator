package com.backend.documentservice.service;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;

class ProjectNameGeneratorTest {

    @Test
    void stripsMarkdownFromPromptBeforeBuildingName() {
        assertEquals(
                "Hướng dẫn IELTS Speaking",
                ProjectNameGenerator.buildConciseProjectName(
                        "Hãy tạo *một bài trình chiếu khoảng 15 slide* với chủ đề: Hướng dẫn IELTS Speaking",
                        null
                )
        );
    }

    @Test
    void removesRoleInstructionFromVietnamesePrompt() {
        assertEquals(
                "Tổng quan IELTS",
                ProjectNameGenerator.buildConciseProjectName(
                        "Tổng quan IELTS. Bạn là chuyên gia luyện thi, hãy tạo nội dung chi tiết.",
                        null
                )
        );
    }

    @Test
    void removesLeadingRoleSentenceBeforeExtractingTopic() {
        assertEquals(
                "IELTS Speaking",
                ProjectNameGenerator.buildConciseProjectName(
                        "Bạn là chuyên gia luyện thi IELTS và thiết kế bài giảng. Hãy tạo 15 slide về IELTS Speaking.",
                        null
                )
        );
    }

    @Test
    void removesSlideCommandAndLanguageMetadata() {
        assertEquals(
                "Ứng dụng AI trong giáo dục",
                ProjectNameGenerator.buildConciseProjectName(
                        "Tạo đúng 10 slide bằng tiếng Việt về Ứng dụng AI trong giáo dục. Yêu cầu: có ví dụ.",
                        null
                )
        );
    }

    @Test
    void usesCleanFileNameWhenPromptIsMissing() {
        assertEquals(
                "Thinkpython2 copy",
                ProjectNameGenerator.buildConciseProjectName(null, "thinkpython2_copy.pdf")
        );
    }
}
