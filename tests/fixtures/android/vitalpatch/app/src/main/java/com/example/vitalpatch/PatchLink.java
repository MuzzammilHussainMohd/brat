package com.example.vitalpatch;

import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothGatt;
import android.bluetooth.BluetoothGattCallback;
import android.bluetooth.BluetoothGattCharacteristic;
import android.bluetooth.BluetoothGattDescriptor;
import android.bluetooth.BluetoothGattService;
import android.bluetooth.BluetoothProfile;
import android.content.Context;
import android.os.Build;

import java.security.SecureRandom;

/** Connection to one patch: subscribe, run the handshake, deliver readings. */
final class PatchLink extends BluetoothGattCallback {
    interface Listener {
        void onIdentified(String deviceId, int firmwareMajor, int firmwareMinor);
        void onReading(Reading reading);
        void onHistoryRecord(int index, Reading reading);
    }

    private final Listener listener;
    private final FrameCodec codec = new FrameCodec();
    private BluetoothGatt gatt;
    private BluetoothGattCharacteristic command;
    private int sentNonce;

    PatchLink(Listener listener) {
        this.listener = listener;
    }

    @SuppressWarnings("MissingPermission")
    void connect(Context context, BluetoothDevice device) {
        gatt = device.connectGatt(context, false, this, BluetoothDevice.TRANSPORT_LE);
    }

    @Override
    @SuppressWarnings("MissingPermission")
    public void onConnectionStateChange(BluetoothGatt gatt, int status, int newState) {
        if (newState == BluetoothProfile.STATE_CONNECTED) {
            gatt.discoverServices();
        }
    }

    @Override
    @SuppressWarnings("MissingPermission")
    public void onServicesDiscovered(BluetoothGatt gatt, int status) {
        BluetoothGattService service = gatt.getService(Protocol.SERVICE);
        if (service == null) {
            return;
        }
        command = service.getCharacteristic(Protocol.COMMAND);
        BluetoothGattCharacteristic data = service.getCharacteristic(Protocol.DATA);
        gatt.setCharacteristicNotification(data, true);
        BluetoothGattDescriptor cccd = data.getDescriptor(Protocol.CCCD);
        if (Build.VERSION.SDK_INT >= 33) {
            gatt.writeDescriptor(cccd, BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE);
        } else {
            cccd.setValue(BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE);
            gatt.writeDescriptor(cccd);
        }
    }

    @Override
    public void onDescriptorWrite(BluetoothGatt gatt, BluetoothGattDescriptor descriptor, int status) {
        sentNonce = new SecureRandom().nextInt();
        send(Protocol.OP_HELLO, Commands.hello(sentNonce));
    }

    @SuppressWarnings("MissingPermission")
    void close() {
        if (gatt != null) {
            gatt.close();
            gatt = null;
        }
    }

    void startStreaming(int intervalSeconds) {
        send(Protocol.OP_START_STREAM, Commands.startStream(intervalSeconds));
    }

    void stopStreaming() {
        send(Protocol.OP_STOP_STREAM, Commands.stopStream());
    }

    void requestHistory(int startIndex, int count) {
        send(Protocol.OP_HISTORY, Commands.history(startIndex, count));
    }

    @SuppressWarnings({"MissingPermission", "deprecation"})
    private void send(int opcode, byte[] payload) {
        byte[] frame = codec.encode(opcode, payload);
        if (Build.VERSION.SDK_INT >= 33) {
            gatt.writeCharacteristic(command, frame, BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE);
        } else {
            command.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_NO_RESPONSE);
            command.setValue(frame);
            gatt.writeCharacteristic(command);
        }
    }

    @Override
    public void onCharacteristicChanged(BluetoothGatt gatt, BluetoothGattCharacteristic characteristic, byte[] value) {
        handle(value);
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onCharacteristicChanged(BluetoothGatt gatt, BluetoothGattCharacteristic characteristic) {
        if (Build.VERSION.SDK_INT < 33) {
            handle(characteristic.getValue());
        }
    }

    private void handle(byte[] raw) {
        FrameCodec.Frame frame = FrameCodec.decode(raw);
        if (frame == null) {
            return;
        }
        byte[] p = frame.payload;
        switch (frame.opcode) {
            case Protocol.OP_HELLO | Protocol.REPLY: {
                if (p.length < 12) return;
                StringBuilder id = new StringBuilder();
                for (int i = 0; i < 6; i++) {
                    id.append(String.format("%02X", p[i]));
                }
                int echoedNonce = (p[8] & 0xFF) | (p[9] & 0xFF) << 8 | (p[10] & 0xFF) << 16 | (p[11] & 0xFF) << 24;
                if (echoedNonce != sentNonce) return;
                listener.onIdentified(id.toString(), p[7] & 0xFF, p[6] & 0xFF);
                send(Protocol.OP_SET_TIME, Commands.setTime(System.currentTimeMillis() / 1000));
                break;
            }
            case Protocol.OP_SET_TIME | Protocol.REPLY:
                if (p.length >= 1 && p[0] == 0x00) startStreaming(5);
                break;
            case Protocol.OP_READING: {
                Reading reading = Reading.parse(p, 0);
                if (reading != null) listener.onReading(reading);
                break;
            }
            case Protocol.OP_HISTORY_RECORD: {
                int index = (p[0] & 0xFF) | ((p[1] & 0xFF) << 8);
                Reading reading = Reading.parse(p, 2);
                if (reading != null) listener.onHistoryRecord(index, reading);
                break;
            }
            default:
                break;
        }
    }
}
