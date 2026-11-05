package com.example.vitalpatch;

/** CRC-16/KERMIT: poly 0x1021 reflected (0x8408), init 0, no final xor. */
final class Crc16 {
    static int compute(byte[] data, int offset, int length) {
        int crc = 0x0000;
        for (int i = offset; i < offset + length; i++) {
            crc ^= data[i] & 0xFF;
            for (int bit = 0; bit < 8; bit++) {
                crc = (crc & 1) != 0 ? (crc >>> 1) ^ 0x8408 : crc >>> 1;
            }
        }
        return crc & 0xFFFF;
    }

    private Crc16() {}
}
