package com.backend.documentservice.service;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.*;

/** Đặt tên gợi ý cho bài trình chiếu từ yêu cầu hoặc tên tệp của người dùng. */
public final class ProjectNameGenerator {

    private ProjectNameGenerator() {
    }

    public static String generateProjectName(String prompt, String fileName) {
        String conciseName = buildConciseProjectName(prompt, fileName);
        if (conciseName != null) {
            return conciseName;
        }

        if (prompt != null && !prompt.isBlank()) {
            String name = prompt.trim().replaceAll("\\s+", " ");
            
            String[] stopPhrases = {
                "tạo slide về", "tạo bài thuyết trình về", "làm slide về", 
                "hãy tạo slide về", "viết slide về", "thuyết trình về", 
                "bài thuyết trình về", "tạo slide", "tạo bài"
            };
            
            String lowerName = name.toLowerCase();
            for (String phrase : stopPhrases) {
                if (lowerName.startsWith(phrase)) {
                    name = name.substring(phrase.length()).trim();
                    break;
                }
            }
            
            if (!name.isEmpty()) {
                name = Character.toUpperCase(name.charAt(0)) + name.substring(1);
            }
            
            if (name.length() > 40) {
                int lastSpace = name.lastIndexOf(' ', 37);
                if (lastSpace != -1) {
                    name = name.substring(0, lastSpace) + "...";
                } else {
                    name = name.substring(0, 37) + "...";
                }
            }
            
            return name.isEmpty() ? "Dự án không tên" : name;
        }

        if (fileName != null && !fileName.isBlank()) {
            return "Dự án từ file: " + fileName;
        }

        return "Dự án slide mới (" + LocalDateTime.now().format(DateTimeFormatter.ofPattern("dd/MM HH:mm")) + ")";
    }

    static String buildConciseProjectName(String prompt, String fileName) {
        String name = prompt == null ? "" : prompt.trim().replaceAll("\\s+", " ");
        if (!name.isBlank()) {
            // Markdown emphasis around natural-language instructions must not
            // prevent the prompt prefix from being recognized.
            name = name.replaceAll("[*_`]+", "").trim();
            String explicitTopic = name.replaceFirst(
                    "(?iu)^.*?(?:(?:với|về)\\s+)?chủ\\s+đề\\s*:\\s*|^.*?topic\\s*:\\s*",
                    ""
            ).trim();
            if (!explicitTopic.equals(name) && !explicitTopic.isBlank()) {
                name = explicitTopic;
            }
            name = name
                    .replaceFirst("(?iu)^(?:(?:bạn|you)\\s+(?:là|are)\\s+.*?[.!?;:]\\s*)", "")
                    .replaceFirst("(?iu)^(?:hãy\\s+)?(?:tạo|làm|soạn|viết|thiết kế|create|make|prepare|generate)\\s+(?:đúng\\s+|exactly\\s+)?(?:\\d+\\s+)?(?:slide|slides|trang chiếu|bài thuyết trình|bài giảng|presentation|lecture)\\s*", "")
                    .replaceFirst("(?iu)^(?:bằng|in)\\s+(?:tiếng\\s+)?(?:việt|anh|vietnamese|english)\\s*", "")
                    .replaceFirst("(?iu)^(?:về|on|about|chủ đề|topic)\\s+", "");

            String[] instructionMarkers = {
                    "(?iu)[.!?;]\\s*(?=(?:bạn|you)\\s+(?:là|are)\\b)",
                    "(?iu)[.!?;]\\s*(?=(?:yêu cầu|requirements?|hãy|please|đối tượng|audience|phong cách|style|mục tiêu|goal)\\b)",
                    "(?iu)\\s+(?=(?:bạn|you)\\s+(?:là|are)\\s+(?:một\\s+)?(?:chuyên gia|expert)\\b)",
                    "(?iu)\\s+(?=(?:yêu cầu|requirements?|đối tượng|audience|phong cách|style)\\s*:)"
            };
            for (String marker : instructionMarkers) {
                name = name.split(marker, 2)[0].trim();
            }

            name = name
                    .replaceFirst("(?iu)\\s+(?:bằng|in)\\s+(?:tiếng\\s+)?(?:việt|anh|vietnamese|english)\\b.*$", "")
                    .replaceFirst("(?iu)[,;:]?\\s+(?:gồm|bao gồm|with|including)\\s+\\d+\\s+(?:slide|slides|trang).*$", "")
                    .replaceAll("^[\\s:,.\\-–—]+|[\\s:,.\\-–—]+$", "")
                    .trim();

            if (!name.isBlank() && !name.matches("(?iu)^(?:slide|slides|presentation|bài giảng|bài thuyết trình)$")) {
                name = Character.toUpperCase(name.charAt(0)) + name.substring(1);
                if (name.length() > 64) {
                    int lastSpace = name.lastIndexOf(' ', 61);
                    name = (lastSpace > 20 ? name.substring(0, lastSpace) : name.substring(0, 61)) + "...";
                }
                return name;
            }
        }

        if (fileName != null && !fileName.isBlank()) {
            String cleanFileName = fileName
                    .replaceFirst("(?i)\\.(pdf|docx?|pptx?|txt)$", "")
                    .replaceAll("[_-]+", " ")
                    .replaceAll("\\s+", " ")
                    .trim();
            if (!cleanFileName.isBlank()) {
                return Character.toUpperCase(cleanFileName.charAt(0)) + cleanFileName.substring(1);
            }
        }
        return null;
    }

    public static boolean isUsableGeneratedProjectName(String value) {
        String title = value == null ? "" : value.trim();
        if (title.length() < 3 || title.length() > 100) {
            return false;
        }
        return !title.matches(
                "(?iu)^(?:slide|slides|presentation|bài giảng|bài thuyết trình|nội dung|untitled)(?:\\s+\\d+)?$"
        );
    }
}
