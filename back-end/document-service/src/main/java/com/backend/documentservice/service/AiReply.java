package com.backend.documentservice.service;

import com.fasterxml.jackson.databind.JsonNode;

/**
 * Reads ai-service replies. Every reply, success or error, has the same frame
 * {"code": "OK" | "<ERROR_CODE>", "message": "...", "data": ...}; the payload each caller wants is {@code data}.
 * A reply without that frame (an older ai-service) is returned as it is, so the two services can be deployed in
 * either order.
 */
final class AiReply {

    private AiReply() {
    }

    /** The payload of a reply: its {@code data}, or the reply itself when it has no frame. */
    static JsonNode data(JsonNode reply) {
        if (reply != null && reply.has("code") && reply.has("message") && reply.has("data")) {
            return reply.get("data");
        }
        return reply;
    }

    /** The user-facing reason of an error reply ({@code message}, or {@code detail} from an older ai-service), or null. */
    static String errorMessage(JsonNode reply) {
        if (reply == null) {
            return null;
        }
        for (String field : new String[] {"message", "detail"}) {
            JsonNode value = reply.path(field);
            if (value.isTextual() && !value.asText().isBlank()) {
                return value.asText();
            }
        }
        return null;
    }
}
