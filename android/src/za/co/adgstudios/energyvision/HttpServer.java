package za.co.adgstudios.energyvision;

import android.util.Base64;
import android.util.Log;
import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.SynchronousQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import org.json.JSONException;
import org.json.JSONObject;

/** Small HTTP/1.1 server: one request per connection, bounded threads, headers and bodies. */
final class HttpServer extends Thread {
    static final int PORT = 8080;
    private static final int MAX_CLIENTS = 8, MAX_STREAMS = 3, MAX_HEADER = 8192, MAX_BODY = 4096, TIMEOUT_MS = 10_000;

    private final CameraService service;
    private final Config config;
    private final CameraEngine engine;
    private final ThreadPoolExecutor pool = new ThreadPoolExecutor(0, MAX_CLIENTS, 30, TimeUnit.SECONDS, new SynchronousQueue<>());
    private volatile boolean running = true;
    private volatile ServerSocket listener;

    HttpServer(CameraService s, Config c, CameraEngine e) {
        super("http");
        service = s;
        config = c;
        engine = e;
    }

    void shutdown() {
        running = false;
        try { if (listener != null) listener.close(); } catch (IOException ignored) { }
        pool.shutdownNow();
    }

    @Override public void run() {
        while (running) {
            try (ServerSocket s = new ServerSocket()) {
                listener = s;
                s.setReuseAddress(true);
                s.bind(new InetSocketAddress(PORT), 16);
                while (running) accept(s.accept());
            } catch (IOException e) {
                if (!running) return;
                Log.e(CameraEngine.TAG, "http listener", e);
                try { Thread.sleep(3000); } catch (InterruptedException x) { return; }
            }
        }
    }

    private void accept(Socket c) {
        try {
            pool.execute(() -> {
                try { handle(c); } catch (IOException ignored) { // client went away
                } catch (Exception e) { Log.e(CameraEngine.TAG, "request", e); } finally { closeQuietly(c); }
            });
        } catch (RejectedExecutionException e) { closeQuietly(c); }
    }

    private static void closeQuietly(Socket c) { try { c.close(); } catch (IOException ignored) { } }

    private void handle(Socket c) throws Exception {
        c.setSoTimeout(TIMEOUT_MS);
        c.setTcpNoDelay(true);
        OutputStream out = c.getOutputStream();
        InetAddress peer = c.getInetAddress();
        if (!peer.isLoopbackAddress() && !peer.isSiteLocalAddress() && !peer.isLinkLocalAddress()) return;
        InputStream in = new BufferedInputStream(c.getInputStream());
        String head = readHead(in);
        if (head == null) { error(out, 431, "headers too large"); return; }
        String[] lines = head.split("\r\n");
        String[] req = lines[0].split(" ");
        if (req.length != 3) { error(out, 400, "bad request"); return; }
        Map<String, String> h = new HashMap<>();
        for (int i = 1; i < lines.length; i++) {
            int k = lines[i].indexOf(':');
            if (k > 0) h.put(lines[i].substring(0, k).trim().toLowerCase(Locale.ROOT), lines[i].substring(k + 1).trim());
        }
        if (!authorised(h.get("authorization"))) {
            Thread.sleep(300);
            send(out, 401, "application/json", "{\"error\":\"unauthorised\"}".getBytes(StandardCharsets.UTF_8), "WWW-Authenticate: Basic realm=\"Energy Vision\"\r\n");
            return;
        }
        String path = req[1].split("\\?")[0];
        if (req[0].equals("GET")) get(path, c, out);
        else if (req[0].equals("POST")) post(path, h, in, out);
        else error(out, 405, "method not allowed");
    }

    private void get(String path, Socket c, OutputStream out) throws Exception {
        switch (path) {
            case "/": send(out, 200, "text/html; charset=utf-8", asset("index.html"), ""); break;
            case "/health": {
                JSONObject cam = engine.status();
                boolean ok = "running".equals(cam.getString("state")) && cam.getLong("last_frame_age_ms") < 10_000;
                json(out, ok ? 200 : 503, new JSONObject().put("ok", ok).put("camera", cam.getString("state")));
                break;
            }
            case "/status": json(out, 200, service.status()); break;
            case "/config": json(out, 200, config.json()); break;
            case "/capabilities": json(out, 200, engine.capabilities()); break;
            case "/snapshot":
                try { send(out, 200, "image/jpeg", engine.snapshot(), ""); } catch (IOException e) { error(out, 503, e.getMessage()); }
                break;
            case "/stream": stream(c, out); break;
            default: error(out, 404, "not found");
        }
    }

    private void post(String path, Map<String, String> h, InputStream in, OutputStream out) throws Exception {
        // Browsers cannot add this header cross-site without CORS, which blocks forged requests.
        if (!h.containsKey("x-energyvision")) { error(out, 403, "X-EnergyVision header required"); return; }
        int len;
        try { len = Integer.parseInt(h.containsKey("content-length") ? h.get("content-length") : "0"); } catch (NumberFormatException e) { len = -1; }
        if (len < 0 || len > MAX_BODY) { error(out, 413, "body too large or invalid"); return; }
        byte[] body = new byte[len];
        for (int n = 0; n < len; ) { int r = in.read(body, n, len - n); if (r < 0) return; n += r; }
        switch (path) {
            case "/config":
                try { config.update(new JSONObject(new String(body, StandardCharsets.UTF_8))); }
                catch (JSONException | IllegalArgumentException e) { error(out, 400, e.getMessage()); return; }
                engine.restart("settings changed");
                json(out, 200, config.json());
                break;
            case "/flash/on":
            case "/flash/off":
                if (!engine.torchSupported()) { error(out, 409, "this camera has no torch"); return; }
                engine.setTorch(path.endsWith("on"));
                json(out, 200, new JSONObject().put("ok", true));
                break;
            case "/camera/restart":
                engine.restart("requested");
                json(out, 200, new JSONObject().put("ok", true));
                break;
            default: error(out, 404, "not found");
        }
    }

    private void stream(Socket c, OutputStream out) throws Exception {
        if (engine.viewers.incrementAndGet() > MAX_STREAMS) {
            engine.viewers.decrementAndGet();
            error(out, 503, "too many viewers");
            return;
        }
        // A client that stops reading blocks write(); closing the socket from a timer frees the thread.
        final long[] progress = {System.nanoTime()};
        Thread guard = new Thread(() -> {
            try {
                while (System.nanoTime() - progress[0] < 20_000_000_000L) Thread.sleep(2000);
                closeQuietly(c);
            } catch (InterruptedException ignored) { }
        }, "stream-guard");
        guard.start();
        try {
            out.write(("HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary=frame\r\n"
                    + "Cache-Control: no-store\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
            long seq = engine.seq();
            while (running) {
                byte[] f = engine.nextFrame(seq, 15_000);
                if (f == null) return;
                seq = engine.seq();
                out.write(("--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + f.length + "\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
                out.write(f);
                out.write("\r\n".getBytes(StandardCharsets.US_ASCII));
                out.flush();
                progress[0] = System.nanoTime();
            }
        } finally { guard.interrupt(); engine.viewers.decrementAndGet(); }
    }

    /** Accepts "Bearer TOKEN" or Basic auth with any user name and the token as password. */
    private boolean authorised(String a) {
        if (a == null) return false;
        String given = "";
        if (a.startsWith("Bearer ")) given = a.substring(7);
        else if (a.startsWith("Basic ")) {
            try {
                String s = new String(Base64.decode(a.substring(6), Base64.DEFAULT), StandardCharsets.UTF_8);
                given = s.substring(s.indexOf(':') + 1);
            } catch (IllegalArgumentException e) { return false; }
        }
        return MessageDigest.isEqual(given.getBytes(StandardCharsets.UTF_8), config.token().getBytes(StandardCharsets.UTF_8));
    }

    private static String readHead(InputStream in) throws IOException {
        ByteArrayOutputStream b = new ByteArrayOutputStream();
        int match = 0;
        long end = System.nanoTime() + TIMEOUT_MS * 1_000_000L;
        while (match < 4) {
            int x = in.read();
            if (x < 0 || System.nanoTime() > end) throw new IOException("incomplete request");
            b.write(x);
            if (b.size() > MAX_HEADER) return null;
            match = x == (match % 2 == 0 ? '\r' : '\n') ? match + 1 : x == '\r' ? 1 : 0;
        }
        return b.toString("UTF-8").trim();
    }

    private byte[] asset(String name) throws IOException {
        try (InputStream in = service.getAssets().open(name)) {
            ByteArrayOutputStream b = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            for (int n; (n = in.read(buf)) > 0; ) b.write(buf, 0, n);
            return b.toByteArray();
        }
    }

    private static void json(OutputStream o, int code, JSONObject j) throws IOException {
        send(o, code, "application/json", j.toString().getBytes(StandardCharsets.UTF_8), "");
    }

    private static void error(OutputStream o, int code, String msg) throws IOException, JSONException {
        json(o, code, new JSONObject().put("error", msg));
    }

    private static void send(OutputStream o, int code, String type, byte[] body, String extra) throws IOException {
        o.write(("HTTP/1.1 " + code + " " + (code < 400 ? "OK" : "Error") + "\r\nContent-Type: " + type + "\r\nContent-Length: " + body.length
                + "\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\nConnection: close\r\n" + extra + "\r\n")
                .getBytes(StandardCharsets.US_ASCII));
        o.write(body);
        o.flush();
    }
}
