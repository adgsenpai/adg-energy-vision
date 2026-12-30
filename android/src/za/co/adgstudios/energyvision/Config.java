package za.co.adgstudios.energyvision;

import android.content.Context;
import android.content.SharedPreferences;
import java.security.SecureRandom;
import org.json.JSONException;
import org.json.JSONObject;

/** Persisted settings. Every value is range-checked before it is stored. */
final class Config {
    private static final String[] KEYS = {"width", "height", "fps", "quality", "exposure", "rotation", "torch_max_s"};
    private static final int[] DEFAULTS = {640, 480, 5, 75, 0, 0, 30};
    private static final int[] MIN = {160, 120, 1, 20, -12, 0, 1};
    private static final int[] MAX = {1280, 960, 15, 95, 12, 270, 300};
    private final SharedPreferences prefs;

    Config(Context c) {
        prefs = c.getSharedPreferences("config", Context.MODE_PRIVATE);
        if (!prefs.contains("token")) {
            byte[] b = new byte[24];
            new SecureRandom().nextBytes(b);
            StringBuilder s = new StringBuilder();
            for (byte x : b) s.append(String.format("%02x", x));
            prefs.edit().putString("token", s.toString()).commit();
        }
    }

    String token() { return prefs.getString("token", ""); }

    boolean setToken(String t) {
        return t != null && t.matches("[A-Za-z0-9_-]{16,128}") && prefs.edit().putString("token", t).commit();
    }

    int get(String key) {
        for (int i = 0; i < KEYS.length; i++) if (KEYS[i].equals(key)) return prefs.getInt(key, DEFAULTS[i]);
        throw new IllegalArgumentException(key);
    }

    JSONObject json() throws JSONException {
        JSONObject o = new JSONObject();
        for (String k : KEYS) o.put(k, get(k));
        return o;
    }

    /** All-or-nothing update. */
    void update(JSONObject o) throws JSONException {
        SharedPreferences.Editor e = prefs.edit();
        java.util.Iterator<String> it = o.keys();
        while (it.hasNext()) {
            String k = it.next();
            int i = java.util.Arrays.asList(KEYS).indexOf(k);
            if (i < 0) throw new IllegalArgumentException("unknown setting: " + k);
            Object raw = o.get(k);
            if (!(raw instanceof Integer)) throw new IllegalArgumentException(k + " must be an integer");
            int v = (Integer) raw;
            if (v < MIN[i] || v > MAX[i]) throw new IllegalArgumentException(k + " must be " + MIN[i] + ".." + MAX[i]);
            if (k.equals("rotation") && v % 90 != 0) throw new IllegalArgumentException("rotation must be 0, 90, 180 or 270");
            e.putInt(k, v);
        }
        e.commit();
    }
}
