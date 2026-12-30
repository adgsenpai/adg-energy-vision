package za.co.adgstudios.energyvision;

import android.graphics.ImageFormat;
import android.graphics.Rect;
import android.graphics.SurfaceTexture;
import android.graphics.YuvImage;
import android.hardware.Camera;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.util.Log;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Owns the rear camera. All camera calls run on one thread. */
@SuppressWarnings("deprecation")
final class CameraEngine implements Camera.PreviewCallback, Camera.ErrorCallback {
    static final String TAG = "EnergyVision";
    private static final long NO_FRAME_MS = 10_000, IDENTICAL_MS = 60_000;

    private final Config config;
    private final HandlerThread thread = new HandlerThread("camera");
    private final Handler handler;
    private final Object frameLock = new Object();
    private final Object snapshotLock = new Object();
    final AtomicInteger viewers = new AtomicInteger();

    private Camera camera;
    private SurfaceTexture texture;
    private int width, height, failures;
    private long nextEncode, lastChange, openedAt, retryAt;
    private int lastHash;
    private byte[] jpeg;          // guarded by frameLock
    private long jpegSeq;         // guarded by frameLock
    private volatile long lastFrame, torchOffAt;
    private volatile boolean paused, capturing, torch;
    private volatile int restarts;
    private volatile double cameraFps; // what the sensor delivers; falls in dim light
    private volatile String state = "starting", lastError = "";
    private volatile JSONObject capabilities = new JSONObject();

    CameraEngine(Config c) {
        config = c;
        thread.start();
        handler = new Handler(thread.getLooper());
    }

    void start() { handler.post(this::open); }

    void stop() {
        handler.post(this::close);
        thread.quitSafely();
    }

    void restart(String why) {
        handler.post(() -> { Log.w(TAG, "camera restart: " + why); restarts++; close(); failures = 0; open(); });
    }

    void setPaused(boolean p) {
        if (p == paused) return;
        paused = p;
        handler.post(() -> { if (p) { close(); state = "paused_hot"; } else { failures = 0; open(); } });
    }

    private void open() {
        if (camera != null || paused) return;
        try {
            int id = 0;
            Camera.CameraInfo info = new Camera.CameraInfo();
            for (int i = 0; i < Camera.getNumberOfCameras(); i++) {
                Camera.getCameraInfo(i, info);
                if (info.facing == Camera.CameraInfo.CAMERA_FACING_BACK) { id = i; break; }
            }
            camera = Camera.open(id);
            camera.setErrorCallback(this);
            Camera.Parameters p = camera.getParameters();
            Camera.Size v = closest(p.getSupportedPreviewSizes(), config.get("width"), config.get("height"));
            Camera.Size s = largest(p.getSupportedPictureSizes());
            width = v.width;
            height = v.height;
            p.setPreviewFormat(ImageFormat.NV21);
            p.setPreviewSize(width, height);
            p.setPictureFormat(ImageFormat.JPEG);
            p.setPictureSize(s.width, s.height);
            p.setJpegQuality(95);
            p.setRotation(config.get("rotation"));
            int ev = config.get("exposure");
            p.setExposureCompensation(Math.max(p.getMinExposureCompensation(), Math.min(p.getMaxExposureCompensation(), ev)));
            capabilities = describe(p);
            camera.setParameters(p);
            texture = new SurfaceTexture(0);
            camera.setPreviewTexture(texture);
            for (int i = 0; i < 3; i++) camera.addCallbackBuffer(new byte[width * height * 3 / 2]);
            startPreview();
            state = "running";
        } catch (Exception e) {
            lastError = "open: " + e.getMessage();
            Log.e(TAG, "camera open failed", e);
            close();
            state = "error";
            failures++;
            retryAt = SystemClock.elapsedRealtime() + Math.min(60_000, 1000L << Math.min(failures, 6));
        }
    }

    private void startPreview() {
        camera.setPreviewCallbackWithBuffer(this);
        camera.startPreview();
        openedAt = lastFrame = lastChange = SystemClock.elapsedRealtime();
    }

    private void close() {
        torch = false;
        if (camera != null) {
            try { camera.setPreviewCallbackWithBuffer(null); camera.stopPreview(); } catch (RuntimeException e) { Log.w(TAG, "stop", e); }
            camera.release();
            camera = null;
        }
        if (texture != null) { texture.release(); texture = null; }
        state = "stopped";
    }

    /** Called by the service every few seconds: retries, frozen-frame recovery, torch timeout. */
    void check() {
        handler.post(() -> {
            long now = SystemClock.elapsedRealtime();
            if (camera == null) { if (!paused && now >= retryAt) open(); return; }
            if (torch && now >= torchOffAt) applyTorch(false);
            if (capturing) return;
            if (now - lastFrame > NO_FRAME_MS) recover("no frames");
            else if (now - lastChange > IDENTICAL_MS) recover("frozen image");
            else if (now - openedAt > 60_000) failures = 0;
        });
    }

    private void recover(String why) {
        Log.w(TAG, "camera recovery: " + why);
        lastError = why;
        restarts++;
        failures++;
        close();
        state = "recovering";
        retryAt = SystemClock.elapsedRealtime() + Math.min(60_000, 1000L << Math.min(failures, 6));
    }

    @Override public void onError(int error, Camera c) { if (c == camera) recover("driver error " + error); }

    @Override public void onPreviewFrame(byte[] data, Camera c) {
        if (data == null || c != camera) return;
        long now = SystemClock.elapsedRealtime();
        long gap = now - lastFrame;
        if (gap > 0 && gap < 2000) cameraFps = cameraFps == 0 ? 1000.0 / gap : cameraFps * .9 + 100.0 / gap;
        lastFrame = now;
        int interval = 1000 / config.get("fps");
        if (now >= nextEncode) {
            // Keep to a schedule, so the average is right when the sensor's rate is not a multiple of ours.
            nextEncode = Math.max(nextEncode + interval, now - interval);
            int h = 1;
            for (int i = 0; i < width * height; i += 97) h = 31 * h + data[i];
            if (h != lastHash) { lastHash = h; lastChange = now; }
            if (viewers.get() > 0) {
                ByteArrayOutputStream out = new ByteArrayOutputStream(64 * 1024);
                new YuvImage(data, ImageFormat.NV21, width, height, null)
                        .compressToJpeg(new Rect(0, 0, width, height), config.get("quality"), out);
                synchronized (frameLock) { jpeg = out.toByteArray(); jpegSeq++; frameLock.notifyAll(); }
            }
        }
        c.addCallbackBuffer(data);
    }

    long seq() { synchronized (frameLock) { return jpegSeq; } }

    /** Waits for a frame newer than seq; returns null on timeout. */
    byte[] nextFrame(long seq, long timeoutMs) throws InterruptedException {
        long end = SystemClock.elapsedRealtime() + timeoutMs;
        synchronized (frameLock) {
            while (jpegSeq <= seq) {
                long left = end - SystemClock.elapsedRealtime();
                if (left <= 0) return null;
                frameLock.wait(left);
            }
            return jpeg;
        }
    }

    /** Full-resolution photograph. One at a time. */
    byte[] snapshot() throws IOException, InterruptedException {
        synchronized (snapshotLock) {
            final CountDownLatch done = new CountDownLatch(1);
            final byte[][] result = new byte[1][];
            handler.post(() -> {
                if (camera == null) { done.countDown(); return; }
                capturing = true;
                try {
                    camera.takePicture(null, null, (d, c) -> {
                        result[0] = d;
                        capturing = false;
                        try {
                            // The preview buffers are still queued; adding more here would leak them.
                            if (c == camera) startPreview();
                        } catch (RuntimeException e) { recover("preview after photo: " + e.getMessage()); }
                        done.countDown();
                    });
                } catch (RuntimeException e) {
                    capturing = false;
                    recover("takePicture: " + e.getMessage());
                    done.countDown();
                }
            });
            if (!done.await(15, TimeUnit.SECONDS)) {
                capturing = false;
                handler.post(() -> recover("photo timed out"));
            }
            if (result[0] == null) throw new IOException("camera not ready: " + state + " " + lastError);
            return result[0];
        }
    }

    boolean torchSupported() { return capabilities.optBoolean("torch"); }

    void setTorch(boolean on) {
        torchOffAt = SystemClock.elapsedRealtime() + config.get("torch_max_s") * 1000L;
        handler.post(() -> applyTorch(on));
    }

    private void applyTorch(boolean on) {
        if (camera == null || !torchSupported()) return;
        try {
            Camera.Parameters p = camera.getParameters();
            p.setFlashMode(on ? Camera.Parameters.FLASH_MODE_TORCH : Camera.Parameters.FLASH_MODE_OFF);
            camera.setParameters(p);
            torch = on;
        } catch (RuntimeException e) { lastError = "torch: " + e.getMessage(); }
    }

    JSONObject capabilities() { return capabilities; }

    JSONObject status() throws JSONException {
        return new JSONObject().put("state", state).put("width", width).put("height", height)
                .put("last_frame_age_ms", lastFrame == 0 ? -1 : SystemClock.elapsedRealtime() - lastFrame)
                .put("camera_fps", Math.round(cameraFps * 10) / 10.0).put("restarts", restarts).put("torch", torch).put("viewers", viewers.get()).put("last_error", lastError);
    }

    private static JSONObject describe(Camera.Parameters p) throws JSONException {
        List<String> flash = p.getSupportedFlashModes();
        JSONArray fps = new JSONArray();
        for (int[] r : p.getSupportedPreviewFpsRange()) fps.put(new JSONArray(Arrays.asList(r[0] / 1000.0, r[1] / 1000.0)));
        return new JSONObject().put("preview_sizes", sizes(p.getSupportedPreviewSizes()))
                .put("picture_sizes", sizes(p.getSupportedPictureSizes())).put("fps_ranges", fps)
                .put("focus_modes", new JSONArray(p.getSupportedFocusModes()))
                .put("flash_modes", flash == null ? new JSONArray() : new JSONArray(flash))
                .put("torch", flash != null && flash.contains(Camera.Parameters.FLASH_MODE_TORCH))
                .put("exposure_min", p.getMinExposureCompensation()).put("exposure_max", p.getMaxExposureCompensation())
                .put("exposure_step", p.getExposureCompensationStep());
    }

    private static JSONArray sizes(List<Camera.Size> l) {
        JSONArray a = new JSONArray();
        for (Camera.Size s : l) a.put(s.width + "x" + s.height);
        return a;
    }

    private static Camera.Size largest(List<Camera.Size> l) {
        Camera.Size best = l.get(0);
        for (Camera.Size s : l) if ((long) s.width * s.height > (long) best.width * best.height) best = s;
        return best;
    }

    private static Camera.Size closest(List<Camera.Size> l, int w, int h) {
        Camera.Size best = l.get(0);
        for (Camera.Size s : l)
            if (Math.abs(s.width - w) + Math.abs(s.height - h) < Math.abs(best.width - w) + Math.abs(best.height - h)) best = s;
        return best;
    }
}
