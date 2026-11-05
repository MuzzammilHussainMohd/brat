package com.example.vitalpatch;

import java.util.Arrays;

/** C3 5A | seq | opcode | len | payload | crc16-kermit (LE) over seq..payload. */
final class FrameCodec {
    static final class Frame {
        final int seq;
        final int opcode;
        final byte[] payload;

        Frame(int seq, int opcode, byte[] payload) {
            this.seq = seq;
            this.opcode = opcode;
            this.payload = payload;
        }
    }

    private int nextSeq = 0;

    byte[] encode(int opcode, byte[] payload) {
        byte[] out = new byte[5 + payload.length + 2];
        out[0] = Protocol.SOF1;
        out[1] = Protocol.SOF2;
        out[2] = (byte) nextSeq;
        out[3] = (byte) opcode;
        out[4] = (byte) payload.length;
        System.arraycopy(payload, 0, out, 5, payload.length);
        int crc = Crc16.compute(out, 2, 3 + payload.length);
        out[5 + payload.length] = (byte) (crc & 0xFF);
        out[6 + payload.length] = (byte) (crc >> 8);
        nextSeq = (nextSeq + 1) & 0xFF;
        return out;
    }

    static Frame decode(byte[] raw) {
        if (raw == null || raw.length < 7 || raw[0] != Protocol.SOF1 || raw[1] != Protocol.SOF2) {
            return null;
        }
        int length = raw[4] & 0xFF;
        if (raw.length != 7 + length) {
            return null;
        }
        int expected = (raw[5 + length] & 0xFF) | ((raw[6 + length] & 0xFF) << 8);
        if (Crc16.compute(raw, 2, 3 + length) != expected) {
            return null;
        }
        return new Frame(raw[2] & 0xFF, raw[3] & 0xFF, Arrays.copyOfRange(raw, 5, 5 + length));
    }
}
