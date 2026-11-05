package com.example.vitalpatch;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;

/** One vital-signs sample: u32 time, s16 skin temp (0.01 C), u8 HR, u8 SpO2, u8 battery. */
final class Reading {
    static final int SIZE = 9;

    final long timestamp;
    final double skinTempCelsius;
    final int heartRateBpm;
    final int spo2Percent;
    final int batteryPercent;

    private Reading(long timestamp, double skinTempCelsius, int heartRateBpm, int spo2Percent, int batteryPercent) {
        this.timestamp = timestamp;
        this.skinTempCelsius = skinTempCelsius;
        this.heartRateBpm = heartRateBpm;
        this.spo2Percent = spo2Percent;
        this.batteryPercent = batteryPercent;
    }

    static Reading parse(byte[] payload, int offset) {
        if (payload.length < offset + SIZE) {
            return null;
        }
        ByteBuffer buffer = ByteBuffer.wrap(payload, offset, SIZE).order(ByteOrder.LITTLE_ENDIAN);
        long timestamp = buffer.getInt() & 0xFFFFFFFFL;
        short rawTemp = (short) ((payload[offset + 4] & 0xFF) | (payload[offset + 5] << 8));
        int heartRate = payload[offset + 6] & 0xFF;
        int spo2 = payload[offset + 7] & 0xFF;
        int battery = payload[offset + 8] & 0xFF;
        return new Reading(timestamp, rawTemp / 100.0, heartRate, spo2, battery);
    }

    boolean feverAlert() {
        return skinTempCelsius >= 38.0;
    }

    boolean lowOxygenAlert() {
        return spo2Percent < 92;
    }
}
