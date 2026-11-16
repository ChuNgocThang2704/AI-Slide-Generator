package com.backend.documentservice.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.nio.charset.StandardCharsets;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

class TextEncodingFixerTest {

    private static String garble(String text) {
        return new String(text.getBytes(StandardCharsets.UTF_8), StandardCharsets.ISO_8859_1);
    }

    @Test
    void repairsVietnameseThatWasEncodedTwice() {
        assertEquals("Tiếng Việt", TextEncodingFixer.fixDoubleEncoding(garble("Tiếng Việt")));
    }

    @Test
    void leavesCorrectTextAlone() {
        assertEquals("Tiếng Việt", TextEncodingFixer.fixDoubleEncoding("Tiếng Việt"));
        assertEquals("Plain ASCII", TextEncodingFixer.fixDoubleEncoding("Plain ASCII"));
    }

    @Test
    void passesNullAndEmptyThrough() {
        assertNull(TextEncodingFixer.fixDoubleEncoding(null));
        assertEquals("", TextEncodingFixer.fixDoubleEncoding(""));
    }

    @Test
    void repairsEveryStringInsideNestedJson() throws Exception {
        ObjectMapper mapper = new ObjectMapper();
        JsonNode node = mapper.readTree("{\"title\":\"" + garble("Nội dung") + "\",\"bullets\":[\""
                + garble("Kế hoạch") + "\",\"ok\"],\"count\":3}");

        JsonNode fixed = TextEncodingFixer.fixJsonNodeEncoding(node);

        assertEquals("Nội dung", fixed.get("title").asText());
        assertEquals("Kế hoạch", fixed.get("bullets").get(0).asText());
        assertEquals("ok", fixed.get("bullets").get(1).asText());
        assertEquals(3, fixed.get("count").asInt());
    }
}
