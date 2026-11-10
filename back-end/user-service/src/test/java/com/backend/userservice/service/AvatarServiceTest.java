package com.backend.userservice.service;

import org.junit.jupiter.api.Test;

import java.nio.charset.StandardCharsets;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

class AvatarServiceTest {

    @Test
    void recognisesImagesByTheirSignature() {
        assertEquals("jpg", AvatarService.imageExtension(new byte[]{(byte) 0xFF, (byte) 0xD8, (byte) 0xFF, 0x00}));
        assertEquals("png", AvatarService.imageExtension(new byte[]{(byte) 0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A}));
        assertEquals("webp", AvatarService.imageExtension("RIFF\0\0\0\0WEBPVP8 ".getBytes(StandardCharsets.ISO_8859_1)));
    }

    @Test
    void rejectsAnythingElseEvenWithAnImageName() {
        assertNull(AvatarService.imageExtension("<svg onload=alert(1)>".getBytes(StandardCharsets.UTF_8)));
        assertNull(AvatarService.imageExtension("GIF89a".getBytes(StandardCharsets.US_ASCII)));
        assertNull(AvatarService.imageExtension(new byte[0]));
    }

    @Test
    void servesTheContentTypeOfTheStoredName() {
        assertEquals("image/png", AvatarService.contentType("0b8f.png"));
        assertEquals("image/webp", AvatarService.contentType("0b8f.webp"));
        assertEquals("image/jpeg", AvatarService.contentType("0b8f.jpg"));
    }
}
