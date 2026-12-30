package za.co.adgstudios.energyvision;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.net.wifi.WifiConfiguration;
import android.net.wifi.WifiInfo;
import android.net.wifi.WifiManager;
import android.os.BatteryManager;
import android.os.Debug;
import android.os.Handler;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.Log;
import org.json.JSONException;
import org.json.JSONObject;

/** Foreground service that keeps the camera, HTTP server and Wi-Fi alive. */
public class CameraService extends Service {
    private static final int TICK_MS = 5000;
    // Battery temperature in tenths of a degree C.
    private static final int WARN = 430, PAUSE = 480, RESUME = 420;

    private final Handler handler = new Handler();
    private final long started = SystemClock.elapsedRealtime();
    private Config config;
    private CameraEngine engine;
    private HttpServer server;
    private PowerManager.WakeLock wakeLock;
    private WifiManager.WifiLock wifiLock;
    private WifiManager wifi;
    private long wifiLostAt, nextWifiReset;
    private int wifiResets;
    private volatile boolean hot;

    @Override public void onCreate() {
        super.onCreate();
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), 0);
        startForeground(1, new Notification.Builder(this).setSmallIcon(android.R.drawable.ic_menu_camera)
                .setContentTitle("ADG Energy Vision Camera").setContentText("Camera server running")
                .setContentIntent(open).setPriority(Notification.PRIORITY_LOW).setOngoing(true).build());
        wakeLock = ((PowerManager) getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "energyvision:camera");
        wakeLock.acquire();
        wifi = (WifiManager) getSystemService(WIFI_SERVICE);
        wifiLock = wifi.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "energyvision:http");
        wifiLock.acquire();
        config = new Config(this);
        engine = new CameraEngine(config);
        engine.start();
        server = new HttpServer(this, config, engine);
        server.start();
        registerMdns();
        // Restarts the service if the process dies and START_STICKY is not honoured.
        PendingIntent watchdog = PendingIntent.getBroadcast(this, 0, new Intent(this, StartReceiver.class), 0);
        ((AlarmManager) getSystemService(ALARM_SERVICE)).setRepeating(AlarmManager.ELAPSED_REALTIME_WAKEUP,
                SystemClock.elapsedRealtime() + 60_000, 60_000, watchdog);
        handler.post(tick);
    }

    @Override public int onStartCommand(Intent i, int flags, int id) { return START_STICKY; }
    @Override public IBinder onBind(Intent i) { return null; }

    @Override public void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        server.shutdown();
        engine.stop();
        wifiLock.release();
        wakeLock.release();
        super.onDestroy();
    }

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            try {
                int temp = battery().getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0);
                if (temp >= WARN) engine.setTorch(false);
                if (temp >= PAUSE) hot = true; else if (temp <= RESUME) hot = false;
                engine.setPaused(hot);
                engine.check();
                checkWifi();
            } catch (RuntimeException e) { Log.e(CameraEngine.TAG, "tick", e); }
            handler.postDelayed(this, TICK_MS);
        }
    };

    private void checkWifi() {
        long now = SystemClock.elapsedRealtime();
        if (wifiIp(this) != null) { wifiLostAt = 0; wifiResets = 0; return; }
        if (wifiLostAt == 0) { wifiLostAt = now; nextWifiReset = now + 120_000; return; }
        if (now < nextWifiReset) return;
        // Backs off from 2 minutes to 30 minutes.
        nextWifiReset = now + Math.min(1_800_000L, 120_000L << Math.min(wifiResets++, 4));
        Log.w(CameraEngine.TAG, "Wi-Fi down, resetting radio");
        wifi.setWifiEnabled(false);
        handler.postDelayed(() -> { wifi.setWifiEnabled(true); }, 3000);
        // Android stops trying a network after repeated failures; allow it again.
        handler.postDelayed(() -> {
            if (wifi.getConfiguredNetworks() == null) return;
            for (WifiConfiguration n : wifi.getConfiguredNetworks()) wifi.enableNetwork(n.networkId, false);
            wifi.reconnect();
        }, 10_000);
    }

    private void registerMdns() {
        try {
            NsdServiceInfo s = new NsdServiceInfo();
            s.setServiceName("energyvision-camera");
            s.setServiceType("_http._tcp.");
            s.setPort(HttpServer.PORT);
            ((NsdManager) getSystemService(NSD_SERVICE)).registerService(s, NsdManager.PROTOCOL_DNS_SD, new NsdManager.RegistrationListener() {
                @Override public void onRegistrationFailed(NsdServiceInfo i, int e) { Log.w(CameraEngine.TAG, "mDNS failed " + e); }
                @Override public void onUnregistrationFailed(NsdServiceInfo i, int e) { }
                @Override public void onServiceRegistered(NsdServiceInfo i) { }
                @Override public void onServiceUnregistered(NsdServiceInfo i) { }
            });
        } catch (RuntimeException e) { Log.w(CameraEngine.TAG, "mDNS", e); }
    }

    private Intent battery() {
        Intent i = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        return i == null ? new Intent() : i;
    }

    static String wifiIp(Context c) {
        WifiInfo i = ((WifiManager) c.getSystemService(WIFI_SERVICE)).getConnectionInfo();
        int a = i == null ? 0 : i.getIpAddress();
        return a == 0 ? null : (a & 255) + "." + (a >> 8 & 255) + "." + (a >> 16 & 255) + "." + (a >>> 24);
    }

    JSONObject status() throws JSONException {
        Intent b = battery();
        int temp = b.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0);
        WifiInfo w = wifi.getConnectionInfo();
        String ip = wifiIp(this);
        return new JSONObject()
                .put("version", "0.1.0").put("uptime_s", (SystemClock.elapsedRealtime() - started) / 1000)
                .put("device_uptime_s", SystemClock.elapsedRealtime() / 1000).put("clock_ms", System.currentTimeMillis())
                .put("camera", engine.status())
                .put("battery", new JSONObject().put("percent", b.getIntExtra(BatteryManager.EXTRA_LEVEL, -1))
                        .put("temperature_c", temp / 10.0).put("charging", b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0)
                        .put("health", b.getIntExtra(BatteryManager.EXTRA_HEALTH, 0)).put("voltage_mv", b.getIntExtra(BatteryManager.EXTRA_VOLTAGE, 0)))
                .put("thermal", hot ? "paused" : temp >= WARN ? "warning" : "ok")
                .put("wifi", new JSONObject().put("ip", ip == null ? JSONObject.NULL : ip).put("rssi", w.getRssi())
                        .put("link_mbps", w.getLinkSpeed()).put("resets", wifiResets))
                .put("memory_kb", Debug.getPss());
    }
}
