package com.example.vitalpatch;

import java.util.UUID;

final class Protocol {
    static final UUID SERVICE = UUID.fromString("3f6b0a10-6d21-4c8e-9b7a-2e1d5c0f4a01");
    static final UUID COMMAND = UUID.fromString("3f6b0a11-6d21-4c8e-9b7a-2e1d5c0f4a01");
    static final UUID DATA = UUID.fromString("3f6b0a12-6d21-4c8e-9b7a-2e1d5c0f4a01");
    static final UUID CCCD = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb");

    static final byte SOF1 = (byte) 0xC3;
    static final byte SOF2 = (byte) 0x5A;

    static final int OP_HELLO = 0x01;
    static final int OP_SET_TIME = 0x02;
    static final int OP_START_STREAM = 0x10;
    static final int OP_STOP_STREAM = 0x11;
    static final int OP_READING = 0x20;
    static final int OP_HISTORY = 0x30;
    static final int OP_HISTORY_RECORD = 0x31;
    static final int REPLY = 0x80;

    private Protocol() {}
}
