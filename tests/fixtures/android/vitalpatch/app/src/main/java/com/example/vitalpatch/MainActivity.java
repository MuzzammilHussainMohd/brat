package com.example.vitalpatch;

import android.app.Activity;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothManager;
import android.os.Bundle;
import android.widget.TextView;

public class MainActivity extends Activity implements PatchLink.Listener {
    static final String EXTRA_ADDRESS = "address";

    private final PatchLink link = new PatchLink(this);
    private TextView status;
    private TextView skinTemp;
    private TextView heartRate;
    private TextView spo2;
    private TextView battery;
    private TextView alert;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);
        status = findViewById(R.id.status);
        skinTemp = findViewById(R.id.skin_temp);
        heartRate = findViewById(R.id.heart_rate);
        spo2 = findViewById(R.id.spo2);
        battery = findViewById(R.id.battery);
        alert = findViewById(R.id.alert);
        findViewById(R.id.stop).setOnClickListener(v -> onStopPressed());

        String address = getIntent().getStringExtra(EXTRA_ADDRESS);
        BluetoothAdapter adapter = getSystemService(BluetoothManager.class).getAdapter();
        if (address != null && adapter != null) {
            link.connect(this, adapter.getRemoteDevice(address));
        }
    }

    @Override
    protected void onDestroy() {
        link.close();
        super.onDestroy();
    }

    @Override
    public void onIdentified(String deviceId, int firmwareMajor, int firmwareMinor) {
        runOnUiThread(() -> status.setText(getString(R.string.status_connected, deviceId, firmwareMajor, firmwareMinor)));
    }

    @Override
    public void onReading(Reading reading) {
        runOnUiThread(() -> show(reading));
    }

    @Override
    public void onHistoryRecord(int index, Reading reading) {
        // History is only stored, not shown, in this fixture.
    }

    void onStopPressed() {
        link.stopStreaming();
        link.requestHistory(0, 16);
    }

    private void show(Reading reading) {
        skinTemp.setText(getString(R.string.format_skin_temp, reading.skinTempCelsius));
        heartRate.setText(getString(R.string.format_heart_rate, reading.heartRateBpm));
        spo2.setText(getString(R.string.format_spo2, reading.spo2Percent));
        battery.setText(getString(R.string.format_battery, reading.batteryPercent));
        if (reading.feverAlert()) {
            alert.setText(R.string.alert_fever);
        } else if (reading.lowOxygenAlert()) {
            alert.setText(R.string.alert_low_spo2);
        } else {
            alert.setText("");
        }
    }
}
