package za.co.adgstudios.energyviewer;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.util.Log;
import android.webkit.CookieManager;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Asks the server for new alerts about every 15 minutes, which is the shortest period Android allows. */
public class AlertJob extends JobService {
    private static final int PERIODIC = 1, NOW = 2, SIGN_IN = -1;
    private Thread worker;

    static void schedule(Context c) {
        JobScheduler s = c.getSystemService(JobScheduler.class);
        if (s.getPendingJob(PERIODIC) != null) return;
        s.schedule(new JobInfo.Builder(PERIODIC, new ComponentName(c, AlertJob.class)).setPeriodic(15 * 60_000L)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build());
    }

    static void checkSoon(Context c) {
        c.getSystemService(JobScheduler.class).schedule(new JobInfo.Builder(NOW, new ComponentName(c, AlertJob.class))
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setMinimumLatency(1500).build());
    }

    static void channels(Context c) {
        NotificationManager m = c.getSystemService(NotificationManager.class);
        NotificationChannel critical = new NotificationChannel("critical", "Emergency and critical", NotificationManager.IMPORTANCE_HIGH);
        critical.setDescription("Electricity is nearly finished");
        critical.enableVibration(true);
        critical.setVibrationPattern(new long[] {0, 700, 300, 700, 300, 700});
        critical.setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM),
                new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).build());
        m.createNotificationChannel(critical);
        m.createNotificationChannel(new NotificationChannel("warning", "Top up, high use and camera problems", NotificationManager.IMPORTANCE_HIGH));
        m.createNotificationChannel(new NotificationChannel("good", "Good news", NotificationManager.IMPORTANCE_DEFAULT));
    }

    @Override public boolean onStartJob(JobParameters p) {
        worker = new Thread(() -> {
            try { check(); } catch (IOException | JSONException e) { Log.w("EnergyVision", "alert check failed: " + e); }
            jobFinished(p, false);
        });
        worker.start();
        return true;
    }

    @Override public boolean onStopJob(JobParameters p) { if (worker != null) worker.interrupt(); return false; }

    private void check() throws IOException, JSONException {
        String server = getString(R.string.server), cookie = CookieManager.getInstance().getCookie(server);
        SharedPreferences prefs = getSharedPreferences("alerts", MODE_PRIVATE);
        if (cookie == null || !cookie.contains("ev_session")) return; // never signed in
        long last = prefs.getLong("last", -1);
        HttpURLConnection h = (HttpURLConnection) new URL(server + "/api/events?limit=20&after=" + Math.max(0, last)).openConnection();
        h.setConnectTimeout(20_000);
        h.setReadTimeout(20_000);
        h.setInstanceFollowRedirects(false);
        h.setRequestProperty("Cookie", cookie);
        JSONArray events;
        try {
            int code = h.getResponseCode();
            if (code == 401 && !prefs.getBoolean("signed_out", false)) {
                show(SIGN_IN, "warning", "Sign in again", "Alerts are off until you sign in.", System.currentTimeMillis());
                prefs.edit().putBoolean("signed_out", true).apply();
            }
            if (code != 200) return;
            events = new JSONArray(read(h.getInputStream()));
        } finally { h.disconnect(); }
        prefs.edit().putBoolean("signed_out", false).apply();
        getSystemService(NotificationManager.class).cancel(SIGN_IN);
        // Newest first. On the first check show only the newest alert, not the whole history.
        for (int i = (last < 0 ? Math.min(1, events.length()) : events.length()) - 1; i >= 0; i--) {
            JSONObject e = events.getJSONObject(i);
            String severity = e.getString("severity");
            if (severity.equals("info")) continue;
            // One card per kind, so a new balance replaces the old one.
            show(e.getString("kind").hashCode() & 0x7fffffff, severity.equals("good") ? "good" : severity.equals("warning") ? "warning" : "critical",
                    e.getString("title"), e.getString("body"), (long) (e.getDouble("ts") * 1000));
        }
        if (events.length() > 0) last = events.getJSONObject(0).getLong("id");
        prefs.edit().putLong("last", Math.max(0, last)).apply();
    }

    private void show(int id, String channel, String title, String body, long when) {
        channels(this);
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        int colour = channel.equals("critical") ? 0xffdc3c3d : channel.equals("warning") ? 0xfffbb315 : 0xff0aac23;
        getSystemService(NotificationManager.class).notify(id, new Notification.Builder(this, channel).setSmallIcon(R.drawable.bolt)
                .setContentTitle(title).setContentText(body).setStyle(new Notification.BigTextStyle().bigText(body)).setColor(colour)
                .setContentIntent(open).setAutoCancel(true).setWhen(when).setShowWhen(true)
                .setCategory(channel.equals("critical") ? Notification.CATEGORY_ALARM : Notification.CATEGORY_STATUS).build());
    }

    private static String read(InputStream in) throws IOException {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        byte[] b = new byte[8192];
        for (int n; (n = in.read(b)) > 0; ) { o.write(b, 0, n); if (o.size() > 1_000_000) throw new IOException("too large"); }
        return o.toString("UTF-8");
    }
}
