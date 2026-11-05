package com.example.vitalpatch;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;

/** Payloads the app sends. Mixes ByteBuffer and hand-written shifts, as real apps do. */
final class Commands {
    static byte[] hello(int clientNonce) {
        return ByteBuffer.allocate(4).order(ByteOrder.LITTLE_ENDIAN).putInt(clientNonce).array();
    }

    static byte[] setTime(long epochSeconds) {
        return new byte[] {
            (byte) epochSeconds,
            (byte) (epochSeconds >> 8),
            (byte) (epochSeconds >> 16),
            (byte) (epochSeconds >> 24),
        };
    }

    static byte[] startStream(int intervalSeconds) {
        return new byte[] {(byte) intervalSeconds};
    }

    static byte[] stopStream() {
        return new byte[0];
    }

    static byte[] history(int startIndex, int count) {
        return new byte[] {(byte) startIndex, (byte) (startIndex >> 8), (byte) count};
    }

    private Commands() {}
}
